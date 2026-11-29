(() => {
  'use strict';
  const marker = 'data-sw-rec-hide-assess';
  const controls = 'button,a,[role="button"]';
  const onRecommendations = () => location.pathname.replace(/\/+$/, '') === '/entrepreneur/recommendations';
  const normalize = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  function label(el) {
    const clone = el.cloneNode(true);
    clone.querySelectorAll('svg, .ms, .material-icons, .material-symbols-outlined, [aria-hidden="true"]').forEach(x => x.remove());
    return normalize(clone.textContent) || normalize(el.getAttribute('aria-label'));
  }
  function inResultActions(el) {
    if (el.closest('header, nav, [role="dialog"], dialog')) return false;
    let group = el.parentElement;
    // Match a local action group, never the full recommendation page.
    for (let i = 0; group && i < 4 && group !== document.body; i++, group = group.parentElement) {
      const peers = Array.from(group.querySelectorAll(controls));
      if (peers.length > 10) return false;
      const names = peers.map(label);
      if (names.filter(n => n === 'assess').length === 1 &&
          names.includes('view insight') && names.includes('details') &&
          (names.includes('compare') || names.includes('saved') || names.includes('save'))) return true;
    }
    return false;
  }
  function update() {
    const keep = new Set();
    if (onRecommendations()) {
      for (const el of document.querySelectorAll(controls)) {
        if (label(el) === 'assess' && inResultActions(el)) {
          keep.add(el);
          if (el.getAttribute(marker) !== 'true') el.setAttribute(marker, 'true');
        }
      }
    }
    document.querySelectorAll('[' + marker + ']').forEach(el => {
      if (!keep.has(el)) el.removeAttribute(marker);
    });
  }
  let queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; update(); });
  }
  function init() {
    update();
    new MutationObserver(schedule).observe(document.body, {childList:true, subtree:true, characterData:true, attributes:true, attributeFilter:['aria-label','role']});
    window.addEventListener('popstate', schedule);
    window.addEventListener('pageshow', schedule);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once:true});
  else init();
})();
