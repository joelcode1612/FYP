/* Mark existing Jaspr DOM nodes for scoped CSS. Never replace DOM, values or handlers. */
(() => {
  'use strict';
  const prefix = 'data-sw-assessment-';
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const txt = el => norm(el && el.textContent);
  const marked = new Set();
  const mark = (el, name) => { if (el) { if (!el.hasAttribute(prefix + name)) el.setAttribute(prefix + name, ''); marked.add(el); } return el; };
  function clearMarks() { for (const e of marked) for (const a of Array.from(e.attributes)) if (a.name.startsWith(prefix)) e.removeAttribute(a.name); marked.clear(); }
  const controls = 'button,a,[role="button"]';
  const headings = 'h1,h2,h3,h4,h5,h6,[role="heading"]';
  const candidates = 'h1,h2,h3,h4,h5,h6,p,span,div,small,strong,label,button,a,[role="heading"],[role="button"]';
  const find = (scope, test) => {
    if (!scope) return null;
    const matches = Array.from(scope.querySelectorAll(candidates)).filter(e => test(txt(e)));
    return matches.find(e => !matches.some(child => child !== e && e.contains(child))) || null;
  };
  const exact = (scope, s) => find(scope, t => t.toLowerCase() === s.toLowerCase());
  function common(a, b) {
    if (!a || !b) return null;
    for (let p = a; p && p !== document.body; p = p.parentElement) if (p.contains(b)) return p;
    return null;
  }
  function branch(parent, child) {
    if (!parent || !child || parent === child || !parent.contains(child)) return null;
    while (child.parentElement && child.parentElement !== parent) child = child.parentElement;
    return child.parentElement === parent ? child : null;
  }
  const control = e => e && (e.closest(controls) || null);
  const heading = e => e && (e.closest(headings) || e);
  const closestContaining = (el, test, limit = 10) => {
    for (let p = el && el.parentElement, i = 0; p && p !== document.body && i < limit; p = p.parentElement, i++) if (test(p)) return p;
    return null;
  };
  let queued = false;
  function update() {
    queued = false;
    const route = (location.pathname + location.hash).toLowerCase();
    if (!route.includes('entrepreneur') || !route.includes('assessment') || route.includes('assessment-history')) {
      clearMarks();
      return;
    }
    const title = heading(exact(document, 'Location assessment'));
    const progressTitle = heading(exact(document, 'Assessment progress'));
    const panelTitle = heading(find(document, t => /^Business declaration(?:\s*\(M2 research questionnaire\))?$/i.test(t)));
    if (!title || !progressTitle) { clearMarks(); return; }
    const sectionTitle = heading(exact(document, 'Business preferences'));
    const navTitle = heading(find(document, t => /^Questions\s*\(\d+\)$/i.test(t)));
    const progress = closestContaining(progressTitle, p => /Select property/i.test(txt(p)) && /Questionnaire preview/i.test(txt(p)));
    const panel = panelTitle && navTitle ? common(panelTitle, navTitle) : null;
    const root = common(title, panel || progress || progressTitle);
    if (!root || root === document.documentElement) { clearMarks(); return; }
    // Clear only nodes marked by this patch, not all descendants.
    clearMarks();
    mark(root, 'root'); mark(title, 'title'); mark(progressTitle, 'progress-title');
    if (progress && progress !== root) {
      mark(progress, 'progress');
      const steps = ['Select property','Business preferences','Business review and research goals','Question review','Questionnaire preview'];
      const labels = steps.map(s => exact(progress,s)).filter(Boolean);
      labels.forEach(e => mark(e,'step-label'));
      const stepRow = labels.length === 5 ? common(labels[0],labels[4]) : null;
      if (stepRow && stepRow !== progress) mark(stepRow,'steps');
    }
    const back = control(exact(root, 'Back to assessments'));
    const history = control(exact(root, 'Assessment History'));
    const property = control(exact(root, 'Property detail'));
    const header = common(title, back);
    if (header && header !== root && (!progress || !header.contains(progress))) mark(header, 'header');
    const actions = common(back, property || history);
    if (actions && actions !== root && actions !== header && !actions.contains(title)) mark(actions,'actions');
    if (!panel || panel === root || !navTitle) return;
    mark(panel, 'panel'); mark(panelTitle,'panel-title');
    // Business preferences also appears in the progress stepper. Style only the section heading.
    const actualSection = Array.from(root.querySelectorAll(headings)).find(e => txt(e) === 'Business preferences' && (!progress || !progress.contains(e)));
    mark(actualSection || (sectionTitle && (!progress || !progress.contains(sectionTitle)) ? sectionTitle : null),'section-title');
    mark(navTitle,'nav-title');
    const position = find(panel, t => /^Question\s+\d+\s+of\s+\d+$/i.test(t));
    const previous = control(exact(panel,'Previous'));
    const next = control(find(panel,t => /^(?:Next question|Next|Review answers|Review questions|Continue|Finish questionnaire)$/i.test(t)));
    const qAnchor = position || previous || next;
    const layout = common(navTitle,qAnchor);
    const nav = branch(layout,navTitle), question = branch(layout,qAnchor);
    // Only apply a two-column grid when two separate existing branches are proven.
    if (layout && layout !== panel && nav && question && nav !== question && layout.children.length === 2) {
      mark(layout,'layout'); mark(nav,'nav'); mark(question,'question');
    } else if (nav && question && nav !== question && layout && layout !== root) {
      mark(nav,'nav'); mark(question,'question');
    }
    mark(position,'position');
    mark(control(exact(panel,'Pause for now')),'pause');
    if (!question || question === nav) return;
    const codePattern = /^M\d+V\d+-\d+$/i;
    const code = find(question,t => codePattern.test(t)); mark(code,'code');
    let qTitle = Array.from(question.querySelectorAll(headings)).find(e => {
      const t = txt(e); return t.length >= 12 && !codePattern.test(t) && !/^Question\s+\d+\s+of/i.test(t);
    });
    if (!qTitle) qTitle = find(question,t => t.length >= 20 && t.endsWith('?'));
    mark(qTitle,'question-title');
    // Native radio/checkbox labels and explicitly semantic custom choice controls only.
    question.querySelectorAll('input[type="radio"],input[type="checkbox"]').forEach(input => {
      let row = input.closest('label,[role="radio"],[role="checkbox"]');
      if (!row && input.labels && input.labels.length) row = input.labels[0];
      if (!row && input.parentElement && txt(input.parentElement) && input.parentElement.querySelectorAll('input').length === 1) row = input.parentElement;
      if (row && question.contains(row)) mark(row,'option');
    });
    question.querySelectorAll('[role="radio"],[role="checkbox"]').forEach(e => {
      if (!e.closest('['+prefix+'option]')) mark(e,'option');
    });
    if (previous && next && question.contains(previous) && question.contains(next)) {
      const footer = common(previous,next);
      if (footer && footer !== question) mark(footer,'footer');
      mark(previous,'previous'); mark(next,'next');
    } else {mark(previous,'previous'); mark(next,'next');}
    if (nav) {
      const codes = Array.from(nav.querySelectorAll(candidates)).filter(e => codePattern.test(txt(e)) && !Array.from(e.children).some(c => codePattern.test(txt(c))));
      const rows = Array.from(new Set(codes.map(e => control(e) || e.closest('[role="listitem"],li') || e.parentElement).filter(e => e && e !== nav && nav.contains(e))));
      rows.forEach(e => mark(e,'nav-item'));
      if (rows.length > 1) {
        const list = common(rows[0],rows[rows.length-1]);
        if (list && list !== nav && !list.contains(navTitle)) mark(list,'nav-list');
      }
    }
    const statusPattern = /^(?:M2 status:.*|Draft up to date|Progress is saved to your account|\d+ of \d+ required answered.*|No action taken yet in this session\.)$/i;
    [progress,panel].filter(Boolean).forEach(scope => Array.from(scope.querySelectorAll(candidates)).filter(e => statusPattern.test(txt(e)) && !Array.from(e.children).some(c => statusPattern.test(txt(c)))).forEach(e => mark(e,'status')));
  }
  function schedule() { if (!queued) { queued = true; requestAnimationFrame(update); } }
  function start() {
    schedule();
    new MutationObserver(schedule).observe(document.body,{childList:true,subtree:true,characterData:true});
    window.addEventListener('popstate',schedule); window.addEventListener('hashchange',schedule);
    document.addEventListener('change',schedule,true);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded',start,{once:true}); else start();
})();
