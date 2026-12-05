"""Owner-authorized two-connector provisioning. Never prints credentials.

Run in ordinary local PowerShell. No schema/evidence/policy changes, provider
calls or extra object grants. Secret configuration is written only to ignored
backend/.env after the provisioning transaction commits, before verification.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
from sitewise.core.config import settings
from sitewise.db.research_reader_scope import bind_research_reader
from cp_report05_readonly_audit import error, identity, m2_read, reader_check

PAIRS = (('sitewise_ee01_reader', 'p1_ee01_runtime'),
         ('sitewise_explanation_reader', 'p1ai_runtime'))
AID = UUID('25f6e217-4b00-476c-85ef-69ac2eb5c523')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
TARGET = 'Final_Location_Analysis'
OUTPUT = ROOT / 'backend/reports/cp_report05_20261205/PROVISIONING_RESULT.json'


def target(c):
    if c.execute(text('SELECT current_database(),inet_server_port()')).one() != (TARGET, 5432):
        raise RuntimeError('SERVER_TARGET_MISMATCH')


def privileges(c, role):
    """Actual effective ACLs, including PUBLIC and transitive memberships."""
    attrs = dict(c.execute(text('''SELECT rolname,rolcanlogin,rolsuper,
        rolbypassrls,rolcreatedb,rolcreaterole,rolinherit,rolreplication
        FROM pg_roles WHERE rolname=:r'''), {'r': role}).mappings().one())
    objects = []
    for row in c.execute(text('''SELECT n.nspname,c.relname,c.relkind,
        c.relrowsecurity,c.relforcerowsecurity,c.oid,
        pg_get_userbyid(c.relowner) AS owner
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname NOT IN ('pg_catalog','information_schema')
          AND n.nspname NOT LIKE 'pg_toast%' AND c.relkind IN ('r','p','v','m','f')
        ORDER BY n.nspname,c.relname''')).mappings():
        rights = [p for p in ('SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER')
                  if c.execute(text('SELECT has_table_privilege(:r,:o,:p)'),
                               {'r': role, 'o': row['oid'], 'p': p}).scalar_one()]
        if rights:
            objects.append({**dict(row), 'privileges': rights})
    funcs = [dict(r) for r in c.execute(text('''SELECT n.nspname,p.proname,
        pg_get_function_identity_arguments(p.oid) AS arguments,
        pg_get_userbyid(p.proowner) AS owner
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE p.prosecdef AND n.nspname NOT IN ('pg_catalog','information_schema')
        AND has_function_privilege(:r,p.oid,'EXECUTE')'''), {'r': role}).mappings()]
    schemas = [dict(r) for r in c.execute(text('''SELECT nspname,
        has_schema_privilege(:r,oid,'USAGE') AS usage,
        has_schema_privilege(:r,oid,'CREATE') AS create_objects
        FROM pg_namespace WHERE nspname NOT IN ('pg_catalog','information_schema')
        AND nspname NOT LIKE 'pg_toast%' AND nspname NOT LIKE 'pg_temp%' '''), {'r': role}).mappings()]
    memberships = [r[0] for r in c.execute(text('''SELECT rolname FROM pg_roles
        WHERE rolname<>:r AND pg_has_role(:r,oid,'MEMBER') ORDER BY rolname'''), {'r': role})]
    return {'attributes': attrs, 'table_privileges': objects, 'schema_privileges': schemas,
            'transitive_memberships': memberships,
            'executable_security_definer_functions': funcs,
            'has_table_write_privileges': any(set(x['privileges']) - {'SELECT'} for x in objects),
            'note': 'Existing group privileges are unchanged; read-only connection mode is defense in depth, not an ACL revocation.'}


def verify_reader(raw, login, group, mids, explanation):
    e = create_engine(raw, hide_parameters=True, pool_size=1, max_overflow=0,
                      connect_args={'connect_timeout': 5})
    table = 'project1_ai.explanation_results' if explanation else 'public.ee01_measurement_snapshots'
    try:
        with e.begin() as c:
            target(c)
            initial = identity(c)
            if initial['login_role'] != login or initial['effective_role'] != login:
                raise RuntimeError('LOGIN_IDENTITY_MISMATCH')
            connector_acl = privileges(c, login)
            bind_research_reader(c, group)
            scoped = identity(c)
            pid = c.execute(text('SELECT pg_backend_pid()')).scalar_one()
            acl = privileges(c, group)
            counts = {}
            no_actor = {}
            try:
                with c.begin_nested():
                    c.execute(text("SELECT set_config('project1.actor_id','',true)"))
                    visible = sum(c.execute(text(f'SELECT count(*) FROM {table} WHERE assessment_id=:m'),
                                           {'m': mid}).scalar_one() for mid in mids)
                    no_actor = {'visible_rows': visible}
            except Exception as exc:
                no_actor = error(exc)
            if no_actor.get('visible_rows', 0) != 0:
                raise RuntimeError('RLS_MISSING_ACTOR_VISIBLE')
            for label, actor in [('owner', OWNER), ('wrong_owner', UUID(int=0))]:
                c.execute(text("SELECT set_config('project1.actor_id',:a,true)"), {'a': str(actor)})
                counts[label] = sum(c.execute(text(f'SELECT count(*) FROM {table} WHERE assessment_id=:m'),
                                              {'m': mid}).scalar_one() for mid in mids)
            if counts['wrong_owner'] != 0:
                raise RuntimeError('RLS_WRONG_OWNER_VISIBLE')
        # The same physical pooled connection must lose both SET LOCAL values.
        with e.begin() as c:
            reset = identity(c)
            reset_actor = c.execute(text("SELECT current_setting('project1.actor_id',true)")).scalar_one()
            same_pid = c.execute(text('SELECT pg_backend_pid()')).scalar_one() == pid
            if not same_pid or reset['effective_role'] != login or reset_actor not in (None, ''):
                raise RuntimeError('POOL_IDENTITY_RESET_FAILED')
        # Repeat through rollback, the pool-return path used after failures.
        with e.connect() as c:
            bind_research_reader(c, group)
            c.execute(text("SELECT set_config('project1.actor_id',:a,true)"), {'a': str(OWNER)})
            c.rollback()
        with e.begin() as c:
            if identity(c)['effective_role'] != login or c.execute(text(
                    "SELECT current_setting('project1.actor_id',true)")).scalar_one() not in (None, ''):
                raise RuntimeError('POOL_ROLLBACK_RESET_FAILED')
        return {'status': 'VERIFIED', 'login': initial, 'effective': scoped,
                'connector_permissions': connector_acl, 'missing_actor': no_actor,
                'owner_isolation_counts': counts, 'pool_commit_reset': True,
                'pool_rollback_reset': True, 'effective_group_permissions': acl,
                'isolation_positive_control': counts['owner'] > 0}
    finally:
        e.dispose()


def main(result):
    envfile = ROOT / 'backend/.env'
    if subprocess.run(['git','check-ignore','--quiet',str(envfile)], cwd=ROOT).returncode != 0:
        raise RuntimeError('SECRET_CONFIGURATION_NOT_IGNORED')
    if subprocess.run(['git','check-ignore','--quiet',str(envfile.with_name('.env.cp05-pending'))],
                      cwd=ROOT).returncode != 0:
        raise RuntimeError('SECRET_TEMPORARY_CONFIGURATION_NOT_IGNORED')
    if subprocess.run(['git','ls-files','--error-unmatch',str(envfile)], cwd=ROOT,
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        raise RuntimeError('SECRET_CONFIGURATION_TRACKED')
    base = make_url(settings.database_url)
    if base.host not in ('localhost', '127.0.0.1') or base.port != 5432 or base.database != TARGET:
        raise RuntimeError('CONFIGURED_TARGET_MISMATCH')
    if settings.ee01_database_url.get_secret_value() or settings.explanation_store_database_url.get_secret_value():
        raise RuntimeError('READERS_ALREADY_CONFIGURED_INSPECT_BEFORE_OVERWRITE')
    admin = create_engine(base, hide_parameters=True, connect_args={'connect_timeout': 5})
    passwords = {login: secrets.token_urlsafe(40) for login, _ in PAIRS}
    try:
        with admin.begin() as c:
            target(c)
            # Serialize this tool's own concurrent invocations; never overwrite roles.
            c.execute(text("SELECT pg_advisory_xact_lock(20261205,5432)"))
            for login, group in PAIRS:
                if c.execute(text('SELECT 1 FROM pg_roles WHERE rolname=:r'), {'r': login}).first():
                    raise RuntimeError('CONNECTOR_ALREADY_EXISTS_INSPECT_BEFORE_MODIFICATION')
                p = privileges(c, group)
                result.setdefault('preexisting_group_permissions', {})[group] = p
                if any(p['attributes'][k] for k in ('rolsuper','rolbypassrls','rolcreatedb','rolcreaterole','rolreplication')):
                    raise RuntimeError('EXISTING_GROUP_IS_PRIVILEGED')
            from psycopg2 import sql
            dbapi = c.connection.driver_connection
            for login, group in PAIRS:
                # Generated fixed-alphabet password and psycopg2 literal escaping;
                # exceptions are sanitized by the outer handler, never printed.
                statement = sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB '
                    'NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {}').format(
                        sql.Identifier(login), sql.Literal(passwords[login])).as_string(dbapi)
                c.exec_driver_sql(statement)
                c.exec_driver_sql(sql.SQL('GRANT {} TO {}').format(
                    sql.Identifier(group), sql.Identifier(login)).as_string(dbapi))
        result['provisioning_committed'] = True
        result['connector_names'] = [x[0] for x in PAIRS]
        # Persist secrets immediately after commit so a later verification failure
        # never strands newly generated passwords. Keep all providers disabled.
        urls = {login: base.set(username=login, password=passwords[login]).update_query_dict(
            {'options': '-c default_transaction_read_only=on'}).render_as_string(hide_password=False)
                for login, _ in PAIRS}
        updates = {'EE01_DATABASE_URL': urls[PAIRS[0][0]], 'EE01_EXPECTED_DATABASE': TARGET,
                   'EXPLANATION_STORE_DATABASE_URL': urls[PAIRS[1][0]],
                   'EXPLANATION_STORE_EXPECTED_DATABASE': TARGET,
                   'EXPLANATION_STORE_EXPECTED_PORT': '5432', 'EE01_EXPLANATION_ENABLED': 'false'}
        original = envfile.read_text(encoding='utf-8')
        lines = [line for line in original.splitlines()
                 if line.partition('=')[0].strip() not in updates]
        # JSON double-quoted strings are valid dotenv values for these generated URLs.
        content = '\n'.join(lines + [k+'='+json.dumps(v) for k,v in updates.items()])+'\n'
        # Exclusive temporary creation avoids silently overwriting a leftover secret.
        tmp = envfile.with_name('.env.cp05-pending')
        with tmp.open('x', encoding='utf-8') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, envfile)
        result['private_configuration_written'] = True
        # Refresh settings for expected-port verification without reprinting values.
        settings.explanation_store_expected_port = 5432
        scoped = m2_read(settings.database_url, OWNER, AID)
        active = [r for r in scoped['links'] if r['revoked_at'] is None]
        if len(active) != 1 or active[0]['revision'] != active[0]['confirmed_revision']:
            raise RuntimeError('LATEST_REVISION_NOT_CONFIRMED_OR_LINK_AMBIGUOUS')
        result['assessment_binding'] = scoped
        mids = [r['m2_assessment_id'] for r in active]
        for login, group in PAIRS:
            explanation = group == 'p1ai_runtime'
            check = verify_reader(urls[login], login, group, mids, explanation)
            result.setdefault('readers', {})[login] = check
            result.setdefault('historical_readback', {})[login] = reader_check(
                urls[login], group, TARGET, OWNER, mids, explanation)
        service_readback(result, urls, mids)
        result['status'] = 'PROVISIONED_AND_READER_CHECKS_PASSED'
        result['report_admissible_counts'] = None
        result['note'] = 'Historical readback is not proof of released-version/context matching or report admission. No provider or fielding call made.'
    finally:
        admin.dispose()


def service_readback(result, urls, mids):
    """Invoke existing read-only services; never issue a synthetic capability.

    A synthetic/admission hold is recorded faithfully. Historical rows are not
    upgraded to charts or live LLM outputs by counting them.
    """
    from sitewise.services.ee01_service import Ee01Service
    from sitewise.project1.explanation_store import PostgresExplanationStore
    from sitewise.services.explanation_read_service import ExplanationReadService
    ee_engine = create_engine(urls[PAIRS[0][0]], hide_parameters=True,
                              connect_args={'connect_timeout': 5})
    ex_engine = create_engine(urls[PAIRS[1][0]], hide_parameters=True,
                              connect_args={'connect_timeout': 5})
    proof = {'measurements': [], 'explanations': [], 'release_inventory': []}
    result['service_readback'] = proof
    ee = Ee01Service(ee_engine)
    store = PostgresExplanationStore(ex_engine, actor_id=str(OWNER),
                                    allowed_databases=frozenset({TARGET}), allowed_port=5432)
    explanation_reader = ExplanationReadService(ee, store)
    try:
        with ee.connection(OWNER) as c:
            for mid in mids:
                for row in c.execute(text('''SELECT c.id AS campaign_id,r.id AS release_id,
                    r.manifest_json,r.manifest_hash FROM cq_campaigns c
                    JOIN cq_manifest_releases r ON r.id=c.release_id
                    WHERE c.assessment_id=:mid'''), {'mid': mid}).mappings():
                    from sitewise.domain.customer_questionnaire import digest
                    manifest = row['manifest_json']
                    questions = manifest.get('questions')
                    proof['release_inventory'].append({
                        'campaign_id': row['campaign_id'], 'release_id': row['release_id'],
                        'manifest_integrity': digest(manifest) == row['manifest_hash'],
                        'question_count': len(questions) if isinstance(questions, list) else None,
                        'question_ids': [q.get('question_id',q.get('slot_id')) for q in questions]
                            if isinstance(questions, list) else None,
                        'note': 'Historical campaign release; current-revision eligibility not inferred.'})
        snapshots = result['historical_readback'][PAIRS[0][0]].get('rows', [])
        for row in snapshots:
            item = {'snapshot_id': row['id'], 'question_id': row['slot_id']}
            try:
                value = ee.read(OWNER, row['assessment_id'], row['campaign_id'], row['id'])
                item.update(status='READ', q=value['q'], s=value['s'], a=value['a'], v=value['v'],
                            cells=value['cells'], scope=value['scope'],
                            denominator_invariant=(0 <= value['v'] <= value['a'] <= value['s'] <= value['q']))
            except Exception as exc:
                item.update(error(exc))
            proof['measurements'].append(item)
        for row in result['historical_readback'][PAIRS[1][0]].get('rows', []):
            item = {'result_id': row['result_id'], 'question_id': row['question_id'],
                    'snapshot_id': row['snapshot_id']}
            try:
                value = explanation_reader.read(OWNER, UUID(str(row['assessment_id'])),
                    UUID(str(row['campaign_id'])), UUID(str(row['snapshot_id'])), row['question_id'])
                # No explanation prose is written to the diagnostic.
                item.update(status='SERVICE_RETURNED', binding_state=value.get('binding_state'),
                            returned_result_id=value.get('result_id'), state=value.get('state'))
            except Exception as exc:
                item.update(error(exc))
            proof['explanations'].append(item)
    finally:
        ee_engine.dispose()
        ex_engine.dispose()


if __name__ == '__main__':
    result = {'status': 'STARTED', 'provisioning_committed': False,
              'private_configuration_written': False, 'paid_requests': 0,
              'schema_or_evidence_changes': False}
    try:
        main(result)
    except Exception as exc:
        result['status'] = 'BLOCKED'
        result['error'] = error(exc)
        if type(exc) is RuntimeError:
            result['error']['category'] = str(exc)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, default=str, indent=2)+'\n', encoding='utf-8')
    print('Sanitized provisioning result:', OUTPUT)
    sys.exit(0 if result['status'] == 'PROVISIONED_AND_READER_CHECKS_PASSED' else 2)
