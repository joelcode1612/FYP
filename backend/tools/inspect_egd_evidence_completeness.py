"""Read-only actual release and per-answer delivery evidence; no session writes."""
import runpy,json,csv
from pathlib import Path
from collections import Counter,defaultdict
from uuid import UUID
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sitewise.repositories.cq_repository import get_cq_engine
from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.qg_v7_input import load_confirmed_context,offer_from_packet
from sitewise.domain.customer_questionnaire import digest
from sqlalchemy import text
root=Path('var/egd_24_pool_20261204');out=root/'evidence_completeness';out.mkdir(exist_ok=True)
p=json.loads((root/'PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
actor=UUID(p['owner_user_id']);aid=UUID(p['assessment_id']);cid=UUID(p['campaign_id'])
ee=Ee01Service(get_cq_engine(),SyntheticPreviewAuthorization(UUID(p['run_id']),developer_user_id=actor))
with ee.connection(actor) as c:
    rel=dict(c.execute(text('select * from cq_manifest_releases where id=:r'),{'r':UUID(p['release_id'])}).mappings().one())
assert rel['manifest_hash']==digest(rel['manifest_json'])==p['manifest_hash']
assert rel['policy_hash']==digest(rel['policy_json'])
d=rel['policy_json']['confirmed_pool_transitions']['design'];policy=d['ready_set_policy']
context=load_confirmed_context(get_m2_engine(),actor_id=actor,assessment_id=aid)
assert context['revision']==51
offer,_,_=offer_from_packet(context['packet'])
q={v['id']:v for v in rel['manifest_json']['questions']};rules={r['question_id']:r for r in policy['question_rules']}
mappings=defaultdict(list)
for m in policy['mappings']:mappings[m['question_id']].append(m)
snapshots={s['slot_id']:s for s in json.loads((root/'EE01_PERSISTED_MEASUREMENTS.json').read_text(encoding='utf-8'))}
results=[json.loads((root/'runtime_results'/(case['case_key']+'.json')).read_text(encoding='utf-8')) for case in p['cases']]
states=defaultdict(Counter);terminal=Counter()
for r in results:
    a=r['final_view']['adaptive_execution'];terminal[a['status']]+=1
    for e in a['evidence']:states[e['requirement_id']][e['state']]+=1
catalogue=[]
for requirement in policy['requirements']:
    mapped=[m for m in policy['mappings'] if m['requirement_id']==requirement['requirement_id']]
    catalogue.append({**requirement,'actual_states_across_60':dict(states[requirement['requirement_id']]),
        'questions':[{'question_id':m['question_id'],'version':q[m['question_id']]['version'],
            'wording':q[m['question_id']]['wording']['EN'],'substantive_codes':m['substantive_codes'],
            'item_obligation':rules[m['question_id']]['item_obligation'],'measurement_snapshot':snapshots[m['question_id']]['id']}
            for m in mapped]})
(out/'ACTUAL_REQUIREMENT_CATALOGUE.json').write_text(json.dumps(catalogue,indent=2,ensure_ascii=False),encoding='utf-8')
for index in (0,1,20,40):
    result=results[index];current=None;sequence=[]
    for op in result['operations']:
        if op.get('routing'):current=op['routing']
        if op['operation']=='present' and op.get('next_slot_id'):
            qid=op['next_slot_id'];before=next((r.get('egd_execution') for r in current or [] if r.get('egd_execution')),None)
            sequence.append({'order':len(sequence)+1,'question_id':qid,'question_version':q[qid]['version'],
                'wording':q[qid]['wording']['EN'],'objective':q[qid].get('objective_id'),
                'options':q[qid]['validation']['options'],'evidence_mappings':mappings[qid],
                'item_obligation':rules[qid]['item_obligation'],'before_decision':before})
        if op['operation']=='answer' and sequence:
            active=sequence[-1];row=next(r for r in op['routing'] if r['slot_id']==active['question_id'])
            active.update(selected_answer=row['value'],answer_state=row['state'],answer_event_id=row['event_id'],
                after_decision=row.get('egd_execution'),server_selected_next=op.get('next_slot_id'))
    final=result['final_view']['adaptive_execution']
    report={'provenance':'ACTUAL_PERSISTED_NORMAL_RUNTIME_TRACE','case_key':result['case_key'],
        'session_id':result['session_id'],'profile':result['profile'],'sequence':sequence,
        'omitted':[{'question_id':k,'wording':q[k]['wording']['EN'],'reason':v} for k,v in final['eligibility'].items() if v!='ATTEMPT_RESOLVED'],
        'terminal':final,'submission_receipt':result['final_view'].get('receipt')}
    (out/(result['case_key']+'_COMPLETE_TRACE.json')).write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    with (out/(result['case_key']+'_DELIVERY.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        fields=['order','question_id','question_version','objective','wording','selected_answer','answer_state','item_obligation','server_selected_next']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows({k:r.get(k) for k in fields} for r in sequence)
sample=json.loads((out/'egd-cohort-00_COMPLETE_TRACE.json').read_text(encoding='utf-8'))
lines=['# EGD-CS evidence completeness — actual revision-51 release',
 '## Verified causes',
 f"All 60 terminal states: {dict(terminal)}. Confirmed BCB revision {context['revision']}; exact-offer missing fields from Offer.missing(): {offer.missing()}.",
 'Mandatory unavailable original obligations are retained for O03 exact-offer acceptability and O05 independent feature importance. There are no questions mapped to these two obligations. This is a structural research gap, not a provider or submission failure.',
 'Six bounded collection questions are mandatory and all were delivered. The engine correctly allows synthetic incomplete submission while preserving unresolved research evidence.',
 'Supplementary requirements remain mandatory=false. Their questions are EVIDENCE_ONLY; each distinct unresolved item still has declared collection usefulness. Supplementary omission and early sufficiency are disabled in the adopted policy; no implicit burden limit exists.',
 'Actual rule: eligible mandatory evidence first, then stable canonical question ID. No conditional dependencies, screen-out, group exit or burden budget is adopted.',
 '## Why all received 23',
 'Every question has its own evidence target except the approved O02 alternative pair. Stable-ID order chooses e0e50f4d before ea1f7d26. Substantive answers resolve their shared target; no-preference and empty decline leave it unresolved but prohibit another attempt under the approved no-repeat rule. Therefore the omitted question is the same while omission reasons differ. Negative substantive answers are valid evidence, not screen-out.',
 '## Permanent objective evidence',
 '|Objective|Questions|Structural gap|', '|---|---:|---|',
 '|O01|7|No unavailable policy requirement; non-substantive responses can leave item evidence unresolved.|',
 '|O02|5|Approved alternative target remains unresolved for no-preference/empty decline; no forced repeat. Question-version EE-01 values remain separate.|',
 '|O03|0|Exact product, portion, price, service and charge stimulus must be complete before exact-offer measurement. See current Offer.missing() above; a spending band is not exact price.|',
 '|O04|3|Confirmed takeaway/delivery preference questions; no manufactured dine-in dependency.|',
 '|O05|2|Relative feature preference/hypothetical appeal does not independently measure feature importance.|',
 '|O06|7|Classification and interest items exist; per-item evidence does not by itself establish valid segment comparisons or population sufficiency.|',
 'The current frozen release has no additional-objective questions or adopted additional evidence obligations. Current Stage 3 AO03 approval must not retroactively change this historical release. Additional-objective execution remains deferred by owner.',
 '## Minimum governed corrections (not applied)',
 'O03: owner supplies only genuinely missing exact-offer fields, then normal confirmed BCB/revision and targeted exact-offer question generation/review are required. No values are invented here.',
 'O05: a separately approved feature-importance specification and question(s) for advance ordering and quick collection are needed; do not reinterpret the existing forced preference item as importance.',
 'Both need a future versioned release. Preserve this historical release, 60 receipts and 24 EE-01 snapshots. No paid generation is authorized.',
 'Do not change EVIDENCE_INSUFFICIENT to NORMAL_COMPLETE merely to demonstrate success. NORMAL_COMPLETE in a symbolic fully specified fixture is distinct from completeness of this real release.',
 '## Actual delivered sequence — substantive example',
 '|Order|Question|Objective|Selected answer|State|', '|---|---|---|---|']
for r in sample['sequence']:lines.append(f"|{r['order']}|{r['question_id']}|{r['objective']}|{r.get('selected_answer')}|{r.get('answer_state')}|")
lines+=['Full wording, options, versions, per-answer evidence, eligibility, next selections, omissions and terminal receipts are in the four COMPLETE_TRACE.json files; CSVs provide readable sequence tables.',
 '## Mobile implementation inspection',
 'Mounted component: fyp_mobile_app/lib/features/assessment/presentation/cq_session_page.dart → cqViewModelProvider(sessionId) → CqViewModel → ApiCustomerQuestionnaireRepository → existing CQ APIs.',
 'CqViewModel._presentNext reads server next_slot_id and calls repository.present; it does not advance through a fixed local array. question reads the server presentation slot. answer/submit preserve request IDs and revision bindings.',
 'Potential confirmed UI defect: previousAnsweredSlot scans manifest routing order rather than actual adaptive presentation order. This can navigate to a different previously answered question under mandatory-first/stable-ID selection. Requires minimal backend delivered-order readback and client navigation correction, not a routing-policy change.',
 'ADB currently lists no connected device, so no fresh physical-phone acceptance screenshot is claimed. Existing 60 normal runtime traces are actual persisted server execution, not a new mobile test.',
 'Question-based report remains deployed with 24 offline explanation fixtures, 23 distributions and explicit limitations. Objective measurement/explanation redesign is deferred.']
import re
document=re.sub(r'(?m)(\|[^\n]*\|)\n\n(?=\|)',r'\1\n','\n\n'.join(lines))
(out/'VERIFIED_CAUSES_AND_DELIVERY.md').write_text(document,encoding='utf-8')
print(json.dumps({'terminal_outcomes':dict(terminal),'requirements':len(catalogue),'missing_exact_offer':offer.missing(),
    'unavailable_requirements':[r['requirement_id'] for r in catalogue if r.get('unavailable_reason')],
    'trace_files':4,'actual_sequence':[r['question_id'] for r in sample['sequence']]}))
