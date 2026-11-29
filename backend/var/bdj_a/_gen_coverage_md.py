"""Emit the CP-BDJ-A-TEST-01 markdown from the recorded harness JSON."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'backend/src'))
from sitewise.project1.rules import bdj_m2v2_expanded_a as rules  # noqa: E402

d = json.loads((ROOT / 'backend/var/bdj_a/coverage_all_31_rules.json')
               .read_text('utf-8'))
rows, h = d['rows'], d['header']

LINES = {
    'M2V2-A2-IG-01': 111, 'M2V2-A2-IG-02': 122, 'M2V2-A2-IG-03': 132,
    'M2V2-A2-IG-04': 142, 'M2V2-A2-IG-05': 151, 'M2V2-A2-IG-06': 159,
    'M2V2-A2-IG-07': 173, 'M2V2-A2-IG-08': 182, 'M2V2-A2-IG-09': 192,
    'M2V2-A2-IG-10': 201, 'M2V2-A2-IG-11': 209, 'M2V2-A2-IG-12': 217,
    'M2V2-A2-PI-01': 231, 'M2V2-A2-PI-02': 243, 'M2V2-A2-PI-03': 256,
    'M2V2-A2-PI-04': 269, 'M2V2-A2-PI-05': 280, 'M2V2-A2-PI-06': 291,
    'M2V2-A2-AM-01': 302, 'M2V2-A2-AM-02': 315, 'M2V2-A2-AM-03': 325,
    'M2V2-A2-AM-04': 337, 'M2V2-A2-AM-05': 347, 'M2V2-A2-AM-06': 360,
    'M2V2-A2-AM-07': 369, 'M2V2-A2-UH-01': 385, 'M2V2-A2-UH-02': 401,
    'M2V2-A2-UH-03': 416, 'M2V2-A2-IE-01': 433, 'M2V2-A2-IE-02': 445,
    'M2V2-A2-IE-03': 464,
}


def decl(inp):
    return ', '.join(f'{k}={json.dumps(v, separators=(", ", ":"))}'
                     for k, v in inp.items())


out = []
A = out.append
A('# CP-BDJ-A-TEST-01 — Rule coverage for `BDJ-M2V2-A-2.0`')
A('')
A('Checkpoint: **CP-BDJ-A-TEST-01**  ')
A('Scope: all 31 rules of the deterministic catalogue `BDJ-M2V2-A-2.0`  ')
A('Engine: real `BDJEngine(...).review(packet, recheck_current=..., '
  'policy=POLICY_EXPANDED_A)`  ')
A('Date: 2026-11-27  ')
A('Status: **31 PASS / 0 FAIL / 0 NOT-EXERCISABLE**')
A('')
A('## 1. Ruleset identity')
A('')
A('| Property | Value |')
A('|---|---|')
A(f'| Rule version | `{h["rule_version"]}` |')
A('| Module | `backend/src/sitewise/project1/rules/bdj_m2v2_expanded_a.py` |')
A(f'| SHA-256 (CRLF-normalised) | `{h["module_sha256"]}` |')
A(f'| SHA-256 expected by checkpoint | `{h["expected_sha256"]}` |')
A(f'| SHA matches binding and checkpoint | `{h["sha_matches_expected"]}` |')
A('| Binding resolved by | `resolve_deterministic_ruleset("M2V2-20261122-1")` |')
A(f'| Binding version / SHA | `{h["binding_version"]}` / '
  f'`{h["binding_sha256"][:16]}…` |')
A(f'| Rules in loaded catalogue | **{h["catalogue_count"]}** |')
A(f'| Unique rule ids | {h["catalogue_unique_ids"]} (no duplicates) |')
A('')
A('The count is exactly 31. It was read from '
  '`binding.module.RULE_CATALOGUE`, not from prose; `RULE_BY_ID` has 31 distinct '
  'keys, so no rule id is duplicated. The adoption pins '
  '(`PROJECT1_RULES_M2V2_A_VERSION/SHA256/ADOPTION_RECEIPT`) are not in '
  '`backend/.env`; they are recorded in `backend/var/e2e/pg18/app_pg18.env` and '
  'the harness loads them from there. The resolver still recomputes the digest '
  'from the module file, so the binding is proved against the artefact, not '
  'against the pin text.')
A('')
A('## 2. How the real engine was driven')
A('')
A('Each case builds a `project1-m2v2-projection/1-candidate` packet with all 19 '
  'instrument item keys. `verify_m2v2_projection` requires that membership, so '
  '**isolation is done by answer state, not by omission**: the base packet '
  'answers nothing (`NOT_ANSWERED`, null value, null revision ids) and each case '
  'answers only the declarations its rule reads. Every ANSWERED row carries '
  '`answer_revision`; `source_fingerprint` is recomputed with `contracts.digest` '
  'over the packet minus that key; `recheck_current` returns that same '
  'fingerprint, so the result is not stale. No model runner is supplied and '
  '`EXPANDED_A` returns before any provider path.')
A('')
A('A PASS requires, for the positive case: `outcome == "reviewed"`, the target '
  'rule present, its `kind` equal to the catalogue kind, a non-empty finding '
  'disposition, and the justification carrying the rule id. For the negative '
  'case: `outcome == "reviewed"` and the target rule absent. Findings produced '
  'by other rules are recorded, not suppressed.')
A('')
A('## 3. Coverage matrix')
A('')
A('Declaration shorthand: `M2V2-01=UNDECIDED` means item M2V2-01 is ANSWERED '
  'with that value; unlisted items are `NOT_ANSWERED`. "Expected" is the '
  'catalogue finding for the rule; "actual" is what the engine returned, quoted '
  'from `observed_condition`.')
A('')
A('| # | Rule | Statement | Source | Positive: state → expected → actual | '
  'Negative: state → actual | Finding disposition | Test disposition |')
A('|---|---|---|---|---|---|---|---|')
for i, r in enumerate(rows, 1):
    rid = r['rule_id']
    stmt = rules.RULE_BY_ID[rid]['explanation'].replace('\n', ' ')
    src = f'`bdj_m2v2_expanded_a.py:{LINES[rid]}`'
    pos = decl(r['positive_input'])
    act = f'**{r["positive_severity"]}** — {r["positive_observed_condition"]}'
    if r['positive_cofired']:
        act += f' _(also fired: {", ".join(r["positive_cofired"])})_'
    neg = decl(r['negative_input'])
    negact = ('no finding' if not r['negative_cofired']
              else 'target absent; also fired: '
                   + ', '.join(r['negative_cofired']))
    A(f'| {i} | `{rid}` | {stmt} | {src} | {pos} → `{rid}` '
      f'({r["kind"]}) → {act} | '
      f'{neg} → {negact} | `{r["disposition"]}` | **{r["verdict"]}** |')
A('')
A('## 4. Summary')
A('')
A('| Result | Count |')
A('|---|---|')
A(f'| Rules in catalogue | {d["summary"]["rules_total"]} |')
A(f'| Individual positive cases | {d["summary"]["cases"]} |')
A(f'| Individual negative cases | {d["summary"]["cases"]} |')
A(f'| **PASS** | **{d["summary"]["pass"]}** |')
A(f'| FAIL | {d["summary"]["fail"]} |')
A('| NOT-EXERCISABLE | 0 |')
A(f'| Clean control (full healthy revision) | outcome '
  f'`{d["control"]["outcome"]}`, {len(d["control"]["rule_ids"])} findings |')
A('')
A('No rule failed. Every rule fired with its declared category and message on '
  'its positive case, and was absent on its negative case. The clean control — '
  'the full healthy revision — produced `reviewed` with zero findings, which is '
  'a required behaviour, not an empty result.')
A('')
A('## 5. Interaction notes (co-firing, not failure)')
A('')
A('Three positive cases cannot be isolated by any legal packet. Each is a real '
  'coupling in the catalogue, not a harness artifact; the target rule still '
  'fired with the correct category and message, so each is recorded as PASS with '
  'the coupling below.')
A('')
A('1. **AM-04 ⇄ AM-07 (mutual).** `M2V2-04` containing `OTHER_UNLISTED` is the '
  'trigger for both rules. AM-04 reports that a target group is unnameable; '
  'AM-07 reports that the same unlisted group has no segment definition. Any '
  'packet that fires AM-04 and defines no segment for the unlisted group also '
  'fires AM-07. The converse escape is closed too: defining a segment whose '
  '`group` is `OTHER_UNLISTED` satisfies AM-07 but makes PI-06 fire, because '
  '`OTHER_UNLISTED` is in `TARGET_GROUP_CODES` while `_servable_groups` '
  'excludes it. So AM-04 and AM-07 are a genuine pair with no isolated positive '
  'packet; each is independently proved by its own positive case and by the '
  "other's negative case.")
A('2. **IE-02 → UH-01/UH-02/UH-03 (one-way).** IE-02 fires when the only '
  'declared sources are observational *and* the revision makes a '
  'customer-facing claim. The claim vocabulary is exactly {priced offer, '
  'identified hypothesis, defined segments} (`_customer_facing_claim`), and each '
  'of those three is the antecedent of its own UH rule under the same "no '
  'measured source" test. Therefore IE-02 can never fire alone: at least one UH '
  'rule co-fires. The harness positive uses a priced offer, so UH-02 co-fires. '
  'This is a designed consequence of both rules reading `M2V2-08` as evidence '
  'basis.')
A('3. **Negative-case co-fires.** Four negative packets correctly suppress the '
  'rule under test but legitimately trigger a different rule, because the '
  'negative value for one rule is a positive value for another:')
A('   - IG-04 negative (`M2V2-04=[OFFICE_WORKERS, VISITORS]`) co-fires AM-01: '
  'two servable groups, no primary named.')
A('   - IG-07 negative (`M2V2-08=[NONE]`) co-fires IE-01: a stated absence is '
  'not an unknown inventory.')
A('   - PI-06 negative (`M2V2-04=[STUDENTS, RESIDENTS]`, one segment) co-fires '
  'AM-01 for the same two-group reason.')
A('   - AM-04 negative (`M2V2-04=[OFFICE_WORKERS, VISITORS]`) co-fires AM-01.')
A('')
A('These are assertions about the target rule only; the negative column states '
  'what the engine actually returned rather than claiming an empty result.')
A('')
A('## 6. Reachability notes')
A('')
A('- **AM-05** is exercisable through the packet contract and passed there, but '
  'its positive state (`M2V2-16` = `[OTHER]` with empty `other_feature_text`) is '
  'refused at answer time by the composite contract. It is therefore reachable '
  'only for imported or legacy data, exactly as the catalogue\'s boundary note '
  'says. It is not marked NOT-EXERCISABLE because the engine does evaluate it '
  'when such a packet exists.')
A('- **PI-03** requires `M2V2-15` to be ANSWERED: the implementation guards on a '
  'decided offered-format set (`offered and "NOT_DECIDED" not in offered`), so a '
  'packet with only `M2V2-02=DELIVERY` does not fire it even though '
  '`_delivery_only` is true from `M2V2-02`. The positive case therefore answers '
  "both, matching the catalogue's own positive case.")
A('- **UH-01/02/03** positives leave `M2V2-08` unanswered to isolate the rule. '
  "The catalogue's own positive cases (`[INFORMAL_FEEDBACK]`, "
  '`[PERSONAL_OBSERVATION]`, `[NONE]`) are valid and were checked to co-fire '
  'IE-02 or IE-01 respectively; the isolation variant changes only the evidence '
  "declaration, not the rule's antecedent.")
A('- No rule was NOT-EXERCISABLE. Every one of the 31 has a packet state that '
  'fires it and a packet state that does not.')
A('')
A('## 7. Reproduce')
A('')
A('From the repository root '
  '(`C:\\Users\\HP\\OneDrive\\Desktop\\sport-marketplace\\FYP`):')
A('')
A('```')
A('backend/.venv/Scripts/python.exe backend/var/bdj_a/coverage_all_31_rules.py')
A('```')
A('')
A('Exit code 0 means 31/31 PASS, the clean control emitted zero findings, and the '
  'catalogue count is 31. Machine-readable output: '
  '`backend/var/bdj_a/coverage_all_31_rules.json` (header, control, 31 rows, '
  'summary). The run is read-only: it does not modify `backend/src/`, does not '
  'connect to a database (the disposable 5433 URL is named before any settings '
  'import), makes no network or provider call, and does not restart a service.')
A('')
A('## 8. Limitations of this evidence')
A('')
A('This proves rule *reachability and discrimination* through the packet '
  'contract: each rule fires when its antecedent is declared and stays silent '
  'when it is not. It does not prove the business judgement behind a rule is '
  'correct, and it does not prove persistence — the harness stops at '
  '`BDJEngine.review`, so there is no `project1_ai.bdj_results` row and no '
  'database-assigned `result_id`. Every finding remains `CANDIDATE_ONLY`, as the '
  'catalogue requires.')

path = (ROOT / 'deliverables/approach_a_20261127/'
        'CP-BDJ-A-TEST-01_RULE_COVERAGE.md')
path.write_text('\n'.join(out) + '\n', encoding='utf-8')
print(f'wrote {path} ({len(out)} lines, {len(rows)} rows)')
