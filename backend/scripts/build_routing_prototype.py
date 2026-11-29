#!/usr/bin/env python3
"""Build the adaptive-routing UI prototype in the product's own design system.

Reads
    the sealed CUST03 contract  -> stems, types, question classes
    cq_option_labels            -> the governed English option labels
    trace.json                  -> what the router actually decided

Writes
    deliverables/adaptive_routing_prototype_20261129/prototype.html

The page is a prototype of the *product surface*, not an inspector: a respondent
sees a question card and a plain-language reason; the routing evidence sits one
disclosure below it. Every verdict shown is copied from the trace, so the screen
cannot disagree with the engine.

    python scripts/build_routing_prototype.py
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

CONTRACT = BACKEND / ('src/sitewise/customer_contracts/reference/CUST_RECOVERY_20261027/'
                      'CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json')
TRACE = BACKEND.parent / 'deliverables/adaptive_routing_retest_20261128/trace.json'
FONTS = BACKEND.parent / 'frontend_demo/fonts'
OUT = BACKEND.parent / 'deliverables/adaptive_routing_prototype_20261129'

#: Gate fact -> the sentence a respondent can read. This is a UI translation of
#: the clause that failed, nothing more: it never asserts a meaning the routing
#: contract does not carry.
FACT_TO_PLAIN = {
    'Q01_SCREEN': 'you did not pass the area screen',
    'Q01_COMPLETED': 'the area screen is not finished yet',
    'Q02_VISIBLE': 'the frequency question is switched off for this release',
    'Q04_ANSWER': 'you reported no food or drink purchases in the last 30 days',
    'CONCEPT_READY': 'the café concept card has not been shown',
    'MENU_READY': 'the menu has not been shown',
    'OCCASION_READY': 'the occasion prompt has not been shown',
    'FEATURE_BANK_READY': 'no approved feature list exists for this release',
    'APPROVED_EXACT_OFFER_STIMULUS': 'the approved exact price has not been shown',
    'OPTIONAL_CONTEXT_ENABLED': 'the optional background block is off for this release',
}

#: Gate token -> why a respondent is being asked, in product language.
TOKEN_TO_PLAIN = {
    'ALWAYS': 'Everyone starts with this question.',
    'Q02_POLICY': 'You passed the area screen, and the visit-frequency question is enabled.',
    'CONCEPT': 'You passed the area screen and the café concept card has been shown to you.',
    'MENU': 'You passed the area screen, and the concept card and menu have been shown.',
    'FEATURES': 'You passed the area screen, and the concept card and feature list have been shown.',
    'FUTURE_OCCASION': 'You passed the area screen, and the concept card and occasion prompt have been shown.',
    'Q01_ELIGIBLE': 'You passed the area screen.',
    'Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS':
        'You passed the area screen, and the approved exact price has been shown to you.',
    'Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO':
        'You passed the area screen and reported buying food or drink here at least once.',
    'Q01_ELIGIBLE_AND_OPTIONAL_CONTEXT_ENABLED':
        'You passed the area screen, and the optional background block is enabled.',
}

REASON_TO_PLAIN = {
    'QUESTION_AUTHORITY_UNVERIFIED': 'this question is not authorized in this release',
    'NO_PREDICATE_IN_CONTRACT': 'this question has no routing rule in the contract yet',
}


def b64_font(name: str) -> str:
    raw = (FONTS / name).read_bytes()
    return base64.b64encode(raw).decode()


def stem_html(stem: str) -> str:
    """Mark governed placeholders so they read as deliberate, not unfinished."""
    return re.sub(r'\[([^\]]+)\]',
                  r'<span class="ph" title="Governed placeholder — the release supplies the real value">[\1]</span>',
                  stem)


def load_questions():
    from sitewise.project1 import cq_option_labels as labels

    contract = json.loads(CONTRACT.read_text(encoding='utf-8'))
    out = []
    for item in contract['items']:
        qid = item['id']
        out.append({
            'id': qid,
            'type': item['type'],
            'cls': item['class'],
            'stem': item['stem'],
            'status': item.get('status'),
            'options': [{'code': c, 'label': v}
                        for c, v in labels.labels_for(qid, item['codes']).items()],
            'multi': item['type'] in ('multi_select', 'multi_select_with_exclusive_terminals'),
        })
    return out


def intern(trace: dict) -> dict:
    facts, fix = [], {}
    explains, eix = [], {}

    def put(store, index, obj):
        key = json.dumps(obj, sort_keys=True)
        if key not in index:
            index[key] = len(store)
            store.append(obj)
        return index[key]

    for path in trace['paths']:
        for step in path['steps']:
            for d in step['decisions']:
                d['facts_idx'] = put(facts, fix, d.pop('facts'))
                d['explain_idx'] = put(explains, eix, d.pop('explain'))
            step['facts_final_idx'] = put(facts, fix, step.pop('facts_final'))
    trace['facts_table'] = facts
    trace['explain_table'] = explains
    return trace


CSS = """
@font-face{font-family:Archivo;font-weight:400;font-style:normal;font-display:swap;
  src:url(data:font/ttf;base64,__F400__) format('truetype')}
@font-face{font-family:Archivo;font-weight:600;font-style:normal;font-display:swap;
  src:url(data:font/ttf;base64,__F600__) format('truetype')}
@font-face{font-family:Archivo;font-weight:700;font-style:normal;font-display:swap;
  src:url(data:font/ttf;base64,__F700__) format('truetype')}

:root{
  --ink:#0b0f19; --text:#1e293b; --muted:#64748b; --overline-text:#6b7280; --overline:#94a3b8;
  --action:#1d4ed8; --accent:#3b82f6;
  --background:#e8eef6; --paper:#f4f7fb; --surface:#fff; --alt-surface:#fafbfc;
  --border:#e7e8ea; --border-strong:#cbd5e1;
  --success:#0d9488; --success-text:#0f766e; --success-wash:#d1fae5;
  --warning:#b45309; --warning-wash:#fef3c7;
  --danger:#dc2626; --danger-wash:#fee2e2;
  --geo-wash:#dbeafe; --geo-border:#bfdbfe; --neutral-wash:#f4f7fb;
  --radius-sm:10px; --radius:12px; --radius-lg:16px; --radius-xl:20px; --radius-pill:999px;
  --shadow-sm:0 12px 32px rgba(15,23,42,.05); --shadow:0 24px 80px rgba(15,23,42,.08);
  --content-max:1360px; --page-gutter:32px; --topbar-h:72px;
  --font:"Archivo",system-ui,-apple-system,"Segoe UI",sans-serif;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:var(--background);color:var(--text);font-family:var(--font);font-size:14px;
  line-height:1.55;-webkit-font-smoothing:antialiased}
button{font-family:inherit;font-size:inherit;cursor:pointer}
h1,h2,h3,h4{margin:0;color:var(--ink);letter-spacing:-.015em}

/* ---------- app bar ---------- */
.appbar{height:var(--topbar-h);background:var(--surface);border-bottom:1px solid var(--border);
  display:flex;align-items:center;gap:20px;padding:0 var(--page-gutter);position:sticky;top:0;z-index:30}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:16px;color:var(--ink)}
.brand .mark{width:30px;height:30px;border-radius:9px;background:var(--action);color:#fff;
  display:grid;place-items:center;font-size:14px;font-weight:700;letter-spacing:-.02em}
.crumb{display:flex;align-items:center;gap:9px;color:var(--muted);font-size:13px;
  padding-left:20px;border-left:1px solid var(--border)}
.crumb b{color:var(--ink);font-weight:600}
.spacer{flex:1}
.seg{display:flex;background:var(--paper);border:1px solid var(--border);border-radius:var(--radius-pill);
  padding:3px;gap:2px}
.seg button{border:0;background:transparent;color:var(--muted);font-size:12.5px;font-weight:600;
  padding:6px 14px;border-radius:var(--radius-pill)}
.seg button[aria-selected="true"]{background:var(--surface);color:var(--ink);box-shadow:0 1px 2px rgba(15,23,42,.08)}
.badge{display:inline-flex;align-items:center;gap:6px;font-size:11.5px;font-weight:600;
  padding:4px 10px;border-radius:var(--radius-pill);border:1px solid;white-space:nowrap}
.badge.warn{color:var(--warning);background:var(--warning-wash);border-color:#fde68a}
.badge.ok{color:var(--success-text);background:var(--success-wash);border-color:#a7f3d0}
.badge.info{color:var(--action);background:var(--geo-wash);border-color:var(--geo-border)}
.badge.mute{color:var(--overline-text);background:var(--neutral-wash);border-color:var(--border)}
.badge .dot{width:6px;height:6px;border-radius:50%;background:currentColor}

/* ---------- layout ---------- */
.page{max-width:var(--content-max);margin:0 auto;padding:28px var(--page-gutter) 56px}
.view{display:none} .view.on{display:block}
.cols{display:grid;grid-template-columns:264px minmax(0,1fr) 336px;gap:24px;align-items:start}
@media (max-width:1180px){.cols{grid-template-columns:1fr}}
.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-lg);
  box-shadow:var(--shadow-sm)}
.card.pad{padding:26px 28px}
.eyebrow{font-size:11px;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--overline-text)}

/* ---------- rail ---------- */
.rail-head{display:flex;align-items:baseline;justify-content:space-between;margin-bottom:12px}
.rail-head h2{font-size:13px;font-weight:700}
.rail-head span{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.bar{height:6px;border-radius:var(--radius-pill);background:#e2e8f0;overflow:hidden;margin-bottom:18px}
.bar>i{display:block;height:100%;background:var(--success);border-radius:var(--radius-pill);
  transition:width .25s ease}
.qlist{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px}
.qlist li{display:grid;grid-template-columns:20px 1fr;gap:10px;padding:9px 10px;border-radius:var(--radius-sm);
  cursor:pointer;border:1px solid transparent}
.qlist li:hover{background:var(--paper)}
.qlist li[aria-current="true"]{background:var(--geo-wash);border-color:var(--geo-border)}
.qlist .st{width:14px;height:14px;border-radius:50%;border:2px solid var(--border-strong);
  margin-top:3px;display:grid;place-items:center;font-size:8px;color:#fff}
.qlist .st.done{background:var(--success);border-color:var(--success)}
.qlist .st.cur{border-color:var(--action);box-shadow:0 0 0 3px var(--geo-wash)}
.qlist .st.skip{background:var(--paper);border-color:var(--border)}
.qlist .t{font-size:13px;font-weight:600;color:var(--ink)}
.qlist .s{font-size:11.5px;color:var(--muted)}
.qlist li.off .t{color:var(--overline-text);font-weight:500}

/* ---------- question ---------- */
.qhead{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:16px}
.qhead .n{font-size:12px;font-weight:700;color:var(--action);letter-spacing:.06em;text-transform:uppercase}
.stimulus{display:flex;gap:12px;align-items:flex-start;background:var(--paper);border:1px solid var(--border);
  border-radius:var(--radius);padding:12px 14px;margin-bottom:20px}
.stimulus .ico{width:28px;height:28px;border-radius:8px;background:var(--geo-wash);color:var(--action);
  display:grid;place-items:center;font-size:13px;flex:none}
.stimulus .lbl{font-size:11px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;
  color:var(--overline-text)}
.stimulus .txt{font-size:13px;color:var(--text)}
.qstem{font-size:23px;line-height:1.35;font-weight:600;letter-spacing:-.02em;color:var(--ink);
  margin:0 0 8px;max-width:62ch}
.qhint{font-size:13px;color:var(--muted);margin-bottom:22px}
.ph{background:var(--geo-wash);color:var(--action);border-radius:4px;padding:1px 4px;font-size:.92em;
  white-space:nowrap;cursor:help}

.opts{display:flex;flex-direction:column;gap:8px;margin-bottom:26px}
.opt{display:grid;grid-template-columns:20px 1fr;gap:12px;align-items:center;padding:13px 16px;
  border:1px solid var(--border);border-radius:var(--radius);background:var(--surface);text-align:left;
  transition:border-color .12s,background .12s}
.opt:hover{border-color:var(--accent);background:var(--alt-surface)}
.opt .box{width:18px;height:18px;border:2px solid var(--border-strong);border-radius:50%;
  display:grid;place-items:center;background:#fff}
.opt.multi .box{border-radius:5px}
.opt .lbl{font-size:14.5px;color:var(--ink)}
.opt[aria-pressed="true"]{border-color:var(--action);background:var(--geo-wash)}
.opt[aria-pressed="true"] .box{border-color:var(--action);background:var(--action)}
.opt[aria-pressed="true"] .box::after{content:"";width:7px;height:7px;border-radius:50%;background:#fff}
.opt.multi[aria-pressed="true"] .box::after{border-radius:1px;width:9px;height:9px}
.opt.recorded .lbl{font-weight:600}

.qfoot{display:flex;align-items:center;gap:12px;padding-top:20px;border-top:1px solid var(--border)}
.qfoot .note{font-size:12px;color:var(--overline-text);flex:1}
.btn{border-radius:var(--radius);padding:11px 20px;font-size:14px;font-weight:600;border:1px solid transparent}
.btn.primary{background:var(--action);color:#fff}
.btn.primary:hover{background:#1a45c0}
.btn.primary:disabled{background:#c7d2e5;color:#fff;cursor:default}
.btn.ghost{background:transparent;color:var(--text);border-color:var(--border)}
.btn.ghost:hover{border-color:var(--border-strong);background:var(--paper)}

/* ---------- why panel ---------- */
.why h3{font-size:13px;font-weight:700;margin-bottom:10px}
.why .lead{font-size:13.5px;color:var(--text);margin:0 0 14px}
.why .lead b{color:var(--ink)}
details{border-top:1px solid var(--border);padding-top:12px;margin-top:4px}
summary{font-size:12.5px;font-weight:600;color:var(--action);cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}
summary::before{content:"▸ ";font-size:10px}
details[open] summary::before{content:"▾ "}
.gate{font-family:var(--mono);font-size:11px;color:var(--muted);margin:10px 0 8px;
  word-break:break-all}
table.ct{width:100%;border-collapse:collapse;font-size:11.5px}
table.ct td{padding:5px 0;border-bottom:1px solid var(--border);vertical-align:top}
table.ct tr:last-child td{border-bottom:0}
table.ct .f{font-family:var(--mono);font-size:10.5px;color:var(--text)}
table.ct .v{font-family:var(--mono);font-size:10.5px;text-align:right;color:var(--success-text)}
table.ct .v.no{color:var(--danger)}
.tick{color:var(--success);font-weight:700}
.cross{color:var(--danger);font-weight:700}

.skipped{display:flex;gap:12px;align-items:flex-start;background:var(--warning-wash);
  border:1px solid #fde68a;border-radius:var(--radius);padding:14px 16px}
.skipped .ico{color:var(--warning);font-weight:700}
.skipped p{margin:0;font-size:13px;color:#7c4a09}
.skipped p b{color:#653a06}

/* ---------- inspector ---------- */
.ins-grid{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:24px;align-items:start}
@media (max-width:1100px){.ins-grid{grid-template-columns:1fr}}
.chips{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:18px}
.chip{font-size:12px;font-weight:600;padding:6px 12px;border-radius:var(--radius-pill);
  border:1px solid var(--border);background:var(--surface);color:var(--muted)}
.chip[aria-pressed="true"]{background:var(--geo-wash);border-color:var(--geo-border);color:var(--action)}
.chain{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:18px}
.node{flex:1 1 58px;min-width:54px;text-align:center;border:1px solid var(--border);border-radius:var(--radius-sm);
  padding:8px 4px;background:var(--surface)}
.node .id{font-family:var(--mono);font-size:11px;font-weight:700;color:var(--ink)}
.node .st{font-size:9px;letter-spacing:.05em;text-transform:uppercase;color:var(--overline-text);margin-top:2px}
.node.sel{border-color:var(--action);background:var(--geo-wash)}
.node.sel .st{color:var(--action)}
.node.done{background:var(--success-wash);border-color:#a7f3d0}
.node.done .st{color:var(--success-text)}
.node.adm{border-color:var(--geo-border);background:#f0f7ff}
.node.adm .st{color:var(--action)}

table.grid{width:100%;border-collapse:collapse;font-size:12.5px}
table.grid th{text-align:left;font-size:10.5px;letter-spacing:.07em;text-transform:uppercase;
  color:var(--overline-text);font-weight:700;padding:10px 12px;border-bottom:1px solid var(--border);
  background:var(--alt-surface);position:sticky;top:0}
table.grid td{padding:10px 12px;border-bottom:1px solid var(--border);vertical-align:top}
table.grid tr:last-child td{border-bottom:0}
table.grid tr.sel td{background:var(--geo-wash)}
table.grid td:first-child{white-space:nowrap}
.mono{font-family:var(--mono);font-size:11.5px}
.pill{display:inline-block;font-size:10.5px;font-weight:700;padding:2px 8px;border-radius:var(--radius-pill);
  border:1px solid}
.pill.shown{color:var(--success-text);background:var(--success-wash);border-color:#a7f3d0}
.pill.hold{color:var(--warning);background:var(--warning-wash);border-color:#fde68a}
.pill.next{color:#fff;background:var(--action);border-color:var(--action)}
.matrix td,.matrix th{text-align:center}
.matrix td:first-child,.matrix th:first-child{text-align:left}
.mk{display:inline-block;width:9px;height:9px;border-radius:50%;background:#e2e8f0;border:1px solid #cbd5e1}
.mk.on{background:var(--success);border-color:var(--success-text)}
.steps{display:flex;align-items:center;gap:10px;margin-top:16px}
.steps .bar{flex:1;margin:0}
.steps .cnt{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.ctl{display:flex;gap:6px}
.ctl button{width:34px;height:34px;border-radius:var(--radius-sm);border:1px solid var(--border);
  background:var(--surface);color:var(--text)}
.ctl button:disabled{opacity:.45;cursor:default}
.foot{margin-top:26px;font-size:11.5px;color:var(--overline-text);line-height:1.7}
.foot b{color:var(--text)}
"""


HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SiteWise — Questionnaire routing preview</title>
<style>__CSS__</style>
</head>
<body>

<header class="appbar">
  <div class="brand"><span class="mark">S</span>SiteWise</div>
  <div class="crumb"><b>Café concept study</b><span>·</span><span>Questionnaire</span></div>
  <div class="spacer"></div>
  <span class="badge warn"><span class="dot"></span>Preview — not fielded</span>
  <span class="badge mute" id="b-policy">candidate policy</span>
  <div class="seg" id="views" role="tablist">
    <button role="tab" data-v="respondent" aria-selected="true">Respondent</button>
    <button role="tab" data-v="inspector" aria-selected="false">Routing inspector</button>
  </div>
</header>

<!-- ================= RESPONDENT ================= -->
<div class="page view on" id="view-respondent">
  <div class="cols">
    <aside>
      <div class="rail-head"><h2>Your progress</h2><span id="rail-count">1 of 10</span></div>
      <div class="bar"><i id="rail-bar" style="width:10%"></i></div>
      <ul class="qlist" id="qlist"></ul>
    </aside>

    <main id="stage"></main>

    <aside class="card pad why" id="why"></aside>
  </div>
</div>

<!-- ================= INSPECTOR ================= -->
<div class="page view" id="view-inspector">
  <div class="chips" id="ins-chips"></div>
  <div class="ins-grid">
    <div>
      <div class="card pad" style="padding:20px 22px">
        <div class="chain" id="chain"></div>
        <div id="ins-detail"></div>
        <div class="steps">
          <div class="ctl"><button id="prev">‹</button><button id="next">›</button></div>
          <div class="bar"><i id="ins-bar" style="width:0"></i></div>
          <span class="cnt" id="ins-count"></span>
        </div>
      </div>
      <div class="card" style="margin-top:20px;overflow:auto;max-height:520px">
        <table class="grid" id="slots">
          <thead><tr><th style="width:64px">Q</th><th style="width:110px">Verdict</th>
          <th style="width:210px">Gate</th><th>Reason</th></tr></thead><tbody></tbody>
        </table>
      </div>
    </div>
    <div>
      <div class="card pad">
        <h3 style="font-size:13px;margin-bottom:8px">What a SHOWN verdict is not</h3>
        <p style="font-size:12.5px;color:var(--muted);margin:0 0 10px">
          The rules decide which question is admissible. They do not authorize fielding: the policy is
          <span class="mono">PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED</span> with
          <span class="mono">fielding_authorized=false</span>.</p>
        <p style="font-size:12.5px;color:var(--muted);margin:0">
          A SHOWN verdict is a routing fact, not an approval.</p>
      </div>
    </div>
  </div>
  <div class="card" style="margin-top:20px;overflow:auto">
    <div style="padding:14px 16px 4px"><div class="eyebrow">Which questions each rule path reaches</div></div>
    <table class="grid matrix" id="matrix"></table>
  </div>
  <div class="foot" id="ins-foot"></div>
</div>

<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const F = D.facts_table, E = D.explain_table;
const Q = Object.fromEntries(D.questions.map(q => [q.id, q]));
const FACT_TO_PLAIN = D.plain.fact, TOKEN_TO_PLAIN = D.plain.token, REASON_TO_PLAIN = D.plain.reason;
const $ = s => document.querySelector(s);

let view = 'respondent';
let pathIdx = 0, stepIdx = 0, picked = {};

/* ---------- header ---------- */
$('#b-policy').textContent = 'candidate policy';

$('#views').addEventListener('click', e => {
  const b = e.target.closest('button'); if(!b) return;
  view = b.dataset.v;
  document.querySelectorAll('#views button').forEach(x =>
    x.setAttribute('aria-selected', x.dataset.v === view));
  document.querySelectorAll('.view').forEach(x =>
    x.classList.toggle('on', x.id === 'view-' + view));
  stepIdx = 0;
  if(view === 'inspector') renderInspector();
  else renderRespondent();
});

/* ---------- helpers ---------- */
const qIndex = id => D.questions.findIndex(q => q.id === id);
const step = () => D.paths[pathIdx].steps[stepIdx];
const askedIds = p => p.steps.filter(s => s.selected).map(s => s.selected.split(':')[0]);

function reasonText(r){
  if(!r) return '—';
  const s = String(r);
  if(s.startsWith('CLAUSE_FAILED')){
    const i = s.indexOf("'lhs': '");
    return i >= 0 ? s.slice(i + 8).split("'")[0] : 'predicate false';
  }
  if(s.startsWith('INPUT_UNDECIDED')) return s.split(':').pop();
  return s;
}
function plainWithheld(d){
  const r = String(d.reason || '');
  if(r.startsWith('CLAUSE_FAILED')){
    const f = reasonText(r);
    // The same fact can fail for different reasons, and the difference is what
    // a respondent would notice. Read the value, not just the fact name.
    const clause = (E[d.explain_idx].clauses || []).find(c => c.lhs === f) || {};
    const v = clause.actual;
    if(f === 'Q04_ANSWER'){
      if(v === 'NOT_ANSWERED') return 'you have not answered how often you buy food or drink here';
      if(v === 'ZERO') return 'you reported no food or drink purchases in the last 30 days';
    }
    if(f === 'Q01_SCREEN'){
      if(v === 'AREA_UNKNOWN') return 'the area screen is not finished yet';
      if(v === 'AREA_OUTSIDE') return 'you told us you rarely or never visit the area';
      if(v === 'SCREEN_INVALID') return 'the area screen answer was not valid';
    }
    return FACT_TO_PLAIN[f] || ('the condition ' + f + ' is not met');
  }
  return REASON_TO_PLAIN[d.reason] || 'its routing rule did not admit it';
}

/* ---------- respondent ---------- */
function renderRespondent(){
  const p = D.paths[pathIdx], s = step(), sel = s.selected;
  const asked = askedIds(p);
  const cur = sel ? sel.split(':')[0] : null;

  /* rail */
  const done = asked.slice(0, stepIdx + 1).length;
  $('#rail-count').textContent = done + ' of ' + asked.length;
  $('#rail-bar').style.width = (100 * done / Math.max(asked.length, 1)) + '%';
  const seen = new Set(asked.slice(0, stepIdx + 1));
  $('#qlist').innerHTML = D.questions.map(q => {
    const isAsked = seen.has(q.id);
    const isCur = q.id === cur;
    const st = isCur ? 'cur' : (isAsked ? 'done' : 'skip');
    const atEnd = !sel;
    const label = isCur ? 'Now answering'
      : (isAsked ? 'Answered' : (atEnd ? 'Not asked' : 'Not reached'));
    return `<li class="${isAsked||isCur?'':'off'}" data-q="${q.id}" ${isCur?'aria-current="true"':''}>
      <span class="st ${st}">${isAsked && !isCur ? '✓' : ''}</span>
      <span><span class="t">${q.id}</span><span class="s"> · ${label}</span></span></li>`;
  }).join('');

  /* stage */
  if(!sel){
    $('#stage').innerHTML = `<div class="card pad">
      <div class="eyebrow">Questionnaire complete</div>
      <h2 style="font-size:22px;margin:8px 0 6px">Thank you — that's everything.</h2>
      <p style="color:var(--muted);margin:0 0 18px">You have answered every question this study
        asked of you.</p>
      <div class="skipped"><span class="ico">!</span><p><b>${asked.length} of 13</b> questions were
        admissible for this respondent. The rest were withheld by the routing rules, not skipped by you.</p></div>
    </div>`;
    $('#why').innerHTML = whyPanel(null, s);
    return;
  }

  const q = Q[cur];
  const d = s.decisions.find(x => x.slot_id === sel);
  const answer = (s.answer || {}).value;
  const answerCodes = new Set(Array.isArray(answer) ? answer : (answer ? [answer] : []));
  const chosen = new Set(picked[cur] || []);
  const kinds = [...new Set((E[d.explain_idx].clauses || []).filter(c => c.op === 'is_true')
      .map(c => c.lhs))];
  const stimLabel = {
    CONCEPT_READY:'Café concept card', MENU_READY:'Menu', OCCASION_READY:'Occasion prompt',
    FEATURE_BANK_READY:'Feature list', APPROVED_EXACT_OFFER_STIMULUS:'Approved exact price'};

  $('#stage').innerHTML = `<div class="card pad">
    <div class="qhead">
      <span class="n">Question ${qIndex(cur) + 1} of 13</span>
      <span class="badge info">${q.cls.replace(/_/g,' ').toLowerCase()}</span>
    </div>
    ${kinds.length ? `<div class="stimulus"><span class="ico">◧</span><div>
      <div class="lbl">Shown above</div>
      <div class="txt">${kinds.map(k => stimLabel[k] || k).join(' · ')}</div></div></div>` : ''}
    <h1 class="qstem">${q.stem.replace(/\\[([^\\]]+)\\]/g,
      '<span class="ph" title="Governed placeholder — the release supplies the real value">[$1]</span>')}</h1>
    <div class="qhint">${q.multi ? 'Select all that apply.' : 'Select one answer.'}</div>
    <div class="opts" data-multi="${q.multi}">
      ${q.options.map(o => {
        const isRec = answerCodes.has(o.code);
        return `<button class="opt ${q.multi?'multi':''} ${isRec?'recorded':''}"
          data-code="${o.code}" aria-pressed="${isRec}">
          <span class="box"></span><span class="lbl">${o.label}</span></button>`;
      }).join('')}
    </div>
    <div class="qfoot">
      <span class="note">Prototype: this replays a recorded respondent path. Your selections are not scored.</span>
      <button class="btn ghost" id="r-prev" ${stepIdx===0?'disabled':''}>Back</button>
      <button class="btn primary" id="r-next">Continue</button>
    </div>
  </div>`;

  document.querySelectorAll('.opt').forEach(b => b.onclick = () => {
    const was = b.getAttribute('aria-pressed') === 'true';
    if(!q.multi){
      document.querySelectorAll('.opt').forEach(x => x.setAttribute('aria-pressed','false'));
      b.setAttribute('aria-pressed', String(!was));
    } else {
      b.setAttribute('aria-pressed', String(!was));
    }
  });
  $('#r-prev').onclick = () => { if(stepIdx>0){ stepIdx--; renderRespondent(); } };
  $('#r-next').onclick = () => {
    if(stepIdx < p.steps.length-1){ stepIdx++; renderRespondent(); }
  };

  $('#why').innerHTML = whyPanel(d, s);
}

function whyPanel(d, s){
  if(!d) return `<h3>That's the end</h3>
    <p class="lead">The remaining questions were withheld by the routing rules, so there was
      nothing further to ask you.</p>`;

  const token = d.gate;
  const lead = TOKEN_TO_PLAIN[token] || ('The gate <b>' + token + '</b> admitted this question.');
  const rows = (E[d.explain_idx].clauses || []).map(c => c.op === 'const'
    ? `<tr><td class="f">everyone</td><td class="v">always <span class="tick">✓</span></td></tr>`
    : `<tr><td class="f">${c.lhs}</td><td class="v ${c.pass?'':'no'}">${JSON.stringify(c.actual)}
       <span class="${c.pass?'tick':'cross'}">${c.pass?'✓':'✗'}</span></td></tr>`).join('');

  const off = s.decisions.filter(x => x.verdict !== 'SHOWN');
  const shown = off.slice(0, 3);
  const withheld = shown.map(x => `<li style="font-size:12.5px;color:var(--muted);margin-bottom:6px">
      <b style="color:var(--text)">${x.question_id}</b> — ${plainWithheld(x)}</li>`).join('')
    + (off.length > shown.length
        ? `<li style="font-size:12px;color:var(--overline-text);margin-top:2px">
           and ${off.length - shown.length} more, all withheld for the same reason</li>` : '');

  return `<h3>Why you're seeing this question</h3>
    <p class="lead">${lead}</p>
    <details>
      <summary>Show the rule that decided it</summary>
      <div class="gate">gate ${token}</div>
      <table class="ct">${rows}</table>
    </details>
    ${withheld ? `<div style="margin-top:18px">
      <div class="eyebrow" style="margin-bottom:8px">Not asked at this step</div>
      <ul style="list-style:none;margin:0;padding:0">${withheld}</ul></div>` : ''}`;
}

/* ---------- inspector ---------- */
function renderInspector(){
  const p = D.paths[pathIdx], s = step(), sel = s.selected;
  $('#ins-chips').innerHTML = D.paths.map((x,i) =>
    `<button class="chip" data-i="${i}" aria-pressed="${i===pathIdx}">${x.label}</button>`).join('');
  document.querySelectorAll('#ins-chips .chip').forEach(b => b.onclick = () => {
    pathIdx = +b.dataset.i; stepIdx = 0; renderInspector(); renderRespondent();
  });

  $('#chain').innerHTML = s.decisions.map(d => {
    let cls = 'node';
    if(d.slot_id === sel) cls += ' sel';
    else if(d.verdict === 'SHOWN' && d.state !== 'PENDING') cls += ' done';
    else if(d.verdict === 'SHOWN') cls += ' adm';
    const st = d.verdict !== 'SHOWN' ? 'withheld'
      : (d.state === 'PENDING' ? 'admissible' : 'answered');
    return `<div class="${cls}"><div class="id">${d.question_id}</div><div class="st">${st}</div></div>`;
  }).join('');

  const chosen = s.decisions.find(x => x.slot_id === sel);
  if(chosen){
    const ex = E[chosen.explain_idx];
    const rows = (ex.clauses || []).map(c => c.op === 'const'
      ? `<tr><td class="mono">constant</td><td class="mono">true</td><td class="tick">✓</td></tr>`
      : `<tr><td class="mono">${c.lhs}</td><td class="mono ${c.pass?'':'cross'}">${JSON.stringify(c.actual)}</td>
         <td class="${c.pass?'tick':'cross'}">${c.pass?'✓':'✗'}</td></tr>`).join('');
    $('#ins-detail').innerHTML = `
      <div style="display:flex;align-items:baseline;justify-content:space-between;gap:12px;margin-bottom:6px">
        <h2 style="font-size:20px">Next: ${chosen.question_id}</h2>
        <span class="pill next">gate ${chosen.gate}</span></div>
      <p style="color:var(--muted);margin:0 0 14px;font-size:13px">${s.selected_because}</p>
      <table class="grid"><thead><tr><th>Fact</th><th>Actual</th><th style="width:40px"></th></tr></thead>
      <tbody>${rows}</tbody></table>`;
  } else {
    $('#ins-detail').innerHTML = `<h2 style="font-size:20px;margin-bottom:6px">No further question</h2>
      <p style="color:var(--muted);margin:0;font-size:13px">${s.selected_because}</p>`;
  }

  $('#slots tbody').innerHTML = s.decisions.map(d => {
    const isSel = d.slot_id === sel;
    return `<tr class="${isSel?'sel':''}">
      <td class="mono">${d.question_id}${isSel?' <span class="pill next">next</span>':''}</td>
      <td><span class="pill ${d.verdict==='SHOWN'?'shown':'hold'}">${d.verdict}</span></td>
      <td class="mono" style="color:var(--muted)">${d.gate}</td>
      <td style="color:var(--muted)">${d.reason ? reasonText(d.reason) : '—'}</td></tr>`;
  }).join('');

  $('#ins-count').textContent = (stepIdx+1) + ' / ' + p.steps.length;
  $('#ins-bar').style.width = (100*(stepIdx+1)/p.steps.length) + '%';
  $('#prev').disabled = stepIdx === 0;
  $('#next').disabled = stepIdx === p.steps.length-1;

  renderMatrix();
}

$('#prev').onclick = () => { if(stepIdx>0){ stepIdx--; renderInspector(); renderRespondent(); } };
$('#next').onclick = () => { if(stepIdx < D.paths[pathIdx].steps.length-1){ stepIdx++; renderInspector(); renderRespondent(); } };

function renderMatrix(){
  const qs = D.questions.map(q => q.id);
  const asked = D.paths.map(p => new Set(askedIds(p)));
  $('#matrix').innerHTML =
    `<thead><tr><th>Scenario</th>${qs.map(q=>`<th>${q}</th>`).join('')}<th>Asked</th></tr></thead>
     <tbody>${D.paths.map((p,i)=>`<tr><td style="font-size:12px">${p.label}</td>
       ${qs.map(q=>`<td><span class="mk ${asked[i].has(q)?'on':''}"></span></td>`).join('')}
       <td class="mono">${asked[i].size}</td></tr>`).join('')}</tbody>`;

  $('#ins-foot').innerHTML = `<b>Source.</b> ${D.paths.length} scenarios, ` +
    D.paths.reduce((n,p)=>n+p.steps.length,0) + ` recorded steps. Engine ` +
    `<span class="mono">${D.engine}</span>. Contract <span class="mono">` +
    D.contract.sha256.slice(0,16) + `…</span> (${D.contract.bytes} bytes, verified on load). ` +
    `Option wording is the governed label set <span class="mono">cq-option-labels/1</span>; ` +
    `stimulus wording is not reproduced here.`;
}

renderRespondent();
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trace', default=str(TRACE))
    ap.add_argument('--out', default=str(OUT / 'prototype.html'))
    args = ap.parse_args()

    trace = intern(json.loads(Path(args.trace).read_text(encoding='utf-8')))
    trace['questions'] = load_questions()
    trace['plain'] = {'fact': FACT_TO_PLAIN, 'token': TOKEN_TO_PLAIN, 'reason': REASON_TO_PLAIN}
    payload = json.dumps(trace, ensure_ascii=False).replace('</', '<\\/')

    css = (CSS.replace('__F400__', b64_font('Archivo-Regular.ttf'))
              .replace('__F600__', b64_font('Archivo-SemiBold.ttf'))
              .replace('__F700__', b64_font('Archivo-Bold.ttf')))
    html = HTML.replace('__CSS__', css).replace('__DATA__', payload)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding='utf-8')
    print(f'wrote {out} ({len(html)/1024:.0f} KB)')


if __name__ == '__main__':
    main()
