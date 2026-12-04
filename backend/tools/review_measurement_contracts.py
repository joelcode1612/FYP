"""Read-only scientific/technical review; no semantic mappings are activated."""
import runpy,json,csv
from pathlib import Path
from collections import defaultdict,Counter
from uuid import UUID
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sitewise.project1.objective_identity import _CATALOGUE
from sitewise.services.ee01_service import Ee01Service
from sitewise.repositories.cq_repository import get_cq_engine
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sqlalchemy import text
root=Path('var/egd_24_pool_20261204');out=root/'measurement_contract_review';out.mkdir(exist_ok=True)
plan=json.loads((root/'PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
snapshots=json.loads((root/'EE01_PERSISTED_MEASUREMENTS.json').read_text(encoding='utf-8'))
byid={s['slot_id']:s for s in snapshots};audit=[];aliases=defaultdict(set)
for q in plan['manifest']['questions']:
    m=q['measurement_specification'];s=byid[q['id']]
    rules=q['validation']['measurement_rules']
    with_label={o['code']:o for o in q['validation'].get('options',[])}
    # Manifest labels are keyed by locale, not inferred from code spelling.
    labels=q.get('labels',{})
    if 'EN' in labels:labels=labels['EN']
    if not labels:
        report=json.loads((root/'objective_explanation/REPORT_API_READBACK.json').read_text(encoding='utf-8'))
        row=next(r for r in report['questions'] if r['question_id']==q['id'])
        labels={o['code']:o['label'] for o in (row.get('objective_evidence') or {}).get('options',[])}
    for code in q['codes']:
        label=labels.get(code) or str(with_label.get(code,{}).get('label','LABEL_NOT_FOUND'))
        aliases[code].add(label)
        audit.append({'question_id':q['id'],'question_version':q['version'],'objective_id':q.get('objective_id') or q['validation'].get('objective_id'),
            'wording':q['wording']['EN'],'construct':m.get('construct'),'response_format':q['validation']['type'],
            'code':code,'label':label,'denominator_member':code in rules.get('denominator_codes',[]),
            'substantive_evidence_member':code in q['validation'].get('substantive_codes',[]),
            'non_substantive_member':code in rules.get('non_substantive_codes',[]),'exclusive':code in q['validation'].get('exclusive_codes',[]),
            'snapshot_id':s['id'],'snapshot_fingerprint':s['fingerprint'],'q':s['q'],'s':s['s'],'a':s['a'],'v':s['v'],
            'proposed_semantic_mapping':'REVIEW_REQUIRED: interpret this exact label/construct; no global code remapping adopted',
            'measurement_interpretation':m.get('interpretation')})
with (out/'ALL_24_OPTION_SEMANTICS.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(audit[0]));w.writeheader();w.writerows(audit)
collisions={k:sorted(v) for k,v in aliases.items() if len(v)>1}
(out/'CODE_LABEL_COLLISIONS.json').write_text(json.dumps(collisions,indent=2,ensure_ascii=False),encoding='utf-8')
ee=Ee01Service(get_cq_engine(),SyntheticPreviewAuthorization(UUID(plan['run_id']),developer_user_id=UUID(plan['owner_user_id'])))
classifier=next(q['id'] for q in plan['manifest']['questions'] if q['id'].startswith('v7:f0d440a7'))
interest=next(q['id'] for q in plan['manifest']['questions'] if q['id'].startswith('v7:758df7f1'))
with ee.connection(UUID(plan['owner_user_id'])) as c:
    # Raw-code joint distribution only. No new positive-interest cutpoint or
    # segment eligibility policy is invented and no snapshots are rewritten.
    linked=[dict(r) for r in c.execute(text('''SELECT ca.value_json AS classifier_code,ia.value_json AS interest_code,
        ce.state AS classifier_state,ie.state AS interest_state,count(*) AS respondents
        FROM cq_sessions s
        JOIN cq_effective_answers ce ON ce.session_id=s.id AND ce.slot_id=:classifier
        JOIN cq_answer_revisions ca ON ca.id=ce.answer_event_id AND ca.session_id=s.id
        JOIN cq_effective_answers ie ON ie.session_id=s.id AND ie.slot_id=:interest
        JOIN cq_answer_revisions ia ON ia.id=ie.answer_event_id AND ia.session_id=s.id
        WHERE s.campaign_id=:campaign AND s.release_id=:release AND s.state='SUBMITTED'
        GROUP BY ca.value_json,ia.value_json,ce.state,ie.state ORDER BY ca.value_json,ia.value_json'''),
        {'classifier':classifier,'interest':interest,'campaign':UUID(plan['campaign_id']),'release':UUID(plan['release_id'])}).mappings()]
assert sum(r['respondents'] for r in linked)==60
(out/'O06_SAME_SESSION_RAW_CODE_AUDIT.json').write_text(json.dumps({'state':'AUDIT_ONLY_NOT_ADOPTED_DERIVED_INDICATOR',
    'campaign_id':plan['campaign_id'],'release_id':plan['release_id'],'classifier':classifier,'interest':interest,
    'linked_sessions':60,'joint_distribution':linked,'limitation':'Synthetic joint code counts; no approved subgroup denominator or positive-interest threshold has been assumed.'},indent=2,default=str),encoding='utf-8')
mapping={
 'AO01':('INTENTION + CLASSIFICATION','Existing-alternative screen + defined-occasion switching intention; optional consideration is distinct'),
 'AO02':('INTENTION or LIKELIHOOD + CLASSIFICATION','Existing journey screen + purchase-stop intention; no observed footfall inference'),
 'AO03':('MULTI_CONSIDERATION + OPTIONAL IMPORTANCE','Perceived barrier identification; severity/importance requires separate approved scale'),
 'AO04':('SINGLE_PREFERENCE','Feasible ordering methods, distinct from fulfilment service'),
 'AO05':('ACCEPTABILITY','Specific prepayment amount/timing/refund stimulus; no exact-price substitution'),
 'AO06':('ACCEPTABILITY or INTENTION','Specified reservation/cancellation terms; these constructs are not interchangeable'),
 'AO07':('ACCEPTABILITY or CONDITIONAL_PREFERENCE','Named primary and substitute product plus unavailability condition')}
lines=['# Measurement contracts and objective explanation review — 4 December 2026',
 'Status: REVIEW PROPOSALS ONLY. No response codes, scientific mappings, snapshots or adopted policies were changed.',
 'The existing 24-question synthetic release, 60 submissions and 24 snapshots remain the evidence base.',
 '## Verified capabilities',
 '- Canonical O01–O06 and AO01–AO07 exist in restored_v3_objectives.json. Catalogue membership is not entrepreneur approval.',
 '- legacy_qg_generation.build_input uses canonical identity, existing authority resolution and BCB binding. request_hold checks additional-objective eligibility/readiness. prepare_requests supports repeated measurement intentions; its 1–20 bound is an execution budget, not two questions per objective.',
 '- qg_fixed_options validates format, unique codes/labels, ordered option positions, cardinality, exclusive choices and numeric range integrity. It does not establish scientific measurement validity.',
 '- EGD ready-set mappings carry question identities, substantive codes, evidence requirements and approved alternative rules. Evidence resolution differs from denominator inclusion.',
 '- EE-01 remains question-version-specific and computes Q/S/A/V and option counts. Current objective grouping is descriptive composition, not pooled scoring.',
 '- REPORT_SYNTHESIS existed as a task enum; historical service/store/readback primarily bound one snapshot. The compatible bundle extension hashes every supporting snapshot and retains the existing result table and provider/ledger.',
 '## Adversarial findings and dispositions',
 '|Severity|Finding / evidence|Recommendation|Acceptance|',
 '|---|---|---|---|',
 '|High|Code spelling is not measurement meaning: see all 24 per-option rows and CODE_LABEL_COLLISIONS.json.|CORRECT DEFECT if any global code inference exists; preserve per-question definitions.|Same code/different labels stays separate; different codes/same labels does not prove equivalence.|',
 '|High|NO_PREFERENCE belongs to the denominator in some current measurements but is excluded from substantive evidence in the approved O02 pair.|KEEP EXISTING historical definitions; prospective policy review per construct.|Stored denominators and EGD evidence mappings remain unchanged.|',
 '|High|Interest, likelihood and visit intention are related but not interchangeable. The catalogue O01 definition is likelihood while current questions include interest intensity.|EXTEND EXISTING construct-specific contract metadata; do not label interest as calibrated likelihood.|Explicit construct ID, stem, stimulus, population, response semantics and boundary required.|',
 '|High|O05 relative feature preference does not measure feature importance.|KEEP partial status; DEFER full importance until approved contract and questions exist.|No complete-coverage claim from current two preference items.|',
 '|High|O06 marginal classifier and interest charts cannot establish segment-specific interest.|EXTEND existing deterministic evidence adapter with approved same-session linkage/denominator. Raw linked audit attached.|Join only effective events within exact campaign/release; exclude missing/refused classifier per approved policy; no marginal multiplication.|',
 '|High|Generic fixed-option validation currently accepts model-proposed interpretation/measurement specifications; no complete construct-semantic option registry is enforced.|EXTEND EXISTING prospectively after approval; drafts may remain PROPOSED_NOT_CONFIRMED, production measurement admission must require authorized rules.|Unsupported contracts held at admission; LLM never supplies authoritative calculation policy.|',
 '|Medium|A universal interest scale or code alias migration would falsely imply equivalence.|REJECT universal scale and historical rewriting.|Preserve original labels, order, versions, denominators and stimulus identity.|',
 '|Medium|REPORT_SYNTHESIS enum alone does not bind multiple snapshots.|CORRECT DEFECT with objective bundle hashes and stale-source checks; no new engine.|Changed source/count/version/campaign must invalidate the explanation.|',
 '|Medium|Fixed AA code names cannot cover BCB-dependent product/service alternatives.|KEEP stable semantic scale codes; EXTEND business option identity as versioned category/stimulus keys.|Unknown BCB products cannot be asserted as confirmed; hypothetical exploration labelled.|',
 '|Low|Frequency contracts require reference period; likelihood needs a defined event/horizon. A period is unnecessary for timeless preference/classification.|DEFER specific contracts until actual constructs require them.|No invented reference periods or compulsory scale for unrelated constructs.|',
 '## Proposed reusable families (not adopted)',
 'Interest intensity; single preference; multiple consideration; acceptability; importance; intention; classification; frequency; likelihood. Occasion, product, service and ordering are stimulus domains, not separate calculation engines.',
 'Each contract needs version, construct, response format, semantic code/label/order meanings, stimulus requirements, denominator, non-substantive and refusal treatment, cardinality/exclusivity, evidence-resolution rule, approved derived indicators and authority reference.',
 'NONE_ACCEPTABLE can be a substantive negative acceptability answer; neutral can be substantive intensity evidence; DONT_KNOW and refusal are not equivalent; NO_PREFERENCE depends on the construct. No global treatment is proposed.',
 '## Additional-objective mappings (proposed)',
 '|Objective|Candidate reusable contracts|Scientific boundary|', '|---|---|---|']
for obj in _CATALOGUE['objectives']:
    if obj['id'] in mapping:
        family,reason=mapping[obj['id']]
        lines.append(f"|{obj['id']} — {obj['name']}|{family}|{reason}. Required inputs: {obj['needs']}. {obj['boundary']}|")
lines += ['## Admission and dynamic support',
 'AO01–AO07 may share formats but not automatically evidence meaning. One objective may require screening plus a separate measurement. None becomes mandatory solely because it is additional.',
 'Approved/applicable objectives with released questions enter the same objective panel and bundle path. A catalogue entry alone must not create an additional section. An approved objective without released measurements requires an explicit approval/admission source before an unavailable panel is added; the historical release must not silently acquire new research obligations.',
 'Current release contains no additional-objective questions. AO03 current Stage 3 approval is separate from this release: no historical questionnaire changes are proposed.',
 'Unsupported construct: HOLD MEASUREMENT ADMISSION / contract review, not an invented LLM calculation rule. Do not retroactively block approved historical diagnostic readback under a newly proposed registry.',
 '## Approval decisions required before scientific activation',
 '1. Approve construct-specific prospective registry scope and authority/versioning rules; exact option meanings and denominators require per-contract review.',
 '2. Approve any question-specific historical aliases only as interpretation metadata, never rewritten codes or proof of equivalence.',
 '3. Approve O06 classifier/interest pairing, population/segment eligibility and denominator before publishing derived subgroup indicators; positive-interest cutpoints are a separate decision.',
 '4. Confirm whether currently approved additional objectives without released questions should be displayed as current-scope limitations, with their admission bindings, separately from frozen release obligations.',
 '5. Review the qualitative synthetic objective-synthesis policy; no new objective score, pooled percentage or numerical indicator is proposed.',
 '## Acceptance and limitations',
 'New objective tests challenge zero/one/multiple additional objectives, changed fingerprints, wrong source references, unsupported output scope, missing limitations, invalid origin and unshown alternative references. Existing QG contract tests cover response cardinality/exclusivity. Scientific/psychometric validity and empirical equivalence cannot be established by these software tests.',
 'Raw-code same-session linkage audit verifies 60 linked sessions without publishing a new derived measurement or altering EE-01 snapshots.',
 'No generation, AR, publication, respondent simulation, migration or paid call was executed for this review.']
(out/'MEASUREMENT_ARCHITECTURE_REVIEW.md').write_text('\n\n'.join(lines),encoding='utf-8')
print(json.dumps({'questions':len(plan['manifest']['questions']),'option_rows':len(audit),'code_collisions':len(collisions),'same_session_links':60,'review':str(out/'MEASUREMENT_ARCHITECTURE_REVIEW.md')}))
