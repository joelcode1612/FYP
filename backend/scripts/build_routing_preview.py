#!/usr/bin/env python3
"""Render the adaptive-routing preview screen from a retest trace.

The screen is generated from ``trace.json`` produced by
``adaptive_routing_retest.py``. Every verdict, reason and clause value shown is
copied from that file -- the page performs no routing of its own, so it cannot
disagree with the engine it is illustrating.

    python scripts/build_routing_preview.py [--trace FILE] [--out FILE]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
DEFAULT_DIR = BACKEND.parent / 'deliverables/adaptive_routing_retest_20261128'


def embed(payload) -> str:
    return json.dumps(payload, ensure_ascii=False).replace('</', '<\\/')


def intern_facts(trace: dict) -> dict:
    """Replace repeated fact vectors with an index into one table.

    ``route()`` re-evaluates facts per item, so a step can carry up to thirteen
    near-identical vectors. Interning cuts the page by roughly four fifths
    without changing a single displayed value.
    """
    facts, facts_ix = [], {}
    explains, explain_ix = [], {}

    def put(store, index, obj):
        key = json.dumps(obj, sort_keys=True)
        if key not in index:
            index[key] = len(store)
            store.append(obj)
        return index[key]

    for path in trace['paths']:
        for step in path['steps']:
            for decision in step['decisions']:
                decision['facts_idx'] = put(facts, facts_ix, decision.pop('facts'))
                decision['explain_idx'] = put(explains, explain_ix, decision.pop('explain'))
            step['facts_final_idx'] = put(facts, facts_ix, step.pop('facts_final'))
    trace['facts_table'] = facts
    trace['explain_table'] = explains
    return trace


HTML = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Adaptive Routing — Selection Preview</title>
<style>
:root{
  --bg:#0b0f14; --panel:#121821; --panel-2:#0e141c; --line:#222c38; --line-soft:#1a2330;
  --ink:#e8eef6; --ink-dim:#93a1b3; --ink-faint:#63717f;
  --accent:#5aa9ff; --accent-dim:#1d3a52; --accent-ink:#8fc4ff; --shown:#3fb950; --shown-bg:#0f2a18;
  --hold:#d29922; --hold-bg:#2a220f; --block:#f85149; --block-bg:#2c1416;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--bg);color:var(--ink);font-family:var(--sans);}
body{font-size:13px;line-height:1.5;-webkit-font-smoothing:antialiased}
.wrap{max-width:1480px;margin:0 auto;padding:22px 24px 48px}
a{color:var(--accent)}

/* ---------- header ---------- */
header.top{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start;justify-content:space-between;
  padding-bottom:16px;border-bottom:1px solid var(--line)}
h1{font-size:17px;font-weight:600;margin:0 0 4px;letter-spacing:-.01em}
.sub{color:var(--ink-dim);font-size:12px}
.badges{display:flex;flex-wrap:wrap;gap:7px;margin-top:9px}
.badge{font-family:var(--mono);font-size:10.5px;letter-spacing:.02em;padding:3px 8px;border-radius:4px;
  border:1px solid var(--line);color:var(--ink-dim);background:var(--panel-2);white-space:nowrap}
.badge.warn{border-color:#4a3a12;color:var(--hold);background:var(--hold-bg)}
.badge.block{border-color:#4a1d20;color:var(--block);background:var(--block-bg)}
.badge.ok{border-color:#1c4429;color:var(--shown);background:var(--shown-bg)}

/* ---------- scenario tabs ---------- */
.tabs{display:flex;flex-wrap:wrap;gap:6px;margin:18px 0 16px}
.tab{font-size:12px;padding:6px 11px;border-radius:6px;border:1px solid var(--line);
  background:var(--panel-2);color:var(--ink-dim);cursor:pointer;transition:.12s}
.tab:hover{border-color:#31404f;color:var(--ink)}
.tab[aria-selected="true"]{background:#16263c;border-color:#2f5f96;color:#cfe4ff}

/* ---------- layout ---------- */
.grid{display:grid;grid-template-columns:250px minmax(0,1fr) 340px;gap:16px;align-items:start}
@media (max-width:1180px){.grid{grid-template-columns:1fr}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.panel > h2{font-size:11px;text-transform:uppercase;letter-spacing:.09em;color:var(--ink-faint);
  margin:0;padding:11px 14px;border-bottom:1px solid var(--line-soft);font-weight:600}
.panel-body{padding:13px 14px}

/* ---------- rail ---------- */
.steps{display:flex;flex-direction:column;gap:2px}
.step{display:grid;grid-template-columns:22px 1fr;gap:9px;padding:7px 8px;border-radius:6px;
  cursor:pointer;border:1px solid transparent}
.step:hover{background:#161d27}
.step[aria-current="true"]{background:#16263c;border-color:#2f5f96}
.step .n{font-family:var(--mono);font-size:10px;color:var(--ink-faint);padding-top:2px}
.step .q{font-weight:600;font-size:12.5px}
.step .a{font-family:var(--mono);font-size:10.5px;color:var(--ink-dim);word-break:break-word}
.step .g{font-family:var(--mono);font-size:9.5px;color:var(--ink-faint);margin-top:2px}
.step.end .q{color:var(--ink-dim);font-weight:500}

/* ---------- centre ---------- */
.hero{padding:16px 18px;border-bottom:1px solid var(--line-soft);background:var(--panel-2)}
.hero .kicker{font-size:10.5px;text-transform:uppercase;letter-spacing:.1em;color:var(--ink-faint)}
.hero .big{font-size:27px;font-weight:650;letter-spacing:-.02em;margin:5px 0 7px;display:flex;
  align-items:baseline;gap:11px;flex-wrap:wrap}
.hero .big .tok{font-family:var(--mono);font-size:11px;font-weight:500;color:var(--accent);
  border:1px solid #23425f;background:#101d2b;padding:3px 8px;border-radius:4px;letter-spacing:.01em}
.hero .why{color:var(--ink-dim);font-size:12.5px;max-width:70ch}
.hero.none .big{color:var(--ink-dim);font-size:20px}

table{width:100%;border-collapse:collapse;font-size:12px}
th{text-align:left;font-size:10px;text-transform:uppercase;letter-spacing:.07em;color:var(--ink-faint);
  font-weight:600;padding:7px 9px;border-bottom:1px solid var(--line-soft);white-space:nowrap}
td{padding:7px 9px;border-bottom:1px solid var(--line-soft);vertical-align:top}
tr:last-child td{border-bottom:none}
.mono{font-family:var(--mono);font-size:11.5px}
.muted{color:var(--ink-dim)}
.faint{color:var(--ink-faint)}
.pass{color:var(--shown)}
.fail{color:var(--block)}
.pill{display:inline-block;font-family:var(--mono);font-size:10px;padding:2px 7px;border-radius:999px;
  border:1px solid;white-space:nowrap}
.pill.shown{color:var(--shown);border-color:#1c4429;background:var(--shown-bg)}
.pill.hold{color:var(--hold);border-color:#4a3a12;background:var(--hold-bg)}
.pill.block{color:var(--block);border-color:#4a1d20;background:var(--block-bg)}
.pill.idle{color:var(--ink-faint);border-color:var(--line);background:var(--panel-2)}

/* facts */
.facts{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:5px}
.fact{border:1px solid var(--line-soft);border-radius:6px;padding:6px 8px;background:var(--panel-2)}
.fact .k{font-family:var(--mono);font-size:9px;color:var(--ink-faint);letter-spacing:.02em;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fact .v{font-family:var(--mono);font-size:11.5px;margin-top:2px}
.fact .v.t{color:var(--shown)} .fact .v.f{color:var(--ink-dim)}

/* chain */
.chain{display:flex;gap:4px;flex-wrap:wrap;padding:12px 14px;border-bottom:1px solid var(--line-soft)}
.node{flex:1 1 54px;min-width:52px;border-radius:5px;border:1px solid var(--line);padding:6px 4px;
  text-align:center;background:var(--panel-2)}
.node .id{font-family:var(--mono);font-size:10.5px;font-weight:600}
.node .st{font-size:8.5px;letter-spacing:.04em;text-transform:uppercase;margin-top:2px;color:var(--ink-faint)}
.node.shown{border-color:#1c4429;background:var(--shown-bg)} .node.shown .st{color:var(--shown)}
.node.sel{border-color:#2f5f96;background:#16263c;box-shadow:0 0 0 1px #2f5f96 inset}
.node.sel .st{color:#8fc4ff}
.node.done{border-color:#243040} .node.done .st{color:var(--ink-dim)}

/* controls */
.controls{display:flex;align-items:center;gap:9px;padding:11px 14px;border-top:1px solid var(--line-soft);
  background:var(--panel-2)}
button{font-family:var(--sans);font-size:12px;padding:6px 13px;border-radius:6px;border:1px solid var(--line);
  background:#182130;color:var(--ink);cursor:pointer}
button:hover:not(:disabled){border-color:#3a4a5e;background:#1d2836}
button:disabled{opacity:.4;cursor:default}
.progress{flex:1;height:3px;background:#1b2431;border-radius:2px;overflow:hidden}
.progress > i{display:block;height:100%;background:var(--accent);width:0;transition:width .18s}
.count{font-family:var(--mono);font-size:11px;color:var(--ink-dim)}

/* oracles */
.oracles{margin-top:18px}
.ogrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:0}
.orow{display:grid;grid-template-columns:44px minmax(0,1fr) 48px;gap:9px;padding:7px 14px;align-items:start;
  border-bottom:1px solid var(--line-soft)}
.orow .id{font-family:var(--mono);font-size:10.5px;color:var(--ink-faint)}
.orow .cl{font-size:11.5px;color:var(--ink-dim);overflow-wrap:anywhere;min-width:0}
.orow .rs{font-family:var(--mono);font-size:10px;text-align:right}
.note{margin-top:14px;padding:12px 14px;border:1px solid #4a3a12;background:var(--hold-bg);
  border-radius:8px;color:#e0c37a;font-size:11.5px;line-height:1.6}
.note b{color:#f0d9a0}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#1e2836;
  border:1px solid #2a3646;vertical-align:middle}
.dot.on{background:var(--shown);border-color:#1c4429;box-shadow:0 0 0 2px rgba(63,185,80,.12)}
footer{margin-top:22px;padding-top:14px;border-top:1px solid var(--line);color:var(--ink-faint);font-size:11px}
</style>
</head>
<body>
<div class="wrap">

<header class="top">
  <div>
    <h1>Adaptive routing — question selection preview</h1>
    <div class="sub">Every verdict below is the output of <span class="mono">cq_runtime.route()</span>
      and the sealed A2 gate interpreter, recorded in <span class="mono">trace.json</span>.
      This page computes nothing of its own.</div>
    <div class="badges" id="badges"></div>
  </div>
</header>

<div class="tabs" id="tabs" role="tablist"></div>

<div class="grid">
  <section class="panel">
    <h2>Respondent path</h2>
    <div class="panel-body"><div class="steps" id="steps"></div></div>
  </section>

  <section class="panel" id="stage">
    <div class="chain" id="chain"></div>
    <div id="hero"></div>
    <div id="detail"></div>
    <div class="controls">
      <button id="prev">←</button>
      <button id="play">Play</button>
      <button id="next">→</button>
      <div class="progress"><i id="bar"></i></div>
      <span class="count" id="count"></span>
    </div>
  </section>

  <section class="panel">
    <h2>All 13 slots at this step</h2>
    <div style="max-height:620px;overflow:auto">
      <table id="slots"><thead><tr><th>Q</th><th>Verdict</th><th>Reason</th></tr></thead>
      <tbody></tbody></table>
    </div>
  </section>
</div>

<section class="panel oracles" style="margin-top:16px">
  <h2>Rule performance across the eight scenarios</h2>
  <div class="panel-body" style="padding:0;overflow-x:auto"><table id="matrix"></table></div>
</section>

<section class="panel oracles" style="margin-top:16px">
  <h2>Retest oracles</h2>
  <div class="ogrid" id="oracles"></div>
</section>

<div class="note" id="note"></div>

<footer id="footer"></footer>
</div>

<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const F = D.facts_table, E = D.explain_table;
const $ = s => document.querySelector(s);
let pathIdx = 0, stepIdx = 0, timer = null;

/* ---------- header ---------- */
$('#badges').innerHTML = [
  ['warn', 'policy: ' + D.policy.status],
  ['block', 'fielding_authorized = ' + D.policy.fielding_authorized],
  ['', 'policy ' + D.policy.version],
  ['', 'contract ' + D.contract.sha256.slice(0,12) + '…'],
  ['', 'q02_policy default: UNDECIDED'],
  ['ok', D.oracles.filter(o=>o.result==='PASS').length + '/' + D.oracles.length + ' oracles pass']
].map(([c,t]) => `<span class="badge ${c}">${t}</span>`).join('');

/* ---------- tabs ---------- */
$('#tabs').innerHTML = D.paths.map((p,i) =>
  `<button class="tab" role="tab" data-i="${i}" aria-selected="${i===0}">${p.label}</button>`).join('');
$('#tabs').addEventListener('click', e => {
  const b = e.target.closest('.tab'); if(!b) return;
  stop(); pathIdx = +b.dataset.i; stepIdx = 0;
  document.querySelectorAll('.tab').forEach(t =>
    t.setAttribute('aria-selected', t.dataset.i === String(pathIdx)));
  render();
});

/* ---------- rendering ---------- */
function current(){ return D.paths[pathIdx]; }
function step(){ return current().steps[stepIdx]; }

function render(){
  const p = current(), s = step();

  /* rail */
  $('#steps').innerHTML = p.steps.map((x,i) => {
    if(!x.selected){
      return `<div class="step end" data-i="${i}" aria-current="${i===stepIdx}">
        <div class="n">${x.index}</div>
        <div><div class="q">No further question</div>
        <div class="a">${x.selected_because}</div></div></div>`;
    }
    const gate = (x.decisions.find(d => d.slot_id === x.selected) || {}).gate || '';
    return `<div class="step" data-i="${i}" aria-current="${i===stepIdx}">
      <div class="n">${x.index}</div>
      <div><div class="q">${x.selected}</div>
      <div class="a">${fmt(x.answer.value)}</div>
      <div class="g">${gate}</div></div></div>`;
  }).join('');
  document.querySelectorAll('.step').forEach(el => el.onclick = () => { stop(); stepIdx = +el.dataset.i; render(); });

  /* chain */
  $('#chain').innerHTML = s.decisions.map(d => {
    let cls = 'node';
    if(d.slot_id === s.selected) cls += ' sel';
    else if(d.verdict === 'SHOWN' && d.state !== 'PENDING') cls += ' done';
    else if(d.verdict === 'SHOWN') cls += ' shown';
    const label = d.verdict === 'SHOWN'
      ? (d.state === 'PENDING' ? 'admissible' : d.state.toLowerCase())
      : 'withheld';
    return `<div class="${cls}" title="${d.gate}"><div class="id">${d.question_id}</div>
      <div class="st">${label}</div></div>`;
  }).join('');

  /* hero */
  const chosen = s.decisions.find(d => d.slot_id === s.selected);
  if(!chosen){
    $('#hero').innerHTML = `<div class="hero none"><div class="kicker">Selection halts</div>
      <div class="big">No further question</div>
      <div class="why">${s.selected_because}</div></div>`;
    $('#detail').innerHTML = factsPanel(F[s.facts_final_idx],
      'Route facts at the final step');
  } else {
    const ex = E[chosen.explain_idx];
    $('#hero').innerHTML = `<div class="hero"><div class="kicker">Next question selected</div>
      <div class="big">${chosen.question_id}<span class="tok">gate ${chosen.gate}</span></div>
      <div class="why">${s.selected_because}</div></div>`;
    $('#detail').innerHTML = clauseTable(ex, chosen) +
      factsPanel(F[chosen.facts_idx], 'Route facts when ' + chosen.question_id + ' was evaluated');
  }

  /* slots */
  $('#slots tbody').innerHTML = s.decisions.map(d => {
    const isSel = d.slot_id === s.selected;
    const cls = d.verdict === 'SHOWN' ? 'shown' : (d.state === 'NOT_SHOWN' ? 'hold' : 'idle');
    const reason = reasonText(d.reason);
    return `<tr${isSel?' style="background:#16263c"':''}>
      <td class="mono">${d.question_id}${isSel?' <span class="pill shown" style="font-size:9px">next</span>':''}</td>
      <td><span class="pill ${cls}">${d.verdict}</span></td>
      <td class="muted" style="font-size:11px">${reason}</td></tr>`;
  }).join('');

  /* controls */
  $('#count').textContent = (stepIdx+1) + ' / ' + p.steps.length;
  $('#bar').style.width = (100*(stepIdx+1)/p.steps.length) + '%';
  $('#prev').disabled = stepIdx === 0;
  $('#next').disabled = stepIdx === p.steps.length-1;
}

function fmt(v){
  if(Array.isArray(v)) return v.join(' + ');
  return String(v);
}

/* The engine returns the failed predicate as a raw clause dump. Surface the
   fact it names so the column says *which* condition failed. */
function reasonText(r){
  if(!r) return '—';
  const s = String(r);
  if(s.startsWith('CLAUSE_FAILED')){
    const i = s.indexOf("'lhs': '");
    if(i >= 0){
      const rest = s.slice(i + 8);
      return 'false: ' + rest.slice(0, rest.indexOf("'"));
    }
    return 'predicate false';
  }
  if(s.startsWith('INPUT_UNDECIDED')) return 'undecided: ' + s.split(':').pop();
  if(s === 'QUESTION_AUTHORITY_UNVERIFIED') return 'not authorized';
  if(s === 'NO_PREDICATE_IN_CONTRACT') return 'no predicate';
  return s;
}

function clauseTable(ex, chosen){
  if(ex.undecided){
    return `<div class="panel-body"><div class="note" style="margin:0">
      This token has <b>no predicate in the contract</b>. ${ex.note || ''}
      ${ex.corresponds_to ? 'Corresponds to <span class="mono">'+ex.corresponds_to+'</span>.' : ''}
      Policy resolves an unregistered predicate to NOT_SHOWN.</div></div>`;
  }
  const rows = ex.clauses.map(c => {
    if(c.op === 'const'){
      return `<tr><td class="mono faint">constant</td><td class="mono">true</td>
        <td class="pass">✓</td></tr>`;
    }
    return `<tr><td class="mono">${c.lhs}</td>
      <td class="mono ${c.pass?'pass':'fail'}">${JSON.stringify(c.actual)}</td>
      <td class="${c.pass?'pass':'fail'}">${c.pass?'✓':'✗'}</td></tr>`;
  }).join('');
  const allPass = ex.clauses.every(c => c.pass);
  return `<div class="panel-body">
    <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:8px">
      <div style="font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--ink-faint)">
        Gate ${ex.token} — clause evaluation</div>
      <div class="mono" style="font-size:10.5px;color:${allPass?'var(--shown)':'var(--block)'}">
        ${allPass?'all clauses true → SHOWN':'a clause is false → NOT_SHOWN'}</div>
    </div>
    <table><thead><tr><th>Fact</th><th>Actual</th><th></th></tr></thead><tbody>${rows}</tbody></table>
  </div>`;
}

function factsPanel(facts, label){
  const order = ['Q01_SCREEN','Q01_COMPLETED','Q02_VISIBLE','Q04_ANSWER','CONCEPT_READY','MENU_READY',
    'OCCASION_READY','FEATURE_BANK_READY','APPROVED_EXACT_OFFER_STIMULUS','OPTIONAL_CONTEXT_ENABLED'];
  const items = order.filter(k => k in facts).map(k => {
    const v = facts[k];
    const cls = v === true ? 't' : (v === false ? 'f' : '');
    const txt = typeof v === 'boolean' ? String(v) : JSON.stringify(v);
    return `<div class="fact"><div class="k">${k}</div><div class="v ${cls}">${txt}</div></div>`;
  }).join('');
  return `<div class="panel-body" style="border-top:1px solid var(--line-soft)">
    <div style="font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--ink-faint);
      margin-bottom:8px">${label}</div>
    <div class="facts">${items}</div></div>`;
}

/* ---------- playback ---------- */
function stop(){ if(timer){ clearInterval(timer); timer = null; $('#play').textContent = 'Play'; } }
$('#next').onclick = () => { stop(); if(stepIdx < current().steps.length-1){ stepIdx++; render(); } };
$('#prev').onclick = () => { stop(); if(stepIdx > 0){ stepIdx--; render(); } };
$('#play').onclick = () => {
  if(timer){ stop(); return; }
  if(stepIdx === current().steps.length-1) stepIdx = 0;
  $('#play').textContent = 'Pause';
  timer = setInterval(() => {
    if(stepIdx >= current().steps.length-1){ stop(); return; }
    stepIdx++; render();
  }, 1100);
};

/* ---------- oracles + footer ---------- */
function renderMatrix(){
  const qs = D.paths[0].steps[0].decisions.map(d => d.question_id);
  const asked = D.paths.map(p => {
    const s = new Set();
    p.steps.forEach(x => { if(x.selected) s.add(x.selected.split(':')[0]); });
    return s;
  });
  const head = '<tr><th style="min-width:230px">Scenario</th>' +
    qs.map(q => `<th style="text-align:center">${q}</th>`).join('') + '<th style="text-align:center">Asked</th></tr>';
  const rows = D.paths.map((p,i) => {
    const gateOf = {};
    p.steps.forEach(x => { if(x.selected){
      const d = x.decisions.find(y => y.slot_id === x.selected);
      gateOf[x.selected.split(':')[0]] = d ? d.gate : '';
    }});
    const cells = qs.map(q => asked[i].has(q)
      ? `<td style="text-align:center" title="${q} · gate ${gateOf[q]||''}"><span class="dot on"></span></td>`
      : '<td style="text-align:center" title="never admissible in this scenario"><span class="dot"></span></td>').join('');
    return `<tr><td style="font-size:11.5px">${p.label}</td>${cells}
      <td style="text-align:center" class="mono muted">${asked[i].size}</td></tr>`;
  }).join('');
  const totals = qs.map((q,qi) => {
    const n = asked.filter(s => s.has(q)).length;
    return `<td style="text-align:center" class="mono ${n?'pass':'faint'}">${n}</td>`;
  }).join('');
  $('#matrix').innerHTML = `<thead>${head}</thead><tbody>${rows}
    <tr style="border-top:1px solid var(--line)"><td class="faint" style="font-size:10.5px;
      text-transform:uppercase;letter-spacing:.07em">Scenarios where asked</td>${totals}
      <td></td></tr></tbody>`;
}

$('#oracles').innerHTML = D.oracles.map(o => {
  const cls = o.result === 'PASS' ? 'pass' : 'fail';
  return `<div class="orow"><div class="id">${o.id}</div>
    <div class="cl">${o.clause}</div>
    <div class="rs ${cls}">${o.result}</div></div>`;
}).join('');

$('#note').innerHTML = `<b>What this screen does not say.</b> The routing rules below decide
  <i>which question is admissible</i>. They do not authorize fielding: the candidate policy is
  <span class="mono">${D.policy.status}</span> with <span class="mono">fielding_authorized=false</span>,
  and no item has been scientifically accepted. A SHOWN verdict is a routing fact, not an approval.
  Scenario answers are fixture values chosen to exercise the clauses; the stimulus bodies are
  placeholders whose wording is never read by the router.`;

$('#footer').textContent = 'Generated from ' + D.paths.length + ' scenarios / ' +
  D.paths.reduce((n,p)=>n+p.steps.length,0) + ' recorded steps · engine: ' + D.engine +
  ' · trace date ' + D.generated;

render();
renderMatrix();
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trace', default=str(DEFAULT_DIR / 'trace.json'))
    ap.add_argument('--out', default=str(DEFAULT_DIR / 'routing_preview.html'))
    args = ap.parse_args()
    trace = intern_facts(json.loads(Path(args.trace).read_text(encoding='utf-8')))
    html = HTML.replace('__DATA__', embed(trace))
    Path(args.out).write_text(html, encoding='utf-8')
    print(f'wrote {args.out} ({len(html)/1024:.0f} KB)')


if __name__ == '__main__':
    main()
