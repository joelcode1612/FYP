"""Read-only CP-REPORT-05 diagnostic using existing local settings only.

Run from the repository root with backend/.venv/Scripts/python.exe.
No configuration, schema, evidence, grant or association is changed. The
primary connection is used for administrative metadata/ownership inspection,
never as an EE-01 or explanation runtime substitute. All connections enforce
default_transaction_read_only and are rolled back. Outputs contain identities
and technical counts, not customer answers or explanation prose.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from uuid import UUID

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sitewise.core.config import settings

TABLES = (
    'fyp.assessment', 'public.m2_assessment_links', 'public.m2_assessments',
    'public.m2_confirmation_snapshots', 'public.m2_business_contexts',
    'public.cq_campaigns', 'public.cq_manifest_releases', 'public.cq_sessions',
    'public.ee01_measurement_snapshots', 'public.ee01_report_readbacks',
    'project1_ai.explanation_results', 'project1_ai.explanation_result_validations',
)
ROLES = ('p1_m2_runtime', 'p1_ee01_runtime', 'p1ai_runtime')


def public_target(raw):
    if not raw:
        return {'configured': False}
    u = make_url(raw)
    return {'configured': True, 'host': u.host, 'port': u.port,
            'database': u.database, 'role': u.username}


def error(exc):
    orig = getattr(exc, 'orig', exc)
    value = str(orig)
    code = getattr(orig, 'pgcode', None)
    category = ('LOCAL_SOCKET_ACCESS_DENIED' if '10013' in value else
                'MISSING_SCHEMA_OBJECT' if code in ('42P01', '3F000') else
                'INSUFFICIENT_PRIVILEGE' if code == '42501' else
                getattr(exc, 'code', None) or type(exc).__name__)
    return {'status': 'BLOCKED', 'category': category, 'sqlstate': code,
            'exception': type(exc).__name__}


def engine(raw):
    return create_engine(raw, hide_parameters=True, pool_pre_ping=True,
                         connect_args={'connect_timeout': 4,
                                       'options': '-c default_transaction_read_only=on -c statement_timeout=10000'})


def identity(c):
    return dict(c.execute(text('''
        SELECT current_database() AS database, inet_server_port() AS port,
               current_user AS effective_role, session_user AS login_role,
               r.rolsuper AS superuser, r.rolbypassrls AS bypassrls,
               current_setting('transaction_read_only') AS read_only
        FROM pg_roles r WHERE r.rolname=current_user
    ''')).mappings().one())


def inspect_metadata(c):
    result = {'identity': identity(c), 'roles': [], 'tables': []}
    for role in ROLES:
        row = c.execute(text('''SELECT rolname,rolcanlogin,rolsuper,rolbypassrls
            FROM pg_roles WHERE rolname=:name'''), {'name': role}).mappings().first()
        result['roles'].append(dict(row) if row else {'rolname': role, 'exists': False})
    result['existing_login_memberships'] = []
    logins = list(c.execute(text('''SELECT rolname,rolsuper,rolbypassrls
        FROM pg_roles WHERE rolcanlogin ORDER BY rolname''')).mappings())
    for login in logins:
        item = dict(login)
        item['member_of'] = {}
        for role in result['roles']:
            if role.get('exists') is not False:
                item['member_of'][role['rolname']] = c.execute(text(
                    "SELECT pg_has_role(:login,:role,'MEMBER')"),
                    {'login': login['rolname'], 'role': role['rolname']}).scalar_one()
        result['existing_login_memberships'].append(item)
    for table in TABLES:
        row = c.execute(text('''SELECT n.nspname AS schema,c.relname,c.relkind,
            c.relrowsecurity AS rls,c.relforcerowsecurity AS force_rls,c.oid
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE c.oid=to_regclass(:table)'''), {'table': table}).mappings().first()
        if not row:
            result['tables'].append({'table': table, 'exists': False})
            continue
        item = {'table': table, **dict(row), 'role_select': {}}
        for role in result['roles']:
            if role.get('exists') is False:
                continue
            item['role_select'][role['rolname']] = c.execute(text(
                "SELECT has_table_privilege(:role,:oid,'SELECT')"),
                {'role': role['rolname'], 'oid': row['oid']}).scalar_one()
        result['tables'].append(item)
    return result


def m2_read(raw, owner, aid):
    from sitewise.repositories.m2_context_bindings import bind_restricted_principal
    e = engine(raw)
    try:
        with e.connect() as c:
            bind_restricted_principal(c, UUID(str(owner)))
            proof = identity(c)
            if (proof['effective_role'], proof['superuser'], proof['bypassrls']) != ('p1_m2_runtime', False, False):
                raise ValueError('M2_RESTRICTED_PRINCIPAL_NOT_ESTABLISHED')
            links = [dict(r) for r in c.execute(text('''
                SELECT l.marketplace_assessment_id,l.m2_assessment_id,l.user_id,
                       l.revoked_at,a.owner_user_id,a.revision,a.confirmed_revision
                FROM public.m2_assessment_links l
                JOIN public.m2_assessments a ON a.id=l.m2_assessment_id
                WHERE l.marketplace_assessment_id=:aid AND l.user_id=:owner
                ORDER BY l.revoked_at NULLS FIRST
            '''), {'aid': aid, 'owner': owner}).mappings()]
            for row in links:
                mid = row['m2_assessment_id']
                row['confirmations'] = [dict(x) for x in c.execute(text('''
                    SELECT id,assessment_revision,actor_user_id,created_at
                    FROM public.m2_confirmation_snapshots
                    WHERE assessment_id=:mid ORDER BY assessment_revision DESC LIMIT 50
                '''), {'mid': mid}).mappings()]
                row['contexts'] = [dict(x) for x in c.execute(text('''
                    SELECT to_jsonb(b)->>'context_id' AS context_id,
                           to_jsonb(b)->>'id' AS id,
                           to_jsonb(b)->>'assessment_revision' AS assessment_revision,
                           to_jsonb(b)->>'confirmation_id' AS confirmation_id,
                           to_jsonb(b)->>'lifecycle_status' AS lifecycle_status
                    FROM public.m2_business_contexts b
                    WHERE to_jsonb(b)->>'assessment_id'=:mid LIMIT 50
                '''), {'mid': str(mid)}).mappings()]
            c.rollback()
            return {'status': 'READ', 'identity': proof, 'links': links}
    finally:
        e.dispose()


def reader_check(raw, expected_role, expected_database, owner, mids, explanation=False):
    if not raw:
        return {'status': 'BLOCKED', 'category': 'EXISTING_READER_CREDENTIALS_NOT_CONFIGURED'}
    u = make_url(raw)
    primary = make_url(settings.database_url)
    if (u.host, u.port, u.database) != (primary.host, primary.port, primary.database) or u.database != expected_database:
        return {'status': 'BLOCKED', 'category': 'DATABASE_TARGET_MISMATCH'}
    if not u.username:
        return {'status': 'BLOCKED', 'category': 'EXPLICIT_READER_LOGIN_REQUIRED'}
    if explanation and u.port != settings.explanation_store_expected_port:
        return {'status': 'BLOCKED', 'category': 'EXPLANATION_EXPECTED_PORT_MISMATCH'}
    e = engine(raw)
    try:
        with e.connect() as c:
            from sitewise.db.research_reader_scope import bind_research_reader
            bind_research_reader(c, expected_role)
            proof = identity(c)
            if (proof['effective_role'], proof['superuser'], proof['bypassrls']) != (expected_role, False, False):
                raise ValueError('RESTRICTED_READER_REQUIRED')
            if proof['database'] != expected_database:
                raise ValueError('SERVER_DATABASE_IDENTITY_MISMATCH')
            c.execute(text("SELECT set_config('project1.actor_id',:owner,true)"), {'owner': str(owner)})
            rows = []
            for mid in mids:
                if explanation:
                    # Identities only. A persisted validated row is not automatically
                    # current, correctly context-bound, or admitted to a report.
                    q = '''SELECT result_id,assessment_id,campaign_id,snapshot_id,
                        question_id,source_fingerprint,context_id,validation_status,
                        execution_kind,stale_reason,admitted
                        FROM project1_ai.explanation_results
                        WHERE assessment_id=:mid AND owner_user_id=:owner'''
                else:
                    q = '''SELECT id,assessment_id,campaign_id,slot_id,
                        question_version,fingerprint,cutoff,created_at
                        FROM public.ee01_measurement_snapshots
                        WHERE assessment_id=:mid AND owner_user_id=:owner'''
                rows.extend(dict(r) for r in c.execute(text(q), {'mid': mid, 'owner': owner}).mappings())
            c.rollback()
            return {'status': 'READ', 'identity': proof, 'historical_row_count': len(rows),
                    'rows': rows, 'reportable_count': None,
                    'note': 'Historical identities only; no admission or measurement-context equivalence is inferred.'}
    finally:
        e.dispose()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--assessment-id', action='append', required=True, type=UUID)
    p.add_argument('--expected-owner-id', type=UUID,
                   help='Optional independently verified signed-in owner UUID; mismatches stop scoped reads.')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    result = {'configuration': {
        'primary': public_target(settings.database_url),
        'm2': public_target(settings.database_url),
        'ee01': public_target(settings.ee01_database_url.get_secret_value()),
        'ee01_expected_database': settings.ee01_expected_database,
        'explanations_enabled': settings.ee01_explanation_enabled,
        'explanation_store': public_target(settings.explanation_store_database_url.get_secret_value()),
        'explanation_expected_database': settings.explanation_store_expected_database,
        'explanation_expected_port': settings.explanation_store_expected_port,
    }, 'assessments': [], 'changes_performed': False}
    e = engine(settings.database_url)
    try:
        with e.connect() as c:
            result['administrative_metadata_only'] = inspect_metadata(c)
            for aid in args.assessment_id:
                row = c.execute(text('''SELECT assessment_id,user_id,property_id
                    FROM fyp.assessment WHERE assessment_id=:id'''), {'id': aid}).mappings().first()
                result['assessments'].append(dict(row) if row else {'assessment_id': aid, 'status': 'NOT_FOUND'})
            c.rollback()
    except Exception as exc:
        result['administrative_metadata_only'] = error(exc)
    finally:
        e.dispose()
    for a in result['assessments']:
        owner = a.get('user_id')
        if owner is None:
            continue
        if args.expected_owner_id is not None and str(owner) != str(args.expected_owner_id):
            a['scope'] = {'status': 'BLOCKED', 'category': 'EXPECTED_SIGNED_IN_OWNER_MISMATCH'}
            continue
        a['owner_identity_source'] = 'Stored owner of explicitly named assessment; not fresh JWT verification'
        try:
            a['m2'] = m2_read(settings.database_url, owner, a['assessment_id'])
        except Exception as exc:
            a['m2'] = error(exc)
        mids = list({r['m2_assessment_id'] for r in a['m2'].get('links', []) if r['revoked_at'] is None})
        for key, raw, role, expected, explanation in (
            ('ee01', settings.ee01_database_url.get_secret_value(), 'p1_ee01_runtime', settings.ee01_expected_database, False),
            ('explanations', settings.explanation_store_database_url.get_secret_value(), 'p1ai_runtime', settings.explanation_store_expected_database, True),
        ):
            try:
                a[key] = reader_check(raw, role, expected, owner, mids, explanation)
            except Exception as exc:
                a[key] = error(exc)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, default=str, indent=2) + '\n', encoding='utf-8')
    print(f'Wrote sanitized read-only diagnostic: {args.output.resolve()}')
    return 2 if result.get('administrative_metadata_only', {}).get('status') == 'BLOCKED' else 0


if __name__ == '__main__':
    raise SystemExit(main())
