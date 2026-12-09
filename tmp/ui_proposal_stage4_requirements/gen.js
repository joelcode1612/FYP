const fs = require('fs');

const HEAD = `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin="anonymous"/>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:opsz,wght,FILL,GRAD@24,400,0,0&display=block"/>
<link rel="stylesheet" href="../../fyp_jaspr_web/web/styles.css"/>
<link rel="stylesheet" href="../../fyp_jaspr_web/web/sitewise_stage4_question_development.css"/>
<style>
  body { background:#eef1f6; margin:0; }
  .pv-page { max-width: 940px; margin:0 auto; padding:22px 22px 40px; font:16px/1.5 system-ui,'Segoe UI',sans-serif; color:#182438; }
  .pv-h { font-size:12px; letter-spacing:.06em; text-transform:uppercase; color:#64748b; margin:26px 0 10px; font-weight:700; }
  .pv-h:first-child { margin-top:0; }
  .pv-sub { font-size:13px; color:#475569; margin:0 0 12px; }
  .pv-bad { color:#b42318; }
  .pv-good { color:#0a7d32; }
  .pv-wrap { background:#fff; border:1px solid #e2e8f0; border-radius:14px; padding:4px 16px; }
  .pv-tbl { width:100%; border-collapse:collapse; font-size:12.5px; background:#fff; border:1px solid #e2e8f0; border-radius:12px; overflow:hidden; }
  .pv-tbl th, .pv-tbl td { text-align:left; padding:9px 11px; border-bottom:1px solid #eef2f7; vertical-align:top; }
  .pv-tbl th { background:#f8fafc; font-size:11px; letter-spacing:.05em; text-transform:uppercase; color:#64748b; }
  .pv-tbl tr:last-child td { border-bottom:none; }
  .pv-tbl code { font-size:11.5px; color:#334155; background:#f1f5f9; padding:1px 5px; border-radius:4px; }
  .pv-pill { display:inline-block; font-size:11px; font-weight:600; padding:2px 8px; border-radius:999px; white-space:nowrap; }
  .pv-pill--prep { background:#eef2ff; color:#3730a3; }
  .pv-pill--exec { background:#fff7ed; color:#8a4b12; }
  .pv-pill--route { background:#eff6ff; color:#084bd4; }
  .pv-pill--contract { background:#f0fdf4; color:#0a7d32; }
  .pv-pill--info { background:#f1f5f9; color:#475569; }
  .pv-req { display:flex; align-items:center; gap:10px; padding:8px 0; border-bottom:1px solid #eef2f7; font-size:12.5px; }
  .pv-req:last-child { border-bottom:none; }
  .pv-req code { font-size:11.5px; color:#334155; background:#f1f5f9; padding:1px 6px; border-radius:4px; }
  .pv-req .pv-note { margin-left:auto; color:#64748b; font-size:11.5px; text-align:right; }
  .pv-reuse { display:flex; align-items:center; gap:10px; background:#f0f7ff; border:1px solid #bfdbfe; border-radius:10px; padding:11px 13px; font-size:13px; color:#0b3d91; }
  .pv-reuse .ms { color:#084bd4; font-size:18px; }
  .pv-btn { display:inline-flex; align-items:center; gap:6px; font:600 13px system-ui,'Segoe UI',sans-serif; border-radius:8px; padding:8px 13px; border:1px solid #cbd5e1; background:#fff; color:#0f172a; }
  .pv-btn--primary { background:#1d4ed8; border-color:#1d4ed8; color:#fff; }
  .pv-btn--muted { color:#94a3b8; border-color:#e2e8f0; background:#f8fafc; }
  .pv-row { display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-top:12px; }
</style></head><body><div class="pv-page">`;

const FOOT = `</div></body></html>`;

const ms = (name, fill) => `<span class="ms ms--sm${fill ? ' ms--fill' : ''}">${name}</span>`;
const chip = (tone, icon, text, filled) =>
  `<span class="s4d-dash__summary-state ${tone}" role="status">${icon ? ms(icon, filled) : ''}<span>${text}</span></span>`;
const dashChip = (tone, text) => `<span class="s4d-dash__chip s4d-dash__chip--${tone}">${text}</span>`;
const metric = (label, value) =>
  `<div class="s4d-dash__metric"><span class="s4d-dash__metric-label">${label}</span><strong>${value}</strong></div>`;
const section = (title, statusHtml) =>
  `<details class="s4d-dash__section"><summary><span>${title}</span>${statusHtml}</summary></details>`;

const readiness = (tone, headline, m, note) => `<div class="s4d-dash__readiness">
  <div class="s4d-dash__readiness-head"><h3>Routing disposition readiness</h3>${dashChip(tone, headline)}</div>
  <div class="s4d-dash__metrics">${m.map(([l, v]) => metric(l, v)).join('')}</div>
  ${note ? `<p class="s4d-dash__readiness-note">${note}</p>` : ''}
</div>`;

// ---------------------------------------------------------------- BEFORE
const before = HEAD + `
<p class="pv-h">Before — what the owner sees today</p>
<p class="pv-sub">HTTP 200, routing results current, nothing actually broken. The panel still reports a read failure and asks for consent to re-run work it already has.</p>
<div class="pv-wrap"><div class="s4d">

${readiness('danger', 'Readiness could not be read', [['Confirmed', '—'], ['Resolved dispositions', '—'], ['Unresolved routing', '—'], ['Outdated', '—']],
  '<span class="pv-bad">Confirmed pool: Failed to read.</span>')}

<div style="margin-top:14px">${section('2 · Adaptive design', chip('is-fail', 'error', 'Failed — readiness could not be read', false))}</div>
<div style="margin-top:8px">${section('3 · EGD-CS execution policy', chip('is-fail', 'error', 'Failed — execution policy could not be read', false))}</div>

<div class="s4d-ar__head" style="margin-top:18px"><div>
  <p class="muted" style="margin:0 0 4px;font-size:12px;color:#475569">Section 2 — Adaptive design generation and review</p>
  <h3>Adaptive Routing design</h3>
  <p class="muted" style="margin:0;font-size:13px;color:#475569">Existing routing results are current.</p>
</div><span class="s4d-ar__badge s4d-ar__badge--fail">${ms('error', false)}Failed</span></div>

<div class="s4d-ar__errors" style="margin-top:12px">
  <div class="pv-req"><span class="pv-bad" style="font-weight:600">Execution disclosure</span><code>Failed to read</code><span class="pv-note">HTTP 200</span></div>
  <div class="pv-req"><span class="pv-bad" style="font-weight:600">Confirmed pool</span><code>Failed to read</code><span class="pv-note">HTTP 200</span></div>
</div>

<div class="s4d-ar__blockers" style="margin-top:14px">
  <div class="pv-req"><span class="ms ms--sm pv-bad">error</span><code>RD_FRESH_EXECUTION_CONSENT_REQUIRED</code></div>
  <div class="pv-req"><span class="ms ms--sm" style="color:#475569">info</span><code>RD_ADAPTIVE_RESULTS_ALREADY_CURRENT</code></div>
</div>

<div class="pv-row">
  <span class="pv-btn pv-btn--muted">${ms('cloud_off', false)}Authorise cloud execution</span>
  <span style="font-size:12px;color:#64748b">Consent requested for a re-run of results that are already current</span>
</div>

</div></div>` + FOOT;

// ---------------------------------------------------------------- AFTER
const after = HEAD + `
<p class="pv-h">After — FIX01 + FIX03: current results are reused, not re-authorised</p>
<p class="pv-sub">Same assessment, same HTTP 200. Reuse is stated as a fact. No consent control, no regeneration, and the codes are still readable under More details.</p>
<div class="pv-wrap"><div class="s4d">

${readiness('success', 'All routing dispositions are resolved', [['Confirmed', '10'], ['Resolved dispositions', '10'], ['Unresolved routing', '0'], ['Outdated', '0']],
  '10 of 10 confirmed questions have exactly one current owner disposition.')}

<div style="margin-top:14px">${section('2 · Adaptive design', chip('is-done', 'check_circle', 'Completed', true))}</div>
<div style="margin-top:8px">${section('3 · EGD-CS execution policy', chip('is-done', 'check_circle', 'Completed', true))}</div>

<div class="s4d-ar__head" style="margin-top:18px"><div>
  <p class="muted" style="margin:0 0 4px;font-size:12px;color:#475569">Section 2 — Adaptive design generation and review</p>
  <h3>Adaptive Routing design</h3>
  <p class="muted" style="margin:0;font-size:13px;color:#475569">Review and adopt each routing disposition. Nothing is re-dispatched.</p>
</div><span class="s4d-ar__badge s4d-ar__badge--done">${ms('check_circle', true)}Completed</span></div>

<div class="pv-reuse" style="margin-top:12px">
  ${ms('verified', false)}
  <div><strong>Existing routing results are current.</strong> They were produced from this exact pool, question versions and business context. Reuse them for adoption, EGD-CS preparation and publication.</div>
</div>

<div class="pv-row">
  <span class="pv-btn pv-btn--primary">${ms('fact_check', false)}Review dispositions</span>
  <span class="pv-btn">${ms('policy', false)}Prepare EGD-CS policy</span>
</div>

<details style="margin-top:14px;border-top:1px solid #eef2f7;padding-top:10px">
  <summary style="font-size:12.5px;color:#475569;cursor:pointer">More details — technical requirements</summary>
  <div style="margin-top:8px">
    <div class="pv-req"><span class="pv-pill pv-pill--info">Reuse</span><code>RD_ADAPTIVE_RESULTS_ALREADY_CURRENT</code><span class="pv-note">Informational · no action</span></div>
    <div class="pv-req"><span class="pv-pill pv-pill--exec">Execution</span><code>RD_FRESH_EXECUTION_CONSENT_REQUIRED</code><span class="pv-note">Only when a new execution is needed</span></div>
  </div>
</details>

</div></div>

<p class="pv-h">After — current results with pending adoption</p>
<p class="pv-sub">Reuse is true but three dispositions are still unresolved. The header says Awaiting adoption, not Failed, and the action is review — not regeneration.</p>
<div class="pv-wrap"><div class="s4d">

${readiness('warning', 'Awaiting adoption', [['Confirmed', '10'], ['Resolved dispositions', '7'], ['Unresolved routing', '3'], ['Outdated', '0']],
  '3 of 10 confirmed questions still need an owner disposition.')}

<div style="margin-top:14px">${section('2 · Adaptive design', chip('is-warn', 'pending_actions', 'Awaiting adoption — 3 of 10', false))}</div>

<div class="s4d-ar__head" style="margin-top:16px"><div>
  <p class="muted" style="margin:0 0 4px;font-size:12px;color:#475569">Section 2 — Adaptive design generation and review</p>
  <h3>Adaptive Routing design</h3>
</div><span class="s4d-ar__badge s4d-ar__badge--held">${ms('pending_actions', false)}Awaiting adoption</span></div>

<div class="pv-reuse" style="margin-top:12px">
  ${ms('verified', false)}
  <div><strong>Existing routing results are current.</strong> 3 proposals from these results still need your decision.</div>
</div>

<div class="pv-row">
  <span class="pv-btn pv-btn--primary">${ms('fact_check', false)}Review 3 dispositions</span>
  <span style="font-size:12px;color:#64748b">No regeneration offered — the results already answer this pool</span>
</div>

</div></div>` + FOOT;

fs.writeFileSync(__dirname + '/proposal.html', after);
fs.writeFileSync(__dirname + '/before.html', before);
console.log('wrote proposal.html before.html');
