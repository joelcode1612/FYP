import json, os, sys, time
from pathlib import Path
import psycopg2
from dotenv import dotenv_values
BACKEND=Path(__file__).resolve().parents[1]
cfg=dotenv_values(str(BACKEND/'var/e2e/pg18/app_pg18.env'))
def wait_pg(t=150):
    end=time.time()+t
    while time.time()<end:
        try:
            c=psycopg2.connect('postgresql://postgres@127.0.0.1:5544/project1_pg18_migrated_tests',connect_timeout=3);c.close();return True
        except Exception: time.sleep(2)
    return False
if not wait_pg(): sys.exit(2)
import uuid
NS=uuid.UUID('6f1c5b2e-0d3a-5a4e-9c77-2b8f4d6e1a03')
OWNER='32ef694a-69b0-4863-a77f-b9cf6c056b56'; ASSESS='1ec3e873-265d-4c45-a4ed-1a121bfd66c5'
CAND='0a52b3b9-ead4-51f4-bb95-eb9e0b82afe1'; NEWAUTH='4bfcb645-b787-42f2-b312-91bbbccce92a'
def conn():
    c=psycopg2.connect('postgresql://p1_m2_runtime@127.0.0.1:5544/project1_pg18_migrated_tests')
    c.autocommit=False; cur=c.cursor()
    cur.execute("SELECT set_config('project1.actor_id', %s, true)", (OWNER,))
    return c,cur
c,cur=conn()
print('== EXPECTED recovery request id for 64412bbe ==')
print('uuid5(recovery:64412bbe) =', uuid.uuid5(NS,'recovery:64412bbe-477a-4ff1-8200-34e7296a682c'))

print('\n== ALL authorizations for O3 (assessment) ==')
cur.execute("""select authorization_id, request_id, objective_id, objective_decision_id,
  measurement_basis, prompt_version, issued_at, consumed_at
  from public.m2_qg_authorizations where assessment_id=%s and objective_id='O3' order by issued_at""",(ASSESS,))
for r in cur.fetchall():
    print(dict(zip([d[0] for d in cur.description], [str(x) for x in r])))

print('\n== NEW authorization detail ==')
cur.execute("""select authorization_id, request_id, objective_id, objective_kind, objective_decision_id,
  measurement_basis, left(prompt_sha256,12) ps, left(consent_digest,12) cd, consent_version,
  issued_at, expires_at, consumed_at from public.m2_qg_authorizations where authorization_id=%s""",(NEWAUTH,))
for r in cur.fetchall():
    print(dict(zip([d[0] for d in cur.description],[str(x) for x in r])))

print('\n== consent consumptions for this assessment ==')
cur.execute("""select consent_id, authorization_id, candidate_id, consumed_at
  from public.m2_qg_consent_consumptions where assessment_id=%s order by consumed_at""",(ASSESS,))
for r in cur.fetchall():
    print(dict(zip([d[0] for d in cur.description],[str(x) for x in r])))

print('\n== exception record ==')
cur.execute("""select exception_id, objective_id, prior_authorization_id, objective_decision_id,
  authorized_by, max_additional_attempts, revoked_at, authorized_at from public.m2_qg_recovery_exceptions""")
for r in cur.fetchall():
    print(dict(zip([d[0] for d in cur.description],[str(x) for x in r])))

print('\n== candidate row ==')
cur.execute("""select candidate_id, objective_id, objective_kind, measurement_basis, response_format,
  candidate_state, structural_status, semantic_status, provenance_status, qg_authorization_id,
  execution_mode, model_provider, model_requested, model_returned, run_id, attempt_no,
  left(output_sha256,12) out_sha, created_at
  from public.m2_qg_candidates where candidate_id=%s""",(CAND,))
cols=[d[0] for d in cur.description]
for r in cur.fetchall(): print(dict(zip(cols,[str(x) for x in r])))

print('\n== candidate_json: question + all options ==')
cur.execute("select candidate_json from public.m2_qg_candidates where candidate_id=%s",(CAND,))
j=cur.fetchone()[0]
if isinstance(j,str): j=json.loads(j)
fm=j.get('fixed_measurement') or {}
print('QUESTION:', j.get('question'))
print('DECISION:', j.get('decision'))
print('RESPONSE_FORMAT:', fm.get('response_format'))
print('OPTION_COUNT:', len(fm.get('options') or []))
print('MIN_SELECTIONS:', fm.get('min_selections'), 'MAX_SELECTIONS:', fm.get('max_selections'))
print('EXCLUSIVE_CODES:', fm.get('exclusive_codes'))
print('UNIT:', repr(fm.get('unit')))
print('CONSTRUCT:', fm.get('construct'))
print('POPULATION:', fm.get('population'))
print('REFERENCE_PERIOD:', repr(fm.get('reference_period')))
print('INTERPRETATION:', fm.get('interpretation'))
print('LIMITATIONS:', fm.get('limitations'))
print('OPTIONS_VERBATIM:')
for o in (fm.get('options') or []):
    print('  order=%s code=%-18s label=%s  lower=%s upper=%s' % (o.get('order'), o.get('code'), repr(o.get('label')), o.get('lower'), o.get('upper')))
print('RESPONSE_CODES:', j.get('response_codes'))
print('RESPONSE_OPTIONS:', j.get('response_options'))
print('ROUTING:', j.get('routing'))
print('DENOMINATOR:', j.get('denominator_specification'))
print('USED_CONFIRMED_FACTS:', j.get('used_confirmed_facts'))

print('\n== validated candidates for assessment ==')
cur.execute("""select candidate_id, objective_id, candidate_state from public.m2_qg_candidates
  where assessment_id=%s and candidate_state='VALIDATED' order by created_at""",(ASSESS,))
rs=cur.fetchall()
for r in rs: print(dict(zip([d[0] for d in cur.description],[str(x) for x in r])))
print('VALIDATED_COUNT', len(rs))
c.rollback(); c.close()
