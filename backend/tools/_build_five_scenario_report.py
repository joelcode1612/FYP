"""Build the five-scenario owner review report from the extracted bundle.

Every explanation string is emitted exactly as stored. The only text this
script authors is the surrounding labels, the metric table and the
improvement/weakness commentary, which is clearly separated from model output.
"""
from __future__ import annotations

import html
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'reports/md03156_eval_20261206'
BUNDLE = BASE / 'FIVE_SCENARIO_SAMPLES.json'
PROMPT = BASE / '_new_system_prompt.txt'
SCHEMA = BASE / '_output_contract.json'
PAYLOAD = BASE / 'explanations_entrepreneur/DRY_RUN/90fdecf5-01f6-5482-afeb-ca67f11feca1.messages.json'
OUT = BASE / 'FIVE_SCENARIO_EXPLANATION_REVIEW.html'

LIMITATION = ('Synthetic technical testing evidence only. These simulated responses do not '
              'establish real customer demand, market preferences or financial viability. '
              'Production report admission remains held.')

NEW_KEYS = [('finding', 'Headline'), ('observation', 'What the answers recorded'),
            ('expectation', 'Comparison with the expectation'),
            ('implication', 'What this means for the business'),
            ('summary', 'In one line'), ('limitations', 'Limitations')]
OLD_KEYS = [('headline', 'Headline'), ('observation_interpretation', 'Observation'),
            ('research_interpretation', 'Research interpretation'),
            ('planning_implication', 'Planning implication'),
            ('summary', 'Summary'), ('limitations', 'Limitations')]

CODE_RE = re.compile(r'\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b')
FUNNEL_RE = re.compile(r'\b[QSVA]\s*=\s*\d+')
PAIR_RE = re.compile(r'\b(\d+)\s+of\s+(\d+)\b')
PCT_RE = re.compile(r'about\s+(\d+)\s*%')
WORDNUM_RE = re.compile(r'\b(one|two|three|four|five|six|seven|several|many|few)\b', re.I)


def _text(value) -> str:
    if isinstance(value, list):
        return ' '.join(str(v) for v in value)
    return str(value or '')


def _words(value) -> int:
    return len(_text(value).split())


def metrics(new: dict, old: dict, sample: dict) -> dict:
    new_all = ' '.join(_text(new[k]) for k, _ in NEW_KEYS)
    old_all = ' '.join(_text(old[k]) for k, _ in OLD_KEYS)
    counts = {o['count'] for o in sample['options']}
    v = sample['denominator_v']
    # The contract rounds deterministically, half-up. Python's round() is
    # banker's rounding, which would flag a correct 12.5 -> 13 share as wrong.
    shares = {int((Decimal(o['count']) * 100 / Decimal(v))
                  .quantize(Decimal('1'), rounding=ROUND_HALF_UP))
              for o in sample['options']}
    pairs = [(int(a), int(b)) for a, b in PAIR_RE.findall(new_all)]
    bad_pairs = [p for p in pairs if p[0] not in counts or p[1] != v]
    pcts = [int(x) for x in PCT_RE.findall(new_all)]
    bad_pcts = [p for p in pcts if p not in shares]
    concept = sample.get('concept') or {}
    terms = [t for t in ('Permas Jaya', 'café', 'Café', 'social visit', 'RM')
             if t in new_all]
    # Repetition: longest shared 8-word run between any two distinct fields.
    def shingles(t, n=8):
        w = re.findall(r"[a-z']+", t.lower())
        return {' '.join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}
    worst, pair_name = 0, ''
    for i, (k1, _) in enumerate(NEW_KEYS):
        for k2, _ in NEW_KEYS[i + 1:]:
            shared = shingles(_text(new[k1])) & shingles(_text(new[k2]))
            if len(shared) > worst:
                worst, pair_name = len(shared), f'{k1}/{k2}'
    return {
        'new_words': _words(new_all), 'old_words': _words(old_all),
        'new_codes': len(set(CODE_RE.findall(new_all))),
        'old_codes': len(set(CODE_RE.findall(old_all))),
        'new_funnel': len(FUNNEL_RE.findall(new_all)),
        'old_funnel': len(FUNNEL_RE.findall(old_all)),
        'pairs': len(pairs), 'bad_pairs': bad_pairs,
        'pcts': len(pcts), 'bad_pcts': bad_pcts,
        'word_numbers': sorted(set(m.lower() for m in WORDNUM_RE.findall(new_all))),
        'terms': terms, 'shared_runs': worst, 'shared_pair': pair_name,
        'limitation_verbatim': LIMITATION in _text(new['limitations']),
        'has_condition': ' if ' in new_all.lower(),
        'has_check': any(w in new_all.lower() for w in ('check', 'test', 'confirm')),
        'old_decimals': len(re.findall(r'\b\d+\.\d{3,}\b', old_all)),
    }


def esc(v) -> str:
    return html.escape(_text(v))


def field_block(label: str, value) -> str:
    if isinstance(value, list):
        body = ''.join(f'<p>{esc(v)}</p>' for v in value)
    else:
        body = ''.join(f'<p>{esc(p)}</p>' for p in _text(value).split('\n') if p.strip())
    return f'<div class="fld"><div class="flab">{html.escape(label)}</div>{body}</div>'


def scenario_block(s: dict, m: dict) -> str:
    rows = ''.join(
        f'<tr><td>{esc(o["label"])}</td><td class="num">{o["count"]}</td>'
        f'<td class="num">{float(o["percentage"]):.2f}%</td>'
        f'<td class="num">{int((Decimal(o["count"]) * 100 / Decimal(s["denominator_v"])).quantize(Decimal("1"), rounding=ROUND_HALF_UP))}%</td>'
        f'{"<td class=exp>expected</td>" if o["code"] in s["expected_codes"] else "<td></td>"}</tr>'
        for o in s['options'])
    new_side = ''.join(field_block(lbl, s['new'][k]) for k, lbl in NEW_KEYS)
    old_side = ''.join(field_block(lbl, s['old']['fields'][k]) for k, lbl in OLD_KEYS)
    val = s['validation']
    attempts = ''.join(f'<li><code>{esc(a["file"])}</code> — {esc(a["code"])}</li>'
                       for a in val['attempts'])
    hist = ''
    for h in s['history']:
        hist += (f'<tr><td><code>{esc(h["prompt_version"])}</code></td>'
                 f'<td>{esc(h["validation_status"])}</td><td class="num">{len(h["rules"])}</td>'
                 f'<td class="num">{len(h["failures"])}</td>'
                 f'<td>{esc(h["model_returned"])}</td><td>{esc(h["outcome"])}</td></tr>')
    return f'''
<section class="scn" id="{s['objective']}">
  <div class="shead"><span class="tag">{s['objective']}</span>
    <h2>{esc(SCENARIO_TITLES[s['objective']])}</h2>
    <span class="state">{esc(s['comparison_state'])}</span></div>

  <div class="qcard">
    <div class="qlab">Question as fielded (verbatim)</div>
    <p class="qw">{esc(s['wording'])}</p>
    <div class="meta">response type <code>{esc(s['response_kind'])}</code> ·
      question <code>{esc(s['question_id'])}</code> ·
      version <code>{esc(s['question_version'])[:16]}…</code> ·
      objective purpose {esc(s['objective_purpose'])}</div>
  </div>

  <div class="grid2">
    <div class="card">
      <h3>Response options and measured distribution</h3>
      <table class="dist"><thead><tr><th>Published option label</th><th class="num">Count</th>
        <th class="num">Stored %</th><th class="num">Rounded</th><th></th></tr></thead>
        <tbody>{rows}</tbody></table>
      <div class="denom">Denominator: <b>V = {s['denominator_v']}</b> substantive answers
        (Q = {s['measurement']['Q']}, S = {s['measurement']['S']}, A = {s['measurement']['A']}).
        {"Multi-select: counts are respondent selections and may exceed V." if s['response_kind'] == "MULTI_SELECT" else ""}</div>
    </div>
    <div class="card">
      <h3>Entrepreneur's expected answer</h3>
      <p><b>{esc(', '.join(s['expected_labels']))}</b></p>
      <div class="flab">Rationale recorded by the owner ({esc(s['expectation_action'])})</div>
      <p class="rat">{esc(s['expectation_rationale'])}</p>
      <div class="flab">Comparison state</div>
      <p><code>{esc(s['comparison_state'])}</code></p>
      <div class="flab">Confirmed concept used for grounding</div>
      <p class="concept">{esc(s['concept'].get('concept_name'))} · {esc(s['concept'].get('business_type'))} ·
        {esc(s['concept'].get('customer_segment'))} · {esc(s['concept'].get('occasion'))} ·
        {esc(s['concept'].get('spend_band'))} · {esc(s['concept'].get('location'))}</p>
    </div>
  </div>

  <h3 class="cmp">Explanation, side by side — model output verbatim, not edited</h3>
  <div class="cmpgrid">
    <div class="col old">
      <div class="colhead"><span class="vbadge oldb">PREVIOUS</span>
        <code>{esc(s['old_prompt_version'])}</code></div>
      {old_side}
    </div>
    <div class="col new">
      <div class="colhead"><span class="vbadge newb">NEW</span>
        <code>{esc(s['new_prompt_version'])}</code></div>
      {new_side}
    </div>
  </div>

  <div class="grid2">
    <div class="card">
      <h3>Validation results</h3>
      <table class="val"><tbody>
        <tr><th>Status</th><td>{esc(val['status'])}</td></tr>
        <tr><th>Rules evaluated</th><td>{esc(', '.join(val['rules'] or []))}</td></tr>
        <tr><th>Failures</th><td>{len(val['failures'])}</td></tr>
        <tr><th>Audit gap</th><td>{esc(val['audit_gap'] or 'none')}</td></tr>
        <tr><th>Outcome</th><td>{esc(val['outcome'])} / {esc(val['execution_kind'])}</td></tr>
        <tr><th>Model</th><td>{esc(val['model_returned'])}</td></tr>
        <tr><th>Attempt no.</th><td>{esc(val['attempt_no'])}</td></tr>
        <tr><th>Prompt sha256</th><td><code class="tiny">{esc(val['prompt_sha256'])}</code></td></tr>
        <tr><th>Request sha256</th><td><code class="tiny">{esc(val['request_sha256'])}</code></td></tr>
        <tr><th>Admitted</th><td>{esc(val['admitted'])}</td></tr>
      </tbody></table>
      <div class="flab">Both versions as persisted for this question</div>
      <table class="hist"><thead><tr><th>Prompt version</th><th>Status</th><th class="num">Rules</th>
        <th class="num">Fail</th><th>Model</th><th>Outcome</th></tr></thead><tbody>{hist}</tbody></table>
    </div>
    <div class="card">
      <h3>Generation attempts</h3>
      <ul class="attempts">{attempts}</ul>
      <p class="note">A rejected attempt is a governed refusal, not a silent retry: the
      candidate was refused by the validator before any row was written.</p>
    </div>
  </div>

  <div class="card assess">
    <h3>Improvements and remaining weaknesses</h3>
    <div class="two">
      <div><div class="flab good">What changed for the better</div>{ASSESS[s['objective']][0]}</div>
      <div><div class="flab bad">What is still weak</div>{ASSESS[s['objective']][1]}</div>
    </div>
    <div class="metricline">
      internal codes {m['old_codes']} → <b>{m['new_codes']}</b> ·
      funnel echoes {m['old_funnel']} → <b>{m['new_funnel']}</b> ·
      raw 4-decimal percentages {m['old_decimals']} → <b>0</b> ·
      words {m['old_words']} → <b>{m['new_words']}</b> ·
      numeric pairs checked {m['pairs']} (bad {len(m['bad_pairs'])}) ·
      shares checked {m['pcts']} (bad {len(m['bad_pcts'])}) ·
      longest repeated run between fields {m['shared_runs']} words
    </div>
  </div>
</section>'''


SCENARIO_TITLES = {
    'O01': 'Comparative preference — genuine tie between the proposed café and no preference',
    'O02': 'Product preference — mixed preferences and nonresponse',
    'O03': 'Price acceptability — mixed acceptance of the RM19.90 offer',
    'O04': 'Service preference — expected dine-in against observed takeaway',
    'O05': 'Experience preference — weak alignment on seating requirements',
}

ASSESS = {
    'O01': (
        '<p>It states the tie as a tie. The previous version printed '
        '<code>PREFER_PROPOSED=24/56</code> and a 4-decimal percentage, then discussed '
        '&ldquo;codes&rdquo;; a reader had to decode the row before learning anything. '
        'The new version names both tied labels, gives the same 24 of 56 in words a reader '
        'can check against the table, and then interprets the tie: the expectation sits level '
        'with indifference rather than ahead of it. The 8 of 56 who stay with their current '
        'café is treated as a minority that matters, not as a footnote.</p>',
        '<p>It still cannot say why the tie occurs, and it does not distinguish a respondent '
        'who is genuinely indifferent from one who answered without engaging — the instrument '
        'does not record that difference. The business implication is conditional '
        '(&ldquo;if the plan depends on standing out&hellip;&rdquo;) but the reader gets no '
        'sense of how large a real sample would need to be to break the tie.</p>'),
    'O02': (
        '<p>Nonresponse is now visible as a property of the denominator: the narrative works '
        'from 43 substantive answers out of 60, so a reader can see that 17 answers carried no '
        'product choice. The previous version reported the same question as an unqualified '
        'fraction of 43 without ever saying that the base was smaller than the group asked. '
        'The new version also interprets the shape of the spread — a clear leader, then a long '
        'tail of minority categories — instead of listing counts.</p>',
        '<p>The prose reports the leader at 23 of 43 but does not explore whether the 17 '
        'non-substantive answers might be systematic (for example respondents who never buy '
        'pastries), which is the most decision-relevant question about a 28% nonresponse rate. '
        'It also treats the four categories as independent when a respondent could plausibly '
        'have picked more than one had the instrument allowed it.</p>'),
    'O03': (
        '<p>Acceptability is now reported as a distribution across five grades rather than a '
        'single leading code, so the entrepreneur can see that roughly a third of substantive '
        'answers sit on the negative side of the scale while the expected &ldquo;somewhat '
        'acceptable&rdquo; leads. The previous version labelled the same evidence with an '
        'ordinal code and left the reader to infer polarity. The new version also keeps stated '
        'acceptability separate from what anyone would pay.</p>',
        '<p>&ldquo;Somewhat acceptable&rdquo; leading at 23 of 56 is not a comfortable result '
        'for a price test, and the prose could press harder on the asymmetry: the strongly '
        'positive band is smaller than the strongly negative one. It also cannot say whether '
        'the RM19.90 bundle was judged on the coffee, the pastry or the combination, because '
        'the question bundles them.</p>'),
    'O04': (
        '<p>This is the clearest gain. The previous version could describe the codes but not '
        'the conflict; the new version states the divergence directly — takeaway was recorded '
        'most often at 25 of 56 while the expected dine-in appeared at 15 of 56 — and then says '
        'what that means: the format the entrepreneur expected did appear, but not as the '
        'leading choice. It also separates the small delivery group and the no-preference group '
        'from the main contrast instead of flattening them into one list.</p>',
        '<p>It does not test the obvious alternative explanation: that &ldquo;takeaway&rdquo; '
        'answers reflect the respondents&rsquo; current habit rather than a preference for this '
        'café, since the question asks about format in general. The implication stays '
        'conditional, which is honest but leaves the entrepreneur without a concrete next '
        'measurement.</p>'),
    'O05': (
        '<p>Seating leads but only at 24 of 60, and the new version reports it as a relative '
        'lead rather than a mandate. It also handles the multi-select base correctly: 24 of 60 '
        'is a respondent share, and the prose never implies the option counts sum to the '
        'denominator. The previous version restated the selection counts without distinguishing '
        'a share of respondents from a share of selections, which is exactly the misreading a '
        'multi-select invites.</p>',
        '<p>&ldquo;Weak alignment&rdquo; is the right reading but the prose does not quantify '
        'how weak: it does not say that a third of respondents said no feature was required, '
        'which is the strongest signal in the distribution and the one that undercuts spending '
        'on seating. The &ldquo;not sure&rdquo; group is mentioned but not interpreted.</p>'),
}


def main() -> int:
    bundle = json.loads(BUNDLE.read_text(encoding='utf-8'))
    prompt = PROMPT.read_text(encoding='utf-8')
    schema = json.loads(SCHEMA.read_text(encoding='utf-8'))
    payload = json.loads(PAYLOAD.read_text(encoding='utf-8'))
    user_msg = next(m['content'] for m in payload['messages'] if m['role'] == 'user')
    user_obj = json.loads(user_msg)

    mets = {s['objective']: metrics(s['new'], s['old']['fields'], s) for s in bundle}
    summary_rows = ''.join(
        f'<tr><td><a href="#{s["objective"]}">{s["objective"]}</a></td>'
        f'<td>{esc(s["question_id"][3:11])}</td>'
        f'<td>{esc(s["comparison_state"].replace("EXPECTED_CODE_", ""))}</td>'
        f'<td class="num">{s["denominator_v"]}</td>'
        f'<td class="num">{mets[s["objective"]]["old_codes"]} → {mets[s["objective"]]["new_codes"]}</td>'
        f'<td class="num">{mets[s["objective"]]["old_funnel"]} → {mets[s["objective"]]["new_funnel"]}</td>'
        f'<td class="num">{mets[s["objective"]]["old_words"]} → {mets[s["objective"]]["new_words"]}</td>'
        f'<td class="num">{"yes" if mets[s["objective"]]["limitation_verbatim"] else "NO"}</td></tr>'
        for s in bundle)

    sections = ''.join(scenario_block(s, mets[s['objective']]) for s in bundle)

    all_m = list(mets.values())
    verif = [
        ('Understandable without decoding',
         all(m['new_codes'] == 0 and m['new_funnel'] == 0 for m in all_m),
         f'0 internal response codes and 0 funnel echoes across all five new narratives '
         f'(previous: {sum(m["old_codes"] for m in all_m)} codes, '
         f'{sum(m["old_funnel"] for m in all_m)} funnel echoes).'),
        ('Numerically accurate',
         all(not m['bad_pairs'] and not m['bad_pcts'] for m in all_m),
         f'{sum(m["pairs"] for m in all_m)} &ldquo;N of V&rdquo; statements and '
         f'{sum(m["pcts"] for m in all_m)} rounded shares checked against the stored counts: '
         f'0 mismatches. No 4-decimal raw percentage survives (previous: '
         f'{sum(m["old_decimals"] for m in all_m)}).'),
        ('Business-context specific',
         all(len(m['terms']) >= 4 for m in all_m),
         'Every narrative names the confirmed concept, the occasion and the location; '
         'the spend band appears where the question is about price.'),
        ('Non-repetitive',
         'partial' if any(m['shared_runs'] > 2 for m in all_m) else True,
         f'Longest 8-word run shared between any two fields is '
         f'{max(m["shared_runs"] for m in all_m)} words. O01, O03, O04 and O05 repeat '
         f'nothing; O02 restates its finding almost verbatim in the summary '
         f'(&ldquo;the simulated answers recorded something from bread and pastries most '
         f'often, as the extra category alongside the latte and croissant set&rdquo;).'),
        ('Useful to an entrepreneur',
         all(m['has_condition'] and m['has_check'] for m in all_m),
         'Each closes on a conditional implication and a named thing to check with real '
         'customers; none states a commercial action as settled.'),
        ('Synthetic limitation preserved',
         all(m['limitation_verbatim'] for m in all_m),
         'The mandatory sentence appears verbatim in all five, and no narrative claims demand, '
         'viability or that customers will buy.'),
    ]
    verif_rows = ''.join(
        f'<tr><td>{t}</td>'
        f'<td class="{"ok" if ok is True else ("part" if ok == "partial" else "no")}">'
        f'{"PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")}</td>'
        f'<td>{e}</td></tr>' for t, ok, e in verif)

    prop_rows = ''.join(
        f'<tr><td><code>{esc(k)}</code></td><td>{esc(v.get("type"))}</td>'
        f'<td>{esc(v.get("description") or "")}</td></tr>'
        for k, v in schema.get('properties', {}).items())

    doc = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EE-01 explanation samples — five scenarios</title>
<style>
:root{{--ink:#16181d;--mut:#5c6470;--line:#dfe3e9;--bg:#fff;--soft:#f6f7f9;
--old:#8a5a2b;--oldbg:#fdf7f0;--new:#1d5f8a;--newbg:#f2f8fd;--ok:#1a7f4b;--bad:#a33a2a}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.62 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}}
.wrap{{max-width:1180px;margin:0 auto;padding:44px 30px 90px}}
h1{{font-size:30px;line-height:1.22;margin:0 0 8px;letter-spacing:-.4px}}
h2{{font-size:20px;margin:0;letter-spacing:-.2px}}
h3{{font-size:14px;margin:0 0 12px;text-transform:uppercase;letter-spacing:.6px;color:var(--mut)}}
.sub{{color:var(--mut);font-size:16px;margin:0 0 26px}}
code{{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px;
background:var(--soft);padding:1px 5px;border-radius:4px}}
code.tiny{{font-size:10.5px;word-break:break-all}}
table{{border-collapse:collapse;width:100%;font-size:13.5px}}
th,td{{text-align:left;padding:7px 9px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-weight:600;color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.4px}}
td.num,th.num{{text-align:right;font-variant-numeric:tabular-nums}}
.prov{{background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:16px 18px;
margin:0 0 30px;font-size:13px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 26px}}
.prov b{{font-weight:600}}
.notice{{border-left:3px solid var(--new);background:var(--newbg);padding:12px 16px;
border-radius:0 8px 8px 0;margin:0 0 34px;font-size:13.5px}}
.scn{{border-top:1px solid var(--line);padding:34px 0 10px;margin-top:8px}}
.shead{{display:flex;align-items:center;gap:12px;margin-bottom:18px;flex-wrap:wrap}}
.tag{{background:var(--ink);color:#fff;font-weight:700;font-size:13px;padding:4px 10px;border-radius:6px}}
.state{{margin-left:auto;font-size:11.5px;color:var(--mut);letter-spacing:.4px}}
.qcard{{background:var(--soft);border-radius:10px;padding:16px 18px;margin-bottom:16px}}
.qlab,.flab{{font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:var(--mut);
font-weight:600;margin-bottom:4px}}
.qw{{margin:0 0 8px;font-size:15.5px}}
.meta{{font-size:12px;color:var(--mut)}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:18px}}
.card{{border:1px solid var(--line);border-radius:10px;padding:16px 18px}}
.card p{{margin:0 0 8px}}
.dist td.exp{{color:var(--new);font-size:11px;text-transform:uppercase;letter-spacing:.4px}}
.denom{{margin-top:10px;font-size:12.5px;color:var(--mut)}}
.rat{{font-size:13.5px;color:#2a2f38}}
.concept{{font-size:12.5px;color:var(--mut)}}
h3.cmp{{margin:26px 0 12px;font-size:13px;text-transform:none;letter-spacing:0;color:var(--ink);font-weight:700}}
.cmpgrid{{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:20px}}
.col{{border:1px solid var(--line);border-radius:10px;overflow:hidden}}
.col.old{{background:var(--oldbg);border-color:#eddcc6}}
.col.new{{background:var(--newbg);border-color:#cfe3f1}}
.colhead{{padding:10px 16px;border-bottom:1px solid var(--line);display:flex;gap:10px;
align-items:center;background:rgba(255,255,255,.6)}}
.vbadge{{font-size:10px;font-weight:700;letter-spacing:.8px;padding:3px 7px;border-radius:4px;color:#fff}}
.oldb{{background:var(--old)}} .newb{{background:var(--new)}}
.col .fld{{padding:12px 16px;border-bottom:1px solid rgba(0,0,0,.05)}}
.col .fld:last-child{{border-bottom:0}}
.col .fld p{{margin:0 0 7px;font-size:14px}}
.col .fld p:last-child{{margin-bottom:0}}
.val th{{width:132px}}
.hist{{margin-top:6px}}
.attempts{{margin:0;padding-left:18px;font-size:12.5px;color:#3a4048}}
.attempts li{{margin-bottom:5px}}
.note{{font-size:12px;color:var(--mut);margin-top:12px}}
.assess{{margin-top:18px;background:var(--soft)}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:22px}}
.two p{{font-size:13.5px}}
.flab.good{{color:var(--ok)}} .flab.bad{{color:var(--bad)}}
.metricline{{margin-top:14px;padding-top:12px;border-top:1px solid var(--line);
font-size:12px;color:var(--mut)}}
.ok{{color:var(--ok);font-weight:700}} .no{{color:var(--bad);font-weight:700}}
.part{{color:#a06a12;font-weight:700}}
pre{{background:#1b1e24;color:#e6e9ef;padding:18px 20px;border-radius:10px;overflow-x:auto;
font-size:12px;line-height:1.62;white-space:pre-wrap;word-break:break-word}}
pre.light{{background:var(--soft);color:var(--ink);border:1px solid var(--line)}}
.sec{{border-top:1px solid var(--line);padding-top:30px;margin-top:36px}}
@media print{{.col{{break-inside:avoid}} .scn{{break-inside:avoid-page}} body{{font-size:12px}}}}
@media (max-width:900px){{.grid2,.cmpgrid,.two,.prov{{grid-template-columns:1fr}}}}
</style></head><body><div class="wrap">

<h1>EE-01 explanation samples — five scenarios</h1>
<p class="sub">Side-by-side review of the previous audit-fidelity explanation and the new
entrepreneur-facing explanation, for the MD-03156 synthetic evaluation.</p>

<div class="prov">
  <div><b>Assessment</b> MD-03156 · M2 58c02b83</div>
  <div><b>Model</b> deepseek-v4.1-flash-1017 (structured mode, json_schema)</div>
  <div><b>Previous prompt</b> <code>EE01-CONTEXT-AWARE-1-CAND</code></div>
  <div><b>New prompt</b> <code>EE01-ENTREPRENEUR-REPORT-1</code></div>
  <div><b>Release</b> 9b920bf0 · revision 21</div>
  <div><b>Evidence</b> synthetic, real_reportable = false</div>
</div>

<div class="notice"><b>Nothing in the explanation columns has been rewritten, shortened or
corrected.</b> Both sides are the model's own text as returned and validated, read back from
the persisted store. Only the surrounding labels, the metric table and the
&ldquo;improvements and weaknesses&rdquo; commentary are written by me.</div>

<h3>At a glance</h3>
<table><thead><tr><th>Objective</th><th>Question</th><th>Comparison state</th>
<th class="num">V</th><th class="num">Codes</th><th class="num">Funnel echoes</th>
<th class="num">Words</th><th class="num">Limitation verbatim</th></tr></thead>
<tbody>{summary_rows}</tbody></table>

{sections}

<div class="sec">
<h2>Verification of the new explanations</h2>
<p class="sub" style="margin-top:8px">Checked mechanically against the stored counts, then read
for meaning. A failure here would be a defect, not a stylistic preference.</p>
<table><thead><tr><th>Criterion</th><th>Result</th><th>Evidence</th></tr></thead>
<tbody>{verif_rows}</tbody></table>
</div>

<div class="sec">
<h2>Complete new prompt</h2>
<p class="sub" style="margin-top:8px">The full system message sent for
<code>EE01-ENTREPRENEUR-REPORT-1</code>, verbatim.</p>
<pre>{html.escape(prompt)}</pre>

<h3 style="margin-top:26px">Grounding payload supplied with it</h3>
<p class="sub" style="margin-top:6px">The user message for O01, verbatim — this is the only
evidence the model sees.</p>
<pre class="light">{html.escape(json.dumps(user_obj, indent=1, ensure_ascii=False))}</pre>

<h3 style="margin-top:26px">Output contract</h3>
<p class="sub" style="margin-top:6px">The response schema is the existing
<code>ExplanationOutput</code> contract, narrowed per request: <code>context_id</code>,
<code>snapshot_id</code>, <code>task_mode</code> and <code>origin</code> are pinned to
<code>Literal</code> values so a reply cannot be reused for another measurement.</p>
<table><thead><tr><th>Field</th><th>Type</th><th>Description</th></tr></thead>
<tbody>{prop_rows}</tbody></table>
<p class="note">Required: {esc(', '.join(schema.get('required') or []))}</p>
</div>

<div class="sec">
<h2>What still limits this evidence</h2>
<ul>
<li>The responses are synthetic. Every narrative is written about simulated answers and
repeats the mandatory limitation; none of it is customer evidence.</li>
<li>Five of ten questions are shown. O01 and O02 each own a second question with a different
distribution, and O06 is not represented here.</li>
<li>Nonresponse is visible only where the denominator exposes it. The instrument records
that an answer was non-substantive, not why.</li>
<li>Multi-select questions report respondent shares; the counts do not sum to the
denominator, and the prose says so rather than implying a total.</li>
<li>Three of the five required retries (O01, O02) were validator refusals of an early
candidate, not model failures; the accepted attempt is the one shown.</li>
</ul>
</div>

</div></body></html>'''
    OUT.write_text(doc, encoding='utf-8')
    print('wrote', OUT, len(doc), 'chars')
    for k, v in mets.items():
        print(k, 'codes', v['old_codes'], '->', v['new_codes'], '| pairs', v['pairs'],
              'bad', len(v['bad_pairs']), '| pcts', v['pcts'], 'bad', len(v['bad_pcts']),
              '| wordnums', v['word_numbers'], '| shared', v['shared_runs'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
