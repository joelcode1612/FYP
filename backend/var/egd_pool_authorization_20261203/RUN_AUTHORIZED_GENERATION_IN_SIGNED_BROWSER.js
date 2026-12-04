// Run once in the Console of the existing signed-in SiteWise page on port 8090.
// Uses the normal deployed authentication helper. Never reads or exports tokens.
// Executes only the eight calls explicitly approved by the owner in this chat.
(async () => {
  'use strict';
  if (location.protocol !== 'http:' || location.port !== '8090' ||
      !['127.0.0.1', 'localhost'].includes(location.hostname)) {
    throw new Error('Open the existing local SiteWise application on port 8090.');
  }
  const auth = window.sitewiseAuth;
  if (!auth || typeof auth.requestDetailed !== 'function') {
    throw new Error('The normal SiteWise authentication helper is unavailable.');
  }
  const owner = '32ef694a-69b0-4863-a77f-b9cf6c056b56';
  const assessment = '15ad0136-6b51-4ce7-aeb8-762f7db41119';
  const confirmation = '10aff961-7144-4f97-9a18-f71155eb507c';
  const context = 'bc2a6db4-e16f-5724-89fb-d3e8cc35d3ab';
  const manifestHash = '6141a8c1c0a1d581c8d828c597a74c800ff0f3734738981b7d51d0bd495b9597';
  const key = 'sitewise:authorized-qg:' + manifestHash;
  const base = '/api/v1/m2/assessments/' + assessment + '/qg-v7';
  const scope = {
    objective_ids: ['O01', 'O02', 'O04', 'O05', 'O06'],
    quantity: 8, model: 'deepseek-v4.1-flash-1017', output_token_limit: 8000,
    question_counts: {O01: 2, O02: 2, O04: 1, O05: 2, O06: 1},
    request_purposes: {O01: ['VALIDATION', 'EXPLORATION'], O02: ['VALIDATION', 'EXPLORATION'],
      O04: ['EXPLORATION'], O05: ['VALIDATION', 'EXPLORATION'], O06: ['EXPLORATION']}
  };
  async function request(path, method = 'GET', body) {
    const result = JSON.parse(await auth.requestDetailed(path, method,
      body === undefined ? null : JSON.stringify(body)));
    if (!result.ok) {
      throw new Error([result.status, result.code, result.message].filter(Boolean).join(' '));
    }
    return result.body;
  }
  const statusPath = base + '/generation-status?confirmation_id=' + confirmation + '&context_id=' + context;
  if (!navigator.locks) throw new Error('Browser request locking unavailable; nothing dispatched.');
  return navigator.locks.request(key, async () => {
    if (localStorage.getItem(key)) {
      console.info('This authorized operation was already started. Reading status only.');
      console.info(await request(statusPath));
      return;
    }
    const me = await request('/api/v1/auth/me');
    if (me.user_id !== owner || String(me.role).toLowerCase() !== 'entrepreneur' ||
        String(me.account_status).toUpperCase() !== 'ACTIVE') {
      throw new Error('The signed-in account is not the authorized active project owner.');
    }
    const previous = await request(statusPath);
    if (previous.unresolved || previous.persisted_questions > 0 || previous.reserved_attempts > 0 ||
        previous.attempts?.length > 0 || previous.status !== 'NOT_STARTED') {
      console.info(previous);
      throw new Error('Existing execution or questions need reconciliation; no duplicate generation dispatched.');
    }
    const preview = await request(base + '/execution-preview', 'POST', scope);
    if (!preview.ready_for_consent || preview.manifest_sha256 !== manifestHash ||
        preview.manifest.max_calls !== 8 || preview.manifest.calls.some(c =>
          c.revision !== 51 || c.confirmation_id !== confirmation || c.context_id !== context)) {
      throw new Error('Prepared request binding changed; fresh owner consent is required.');
    }
    const mark = stage => localStorage.setItem(key, JSON.stringify({stage, manifestHash, at: new Date().toISOString()}));
    mark('CONSENT_REQUEST_STARTED');
    try {
      const consent = await request(base + '/execution-consent', 'POST', {...scope,
        manifest_sha256: manifestHash, granted: true,
        request_id: 'e7fc30eb-2309-481b-a8ed-6ae587c5f037'});
      if (!consent.granted || consent.manifest_sha256 !== manifestHash || consent.consent_ids.length !== 8) {
        throw new Error('Exact eight-call consent was not recorded.');
      }
      mark('GENERATION_REQUEST_STARTED');
      console.info('Owner authenticated; eight single-use consents recorded. Starting the authorized generation once.');
      const result = await request(base + '/generate', 'POST', {...scope,
        confirmation_id: confirmation, context_id: context});
      mark('GENERATION_RESPONSE_RECEIVED');
      console.info('Actual generation response:', result);
      console.info('Authoritative persisted status:', await request(statusPath));
      console.info('No approval, selection, publication or additional paid retry was performed by this command.');
      return result;
    } catch (error) {
      mark('STOPPED_RECONCILE_STATUS_NO_RETRY');
      console.error('Stopped; do not repeat the generation request:', error.message);
      try { console.info('Read-only recovery status:', await request(statusPath)); }
      catch (_) { console.info('Status unavailable. Preserve this operation for backend reconciliation.'); }
      throw error;
    }
  });
})();
