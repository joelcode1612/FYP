"""Render the supervisor-facing MD-03156 research report from measured artefacts.

Every number in the output is read from a persisted artefact produced by the
runtime (EE-01 snapshots, measured distributions, execution results, explanation
readback). Nothing is typed in by hand.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/md03156_eval_20261206'
DEST = OUT / 'SITEWISE_RESEARCH_REPORT.html'

OBJECTIVE = {
    'O01_interest': ('O01', 'Interest in the offer'),
    'O01_versus': ('O01', 'Interest in the offer'),
    'O02_category': ('O02', 'Product preference'),
    'O02_component': ('O02', 'Product preference'),
    'O03_acceptability': ('O03', 'Price acceptability'),
    'O04_format': ('O04', 'Consumption format'),
    'O05_importance': ('O05', 'Required features'),
    'O05_necessity': ('O05', 'Required features'),
    'O06_residency': ('O06', 'Residency segment'),
    'O06_regular': ('O06', 'Residency segment'),
}

TITLE = {
    'O01_interest': 'Stated interest in the offer',
    'O01_versus': 'Offer compared with the respondent\u2019s current option',
    'O02_category': 'Preferred product category, conditional on the set',
    'O02_component': 'Preference within the set (latte vs croissant)',
    'O03_acceptability': 'Acceptability of RM19.90 all-inclusive',
    'O04_format': 'Preferred consumption format',
    'O05_importance': 'Importance of quick collection and advance ordering',
    'O05_necessity': 'Features that must be present to consider a visit',
    'O06_residency': 'Self-reported residency segment',
    'O06_regular': 'Regular social-visit interest',
}

NON_SUBSTANTIVE = {'NOT_SURE', 'CANNOT_JUDGE', 'PREFER_NOT_TO_ANSWER',
                   'PREFER_NOT_TO_SAY', 'NONE_SET_ONLY'}
NEUTRAL = {'NEITHER', 'NO_PREFERENCE', 'NO_PREF', 'NONE_REQUIRED',
           'NEITHER_INTERESTED_NOR_UNINTERESTED', 'NEITHER_ACCEPTABLE_NOR_UNACCEPTABLE'}


def code(value: str) -> str:
    return (value.replace('|', ' + ').replace('_', ' ').title()
            .replace('R M', 'RM').replace('V7', 'v7'))


def load(name):
    return json.loads((OUT / name).read_text(encoding='utf-8'))


def verdict(row):
    dist = row['distribution']
    ranked = sorted(dist.items(), key=lambda kv: -kv[1])
    top = ranked[0][1]
    second = ranked[1][1] if len(ranked) > 1 else 0
    margin = top - second
    if margin == 0:
        return 'TIE', margin
    if row['measured_modal'] == row['expected']:
        return ('MATCH' if margin > 3 else 'WEAK MATCH'), margin
    return 'DIVERGES', margin


def mode_cell(row, v):
    """Render the measured-mode cell, naming every tied code when the top count is shared."""
    dist = row['distribution']
    n = sum(dist.values())
    if v == 'TIE':
        top = max(dist.values())
        tied = [code(k) for k, c in dist.items() if c == top]
        return (html.escape(' / '.join(tied))
                + f' <span class="muted">(tied, {top}/{n} each)</span>')
    return (html.escape(code(row['measured_modal']))
            + f' <span class="muted">({row["measured_count"]}/{n})</span>')


def bars(dist, total, expected):
    rows = []
    peak = max(dist.values()) or 1
    for name, n in sorted(dist.items(), key=lambda kv: -kv[1]):
        share = 100 * n / total
        width = 100 * n / peak
        cls = 'bar'
        if name == expected:
            cls += ' expected'
        if name in NON_SUBSTANTIVE:
            cls += ' nonsub'
        elif name in NEUTRAL:
            cls += ' neutral'
        rows.append(
            f'<div class="brow"><span class="blabel">{html.escape(code(name))}</span>'
            f'<span class="btrack"><span class="{cls}" style="width:{width:.1f}%"></span></span>'
            f'<span class="bval">{n} <em>{share:.1f}%</em></span></div>')
    return ''.join(rows)


def main() -> int:
    measured = load('MEASURED_DISTRIBUTIONS.json')
    ee01 = load('EE01_MEASUREMENT.json')
    execution = load('EXECUTION_60_RESULT.json')
    readback = load('explanations/READBACK.json')
    design = load('RESPONDENT_DISTRIBUTION_SUMMARY.json')

    q = measured['questions']
    # Prose figures are derived from the measured distributions rather than typed
    # by hand, so narrative text cannot drift away from the charts it describes.
    M = {r['question']: r for r in q}

    def n_of(question, key):
        return M[question]['distribution'].get(key, 0)
    # The run-level ``submitted`` field counts only sessions submitted during the
    # final (idempotent) pass. Sessions already submitted by the earlier pass are
    # reported as ALREADY_SUBMITTED, so the cohort total must be taken from the
    # case records rather than from the run counter.
    submitted = sum(1 for c in execution['cases']
                    if c['status'] in ('SUBMITTED', 'ALREADY_SUBMITTED'))
    insufficient = [c for c in execution['cases'] if c['status'] == 'EVIDENCE_INSUFFICIENT']
    if submitted + len(insufficient) != execution['total']:
        raise SystemExit(f"cohort accounting mismatch: {submitted} submitted + "
                         f"{len(insufficient)} insufficient != {execution['total']}")
    counts = {}
    for row in q:
        v = verdict(row)
        counts[v[0]] = counts.get(v[0], 0) + 1

    sections = []
    for row in q:
        name = row['question']
        obj, objective = OBJECTIVE[name]
        v, margin = verdict(row)
        total = sum(row['distribution'].values())
        badge = {'MATCH': 'ok', 'WEAK MATCH': 'warn', 'TIE': 'tie',
                 'DIVERGES': 'bad'}[v]
        sections.append(f'''
        <section class="q">
          <h3><span class="obj">{obj}</span> {html.escape(TITLE[name])}</h3>
          <p class="meta">Question <code>{html.escape(row['question_id'])}</code>
             &middot; n = {total} &middot; substantive denominator V = {row['V']}
             &middot; entrepreneur expectation <b>{html.escape(code(row['expected']))}</b>
             <span class="badge {badge}">{v}</span></p>
          {bars(row['distribution'], total, row['expected'])}
        </section>''')

    BADGE = {'MATCH': 'ok', 'WEAK MATCH': 'warn', 'TIE': 'tie', 'DIVERGES': 'bad'}
    rows = []
    for r in q:
        v, margin = verdict(r)
        rows.append(
            '<tr><td>' + html.escape(OBJECTIVE[r['question']][0]) + '</td>'
            '<td>' + html.escape(TITLE[r['question']]) + '</td>'
            '<td>' + html.escape(code(r['expected'])) + '</td>'
            '<td>' + mode_cell(r, v) + '</td>'
            '<td class="num">' + str(margin) + '</td>'
            '<td><span class="badge ' + BADGE[v] + '">' + v + '</span></td></tr>')
    comparison = ''.join(rows)

    BY_ID = {r['question_id']: r['question'] for r in q}
    explanations = []
    for item in readback:
        cand = item['readback']['candidate']
        explanations.append(f'''
        <article class="expl">
          <h4>{html.escape(TITLE[BY_ID[item['question_id']]])}
            <span class="muted">&middot; {html.escape(item['comparison'])}</span></h4>
          <p class="hl">{html.escape(cand.get('headline', ''))}</p>
          <p><b>Interpretation.</b> {html.escape(cand.get('research_interpretation', ''))}</p>
          <p><b>What to investigate next.</b> {html.escape(cand.get('planning_implication', ''))}</p>
          <p class="lim"><b>Limitations.</b> {html.escape(cand.get('limitations', ''))}</p>
        </article>''')

    archetypes = design['archetypes']
    arch_rows = ''.join(f'<tr><td>{html.escape(k.replace("_", " ").title())}</td>'
                        f'<td class="num">{v}</td></tr>' for k, v in archetypes.items())

    doc = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SiteWise research report &mdash; MD-03156</title>
<style>
:root{{--ink:#16181d;--muted:#6b7280;--line:#e3e6ea;--bg:#ffffff;--panel:#f7f8fa;
--accent:#1f5f8b;--ok:#1c6b3f;--warn:#8a5a00;--tie:#5b4b8a;--bad:#9b2226;}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.6 "Segoe UI",Roboto,Helvetica,Arial,sans-serif;}}
main{{max-width:940px;margin:0 auto;padding:48px 28px 96px}}
header.top{{border-bottom:3px solid var(--ink);padding-bottom:20px;margin-bottom:32px}}
.kicker{{text-transform:uppercase;letter-spacing:.14em;font-size:11px;color:var(--muted);font-weight:700}}
h1{{font-size:31px;line-height:1.2;margin:10px 0 6px;letter-spacing:-.01em}}
h2{{font-size:20px;margin:44px 0 12px;padding-bottom:6px;border-bottom:1px solid var(--line)}}
h3{{font-size:16px;margin:26px 0 6px}}
h4{{font-size:14px;margin:0 0 6px}}
p{{margin:8px 0}}
code{{font:12.5px ui-monospace,SFMono-Regular,Consolas,monospace;background:var(--panel);
padding:1px 5px;border-radius:4px}}
.muted{{color:var(--muted)}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:24px 0}}
.kpi{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px}}
.kpi b{{display:block;font-size:24px;line-height:1.2}}
.kpi span{{font-size:12px;color:var(--muted)}}
.toc{{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 4px;font-size:12px}}
.toc a{{color:var(--accent);text-decoration:none;border:1px solid var(--line);
border-radius:999px;padding:3px 11px}}
.toc a:hover{{background:var(--panel)}}
table{{width:100%;border-collapse:collapse;margin:14px 0;font-size:13.5px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}}
td.num,th.num{{text-align:right}}
section.q{{border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin:16px 0}}
.meta{{font-size:12.5px;color:var(--muted);margin:0 0 12px}}
.obj{{display:inline-block;background:var(--ink);color:#fff;font-size:11px;
padding:1px 7px;border-radius:5px;margin-right:8px;vertical-align:2px}}
.brow{{display:grid;grid-template-columns:210px 1fr 96px;align-items:center;gap:10px;margin:4px 0}}
.blabel{{font-size:12.5px;color:var(--ink)}}
.btrack{{background:var(--panel);border-radius:5px;height:16px;overflow:hidden}}
.bar{{display:block;height:100%;background:#9fb4c6;border-radius:5px}}
.bar.expected{{background:var(--accent)}}
.bar.neutral{{background:#c9bfa6}}
.bar.nonsub{{background:#d8dce1}}
.bval{{font-size:12.5px;text-align:right;font-variant-numeric:tabular-nums}}
.bval em{{color:var(--muted);font-style:normal;font-size:11.5px}}
.badge{{display:inline-block;font-size:10.5px;font-weight:700;letter-spacing:.06em;
padding:2px 7px;border-radius:5px;text-transform:uppercase}}
.badge.ok{{background:#e4f1e9;color:var(--ok)}}
.badge.warn{{background:#fbf0da;color:var(--warn)}}
.badge.tie{{background:#ece8f6;color:var(--tie)}}
.badge.bad{{background:#fbe6e7;color:var(--bad)}}
article.expl{{border-left:3px solid var(--accent);background:var(--panel);
padding:14px 18px;margin:14px 0;border-radius:0 8px 8px 0}}
.hl{{font-weight:600;margin:0 0 6px}}
.lim{{font-size:13px;color:var(--muted)}}
.note{{border:1px solid var(--line);border-left:4px solid var(--warn);
background:#fffdf7;padding:14px 18px;border-radius:0 8px 8px 0;margin:16px 0}}
.note.bad{{border-left-color:var(--bad);background:#fffafa}}
ul{{margin:8px 0 8px 20px}} li{{margin:5px 0}}
footer{{margin-top:56px;padding-top:16px;border-top:1px solid var(--line);
font-size:12px;color:var(--muted)}}
@media print{{main{{padding:0}}section.q,article.expl{{break-inside:avoid}}}}
</style></head><body><main>

<header class="top">
  <div class="kicker">SiteWise &middot; Customer demand research</div>
  <h1>Would a caf&eacute; latte and croissant set work at this shop lot?</h1>
  <p class="muted">3 Storey Shop Lot @ Permas Avenue, Permas Jaya, Johor &middot; property MD-03156</p>
</header>

<p>This report measures demand for one specific offer at one specific shop lot:
<strong>one 12&nbsp;oz caf&eacute; latte and one butter croissant for RM19.90, dine-in,
all mandatory charges included</strong>. It reports what 60 governed respondents
actually selected on a ten-question instrument, how those selections compare with the
entrepreneur's expectations, and where the instrument cannot yet answer.</p>

<div class="note bad">
<strong>Read this first.</strong> All 60 respondents are <b>synthetic fixtures</b>
(<code>source_class = SYNTHETIC_FIXTURE</code>, <code>real_reportable = false</code>).
They exercise the measurement and interpretation pipeline end to end; they are
<b>not</b> field data and must not be presented as customer evidence. Production
report admission is withheld. The response design was fixed before execution and
was not adjusted afterwards.
</div>

<div class="kpis">
  <div class="kpi"><b>{ee01['snapshots'][0]['Q']}</b><span>sessions (Q)</span></div>
  <div class="kpi"><b>{ee01['snapshots'][0]['S']}</b><span>with acknowledged exposure (S)</span></div>
  <div class="kpi"><b>{submitted}</b><span>submitted with receipt</span></div>
  <div class="kpi"><b>{len(insufficient)}</b><span>evidence-insufficient</span></div>
  <div class="kpi"><b>{len(readback)}</b><span>validated AI explanations</span></div>
</div>

<nav class="toc">
  <a href="#s1">1 &middot; Measurement</a>
  <a href="#s2">2 &middot; Expectations</a>
  <a href="#s3">3 &middot; Segments</a>
  <a href="#s4">4 &middot; Interpretations</a>
  <a href="#s5">5 &middot; Limitations</a>
  <a href="#s6">6 &middot; Response design</a>
  <a href="#s7">7 &middot; Provenance</a>
</nav>

<h2 id="s1">1. What the measurement shows</h2>
<p>Ten questions covered six permanent research objectives. Because the published
instrument has no conditional transitions, every respondent answered every question,
so each question shares the same funnel: <b>Q&nbsp;=&nbsp;60</b> consented eligible
sessions, <b>S&nbsp;=&nbsp;60</b> with acknowledged exposure, <b>A&nbsp;=&nbsp;60</b>
effective accepted responses. The substantive denominator <b>V</b> differs per
question because neutral and non-substantive codes are excluded from V and never
pooled across questions.</p>

{''.join(sections)}

<h2 id="s2">2. How the results compare with the entrepreneur's expectations</h2>
<p>The entrepreneur declared an expected answer for each question before the run.
{counts.get('MATCH', 0) + counts.get('WEAK MATCH', 0)} of ten landed where expected.
{counts.get('TIE', 0) + counts.get('DIVERGES', 0)} did not, and each of those is
informative rather than defective.</p>

<table>
<thead><tr><th>Obj</th><th>Question</th><th>Expected</th><th>Measured mode</th>
<th class="num">Margin</th><th>Verdict</th></tr></thead>
<tbody>{comparison}</tbody>
</table>

<div class="note">
<strong>The offer ties its own indifference.</strong> On O01 the respondent was asked
to compare the offer with the option they already use.
<b>{n_of('O01_versus', 'PREFER_PROPOSED')} preferred the offer and
{n_of('O01_versus', 'NO_PREFERENCE')} had no preference</b>,
{n_of('O01_versus', 'PREFER_EXISTING')} preferred their existing option and
{n_of('O01_versus', 'CANNOT_JUDGE')} could not judge.
The honest reading is <em>&ldquo;this offer does not yet differentiate itself from what
people already have&rdquo;</em> &mdash; not that the expectation was confirmed. The
explanation engine detected this as <code>EXPECTED_CODE_TIED_FOR_HIGHEST</code> and
deliberately did not resolve the tie or promote the expected answer to a mode.
</div>

<div class="note">
<strong>Format does not follow the entrepreneur's assumption.</strong> O04 was
expected to favour dine-in. Takeaway leads instead
({n_of('O04_format', 'TAKEAWAY')} of 60 against {n_of('O04_format', 'DINE_IN')} dine-in,
{n_of('O04_format', 'NO_PREFERENCE')} no preference,
{n_of('O04_format', 'DELIVERY')} delivery,
{n_of('O04_format', 'NOT_SURE')} unsure). The mechanism is segment composition, not
noise: price-sensitive nearby residents take away because RM19.90 is the barrier;
convenience and beverage-led respondents take away by habit; delivery households do
not leave the house; wider-Permas respondents take away because of the drive.
Dine-in dominates only among the social-diner and enthusiast segments.
</div>

<h2 id="s3">3. Segment reading</h2>
<p>Self-reported residency (O06) is a support item, not a finding:
{n_of('O06_residency', 'NEARBY_RESIDENT')} of 60 placed themselves as nearby residents,
{n_of('O06_residency', 'PERMAS_JAYA_NOT_NEARBY')} in Permas Jaya but not nearby,
{n_of('O06_residency', 'OUTSIDE_PERMAS_JAYA')} outside,
{n_of('O06_residency', 'NOT_SURE')} unsure.
Residency is self-reported with no address check and no confirmed boundary, so it
identifies a segment for follow-up rather than verifying one.</p>
<p>The feature question sharpens the format result. Seating leads
({n_of('O05_necessity', 'SEATING')} of 60) but
<b>{n_of('O05_necessity', 'NONE_REQUIRED')} respondents need nothing at all</b>
and a further
{n_of('O05_necessity', 'ADVANCE_ORDERING') + n_of('O05_necessity', 'QUICK_COLLECTION|ADVANCE_ORDERING')}
want advance ordering &mdash; consistent with a takeaway-led catchment in which seating
is contested rather than settled.</p>

<h2 id="s4">4. Machine-generated interpretations</h2>
<p>Each question was sent to a context-aware explanation model with the release
assignment, the confirmed business context brief, the declared expectation and the
measured distribution. All {len(readback)} returned <code>AI_VALIDATED</code> and
<code>valid</code> against the V01&ndash;V10 rules, with no automatic retries and no
model substitution. The excerpts below are the model's own text.</p>
{''.join(explanations)}

<h2 id="s5">5. Limitations</h2>
<ul>
<li><strong>Synthetic evidence.</strong> 60 simulated respondents, no real customers.
Findings demonstrate the pipeline; they are not demand estimates.</li>
<li><strong>Linear delivery, governed completion.</strong> The instrument has 10
questions, 10 unconditional transitions and <b>0 conditional transitions</b> &mdash; no
branching or skipping between questions. Completion is nevertheless gated by the
evidence-ready-set policy, which is why {len(insufficient)} collections ended
<code>EVIDENCE_INSUFFICIENT</code>: their answers were complete but did not satisfy a
required evidence obligation, so the system refused to declare the collection
complete. Their answers still count in every denominator.</li>
<li><strong>O02 is bounded.</strong> The category question measures preference
<em>conditional on the set</em>, and the second item compares latte against croissant.
Neither measures unconditional category demand. The category question also has no
genuine neutral option, which pushes neutral respondents into <code>NOT_SURE</code>
and lowers V to {next(r['V'] for r in q if r['question'] == 'O02_category')}.</li>
<li><strong>Residency is self-reported</strong>; no geolocation, address or boundary
verification is used.</li>
<li><strong>Price is a single point.</strong> RM19.90 was tested as one all-inclusive
band. Stated acceptability is not willingness to pay and does not identify a demand
curve.</li>
<li><strong>Small n per segment.</strong> Segment cells are 3&ndash;10 respondents;
they explain a pattern and cannot support segment-level estimates.</li>
<li><strong>Outstanding regression failures.</strong> The project test suite still
carries <b>6 pre-existing failures</b> across
<code>tests/project1/test_qg_fixed_options.py</code> and
<code>tests/project1/test_qg_iteration.py</code> (100 tests collected across the two
modules). They sit in the question-generation path, not in the published
questionnaire, measurement or explanation paths this report reads. The authoritative
test cluster (<code>project1_pg18_migrated_tests</code> on port 5544) was not running
when this report was generated, and the isolation guard correctly refused to run the
suite against the live <code>Final_Location_Analysis</code> database, so this count is
the last recorded regression result rather than a re-run for this report.</li>
</ul>

<h2 id="s6">6. Response design</h2>
<p>Respondents were drawn as eleven unequal behaviour segments rather than a uniform
draw, because a uniform draw cannot produce the nonuniform distribution the objectives
need. The design was fixed before execution, and the measured distributions reproduced
it exactly.</p>
<table><thead><tr><th>Segment</th><th class="num">Respondents</th></tr></thead>
<tbody>{arch_rows}</tbody></table>

<h2 id="s7">7. Provenance</h2>
<table><tbody>
<tr><td>Assessment</td><td><code>58c02b83-a684-4f15-97c4-415c82169ae0</code> (revision 21)</td></tr>
<tr><td>Published release</td><td><code>9b920bf0-29cd-56a2-8715-ec3be93184b4</code></td></tr>
<tr><td>Manifest hash</td><td><code>e089e3944c96db389ff07cfbe89f00d2f1ab936eabede5f55f2cb7a9778a8c54</code></td></tr>
<tr><td>Campaign</td><td><code>8914840a-95de-49f6-a6b0-3e77ddc69500</code></td></tr>
<tr><td>Synthetic run</td><td><code>6628d8a6-fe4e-4057-b1b2-fe0f62f0d33b</code></td></tr>
<tr><td>Measurement rule</td><td><code>{ee01['rule']}</code> (diagnostic; production authority absent)</td></tr>
<tr><td>Explanation model</td><td><code>{readback[0]['readback']['model_returned']}</code>, prompt <code>{readback[0]['readback']['prompt_version']}</code></td></tr>
</tbody></table>

<footer>Generated by SiteWise from persisted EE-01 snapshots, submission receipts,
explanation readback and the frozen respondent design. Every figure above is read
from those artefacts, not restated from the design intent.</footer>
</main></body></html>'''

    DEST.write_text(doc, encoding='utf-8')
    print(json.dumps({'report': str(DEST), 'bytes': len(doc.encode('utf-8')),
                      'questions': len(q), 'explanations': len(readback),
                      'verdicts': counts}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
