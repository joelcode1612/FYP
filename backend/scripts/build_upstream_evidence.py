"""PHASE 8 — consolidated upstream evidence artifact.

Read-only. Emits the exact identities, states and counts the checkpoint report
cites, so none of those numbers is typed by hand.
"""
import hashlib
import json
import os

import psycopg2
from psycopg2.extras import RealDictCursor

ENV = 'backend/var/e2e/pg18/app_pg18.env'
OUT = 'deliverables/upstream_closure_20261127/upstream_state.json'
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
TARGET_M2 = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'
TARGET_MKT = 'ce6a2e15-8c0f-40dd-8fa6-5bc2481bb137'
TARGET_PROPERTY = 'MD-03578'
REPORT_M2 = 'df15adf3-be2c-4751-86aa-78fda663cf93'
REPORT_MKT = '7807c154-c945-442e-8c18-b59af65e0be4'
REPORT_CAMPAIGN = 'de3121ff-8e96-46dc-9330-1cc438b143a5'


def dsn(key):
    for line in open(ENV, encoding='utf-8'):
        if line.startswith(key + '='):
            url = line.split('=', 1)[1].strip()
            break
    rest = url.split('://', 1)[1]
    creds, hostpart = rest.split('@', 1)
    user, pw = creds.split(':', 1)
    hostport, dbname = hostpart.split('/', 1)
    host, port = hostport.split(':')
    return dict(host=host, port=port, dbname=dbname, user=user, password=pw)


def rows(cur, sql, params=()):
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def one(cur, sql, params=()):
    cur.execute(sql, params)
    r = cur.fetchone()
    return dict(r) if r else None


out = {}

# --- M2 / marketplace identity ---------------------------------------------
c = psycopg2.connect(**dsn('EE01_DATABASE_URL'))
cur = c.cursor(cursor_factory=RealDictCursor)
cur.execute("SELECT set_config('project1.actor_id', %s, false)", (ACTOR,))
c.commit()

out['identity'] = {
    'property_id': TARGET_PROPERTY,
    'marketplace_assessment_id': TARGET_MKT,
    'm2_assessment_id': TARGET_M2,
    'm2': one(cur, 'SELECT id, instrument_id, revision, confirmed_revision FROM public.m2_assessments WHERE id=%s', (TARGET_M2,)),
    'marketplace': one(cur, 'SELECT assessment_id, property_id, status FROM public.assessment WHERE assessment_id=%s', (TARGET_MKT,)),
    'instrument': one(cur, 'SELECT code, version_tag, approval_state, schema_digest FROM public.m2_instrument_versions WHERE id=(SELECT instrument_id FROM public.m2_assessments WHERE id=%s)', (TARGET_M2,)),
}
c.commit()

out['confirmation'] = one(cur, """
    SELECT id, assessment_revision, snapshot_digest, created_at
      FROM public.m2_confirmation_snapshots
     WHERE assessment_id=%s AND assessment_revision=%s
""", (TARGET_M2, 24))
c.commit()

out['bcb'] = one(cur, """
    SELECT context_id, assessment_revision, confirmation_id, schema_version,
           builder_version, purpose, concept_version, snapshot_digest,
           packet_hash, lifecycle_status, created_at
      FROM public.m2_business_contexts
     WHERE assessment_id=%s
     ORDER BY assessment_revision DESC, created_at DESC
     LIMIT 1
""", (TARGET_M2,))
c.commit()
out['bcb_all_for_target'] = rows(cur, """
    SELECT context_id, assessment_revision, schema_version, builder_version,
           packet_hash, lifecycle_status
      FROM public.m2_business_contexts WHERE assessment_id=%s
     ORDER BY assessment_revision DESC, created_at DESC
""", (TARGET_M2,))
c.commit()

out['bdj_current_api_contract'] = 'sitewise-bdj-current/1'

out['objectives'] = rows(cur, """
    SELECT admission_id, objective_id, decision, confirmation_revision,
           policy_classification, policy_disposition
      FROM public.m2_bdj_objective_admissions WHERE assessment_id=%s
     ORDER BY created_at
""", (TARGET_M2,))
c.commit()

out['proposals'] = rows(cur, """
    SELECT proposal_id, confirmation_revision, review_state, validation_status,
           recommendation_status, research_objective
      FROM public.m2_bdj_objective_proposals WHERE assessment_id=%s
     ORDER BY confirmation_revision, created_at
""", (TARGET_M2,))
c.commit()

out['qg_candidates'] = rows(cur, """
    SELECT candidate_id, assessment_revision, objective_id, objective_kind,
           candidate_state, structural_status, semantic_status, provenance_status,
           execution_mode, model_provider, model_requested, model_returned,
           prompt_version, source_fingerprint, context_packet_hash,
           qg_authorization_id, run_id, attempt_no, measurement_id, created_at
      FROM public.m2_qg_candidates WHERE assessment_id=%s ORDER BY created_at
""", (TARGET_M2,))
c.commit()

out['qg_authorizations'] = rows(cur, """
    SELECT authorization_id, objective_id, objective_kind, purpose, scope,
           source_fingerprint, consent_version, issued_at, expires_at, consumed_at,
           consumed_candidate_id
      FROM public.m2_qg_authorizations WHERE assessment_id=%s ORDER BY issued_at
""", (TARGET_M2,))
c.commit()

out['campaigns'] = rows(cur, """
    SELECT c.id, c.assessment_id, c.release_id, c.created_at,
           s.lifecycle_state, s.respondent_target, s.target_at_closure,
           s.reached_at_closure, s.end_reason
      FROM public.cq_campaigns c
      LEFT JOIN public.cq_collection_state s ON s.campaign_id = c.id
     WHERE c.assessment_id IN (%s, %s)
     ORDER BY c.created_at
""", (TARGET_M2, REPORT_M2))
c.commit()

out['bdj_evaluations'] = rows(cur, """
    SELECT id, assessment_revision, evaluator_version, created_at
      FROM public.m2_bdj_evaluations WHERE assessment_id=%s
""", (TARGET_M2,))
c.commit()

out['bdj_findings'] = rows(cur, """
    SELECT assessment_revision, review_state, count(*) AS n
      FROM public.m2_bdj_findings WHERE assessment_id=%s
     GROUP BY 1,2
""", (TARGET_M2,))
c.commit()

out['report_assessment'] = {
    'marketplace_assessment_id': REPORT_MKT,
    'm2_assessment_id': REPORT_M2,
    'campaign_id': REPORT_CAMPAIGN,
    'm2': one(cur, 'SELECT id, revision, confirmed_revision FROM public.m2_assessments WHERE id=%s', (REPORT_M2,)),
    'campaign_state': one(cur, 'SELECT * FROM public.cq_collection_state WHERE campaign_id=%s', (REPORT_CAMPAIGN,)),
}
c.commit()
c.close()

# --- project1_ai ledger ------------------------------------------------------
c2 = psycopg2.connect(**dsn('PROJECT1_RUNTIME_DATABASE_URL'))
cur2 = c2.cursor(cursor_factory=RealDictCursor)
cur2.execute("SELECT set_config('project1.actor_id', %s, false)", (ACTOR,))
c2.commit()

out['ledger'] = {
    'runs_total': one(cur2, 'SELECT count(*) AS n FROM project1_ai.runs')['n'],
    'runs_for_target': one(cur2, 'SELECT count(*) AS n FROM project1_ai.runs WHERE assessment_id=%s', (TARGET_M2,))['n'],
    'attempts_total': one(cur2, 'SELECT count(*) AS n FROM project1_ai.attempts')['n'],
    'receipts_total': one(cur2, 'SELECT count(*) AS n FROM project1_ai.attempt_receipts')['n'],
    'bdj_results_total': one(cur2, 'SELECT count(*) AS n FROM project1_ai.bdj_results')['n'],
    'consumptions_total': one(cur2, 'SELECT count(*) AS n FROM project1_ai.bdj_authorization_consumptions')['n'],
}
c2.commit()

out['ledger']['runs'] = rows(cur2, """
    SELECT id, assessment_revision, source_fingerprint, work_identity, created_at
      FROM project1_ai.runs WHERE assessment_id=%s ORDER BY created_at
""", (TARGET_M2,))
c2.commit()

out['ledger']['attempts'] = rows(cur2, """
    SELECT run_id, attempt_no, attempt_slot, stage, prompt_version, reserved_at
      FROM project1_ai.attempts ORDER BY reserved_at DESC LIMIT 12
""")
c2.commit()

out['authorizations'] = rows(cur2, """
    SELECT id, assessment_id, assessment_revision, source_fingerprint,
           ruleset_version, rules_sha256, prompt_sha256, consumed_at, expires_at,
           authorized_at
      FROM project1_ai.bdj_real_data_authorizations ORDER BY authorized_at DESC
""")
c2.commit()

out['authorizations_for_target'] = rows(cur2, """
    SELECT count(*) AS n FROM project1_ai.bdj_real_data_authorizations
     WHERE assessment_id=%s
""", (TARGET_M2,))
out['authorizations_live'] = rows(cur2, """
    SELECT count(*) AS n FROM project1_ai.bdj_real_data_authorizations
     WHERE expires_at > clock_timestamp() AND consumed_at IS NULL
""")
c2.commit()
c2.close()

# --- derived: candidate -> run fingerprint comparison -----------------------
by_run = {str(r['id']): r['source_fingerprint'] for r in out['ledger']['runs']}
for cand in out['qg_candidates']:
    rid = str(cand['run_id'])
    cand['run_source_fingerprint'] = by_run.get(rid)
    cand['candidate_matches_run_fingerprint'] = (
        by_run.get(rid) == cand['source_fingerprint'])
    for key in ('candidate_id', 'qg_authorization_id', 'run_id'):
        cand[key] = str(cand[key])

out['generated_at'] = '2026-11-27'
out['evidence_hash'] = hashlib.sha256(
    json.dumps(out, sort_keys=True, default=str).encode('utf-8')).hexdigest()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, 'w', encoding='utf-8') as fh:
    json.dump(out, fh, indent=1, default=str)
print('wrote', OUT)
print('evidence_hash', out['evidence_hash'])
print('candidates', len(out['qg_candidates']),
      '| mismatched run fingerprint',
      sum(1 for c in out['qg_candidates'] if not c['candidate_matches_run_fingerprint']))
