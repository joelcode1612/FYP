"""Owner-scoped, read-only CP12 investigation; optional QG proposal, no consent.

Run in normal PowerShell at FYP root. No rows, grants or authorizations are
written; no provider is called. Output omits customer answers and credentials.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/src'))
import cp_core_readonly_state as core
from sqlalchemy import text, create_engine
from sitewise.core.config import settings

OUT = ROOT / 'backend/reports/cp_report05_20261205/CP12_QUESTION_POOL_AUDIT.json'


def summarize_candidate(q):
    keys = ('candidate_id','question_row_id','objective_id','assessment_revision',
            'confirmation_id','state','candidate_state','execution_mode',
            'question_sha256','question_version','selected','selection_confirmed',
            'selection_blockers','confirmation_blockers','review','compatibility',
            'development_only','research_advisories','source_kind','model_requested',
            'run_id','source_assessment_revision')
    return {k:q[k] for k in keys if k in q}


def main(result, prepare_qg):
    baseline = {}
    core.main(baseline)
    result['baseline'] = baseline
    if 'binding' not in baseline:
        raise RuntimeError('BASELINE_BINDING_NOT_READ')
    links = [x for x in baseline['binding']['links'] if x['revoked_at'] is None]
    if len(links) != 1:
        raise RuntimeError('ACTIVE_BINDING_AMBIGUOUS')
    mid = links[0]['m2_assessment_id']
    # CP11 metadata only: no owner data is read through this administrative
    # connection and no role or schema operation is performed.
    metadata_engine = create_engine(settings.database_url, hide_parameters=True,
                                   connect_args={'connect_timeout':5})
    try:
        with metadata_engine.connect() as c:
            result['migration_preflight'] = {
                'application_role': dict(row) if (row := c.execute(text('''
                    SELECT rolname,rolcanlogin,rolsuper,rolbypassrls FROM pg_roles
                    WHERE rolname='sitewise_e2e' ''')).mappings().first()) else None,
                'project1_schema_exists': c.execute(text("SELECT to_regnamespace('project1') IS NOT NULL")).scalar_one(),
                'migration_ledger_exists': c.execute(text("SELECT to_regclass('project1.rd_schema_migrations') IS NOT NULL")).scalar_one(),
                'trigger_function_exists': c.execute(text("SELECT to_regprocedure('project1.rd_immutable_record()') IS NOT NULL")).scalar_one(),
                'uuid_generator_exists': c.execute(text("SELECT to_regprocedure('gen_random_uuid()') IS NOT NULL")).scalar_one(),
            }
            c.rollback()
    except Exception as exc:
        result['migration_preflight'] = core.core_error(exc)
    finally:
        metadata_engine.dispose()
    from sitewise.db.m2_session import get_m2_engine, m2_session_for
    from sitewise.project1.qg_v7_input import build_input
    from sitewise.services import v7_question_selection
    engine = get_m2_engine()

    # Independent operations get independent read-only transactions, so an absent
    # optional history table cannot poison later diagnostic reads.
    try:
        source, binding = build_input(engine, actor_id=core.OWNER,
                                      assessment_id=mid, bank='customer')
        fields = ('objective_id','name','version','relevance','justification_decision',
                  'objective_authorized','separately_authorized','applicability_revalidated',
                  'measurement_ready','exploration_ready','measurement_requirements',
                  'exploration_requirements','decision_ref','measurement_basis')
        result['objectives'] = [{**{k:getattr(o,k,None) for k in fields},
                                 'eligible':o.eligible()} for o in source.objectives]
        result['current_source_binding'] = {k:binding.get(k) for k in
            ('assessment_id','revision','confirmation_id','context_id','bcb_fingerprint','context_packet_hash')}
    except Exception as exc:
        result['objective_read'] = core.core_error(exc)
        source = None
    try:
        from sitewise.services.confirmed_question_pool import baseline_questions
        result['permanent_question_definitions'] = baseline_questions()
    except Exception as exc:
        result['fixed_definition_read'] = core.core_error(exc)

    for label, table in (
        ('v7_run_history','public.m2_qg_v7_runs'),
        ('v7_question_history','public.m2_qg_v7_questions'),
        ('v7_pool_decisions','public.m2_qg_v7_pool_decisions'),
        ('direct_qg_candidate_history','public.m2_qg_candidates'),
        ('additional_objective_proposals','public.m2_bdj_objective_proposals'),
        ('objective_admissions','public.m2_bdj_objective_admissions'),
        ('restored_additional_decisions','public.m2_restored_v3_justification_decisions'),
    ):
        try:
            with m2_session_for(core.OWNER) as session:
                c = session.connection()
                if not c.execute(text('SELECT to_regclass(:t)'), {'t':table}).scalar():
                    result[label] = {'status':'TABLE_ABSENT','table':table}
                    continue
                rows = []
                for raw in c.execute(text(f'''SELECT to_jsonb(t) AS row FROM {table} t
                    WHERE to_jsonb(t)->>'assessment_id'=:a'''), {'a':str(mid)}).scalars():
                    # Whitelist identities/statuses only, including older revisions.
                    keys = ('run_id','question_row_id','candidate_id','proposal_id','admission_id',
                            'objective_id','assessment_revision','confirmation_revision','confirmation_id',
                            'context_id','context_packet_hash','bcb_fingerprint','state','candidate_state',
                            'execution_mode','question_sha256','question_version','action','event_no',
                            'review_state','decision','policy_disposition','result','question_count',
                            'created_at','decided_at','selected_by','owner_user_id',
                            'decision_id','finding_key','justification_sha256',
                            'objective_catalogue_version','rules_source_sha256')
                    rows.append({k:raw[k] for k in keys if k in raw})
                result[label] = {'status':'READ','count':len(rows),'rows':rows}
        except Exception as exc:
            result[label] = core.core_error(exc)
    try:
        value = v7_question_selection.read(engine, actor_id=core.OWNER, assessment_id=mid)
        result['v7_selection_readback'] = {k:value[k] for k in
            ('revision','confirmation_id','bcb_fingerprint','pool_fingerprint','schema_adopted','development_policy')}
        for key in ('candidates','historical_candidates','excluded_test_candidates'):
            result['v7_selection_readback'][key] = [summarize_candidate(q) for q in value.get(key,[])]
    except Exception as exc:
        result['v7_selection_readback'] = core.core_error(exc)
    try:
        from sitewise.project1.qg_candidate_read import list_candidates_in_session
        with m2_session_for(core.OWNER) as session:
            value = list_candidates_in_session(session, actor_id=core.OWNER, assessment_id=mid, limit=200)
            result['direct_qg_readback'] = {'returned_count':value['candidate_count'],
                'limit':200,'candidates':[summarize_candidate(q) for q in value['candidates']]}
    except Exception as exc:
        result['direct_qg_readback'] = core.core_error(exc)
    if prepare_qg and source is not None:
        # Proposal only: one question per eligible objective, capped by the
        # established service. No consent, reservation or provider dispatch.
        ids = [o.objective_id for o in source.objectives if o.eligible()]
        if ids:
            try:
                from sitewise.services.qg_v7_execution import prepare
                result['qg_execution_proposal'] = prepare(engine, actor_id=core.OWNER,
                    assessment_id=mid, objective_ids=ids, quantity=len(ids),
                    question_counts={o:1 for o in ids},output_token_limit=4000)
                result['qg_proposal_basis'] = 'REVIEW_ONLY_ONE_PER_ELIGIBLE_OBJECTIVE_NOT_SUFFICIENCY_OR_CONSENT'
            except Exception as exc:
                result['qg_execution_proposal'] = core.core_error(exc)
    result['status'] = 'READ_COMPLETED'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare-qg-proposal', action='store_true')
    args = parser.parse_args()
    result = {'status':'STARTED','changes_performed':False,'paid_requests':0,
              'consent_created':False,'policy_adopted':False}
    try:
        main(result, args.prepare_qg_proposal)
    except Exception as exc:
        result['status'] = 'BLOCKED'
        result['error'] = core.core_error(exc)
        if type(exc) is RuntimeError:
            result['error']['category'] = str(exc)
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,default=str,indent=2)+'\n',encoding='utf-8')
    print('Sanitized CP12 audit:', OUT)
    sys.exit(0 if result['status']=='READ_COMPLETED' else 2)
