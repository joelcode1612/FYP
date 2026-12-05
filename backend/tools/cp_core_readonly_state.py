"""Read current owner-bound routing readiness and RLS metadata, never adopt it.

Uses the existing routing application's two-session architecture. The primary
connection reads policy metadata and the established routing service; it is
never used to substitute for EE-01 or explanation readers. No provider calls.
"""
from pathlib import Path
import json
import sys
from uuid import UUID

from sqlalchemy import create_engine, text, event
from sqlalchemy.engine import make_url, Engine
from sqlmodel import Session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/src'))
from sitewise.core.config import settings
from cp_report05_readonly_audit import error, identity, m2_read
from sitewise.project1.contracts import WorkflowHeld
import re

AID = UUID('25f6e217-4b00-476c-85ef-69ac2eb5c523')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
OUT = ROOT / 'backend/reports/cp_report05_20261205/CORE_READONLY_STATE.json'


def core_error(exc):
    result = error(exc)
    # WorkflowHeld explicitly carries fixed, non-source reason codes. Preserve
    # those instead of collapsing all missing prerequisites to its class name.
    if isinstance(exc, WorkflowHeld) and re.fullmatch(r'[A-Z][A-Z0-9_:.-]{1,180}', str(exc)):
        result['category'] = str(exc)
    return result


def main(result):
    raw = make_url(settings.database_url)
    if raw.host not in ('localhost','127.0.0.1') or raw.port != 5432 or raw.database != 'Final_Location_Analysis':
        raise RuntimeError('TARGET_MISMATCH')
    def database_error(context):
        # Capture swallowed causal errors without SQL parameters, source values,
        # exception messages or full statements.
        relations = re.findall(r'\b(?:FROM|JOIN|UPDATE|INTO)\s+([a-zA-Z_][a-zA-Z_0-9.]*)',
                               context.statement or '', flags=re.IGNORECASE)
        item = {'sqlstate': getattr(context.original_exception, 'pgcode', None),
                'relations': sorted(set(relations))}
        errors = result.setdefault('database_errors', [])
        if item not in errors and len(errors) < 30:
            errors.append(item)
    event.listen(Engine, 'handle_error', database_error)
    # Process-only read-only setting also covers nested existing M2 services.
    settings.database_url = raw.update_query_dict({'options':
        '-c default_transaction_read_only=on -c statement_timeout=15000'}).render_as_string(hide_password=False)
    e = create_engine(settings.database_url, hide_parameters=True,
                      connect_args={'connect_timeout': 5})
    try:
        with e.connect() as c:
            proof = identity(c)
            if (proof['database'],proof['port'],proof['read_only']) != ('Final_Location_Analysis',5432,'on'):
                raise RuntimeError('SERVER_TARGET_OR_READONLY_MISMATCH')
            result['metadata_connection'] = proof
            required = ('project1.routing_design_candidates', 'project1.routing_design_rules',
                        'project1.routing_design_events', 'public.m2_qg_v7_runs',
                        'public.m2_qg_v7_questions', 'public.m2_qg_v7_pool_decisions')
            result['required_relations'] = {name: c.execute(text(
                'SELECT to_regclass(:name) IS NOT NULL'), {'name': name}).scalar_one()
                for name in required}
            c.rollback()
        binding = m2_read(settings.database_url, OWNER, AID)
        links = [x for x in binding['links'] if x['revoked_at'] is None]
        if len(links) != 1 or links[0]['revision'] != links[0]['confirmed_revision']:
            raise RuntimeError('CURRENT_CONFIRMED_LINK_REQUIRED')
        result['binding'] = binding
        mid, revision = links[0]['m2_assessment_id'], links[0]['confirmed_revision']
        confirmation = next(x['id'] for x in links[0]['confirmations']
                            if x['assessment_revision'] == revision)
        from sitewise.db.m2_session import get_m2_engine
        from sitewise.services.confirmed_routing_policy import execution_contract_readiness
        # Independent status evidence survives a downstream execution hold.
        try:
            from sitewise.repositories.business_context_repository import SqlBusinessContextStore
            from sitewise.repositories.m2_context_bindings import M2ContextBindings
            from sitewise.services.persisted_business_context_service import PersistedBusinessContextService
            from sitewise.services.ports.business_context_store_port import ContextActor
            service = PersistedBusinessContextService(SqlBusinessContextStore(get_m2_engine(), M2ContextBindings))
            status = service.status(UUID(str(mid)), UUID(str(confirmation)), ContextActor(OWNER, 'entrepreneur'))
            result['bcb_readiness'] = {k: status.get(k) for k in (
                'builder_version','context_compatible','context_incompatible_reason',
                'uncertainty_version_status','uncertainty_supersession_action','source_is_current')}
        except Exception as exc:
            result['bcb_readiness'] = core_error(exc)
        try:
            from sitewise.db.m2_session import m2_session_for
            from sitewise.services.confirmed_question_pool import build
            with m2_session_for(OWNER) as session:
                pool = build(session=session, actor_id=OWNER, assessment_id=mid,
                             revision=revision, confirmation_id=confirmation)
                result['confirmed_pool'] = {
                    'count': len(pool['questions']),
                    'questions': [{k: q.get(k) for k in ('candidate_id','objective_id',
                        'question_text','question_version','assessment_revision','measurement_specification',
                        'question_purpose','accepted_for_questionnaire')} for q in pool['questions']],
                    'excluded': pool.get('excluded'), 'v7_excluded': pool.get('v7_excluded'),
                    'development_only': pool.get('development_only'),
                    'deferred_research_review': pool.get('deferred_research_review'),
                    'scientifically_accepted': pool.get('scientifically_accepted'),
                    'fielding_authorized': pool.get('fielding_authorized')}
        except Exception as exc:
            result['confirmed_pool'] = core_error(exc)
        # Routing service normally uses AppSession plus restricted M2 session.
        # This invokes only its established read-only projection, not prepare/adopt.
        try:
            with Session(e) as session:
                readiness = execution_contract_readiness(session,get_m2_engine(),
                    actor_id=OWNER,assessment_id=mid,expected_revision=revision)
                result['execution_contract'] = readiness
                session.rollback()
        except Exception as exc:
            result['execution_contract'] = core_error(exc)
        # Historical dispositions are facts, not proof of current adoption.
        try:
            with e.connect() as c:
                result['routing_candidate_dispositions'] = [dict(x) for x in c.execute(text('''
                    SELECT id,question_id,question_version,assessment_revision,
                           decision,status,context_digest
                    FROM project1.routing_design_candidates
                    WHERE assessment_id=:mid ORDER BY created_at,id'''), {'mid': mid}).mappings()]
                result['execution_policy_events'] = [dict(x) for x in c.execute(text('''
                    SELECT e.id,e.created_at,e.detail->>'event_kind' AS event_kind,
                        e.detail->>'manifest_sha256' AS manifest_sha256,
                        e.detail->>'context_digest' AS context_digest,
                        coalesce(e.detail->>'revision',e.detail->'manifest'->>'revision') AS revision
                    FROM project1.routing_design_events e
                    JOIN project1.routing_design_candidates c ON c.id=e.candidate_id
                    WHERE c.assessment_id=:mid AND e.actor=:actor
                      AND e.detail->>'event_kind' IN
                        ('EGD_EXECUTION_POLICY_PREPARED','EGD_EXECUTION_POLICY_ADOPTED')
                    ORDER BY e.created_at,e.id'''),
                    {'mid':mid,'actor':'user:'+str(OWNER)}).mappings()]
                c.rollback()
        except Exception as exc:
            result['routing_dispositions'] = core_error(exc)
        result['status'] = 'READ_COMPLETED'
    finally:
        e.dispose()
        event.remove(Engine, 'handle_error', database_error)


if __name__ == '__main__':
    result = {'status':'STARTED','changes_performed':False,'paid_requests':0,
              'fielding_authorized':False}
    try:
        main(result)
    except Exception as exc:
        result['status'] = 'BLOCKED'
        result['error'] = core_error(exc)
        if type(exc) is RuntimeError:
            result['error']['category'] = str(exc)
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,default=str,indent=2)+'\n',encoding='utf-8')
    print('Sanitized core readiness result:', OUT)
    sys.exit(0 if result['status']=='READ_COMPLETED' else 2)
