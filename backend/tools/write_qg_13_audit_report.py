"""Consolidate verified evidence and explicitly conditional measurement examples."""
import json,csv
from pathlib import Path
root=Path('var/cp_qg_objective_20261204')
readback=json.loads((root/'DATABASE_AND_API_READBACK.json').read_text(encoding='utf-8'))
previews=json.loads((root/'ALL_13_CURRENT_READ_ONLY_PREVIEWS.json').read_text(encoding='utf-8'))
carry=json.loads((root/'AO03_FROZEN_CONTEXT_COMPARISON.json').read_text(encoding='utf-8'))
examples={
 'O01':('V; E supplementary','General concept interest; takeaway/delivery-use interest; hypothetical useful occasion','Context, concept, location; confirmed fulfilment when named','READY for draft generation'),
 'O02':('V; E','Single preferred category; multiple-category consideration; social-occasion category preference','Confirmed planned categories and concept; hypothetical alternatives labelled','READY for draft generation'),
 'O03':('V conditional; E separate construct','Acceptability of the exact offer; required price/charge information before evaluation','V: product, portion, price, service, charges; E: concept and pricing uncertainty','V HELD; E READY'),
 'O04':('V; E','Confirmed-mode preference; mode prioritisation; explicitly hypothetical service alternatives','Confirmed or feasible fulfilment formats; hypothetical alternatives not asserted as offerings','READY for draft generation'),
 'O05':('V; E','Importance of confirmed features; relative feature preference; hypothetical experience improvement','Defined features/convenience emphasis; exploration alternatives clearly hypothetical','READY for draft generation'),
 'O06':('V; E support only','Concept interest linked to segment; self-reported student membership; study-area membership','Concept, location, segment definitions; same-respondent compatible interest/classifier linkage','READY; classifier alone does not cover objective'),
 'AO01':('V currently defined','Stated next-occasion choice; stated preference relative to respondent-screened alternative','Concept, occasion; existing alternatives screened among respondents','CURRENTLY NOT TRIGGERED; no current approval'),
 'AO02':('V currently defined','Purchase-stop intention during usual trip; intention conditional on an existing journey occasion','Location, offer, journey occasion; respondent journey screen','CURRENTLY NOT TRIGGERED; no current approval'),
 'AO03':('V currently defined','Perceived barrier occurrence; single most-discouraging location-related factor','Defined location, physical visit context; neutral options and none; not verified obstacles','APPROVED / REVALIDATED; execution schema BLOCKED'),
 'AO04':('V conditional; E not released','Preference between specified ordering methods; preference between specified order-timing arrangements','Two or more genuinely feasible specified ordering arrangements','BACKLOG / incomplete active stimulus and approval workflow'),
 'AO05':('V conditional; E not released','Acceptance of specified advance-payment terms; acceptance of specified refund conditions','Amount, timing, refund terms supplied explicitly','BACKLOG / incomplete active stimulus and approval workflow'),
 'AO06':('V conditional; E not released','Acceptance of specified reservation terms; acceptance of specified cancellation conditions','Reservation conditions and cancellation terms supplied explicitly','BACKLOG / incomplete active stimulus and approval workflow'),
 'AO07':('V conditional; E not released','Acceptance of a specified substitute; choice among specified substitutes when primary unavailable','Named primary product and specified alternatives','BACKLOG / incomplete active stimulus and approval workflow'),
}
rows=[]
for p in previews:
    oid=p['objective_id'];purposes,intents,needs,status=examples[oid]
    codes=[]
    if p.get('error_code'):codes.append(p['error_code'])
    for held in p.get('held',[]):codes.extend(held.get('blockers') or [held['reason']])
    if oid=='O03':codes.append('MISSING_EXACT_OFFER_TERMS (explicit VALIDATION)')
    if oid.startswith('AO') and oid!='AO03':codes.append('Additional execution schema also unsupported if later authorized')
    correction=('None for canonical identity plumbing; draft scientific review remains required' if not oid.startswith('AO') else
        'Extend existing consent and authorization schema under separate owner authorization; preserve approval and context binding')
    if oid in ('AO01','AO02'):correction+='; no forced activation where current engine says irrelevant'
    if oid in ('AO04','AO05','AO06','AO07'):correction+='; release detailed stimulus/approval/readiness workflow only after governing requirements are approved'
    rows.append({'Objective':oid+' — '+p['name'],'Purposes':purposes,'Example distinct draft intents':intents,
        'Required business inputs':needs,'Current request plan':str(p.get('prepared_calls',0))+' executable preview calls',
        'Validation':'Offline structural PASS; scientific validity not inferred',
        'Question persistence':'Live schema accepts canonical identity; no INSERT performed',
        'Stage 5':'Offline context/registry identity PASS',
        'Exact current failure codes':'; '.join(codes) or 'None in current read-only preview',
        'Required corrections':correction,'Final verification status':status})
with (root/'QG_13_COMPATIBILITY_MATRIX.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
lines=['# CP-QG-13 — verified compatibility matrix','',
    'Assessment: `15ad0136-6b51-4ce7-aeb8-762f7db41119`; revision 51; PostgreSQL `project1_pg18_migrated_tests:5544`. Current confirmed questions: 28. No questions, approvals, consent records, releases or answers were written. No cloud calls were made.',
    '', '## Verification boundary','',
    '125 targeted backend tests and 15 frontend tests passed. The 13-objective fixture campaign used hypothetical in-memory approvals solely to exercise adapter code; these are not owner decisions, live outputs or persisted questions. Candidate probes establish structural/schema compatibility, not scientific acceptance. Actual database reads and actual API-handler evaluations are captured; authenticated browser/HTTP acceptance is not claimed.',
    '', 'V = VALIDATION; E = EXPLORATION. Examples below are possible distinct draft intents, not adopted measurement obligations. Exploration is not required for every objective. O03 exploration cannot satisfy exact-price acceptability. O06 classification alone cannot satisfy segment-interest comparison.',
    '', '## Per-objective matrix','',
    '| '+' | '.join(rows[0])+' |','|'+'|'.join('---' for _ in rows[0])+'|']
for row in rows:lines.append('| '+' | '.join(str(v).replace('|','/').replace('\n',' ') for v in row.values())+' |')
lines += ['', '## Architecture and operational limits','',
    '- The active individual generator is unchanged in architecture: one question per request, independent validation/persistence, maximum concurrency 10, no automatic retries.',
    '- Up to 20 requested questions per campaign remains an explicit existing execution ceiling, not a scientific question minimum or a quota of one question per purpose. Two selected objectives requested eleven questions: eleven read-only requests prepared. The all-13 offline mixed plan prepared twenty requests.',
    '- Additional identities come from the predefined catalogue and persisted authoritative bindings. A legacy permanent-objective link is not converted into an AO identity. `proposal:<uuid>` is internal provenance only for new canonical generation.',
    '- AO01–AO03 have explicit server intent templates. AO04–AO07 use the existing generic catalogue-definition draft-planning fallback. That fallback passes adapter fixtures but does not supply missing business terms, release backlog policy, grant approval, or prove substantive scientific coverage.',
    '- Further requests after the initial templates request distinct, nonredundant measurements within the same authorized objective. There is no deterministic guarantee that the model will find a novel construct. It may abstain; duplicate rejection and independent review remain required.',
    '- The existing store serializes duplicate-check/write transactions using its assessment advisory lock; exact and semantic duplicate checks are preserved.',
    '', '## Independently verified execution schema blockers','',
    'The live question-store check accepts `O01–O06` and `AO01–AO07`; no question-store migration is needed. Separately:',
    '- `m2_qg_v7_execution_consents_objective_id_check` accepts only O01–O06.',
    '- The consent registry-authority column is defined for a permanent registry binding; additional objectives carry an existing approval decision instead.',
    '- `m2_qg_authorizations_authority_present` permits the V7-consent path only for `MANDATORY_REGISTRY_OBJECTIVE` with O01–O06.',
    '- The issuer previously hardcoded the mandatory kind; it now uses the resolved authority kind. Previews and direct issuance fail closed on the independently verified additional-execution schema restriction. Stage 4 distinguishes approval/applicability from execution readiness.',
    'Minimum future change: compatibly extend the existing consent/authorization constraints and exact approval-binding contract for canonical AO identities. Preserve permanent registry authority, single-use consent, RLS and immutable history. No migration was created or applied in this task. The legacy BDJ admission table remains permanent-link-only; normal Restored V3 AO decisions are the existing additional approval authority.',
    '', '## Actual AO03 approval carryover investigation','',
    'Earlier wording that all five approvals failed was incorrect. Revision 21 passes the old full-hash comparison; only the newest row was selected. The four newer approvals differ in travel-mode evidence. The current objective remains about perceived barriers at the same property, not a fixed travel mode.',
    '', '| Original revision | Confirmation ID | Decision ID | Admission ID | Original full-hash result | Corrected scoped association |',
    '|---|---|---|---|---|---|']
for r in carry['approvals']:
    a=r['approval'];same=r['conditions']['FULL_JUSTIFICATION_HASH_MATCH']
    failure='PASS; ignored by latest-row-only lookup' if same else 'FAIL: full justification hash (travel-mode evidence differs)'
    lines.append(f"| {a['assessment_revision']} | `{a['confirmation_id']}` | `{a['decision_id']}` | None — Restored V3 approval, not BDJ admission | {failure} | {'APPLICABLE' if r['scoped_revalidation']['applicable'] else r['scoped_revalidation']['reason']} |")
b=carry['current_binding']
lines += ['', 'Current association for every row: revision **51**, confirmation `'+b['confirmation_id']+'`, context `'+b['context_id']+'`, BCB `'+b['context_packet_hash']+'`.',
    '', 'All five approvals remain approved with matching rules source and catalogue version. The property ID/address/coordinates and recorded transit distance are unchanged; takeaway physical collection remains declared. A5 changed from Walking / Not sure to Public transport for four approvals; A6 and other unrelated business details also changed. These do not remove the broad Accessibility Barriers research requirement. Individual historical question premises still require their own compatibility checks.',
    '', 'The current association reuses the latest existing decision `0df2bea0-5fa6-4fae-96b8-a1c79ae14a3a`. It is a deterministic read-time revalidation, not a new persisted decision. New location, missing physical-visit context, irrelevant/unready current stimulus, a rejected decision, unverifiable original context or changed rules/catalogue remain blocked. Stage 3 reports APPROVED / REVALIDATED; canonical Stage 4 readback returns AO03. Execution remains held separately by the consent/authorization schema.',
    '', '## Modified implementation components','',
    '- `project1/objective_identity.py`: catalogue AO normalization; separate strict new-question identity boundary; historical proposal references retained for historical reads.',
    '- `project1/qg_v7_input.py`: ordered persisted admissions, canonical additional mapping, latest decision filtering, shared applicability and source approval provenance.',
    '- `services/objective_resolution.py`, `services/restored_v3_review.py`, `services/restored_objective_applicability.py`: consistent Stage 3/current-context AO03 carryover and catalogue readback.',
    '- `services/legacy_qg_generation.py`: canonical additional definitions, generic additional planning, repeated purposes without a two-intent ceiling, exact-offer terms transmitted with provenance.',
    '- `services/qg_v7_generation.py`, `services/qg_v7_execution.py`, `api/v1/qg_v7_generation.py`: canonical approval authority, correct authority kind, per-objective execution capability/refusal reporting.',
    '- `project1/qg_v7.py`: optional approval provenance metadata, with canonical identity constraint preserved.',
    '- `project1/routing_design_context.py`: current confirmed pool AO identities also declared in the additional-objective registry.',
    '- Stage 4 notifier/component: change-bus subscription, same-assessment refresh, serialized reads, selections/intended answers retained, execution restrictions shown separately.',
    '', '## Final status','',
    '**Canonical identity and offline adapter compatibility verified. All-13 LIVE generation integration is NOT complete.** Additional-objective execution schema support and AO04–AO07 detailed-stimulus/approval activation remain unresolved. No source of real respondent evidence, scientific approval, publication or report admission is created by these tests.']
(root/'QG_13_COMPATIBILITY_AUDIT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print('Wrote complete 13-row Markdown and CSV matrices with AO03 approval history.')
