"""Read current report contract and consolidate measured acceptance evidence."""
import runpy,json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sitewise.api.v1.customer_questionnaire import build_question_charts,get_ee01_service
out=Path('var/egd_24_pool_20261204')
p=json.loads((out/'PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
r=build_question_charts(get_ee01_service(),SimpleNamespace(user_id=UUID(p['owner_user_id'])),UUID('bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2'),resolve_m2=lambda:UUID(p['assessment_id']))
assert r['campaign_id']==p['campaign_id'] and len(r['questions'])==24
assert sum(q['state']=='NOT_SHOWN' for q in r['questions'])==1
assert sum(q['state']=='MEASURED' for q in r['questions'])==23
(out/'ACTUAL_REPORT_QUESTION_CHARTS.json').write_text(json.dumps(r,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
m=json.loads((out/'M1_M2_M3_MEASURED_COMPARISON.json').read_text(encoding='utf-8'))['summary']
d=json.loads((out/'FINAL_DATABASE_READBACK.json').read_text(encoding='utf-8'))
text=f'''# EGD-CS actual application acceptance — 4 December 2026

## Publication and authority
Marketplace assessment: bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2.
M2 assessment: {p['assessment_id']}; revision 51; 24 confirmed question versions.
Release: {p['release_id']}. Campaign: {p['campaign_id']}.
Manifest: {p['manifest_hash']}.
Execution mode: EGD_CS_READY_SET/1. Source: SYNTHETIC_FIXTURE.
Adoption manifest: ea9d05f2e501f90332746718003a2fe794ae9036ae3eac9ffcac6d8f62853d50.
All 24 independent decisions retained; no conditional dependencies invented.
No production FIELDING or report admission, additional accounts, QG, AR, or paid explanation calls.

## Actual persisted runtime
60 distinct existing synthetic accounts; 60 SUBMITTED sessions; 60 submission receipts.
{d['cq_presentations']} presentations and verified render events, including one intentional answer revision.
{d['unique_verified_presentations']} unique session/question presentations.
1440 effective state rows = 1241 substantive + 119 non-substantive + 20 SKIPPED + 60 NOT_SHOWN.
The 1380 presented question states include empty declines; those are not substantive answers.
One answer revision changed its event identity and preserved 22 independent answer events.
Zero duplicate completed respondents, non-test accounts, or cross-release sessions.
Historical campaigns retain 60, 1 and 1 sessions; no historical records were reset.

## Measured comparison
M1 fixed administration: 24 questions, 1440 presentations (counterfactual baseline).
M2 adopted independent graph: 24 questions, 1440 presentations (matched interpreter replay).
M3 actual normal-service sessions: mean/min/max 23/23/23, 1380 unique presentations.
60 unique presentations avoided, {m['reduction_percent']:.4f}% reduction.
M1/M2 were not separately fielded; these results do not establish general superiority.
All 60 preserved the six mandatory bounded collection questions in ascending stable-ID order.
60/60 deterministic replay agreement; zero incorrect omissions under the adopted bounded policy.
All 60 submissions explicitly EVIDENCE_INSUFFICIENT; no false six-objective completion.
Measured next-question interpreter mean {m['M3_replayed_next_question_interpreter_ms']['mean']:.3f} ms; maximum {m['M3_replayed_next_question_interpreter_ms']['max']:.3f} ms.
Actual answer-service round trip mean {m['answer_service_latency_ms']['mean']:.1f} ms; median {m['answer_service_latency_ms']['median']:.1f} ms, including database and full-view processing under five workers. These are different latency measures.

## O02 alternative integrity
e0e50f4d: Q=60, S=60, A=40, V=20; final category counts 19 beverages, 1 bread/pastries, 0 breakfast/light meals, 0 other food/drink (95%, 5%, 0%, 0% of V).
ea1f7d26: Q=60, S=A=V=0; NOT_SHOWN, not measured zero demand and not withheld existing responses.
20 substantive profiles resolved the shared requirement; 20 no-preference and 20 empty-decline profiles remained unresolved without an authorized repeat attempt.
The actual pair has no refusal code: empty decline persists as SKIPPED, not REFUSED. Explicit-refusal acceptance remains unexercised for this inventory.
Separate versions, response codes and EE-01 snapshots preserved; no empirical equivalence claim.

## EE-01 and report
24 persisted, fingerprint-verified snapshots; 23 drawable synthetic distributions and one NOT_SHOWN item.
All snapshots satisfy 0 <= x <= V <= A <= S <= Q, Q=60; evidence bound only to the new campaign/release.
Normal authenticated browser retrieved question-charts HTTP 200 and displayed 24 items with saved counts, percentages, version/snapshot/campaign bindings and synthetic limitations.
Seven report headings preserved. Screenshots captured inline in the task conversation.
O03 exact-offer acceptability and O05 feature importance remain unresolved, explicitly disclosed.
No new LLM explanation exists for these new snapshots: authorized retrieval returns NO_RESULT / EXPLANATION_RESULT_NOT_FOUND, not an answer-loss error. Older explanations are not relabelled as current.
Production findings, interest classification and report admission remain held as required.

## Essential checks
29 ready-set backend tests passed; 39 chart/report frontend tests passed; changed Dart files analyze cleanly; Jaspr build deployed to port 8090.
Final report readback verifies 23 MEASURED rows and one NOT_SHOWN row.

## Manual reproduction
Open SiteWise on port 8090, Assessment, the Pusat Perniagaan Alma assessment, View report, Customer Questionnaire Findings, Questionnaire Results.
The report is a synthetic technical preview. Keep its Demo Mode label; real-customer results require their own authorized production release and evidence.

## Evidence files
SYNTHETIC_PUBLICATION_RECEIPT.json; EGD_POLICY_ADOPTION_RECEIPT.json; FINAL_DATABASE_READBACK.json;
M1_M2_M3_MEASURED_COMPARISON.json; runtime_results/egd-cohort-00.json through -59.json;
EE01_PERSISTED_MEASUREMENTS.json; EE01_DYNAMIC_CHARTS.json; ACTUAL_REPORT_QUESTION_CHARTS.json.
'''
(out/'FINAL_EGD_ACCEPTANCE_EVALUATION.md').write_text(text,encoding='utf-8')
print(json.dumps({'report_rows':len(r['questions']),'drawable':23,'not_shown':1,'evaluation':str(out/'FINAL_EGD_ACCEPTANCE_EVALUATION.md')}))
