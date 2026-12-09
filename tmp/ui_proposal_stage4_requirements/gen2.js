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
  .pv-wrap { background:#fff; border:1px solid #e2e8f0; border-radius:14px; padding:6px 16px 14px; }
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
  .pv-cols { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  .pv-col { background:#fff; border:1px solid #e2e8f0; border-radius:12px; padding:12px 14px; }
  .pv-col h4 { margin:0 0 8px; font-size:11px; letter-spacing:.06em; text-transform:uppercase; color:#64748b; }
  @media (max-width:640px){ .pv-cols { grid-template-columns:1fr; } }
</style></head><body><div class="pv-page">`;

const FOOT = `</div></body></html>`;
const ms = (n, f) => `<span class="ms ms--sm${f ? ' ms--fill' : ''}">${n}</span>`;

const html = HEAD + `
<p class="pv-h">FIX04 — an HTTP 200 carrying a requirement is not a read failure</p>
<p class="pv-sub">Six reads return 200 with valid JSON. Today a requirement inside the payload is re-labelled as a failed read, which then poisons readiness. After the fix, the transport result and the requirement are separate facts.</p>
<div class="pv-cols">
  <div class="pv-col">
    <h4>Before</h4>
    <div class="pv-req"><span class="pv-bad" style="font-weight:600">Confirmed pool</span><code>Failed to read</code></div>
    <div class="pv-req"><span class="pv-bad" style="font-weight:600">Execution disclosure</span><code>Failed to read</code></div>
    <div class="pv-req"><span class="pv-bad" style="font-weight:600">Whole-pool policy</span><code>Failed to read</code></div>
    <div class="pv-req"><span class="pv-bad" style="font-weight:600">Execution contract</span><code>Failed to read</code></div>
    <p style="font-size:12px;color:#64748b;margin:10px 0 0">Every row shows the same message, so the owner cannot tell a broken service from a requirement they simply have not met.</p>
  </div>
  <div class="pv-col">
    <h4>After</h4>
    <div class="pv-req"><span style="font-weight:600">Confirmed pool</span><span class="pv-pill pv-pill--prep">Loaded</span><span class="pv-note">200 · 10 confirmed</span></div>
    <div class="pv-req"><span style="font-weight:600">Execution disclosure</span><span class="pv-pill pv-pill--exec">Requirement</span><span class="pv-note">200 · consent not needed</span></div>
    <div class="pv-req"><span style="font-weight:600">Whole-pool policy</span><span class="pv-pill pv-pill--route">Loaded</span><span class="pv-note">200 · ready</span></div>
    <div class="pv-req"><span style="font-weight:600">Execution contract</span><span class="pv-pill pv-pill--contract">Loaded</span><span class="pv-note">200 · adopted</span></div>
    <p style="font-size:12px;color:#64748b;margin:10px 0 0">A requirement is reported as a requirement. Only a genuine transport or decode failure says Failed to read.</p>
  </div>
</div>

<p class="pv-h">FIX02 — four requirement scopes, four different gates</p>
<p class="pv-sub">The blockers getter currently merges all four into one list, so a restriction on regeneration reads as a blocker to adoption and completion. After the fix each scope keeps its own verdict and only gates its own operation.</p>
<table class="pv-tbl">
  <thead><tr><th style="width:26%">Scope</th><th style="width:30%">Gates</th><th style="width:44%">Does not gate</th></tr></thead>
  <tbody>
    <tr>
      <td><span class="pv-pill pv-pill--prep">Preparation</span><br/><code>confirmed-pool-input</code></td>
      <td>Question generation and regeneration</td>
      <td>Routing adoption, EGD-CS preparation, questionnaire completion</td>
    </tr>
    <tr>
      <td><span class="pv-pill pv-pill--exec">Execution</span><br/><code>confirmed-pool-execution</code></td>
      <td>A new cloud dispatch, and only when one is genuinely required</td>
      <td>Reuse of current results, adoption of existing dispositions</td>
    </tr>
    <tr>
      <td><span class="pv-pill pv-pill--route">Routing</span><br/><code>confirmed-pool-policy</code></td>
      <td>Section 2 completion — <code>ready</code> with no blockers</td>
      <td>EGD-CS adoption verdict</td>
    </tr>
    <tr>
      <td><span class="pv-pill pv-pill--contract">Contract</span><br/><code>execution-contract</code></td>
      <td>Section 3 completion — <code>ready_set_policy_adopted</code></td>
      <td>Section 2 completion</td>
    </tr>
  </tbody>
</table>

<p class="pv-h">FIX05 — routing completion stands on its own evidence</p>
<p class="pv-sub">A failed preparation-pool read currently contributes to whole-pool readiness. The policy response already carries <code>bundle.question_versions</code>, so the authoritative count survives a pool failure. Only a policy failure makes routing unverifiable.</p>
<div class="pv-cols">
  <div class="pv-col">
    <h4>Before — pool read failed</h4>
    <div class="s4d-dash__readiness" style="margin:0">
      <div class="s4d-dash__readiness-head"><h3>Routing disposition readiness</h3>
        <span class="s4d-dash__chip s4d-dash__chip--danger">Readiness could not be read</span></div>
      <div class="s4d-dash__metrics">
        <div class="s4d-dash__metric"><span class="s4d-dash__metric-label">Confirmed</span><strong>—</strong></div>
        <div class="s4d-dash__metric"><span class="s4d-dash__metric-label">Resolved dispositions</span><strong>—</strong></div>
      </div>
    </div>
    <p style="font-size:12px;color:#64748b;margin:10px 0 0">A verified policy is discarded because a different read failed.</p>
  </div>
  <div class="pv-col">
    <h4>After — pool read failed, policy current</h4>
    <div class="s4d-dash__readiness" style="margin:0">
      <div class="s4d-dash__readiness-head"><h3>Routing disposition readiness</h3>
        <span class="s4d-dash__chip s4d-dash__chip--success">All routing dispositions are resolved</span></div>
      <div class="s4d-dash__metrics">
        <div class="s4d-dash__metric"><span class="s4d-dash__metric-label">Confirmed</span><strong>10</strong></div>
        <div class="s4d-dash__metric"><span class="s4d-dash__metric-label">Resolved dispositions</span><strong>10</strong></div>
      </div>
      <p class="s4d-dash__readiness-note">Counted from the current whole-pool policy. Pool preparation counts are unavailable and are not used here.</p>
    </div>
    <p style="font-size:12px;color:#64748b;margin:10px 0 0">Completion from the evidence that exists; the missing read is named, not substituted.</p>
  </div>
</div>

<p class="pv-h">Unchanged — genuine failures still read as failures</p>
<p class="pv-sub">None of the above weakens the guards. These states keep their current wording and tone.</p>
<div class="pv-wrap"><div class="s4d">
  <div class="pv-req"><span class="ms ms--sm pv-bad">error</span><strong>Policy read failed</strong><span class="pv-note">Section 2 → Failed — readiness could not be read</span></div>
  <div class="pv-req"><span class="ms ms--sm pv-bad">error</span><strong>Contract read failed</strong><span class="pv-note">Section 3 → Failed — execution policy could not be read</span></div>
  <div class="pv-req"><span class="ms ms--sm" style="color:#8a4b12">update</span><strong>Revision changed</strong><span class="pv-note">Outdated — adopted designs no longer bind this revision</span></div>
  <div class="pv-req"><span class="ms ms--sm" style="color:#475569">cloud_off</span><strong>Verdict not observed</strong><span class="pv-note">Unavailable — readiness not reported</span></div>
  <div class="pv-req"><span class="ms ms--sm" style="color:#8a4b12">pending_actions</span><strong>Adoption outstanding</strong><span class="pv-note">Awaiting adoption — 3 of 10</span></div>
</div></div>
` + FOOT;

fs.writeFileSync(__dirname + '/scopes.html', html);
console.log('wrote scopes.html');
