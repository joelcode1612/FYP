const fs = require('fs');

const HEAD = (css) => `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin="anonymous"/>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:opsz,wght,FILL,GRAD@24,400,0,0&display=block"/>
<link rel="stylesheet" href="../../fyp_jaspr_web/web/styles.css"/>
<link rel="stylesheet" href="${css}"/>
<style>
  body { background:#eef1f6; margin:0; }
  .pv-page { max-width: 900px; margin:0 auto; padding:20px; font:16px/1.5 system-ui,'Segoe UI',sans-serif; color:#182438; }
  .pv-h { font-size:12px; letter-spacing:.05em; text-transform:uppercase; color:#64748b; margin:22px 0 8px; font-weight:700; }
</style></head><body><div class="pv-page">`;

const FOOT = `</div></body></html>`;

const chip = (tone, icon, text, filled) => `<span class="s4d-dash__summary-state ${tone}" role="status">${
  icon ? `<span class="ms ms--sm${filled ? ' ms--fill' : ''}">${icon}</span>` : ''
}<span>${text}</span></span>`;

const section = (title, inner, open) =>
  `<details class="s4d-dash__section"${open ? ' open' : ''}><summary><span>${title}</span>${inner}</summary>${
    open ? `<div class="s4d-ar__head"><div><p class="muted" style="margin:0 0 4px;font-size:12px;color:#475569">Section 2 — Adaptive design generation and review</p><h3>Adaptive Routing design</h3><p class="muted" style="margin:0;font-size:13px;color:#475569">Prepare the confirmed question pool, review the exact execution disclosure, then review and adopt each routing disposition separately.</p></div><span class="s4d-ar__badge s4d-ar__badge--done"><span class="ms ms--sm ms--fill">check_circle</span>Completed</span></div>` : ''
  }</details>`;

// ---------- BEFORE: old CSS, old markup ----------
const before = HEAD('old-stage4.css') +
  `<p class="pv-h">Collapsed sections — before</p><div class="s4d">` +
  section('1 · Generated questions', `<span class="s4d-dash__summary-state">12 saved · selection confirmed</span>`) +
  section('2 · Adaptive design', `<span class="s4d-dash__summary-state">all dispositions resolved</span>`) +
  section('3 · EGD-CS execution policy', `<span class="s4d-dash__summary-state">execution policy adopted</span>`) +
  `</div>` + FOOT;

// ---------- AFTER: real new CSS, new markup ----------
const states = [
  ['1 · Generated questions', 'is-done', 'check_circle', 'Confirmed', true],
  ['2 · Adaptive design', 'is-done', 'check_circle', 'Completed', true],
  ['3 · EGD-CS execution policy', 'is-done', 'check_circle', 'Completed', true],
  ['Not started', 'is-muted', null, 'Not started — no questions saved', false],
  ['Waiting', 'is-muted', null, 'Waiting — 3 of 12 selected', false],
  ['Processing', 'is-muted', 'progress_activity', 'Processing', false],
  ['Awaiting adoption', 'is-warn', 'pending_actions', 'Awaiting adoption — 3 of 12', false],
  ['Outdated', 'is-warn', 'update', 'Outdated — adopted designs no longer bind this revision', false],
  ['Failed', 'is-fail', 'error', 'Failed — readiness could not be read', false],
  ['Unavailable', 'is-muted', 'cloud_off', 'Unavailable — readiness not reported', false],
];

const after = HEAD('../../fyp_jaspr_web/web/sitewise_stage4_question_development.css') +
  `<p class="pv-h">Collapsed sections — after (all complete)</p><div class="s4d">` +
  section('1 · Generated questions', chip('is-done', 'check_circle', 'Confirmed', true)) +
  section('2 · Adaptive design', chip('is-done', 'check_circle', 'Completed', true)) +
  section('3 · EGD-CS execution policy', chip('is-done', 'check_circle', 'Completed', true)) +
  `</div>` +
  `<p class="pv-h">All eight states</p><div class="s4d">` +
  states.map(([t, tone, icon, text, fill]) => section(t, chip(tone, icon, text, fill))).join('') +
  `</div>` +
  `<p class="pv-h">Expanded header — badge synchronised</p><div class="s4d">` +
  section('2 · Adaptive design', chip('is-done', 'check_circle', 'Completed', true), true) +
  `</div>` + FOOT;

fs.writeFileSync('before.html', before);
fs.writeFileSync('after.html', after);
console.log('wrote before.html after.html');
