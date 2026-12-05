/* Run in the signed-in SiteWise tab. Uses the real auth bridge; no credentials exported. */
(async () => {
  'use strict';
  const aid = '5d961aa4-a1af-4425-b21e-7c7b7cbdf60a';
  const owner = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01';
  const confirmation = '233b6055-9713-4ba2-b39c-4103fe4a9776';
  const context = 'e734416b-728f-565b-a487-4012a1303bfc';
  const fingerprint = '45995d125cbe3ee12a9db9fcf2344e254c997b68e037a39086465ac7399ee40e';
  const counts = {O01:1,O02:1,O03:1,O04:1,O05:1,O06:2,AO01:2,AO03:2};
  const base = `/api/v1/m2/assessments/${aid}/qg-v7`;
  const key = `sitewise.adaptive-delivery.${aid}.revision14`;
  const evidence = {started_at:new Date().toISOString(), paid_dispatch_requested:false};
  window.sitewiseDeliveryEvidence = evidence;
  const assert = (condition, message) => { if (!condition) throw new Error(message); };
  const api = async (path, method='GET', body) => {
    const result = JSON.parse(await window.sitewiseAuth.requestDetailed(path, method,
      body === undefined ? undefined : JSON.stringify(body)));
    if (!result.ok) throw new Error(`${result.code || result.status}: ${result.message}`);
    return result.body;
  };
  try {
    assert(location.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname) && location.port === '8090',
      `This tab is at ${location.origin}. Run this in the signed-in SiteWise tab at http://localhost:8090 or http://127.0.0.1:8090, with the Console execution context set to that page.`);
    assert(window.sitewiseAuth?.requestDetailed, 'The real application auth bridge is unavailable.');
    await window.sitewiseAuth.ready;
    const me = await api('/api/v1/auth/me');
    assert((me.user_id || me.profile?.user_id) === owner, 'Signed-in owner does not match the confirmed assessment.');
    evidence.authentication = {user_id:owner, verified:true};
    evidence.status_before = await api(`${base}/generation-status?confirmation_id=${confirmation}&context_id=${context}`);
    evidence.history_before = await api(`${base}/questions`);
    // Existing or unresolved work must be reconciled, never silently dispatched again.
    assert(evidence.status_before.status === 'NOT_STARTED' && !evidence.status_before.unresolved,
      'Generation already started: read sitewiseDeliveryEvidence and reconcile its persisted results.');
    assert(evidence.history_before.questions.length === 0 && evidence.history_before.runs.length === 0,
      'Generation history exists. Reconcile before starting a campaign.');
    assert(!localStorage.getItem(key), 'A prior attempt was recorded in this browser. Reconcile before another dispatch.');
    evidence.objectives = await api(`${base}/objectives?confirmation_id=${confirmation}&context_id=${context}`);
    assert(evidence.objectives.revision === 14, 'Confirmed revision changed.');
    for (const id of Object.keys(counts)) assert(evidence.objectives.objectives.some(o => o.objective_id === id && o.eligible), `Objective ${id} is unavailable.`);
    const plan = {objective_ids:Object.keys(counts), quantity:11, question_counts:counts, output_token_limit:4000};
    evidence.preview = await api(`${base}/execution-preview`, 'POST', plan);
    const m = evidence.preview.manifest;
    assert(evidence.preview.ready_for_consent && m.held.length === 0, 'Execution manifest has holds.');
    assert(m.maximum_questions === 11 && m.max_calls === 33 && m.calls.length === 33, 'Execution exceeds authorized scope.');
    for (const call of m.calls) assert(call.revision === 14 && call.confirmation_id === confirmation && call.context_id === context && call.bcb_fingerprint === fingerprint, 'Context binding mismatch.');
    for (const [id,count] of Object.entries(counts)) assert(m.calls.filter(c => c.round === 0 && c.objective_id === id).length === count, 'Allocation mismatch.');
    assert(m.calls.filter(c=>c.objective_id==='O03').every(c=>c.purpose==='EXPLORATION'), 'O03 must remain exploratory.');
    console.table(m.requests);
    // Current owner directive explicitly authorizes this exact development consent.
    localStorage.setItem(key, JSON.stringify({phase:'CONSENT_REQUESTED',at:new Date().toISOString(),manifest_sha256:evidence.preview.manifest_sha256}));
    evidence.consent = await api(`${base}/execution-consent`, 'POST', {...plan,
      model:m.calls[0].model, manifest_sha256:evidence.preview.manifest_sha256,
      granted:true, request_id:crypto.randomUUID()});
    assert(evidence.consent.granted, 'Execution consent was not granted.');
    localStorage.setItem(key, JSON.stringify({phase:'DISPATCH_REQUESTED',at:new Date().toISOString(),manifest_sha256:evidence.preview.manifest_sha256}));
    evidence.paid_dispatch_requested = true;
    try {
      evidence.generation = await api(`${base}/generate`, 'POST', {...plan,
        model:m.calls[0].model, confirmation_id:confirmation, context_id:context});
    } catch (error) {
      evidence.generation_request_error = String(error);
      // Timeout or connection loss is an unknown outcome; never retry generation here.
    }
    evidence.status_after = await api(`${base}/generation-status?confirmation_id=${confirmation}&context_id=${context}`);
    evidence.questions = await api(`${base}/questions`);
    localStorage.setItem(key, JSON.stringify({phase:evidence.status_after.status,at:new Date().toISOString(),manifest_sha256:evidence.preview.manifest_sha256}));
    console.log('Actual persisted QG results', evidence);
    console.log('No pool confirmation, routing adoption, publication or recruitment is performed by this script.');
  } catch (error) {
    evidence.error = String(error);
    console.error('Delivery stopped safely; no automatic retry.', evidence.error);
  }
  console.log('Evidence is available as window.sitewiseDeliveryEvidence; it contains no authentication tokens.');
})();
