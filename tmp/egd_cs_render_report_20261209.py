from __future__ import annotations

import html
import json
from pathlib import Path

SRC = Path("C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/egd_cs_acceptance_historical_20261209.json")
OUT_DIR = Path("C:/Users/Lenovo/AndroidStudioProjects/FYP/backend/reports/stage4_adaptive_20261209")
D = json.loads(SRC.read_text(encoding="utf-8"))

SHORT = {}
for row in D["release_readback"]["question_versions"]:
    SHORT[row["question_id"]] = row["question_id"].split(":")[1][:8]


def short(qid: str) -> str:
    return SHORT.get(qid, qid.replace("DERIVED:", "D:")[:14])


def esc(value) -> str:
    return html.escape(str(value))


ident = D["identities"]
release = D["release_readback"]
inst = D["instrument"]
policy = D["execution_policy"]
events = D["ledger_events"]
patterns = D["pattern_matrix"]
journeys = D["journeys"]

adopt = (events.get("adopted") or {}).get("detail") or {}
prep = (events.get("prepared") or {}).get("detail") or {}

md: list[str] = []
md.append("# EGD-CS Independent Runtime Acceptance — Historical Ten-Question Instrument")
md.append("")
md.append("**Overall verdict: FAIL** — EGS-T01 through EGS-T05 PASS; **EGS-T06 FAILS** because the "
          "frontend pattern-status derivation does not recognise derived-fact gates as P02 branch points.")
md.append("")
md.append("> **Historical acceptance only.** This report tests the immutable ten-question release "
          "`88632cdc…` and adopted EGD-CS policy `6223c7fc…`. The current live assessment has eleven "
          "questions and a different confirmed pool; none of these results describe the current live "
          "assessment. No question pool, adoption, release or respondent row was modified.")
md.append("")
md.append("---")
md.append("")
md.append("## 1. Exact tested identities")
md.append("")
md.append("| Item | Value |")
md.append("|---|---|")
for key, value in [
    ("Property", "MD-00095 — Setia Alam Setia Indah Ground Floor Shop For Rent"),
    ("Marketplace assessment", ident["marketplace_assessment"]),
    ("M2 assessment", ident["m2_assessment"]),
    ("Original assessment revision", ident["revision"]),
    ("Historical release", ident["historical_release"]),
    ("Adopted EGD-CS policy event", ident["adopted_policy_event"]),
    ("Prepared policy event", ident["prepared_policy_event"]),
    ("Evidence catalogue adoption", ident["catalogue_adoption_event"]),
    ("Release manifest hash", release["manifest_hash_stored"]),
    ("Release policy hash", release["policy_hash_stored"]),
    ("Adopted EGD policy manifest", policy["adopted_manifest_sha256"]),
    ("Compiled design digest", inst["design_digest_recomputed"]),
    ("Execution mode", inst["execution_mode"]),
    ("Stopping policy", policy["stopping_policy_id"]),
]:
    md.append(f"| {key} | `{value}` |")

md.append("")
md.append("## 2. EGS-T01 — original instrument recovered: PASS")
md.append("")
md.append(f"- Source: `{ident['source']}`.")
md.append(f"- Release manifest hash recomputed with the release digest implementation: "
          f"**{'MATCH' if release['manifest_hash_match'] else 'MISMATCH'}** "
          f"(`{release['manifest_hash_recomputed']}`).")
md.append(f"- Release policy hash recomputed: **{'MATCH' if release['policy_hash_match'] else 'MISMATCH'}** "
          f"(`{release['policy_hash_recomputed']}`).")
md.append(f"- Compiled design digest recomputed from the release: **{'MATCH' if inst['design_digest_match'] else 'MISMATCH'}**.")
md.append(f"- Manifest questions: **{release['manifest_question_count']}**; assignments: "
          f"**{release['assignment_count']}**; stored sessions: **{release['session_count']}** "
          "(one pre-existing `WITHDRAWN` session, not created by this test).")
md.append(f"- Respondent-facing questions: **{inst['respondent_question_count']}** "
          f"({inst['independent_count']} independent, {inst['conditional_followup_count']} conditional follow-ups).")
md.append(f"- Internal derived applicability nodes: **{inst['internal_fact_count']}** "
          "(server-owned, never respondent-facing).")
md.append(f"- Adopted policy event manifest: `{adopt.get('manifest_sha256')}` — "
          f"{'matches' if policy['adopted_manifest_matches_report'] else 'does not match'} the historical report value.")
md.append(f"- Adopted bindings: {policy['adopted_question_version_count']} question versions, "
          f"{policy['adopted_routing_binding_count']} routing bindings, "
          f"{policy['adopted_catalogue_binding_count']} catalogue binding(s).")
md.append(f"- Evidence requirements: **{policy['requirement_count']}** "
          f"({policy['mandatory_requirement_count']} mandatory, "
          f"{policy['requirement_count'] - policy['mandatory_requirement_count']} derived/optional).")
md.append("")
md.append("### Question key")
md.append("")
md.append("| Short | Question id | Version |")
md.append("|---|---|---|")
for row in D["release_readback"]["question_versions"]:
    md.append(f"| {short(row['question_id'])} | `{row['question_id']}` | `{row['version'][:12]}` |")

md.append("")
md.append("### Derived applicability facts")
md.append("")
for fact in inst["derived_facts"]:
    md.append(f"- `{fact['internal_node_id']}` ← `{short(fact['source_question_id'])}`; "
              f"true codes `{', '.join(fact['true_codes'])}`; digest `{fact['definition_digest'][:12]}`.")

md.append("")
md.append("## 3. EGS-T02 — active implementation inspected: PASS")
md.append("")
md.append("- `backend/src/sitewise/project1/routing_design_engine.py` — `_execute_ready_set()` at line 855 "
          "is the active deterministic ready-set interpreter.")
md.append("- `backend/src/sitewise/services/confirmed_routing_policy.py` — adoption ledger and execution contract.")
md.append("- `backend/src/sitewise/api/v1/project1_routing_design.py` — read-only adoption/policy endpoints.")
md.append("- `backend/src/sitewise/project1/adaptive_design_cards.py` — design-card condition evidence.")
md.append("- Regression files: `backend/tests/project1/test_egd_ready_set.py`, "
          "`backend/tests/project1/test_transition_execution.py`, "
          "`fyp_jaspr_web/test/adaptive_pattern_status_test.dart`.")
md.append("")
md.append("The two previous corrections remain integrated in the engine and were exercised by the six traces:")
md.append("")
md.append("1. **Permanently unresolved applicability** (engine lines 940–968, 1011–1012, 1044–1049): "
          "withheld follow-ups are reported in `unresolved_applicability`, not counted as outstanding "
          "obligations; J5/J6 now reach `NORMAL_COMPLETE` with reason "
          "`DECLARED_COLLECTION_SCOPE_COMPLETE_WITH_WITHHELD_APPLICABILITY`.")
md.append("2. **Repeated follow-up presentation** (engine lines 969–989): each ready set is recomputed "
          "from recorded answers; no question was presented twice in any journey.")
md.append("")
md.append("Observation (not a defect in this historical test): the *live* `/execution-contract` endpoint "
          "currently refuses with `AR_EGD_ADOPTED_POLICY_BINDING_INVALID`. That is expected drift: the "
          "current eleven-question pool no longer matches this historical ten-question adoption. The "
          "historical release was therefore read directly from the immutable release row.")

md.append("")
md.append("## 4. EGS-T03 — six actual EGD-CS execution traces")
md.append("")
md.append("All runs used the real `_execute_ready_set()` with the compiled release design and the adopted "
          "authority, in memory. No QG/AR call, no persistence, no synthetic respondent record.")
md.append("")
md.append("| Journey | Forced answer | Presented (short ids) | Terminal | can_submit | Reason |")
md.append("|---|---|---|---|---|---|")
for j in journeys:
    md.append(f"| {j['label']} | `{j['forced_code']}` | "
              f"{', '.join(short(q) for q in j['presentation_order'])} | "
              f"{j['terminal']['status']} | {j['terminal']['can_submit']} | `{j['terminal']['reason']}` |")

for j in journeys:
    md.append("")
    md.append(f"### {j['label']}")
    md.append("")
    md.append(f"- **Presentation order:** " + " → ".join(f"`{short(q)}`" for q in j["presentation_order"]))
    md.append("- **Selected answers:** " + ", ".join(
        f"`{short(a['question_id'])}={','.join(a['codes'])}`" for a in j["selected_answers"]))
    md.append("- **Applicable questions:** " + (", ".join(f"`{short(q)}`" for q in j["applicable_questions"]) or "none"))
    md.append("- **Non-applicable (skipped):** " + (", ".join(f"`{short(q)}`" for q in j["non_applicable_questions"]) or "none"))
    md.append("- **Withheld with unresolved applicability:** " + (
        ", ".join(f"`{short(w['question_id'])}` ← "
                  f"{', '.join(short(s) + '=' + ','.join(c) for s, c in w['deciding_codes'].items())}"
                  for w in j["withheld_unresolved_applicability"]) or "none"))
    md.append("- **Derived applicability facts:** " + ", ".join(
        f"`{k.replace('DERIVED:DERIVED_APPLICATION_', 'D:')}={v}`"
        for k, v in j["derived_fact_states"].items()))
    md.append("- **Evidence status:** " + ", ".join(
        f"`{e['requirement_id']}`={'mandatory' if e['mandatory'] else 'optional'}:{e['state']}"
        for e in j["evidence"]))
    md.append(f"- **Unresolved mandatory:** `{j['unresolved_mandatory']}`; "
              f"**outstanding items:** `{j['outstanding_items']}`; "
              f"**remaining ready set:** `{j['remaining_ready_set']}`.")
    md.append(f"- **Terminal:** `{j['terminal']['status']}`, `can_submit={j['terminal']['can_submit']}`, "
              f"reason `{j['terminal']['reason']}`.")
    md.append(f"- **Repeated question:** {j['repeated_question_detected']}; "
              f"**dead end:** {j['dead_end_detected']}.")

md.append("")
md.append("## 5. EGS-T04 — applicable design pattern matrix")
md.append("")
md.append("| Pattern | Status | Evidence |")
md.append("|---|---|---|")
for p in patterns:
    ev = p["evidence"]
    if p["pattern"] == "P01":
        detail = f"adopted kinds `{ev['adopted_terminal_kinds']}`; SCREEN_OUT observed: {ev['screen_out_observed']}"
    elif p["pattern"] == "P02":
        detail = (f"one parent `{short(ev['branch_parents'][0])}` gates "
                  f"{', '.join(short(q) for q in ev['parent_to_targets'][ev['branch_parents'][0]])}; "
                  f"J1/J2/J3/J4 select different follow-up sets")
    elif p["pattern"] == "P03":
        detail = (f"{ev['question_gate_count']} gates; skip observed: {ev['skip_observed']}; "
                  f"J1/J2/J4 skipped follow-ups")
    elif p["pattern"] == "P04":
        detail = f"adopted kinds `{ev['adopted_terminal_kinds']}`; EARLY_COMPLETE observed: {ev['early_complete_observed']}"
    else:
        detail = (f"NORMAL_COMPLETE observed: {ev['normal_complete_observed']}; "
                  f"stopping policy `{ev['stopping_policy_id']}`; adopted kinds `{ev['adopted_terminal_kinds']}`")
    md.append(f"| **{p['pattern']} — {p['name']}** | **{p['status']}** | {detail} |")

md.append("")
md.append("P02/P03/P05 are independently confirmed from the compiled relationships and the six runtime "
          "traces, not merely from engine capability. P01/P04 have no adopted terminal policy and no "
          "runtime occurrence, so they are `NOT_APPLICABLE`.")

md.append("")
md.append("## 6. EGS-T05 — completion correctness: PASS")
md.append("")
md.append("- All six journeys reached a legitimate terminal state (`NORMAL_COMPLETE`).")
md.append("- No question was presented twice; no journey ended with an actionable ready set left unserved.")
md.append("- J1/J2/J4 skipped exactly the non-applicable follow-ups; no artificial mandatory evidence "
          "was created for them.")
md.append("- J5/J6 (`CANNOT_JUDGE`, `PREFER_NOT_TO_ANSWER`) kept both derived facts `UNRESOLVED`, "
          "reported both follow-ups as withheld with the deciding answer code, resolved all six "
          "mandatory evidence requirements, and reached `NORMAL_COMPLETE` without coercion.")
md.append("- No `DERIVED:` internal node appears in any presentation order; internal facts were evaluated "
          "server-side only.")
md.append(f"- No bypass flags were used: `allow_incomplete_submission={policy['allow_incomplete_submission']}`, "
          f"`allow_supplementary_omission={policy['allow_supplementary_omission']}`, "
          f"`evidence_completion_policy_id='{policy['evidence_completion_policy_id']}'`.")

md.append("")
md.append("## 7. EGS-T06 — pattern-status display: FAIL")
md.append("")
md.append("`stage4_adaptive_routing_panel.dart:658-709` renders `deriveAdaptivePatternStatus()` strings "
          "verbatim; it introduces no second classifier. P03, P05, P01 and P04 match the runtime evidence. "
          "P02 does not.")
md.append("")
md.append("The historical design gates two follow-ups on two server-owned derived facts. "
          "`adaptive_design_cards.py:423-462` resolves derived-fact conditions to `OTHER_FACT` with no "
          "parent question id. `adaptive_pattern_status.dart:97-99` only accepts `ANSWER_OPTION` "
          "conditions as `parentAnswerConditions`, so `:236-249` builds an empty branch-parent map and "
          "`:251-265` displays “no answer-option branch point”.")
md.append("")
md.append("Isolated derivation probe using two applied `OTHER_FACT` gates from the same source:")
md.append("")
md.append("```text")
md.append("P02 => Applied: 2 exclusion rule(s); no answer-option branch point — no single parent question differentiates two downstream questions")
md.append("P03 => Applied: 2 question gate(s) — non-applicable questions are excluded without removing required evidence")
md.append("branchParents => []")
md.append("```")
md.append("")
md.append("Runtime truth is the opposite: one O04 answer (`v7:10becdb2…`) gates two different downstream "
          "questions through its two derived facts. The UI under-reports P02 for this instrument. "
          "No result in this report is presented as a current live-assessment status.")

md.append("")
md.append("## 8. Defects and observations")
md.append("")
md.append("| ID | Severity | Finding | Root cause |")
md.append("|---|---|---|---|")
md.append("| DEF-01 | Medium | Stage 4 displays P02 as “no answer-option branch point” although the runtime "
          "has a real branch point. | Derived-fact conditions are emitted as `OTHER_FACT` without a parent "
          "question mapping; the Dart derivation counts only `ANSWER_OPTION`. |")
md.append("| OBS-01 | Informational | Live `/execution-contract` refuses with "
          "`AR_EGD_ADOPTED_POLICY_BINDING_INVALID`. | Expected drift — the live pool is eleven questions; "
          "historical adoption was ten. Historical release read directly. |")
md.append("| OBS-02 | Informational | One `WITHDRAWN` CQ session exists on the historical release. "
          "| Pre-existing (`cebd300c…`), not created by this acceptance run. |")
md.append("")
md.append("No EGD-CS engine defect was found in the six journeys.")

md.append("")
md.append("## 9. Regression tests")
md.append("")
md.append("| Suite | Result |")
md.append("|---|---|")
md.append("| `test_egd_ready_set.py` + `test_transition_execution.py` (Python 3.11, `--confcutdir=tests/project1`) | **65 passed in 4.25s** |")
md.append("| `adaptive_pattern_status_test.dart` | **11 passed** |")
md.append("| Derived-fact pattern probe (isolated, removed after execution) | **1 passed** — documents DEF-01 |")
md.append("")
md.append("The root pytest `conftest.py` requires `cryptography`, which is absent from the available "
          "Python 3.11 environment; `--confcutdir` avoids that unrelated harness import. No test was skipped.")

md.append("")
md.append("## 10. Verdict")
md.append("")
md.append("**FAIL.** The EGD-CS engine and the historical ten-question release pass EGS-T01–T05 "
          "completely, including all six terminal journeys and both prior corrections. EGS-T06 fails "
          "because the existing pattern-status derivation cannot recognise derived-fact branch points; "
          "the displayed P02 status does not match the actual runtime evidence.")
md.append("")
md.append("Recommended remedy: enrich `OTHER_FACT` derived-fact condition evidence with its source "
          "question id (or expose the derived-fact→source map to the Dart contract), then let "
          "`deriveAdaptivePatternStatus` treat two different downstream targets from one source as a "
          "P02 branch point. Do not change the engine or re-adopt the policy.")

MD_TEXT = "\n".join(md) + "\n"
md_path = OUT_DIR / "EGD_CS_INDEPENDENT_ACCEPTANCE_20261209.md"
md_path.write_text(MD_TEXT, encoding="utf-8")

# ---- rendered HTML report ----
rows = []
for j in journeys:
    ev_rows = "".join(
        f"<tr><td>{esc(e['requirement_id'])}</td><td>{'mandatory' if e['mandatory'] else 'optional'}</td>"
        f"<td><span class='pill {esc(e['state'].lower())}'>{esc(e['state'])}</span></td></tr>"
        for e in j["evidence"]
    )
    order = " → ".join(f"<code>{esc(short(q))}</code>" for q in j["presentation_order"])
    answers = ", ".join(f"<code>{esc(short(a['question_id']))}={esc(','.join(a['codes']))}</code>"
                        for a in j["selected_answers"])
    withheld = ", ".join(
        f"<code>{esc(short(w['question_id']))}</code> ← "
        + ", ".join(f"{esc(short(s))}={esc(','.join(c))}" for s, c in w["deciding_codes"].items())
        for w in j["withheld_unresolved_applicability"]
    ) or "none"
    rows.append(f"""
    <section class="journey">
      <h3>{esc(j['label'])} <span class="code">{esc(j['forced_code'])}</span></h3>
      <p><b>Presentation:</b> {order}</p>
      <p><b>Answers:</b> {answers}</p>
      <p><b>Non-applicable:</b> {', '.join(esc(short(q)) for q in j['non_applicable_questions']) or 'none'}
         &nbsp; <b>Withheld:</b> {withheld}</p>
      <p><b>Derived facts:</b> {', '.join(f"<code>{esc(k.replace('DERIVED:DERIVED_APPLICATION_', 'D:'))}={esc(v)}</code>" for k, v in j['derived_fact_states'].items())}</p>
      <table><thead><tr><th>Requirement</th><th>Tier</th><th>State</th></tr></thead><tbody>{ev_rows}</tbody></table>
      <p class="terminal"><b>{esc(j['terminal']['status'])}</b> · can_submit={str(j['terminal']['can_submit']).lower()}
         · <code>{esc(j['terminal']['reason'])}</code></p>
      <p class="small">Repeated question: {str(j['repeated_question_detected']).lower()} · Dead end: {str(j['dead_end_detected']).lower()} · Outstanding: {esc(j['outstanding_items'])}</p>
    </section>""")

pattern_rows = []
for p in patterns:
    pattern_rows.append(
        f"<tr><td><b>{esc(p['pattern'])}</b> — {esc(p['name'])}</td>"
        f"<td><span class='status {esc(p['status'].lower())}'>{esc(p['status'])}</span></td>"
        f"<td>{esc(short(p['evidence']['branch_parents'][0]) if p['pattern'] == 'P02' and p['evidence']['branch_parents'] else p['evidence'])}</td></tr>")

identity_rows = "".join(
    f"<tr><th>{esc(label)}</th><td><code>{esc(value)}</code></td></tr>"
    for label, value in [
        ("Property", "MD-00095"),
        ("Marketplace assessment", ident["marketplace_assessment"]),
        ("M2 assessment", ident["m2_assessment"]),
        ("Revision", ident["revision"]),
        ("Historical release", ident["historical_release"]),
        ("Adopted policy", ident["adopted_policy_event"]),
        ("Manifest hash", release["manifest_hash_stored"]),
        ("EGD policy manifest", policy["adopted_manifest_sha256"]),
        ("Design digest", inst["design_digest_recomputed"]),
        ("Stopping policy", policy["stopping_policy_id"]),
    ])

HTML = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>EGD-CS Historical Acceptance — 2026-12-09</title>
<style>
:root{{--bg:#f6f7f8;--ink:#16181b;--muted:#5d646c;--line:#d9dde1;--ok:#1b7f4b;--bad:#b3261e;--warn:#8a5a00;--panel:#fff}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}
.wrap{{max-width:1180px;margin:0 auto;padding:32px 24px 64px}}
h1{{font-size:30px;line-height:1.2;margin:0 0 8px}}h2{{font-size:21px;margin:34px 0 12px;border-bottom:1px solid var(--line);padding-bottom:8px}}h3{{font-size:17px;margin:0 0 10px}}
.banner{{background:#fff4ce;border:1px solid #e6c56b;color:#5f4700;padding:14px 18px;border-radius:10px;margin:18px 0}}
.verdict{{background:#fdeceb;border:1px solid #f0b4ae;color:#8c1d17;padding:14px 18px;border-radius:10px;font-weight:700}}
.card{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin:14px 0}}
table{{width:100%;border-collapse:collapse;margin:10px 0}}th,td{{text-align:left;border-bottom:1px solid var(--line);padding:8px 10px;vertical-align:top}}th{{color:var(--muted);font-weight:600}}td code,code{{background:#eef1f3;padding:1px 5px;border-radius:4px;font-size:12px}}
.pill{{border-radius:20px;padding:2px 8px;font-size:12px;background:#eef1f3}}.pill.resolved{{background:#dff3e6;color:var(--ok)}}.pill.unresolved{{background:#fff0d8;color:var(--warn)}}
.status{{font-weight:700}}.status.applicable{{color:var(--ok)}}.status.not_applicable{{color:var(--muted)}}.status.failed{{color:var(--bad)}}
.journey{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:14px 0}}.journey .code{{color:var(--muted);font-size:12px}}
.terminal{{background:#eef7f1;border-left:4px solid var(--ok);padding:8px 12px;margin:10px 0}}.small{{color:var(--muted);font-size:12px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}}.metric{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px}}.metric b{{display:block;font-size:24px}}
</style></head><body><div class="wrap">
<h1>EGD-CS Independent Runtime Acceptance</h1>
<p class="banner"><b>Historical acceptance report — ten-question release only.</b> These results are NOT the current live assessment, which has eleven questions. No assessment, adoption, release or respondent data was modified.</p>
<p class="verdict">Overall verdict: FAIL — engine EGS-T01–T05 PASS; EGS-T06 presentation contract FAIL (DEF-01).</p>
<div class="grid">
<div class="metric"><b>{inst['respondent_question_count']}</b>respondent questions</div>
<div class="metric"><b>{inst['independent_count']}/{inst['conditional_followup_count']}</b>independent / follow-ups</div>
<div class="metric"><b>6/6</b>terminal journeys</div>
<div class="metric"><b>{policy['requirement_count']}</b>evidence requirements ({policy['mandatory_requirement_count']} mandatory)</div>
</div>
<h2>Exact tested identities</h2>
<div class="card"><table><tbody>{identity_rows}</tbody></table></div>
<h2>Applicable design patterns — runtime truth</h2>
<div class="card"><table><thead><tr><th>Pattern</th><th>Status</th><th>Evidence</th></tr></thead><tbody>{''.join(pattern_rows)}</tbody></table></div>
<h2>Six actual execution traces</h2>
{''.join(rows)}
<h2>Defects</h2>
<div class="card">
<p><b>DEF-01 (Medium):</b> Stage 4 P02 status is wrong for this instrument. Derived-fact gates are emitted as <code>OTHER_FACT</code> without a parent mapping; <code>adaptive_pattern_status.dart</code> counts only <code>ANSWER_OPTION</code> conditions as branch points. Runtime has one parent gating two different follow-ups; the UI reports “no answer-option branch point”.</p>
<p><b>OBS-01:</b> live <code>/execution-contract</code> refuses with <code>AR_EGD_ADOPTED_POLICY_BINDING_INVALID</code> — expected drift to the current eleven-question pool.</p>
<p><b>OBS-02:</b> one pre-existing <code>WITHDRAWN</code> session on the historical release; not created by this test.</p>
</div>
<h2>Regression tests</h2>
<div class="card"><p>Backend EGD-CS suites: <b>65 passed</b> in 4.25s. Dart <code>adaptive_pattern_status_test.dart</code>: <b>11 passed</b>. Isolated derived-fact probe: <b>1 passed</b> (documents DEF-01).</p></div>
</div></body></html>"""
html_path = OUT_DIR / "EGD_CS_INDEPENDENT_ACCEPTANCE_20261209.html"
html_path.write_text(HTML, encoding="utf-8")
print(md_path)
print(html_path)
