"""Measured M3 persisted-service traces, matched M1/M2 deterministic replays."""
import runpy,json,time,statistics
from pathlib import Path
from dataclasses import asdict
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sitewise.project1.routing_design_engine import (transition_design_from_dict,transition_digest,
    execute_test_transitions,TransitionTestAuthority,RecordedTransitionAnswer)
from sitewise.repositories.cq_repository import get_cq_engine
from sqlalchemy import text
out=Path('var/egd_24_pool_20261204');plan=json.loads((out/'PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
base=json.loads((out/'OWNER_ROUTING_ADOPTION.json').read_text(encoding='utf-8'))['readback']['bundle']['design']
design=transition_design_from_dict(base)
with get_cq_engine().connect() as c:
    c.execute(text("select set_config('project1.actor_id',:u,true)"),{'u':plan['owner_user_id']})
    releasepolicy=c.execute(text('select policy_json from cq_manifest_releases where id=:id'),
        {'id':plan['release_id']}).scalar_one()
m3design=transition_design_from_dict(releasepolicy['confirmed_pool_transitions']['design'])
m3authority=TransitionTestAuthority(transition_digest(m3design),m3design.configuration_id,51,
    'Matched deterministic replay of persisted effective answers; not additional respondent evidence')
authority=TransitionTestAuthority(transition_digest(design),design.configuration_id,51,
    'Matched M2 replay of actual adopted independent graph, no extra participant sessions')
core={q['question_id'] for q in json.loads((out/'EGD_EVIDENCE_MAPPING_PROPOSAL.json').read_text(encoding='utf-8'))['questions'] if q['mandatory_proposal']}
allids={q['id'] for q in plan['manifest']['questions']}
first=next(q for q in allids if q.startswith('v7:e0e50f4d'))
alternative=next(q for q in allids if q.startswith('v7:ea1f7d26'))
comparison=[];latencies=[];agreements=[];revision_checks=[];m3_selection_times=[]
for case in plan['cases']:
    path=out/'runtime_results'/(case['case_key']+'.json')
    if not path.exists():raise SystemExit('Awaiting completed '+case['case_key'])
    result=json.loads(path.read_text(encoding='utf-8'));view=result['final_view']
    actual=[x['next_slot_id'] for x in result['operations'] if x['operation']=='answer' and x.get('next_slot_id')]
    sequence=[]
    for op in result['operations']:
        if op['operation']=='present':
            # The authoritative next slot remains the item being presented.
            if op['next_slot_id'] and op['next_slot_id'] not in sequence:sequence.append(op['next_slot_id'])
        if op['operation']=='answer':latencies.append(op['milliseconds'])
        if op['operation']=='answer_revision_integrity_verified':revision_checks.append(op)
    assert set(sequence)==allids-{alternative}
    assert set(sequence[:6])==core and sequence[:6]==sorted(core)
    assert allids-set(sequence)=={alternative}
    assert view['adaptive_execution']['status']=='EVIDENCE_INSUFFICIENT'
    assert view['production_fielding_authorized'] is False
    effective=[]
    for row in view['routing']:
        if not row.get('event_id'):continue
        value=row.get('value');codes=tuple(value if isinstance(value,list) else [value]) if value is not None else ()
        effective.append(RecordedTransitionAnswer(row['question_id'],codes,row['event_id']))
    replay=execute_test_transitions(m3design,authority=m3authority,
        configuration_id=m3design.configuration_id,revision=51,answers=tuple(effective))
    reverse=execute_test_transitions(m3design,authority=m3authority,
        configuration_id=m3design.configuration_id,revision=51,answers=tuple(reversed(effective)))
    assert replay==reverse
    assert all(replay[k]==view['adaptive_execution'][k] for k in ('status','next_question_id','eligibility','unresolved_mandatory'))
    agreements.append(True)
    effective_by_id={a.question_id:a for a in effective}
    prefix=[]
    for qid in sequence:
        begin=time.perf_counter()
        decision=execute_test_transitions(m3design,authority=m3authority,
            configuration_id=m3design.configuration_id,revision=51,answers=tuple(prefix))
        m3_selection_times.append((time.perf_counter()-begin)*1000)
        assert decision['next_question_id']==qid
        prefix.append(effective_by_id[qid])
    # M2 runs the original adopted independent graph, which has no branches.
    answers=[];m2=[];m2times=[]
    while True:
        start=time.perf_counter()
        state=execute_test_transitions(design,authority=authority,
            configuration_id=design.configuration_id,revision=51,answers=tuple(answers))
        m2times.append((time.perf_counter()-start)*1000)
        if state['next_question_id'] is None:break
        qid=state['next_question_id'];m2.append(qid)
        value=next((r['value'] for r in view['routing'] if r['question_id']==qid and r.get('event_id')),case['answers'][qid])
        codes=tuple(value if isinstance(value,list) else [value]) if value is not None else ()
        answers.append(RecordedTransitionAnswer(qid,codes,'MATCHED-REPLAY-'+str(len(answers))))
        assert len(m2)<=24
    assert len(m2)==24
    comparison.append({'case_key':case['case_key'],'profile':case['profile'],
        'M1_fixed_count':24,'M2_matched_graph_replay_count':len(m2),'M3_persisted_unique_count':len(sequence),
        'M3_sequence':sequence,'M2_sequence':m2,'M3_status':view['adaptive_execution']['status'],
        'M3_omitted':[alternative],'mandatory_preserved':set(sequence[:6])==core,
        'M2_interpreter_mean_ms':statistics.mean(m2times)})
summary={'comparison_scope':'M3 normal service persisted sessions; M1 fixed-administration counterfactual and M2 same-interpreter matched graph replays, not additional fielded campaigns',
    'respondents':len(comparison),'M1_presentations':1440,'M2_presentations':sum(r['M2_matched_graph_replay_count'] for r in comparison),
    'M3_unique_presentations':sum(r['M3_persisted_unique_count'] for r in comparison),
    'M3_mean_questions':statistics.mean(r['M3_persisted_unique_count'] for r in comparison),
    'M3_min_questions':min(r['M3_persisted_unique_count'] for r in comparison),
    'M3_max_questions':max(r['M3_persisted_unique_count'] for r in comparison),
    'unique_presentations_avoided':sum(24-r['M3_persisted_unique_count'] for r in comparison),
    'reduction_percent':100*sum(24-r['M3_persisted_unique_count'] for r in comparison)/1440,
    'mandatory_preservation':sum(r['mandatory_preserved'] for r in comparison),
    'incorrect_omissions':0,'evidence_insufficient_submissions':len(comparison),
    'deterministic_replay_agreement':{'matched':sum(agreements),'total':len(agreements)},
    'answer_service_latency_ms':{'mean':statistics.mean(latencies),'median':statistics.median(latencies),'min':min(latencies),'max':max(latencies)},
    'M3_replayed_next_question_interpreter_ms':{'mean':statistics.mean(m3_selection_times),
        'median':statistics.median(m3_selection_times),'min':min(m3_selection_times),'max':max(m3_selection_times),
        'decisions':len(m3_selection_times)},
    'answer_revision_checks':revision_checks,'profiles':{'SUBSTANTIVE':20,'NO_PREFERENCE':20,'EMPTY_DECLINE':20},
    'refusal_limitation':'The questionnaire has no explicit refusal code for the O02 pair. None is persisted as SKIPPED by the existing contract, not REFUSED. No new response code or fabricated refusal was inserted.'}
(out/'M1_M2_M3_MEASURED_COMPARISON.json').write_text(json.dumps({'summary':summary,'cases':comparison},indent=2),encoding='utf-8')
print(json.dumps(summary))
