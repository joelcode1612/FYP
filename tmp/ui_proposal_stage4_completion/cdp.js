const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1100, height: 900 } });
  await p.goto('file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/ui_proposal_stage4_completion/index.html', { waitUntil: 'networkidle' });
  const cdp = await p.context().newCDPSession(p);
  await cdp.send('DOM.enable');
  await cdp.send('CSS.enable');
  const { root } = await cdp.send('DOM.getDocument', { depth: -1 });
  const { nodeId } = await cdp.send('DOM.querySelector', { nodeId: root.nodeId, selector: '.s4d-dash__section' });
  const m = await cdp.send('CSS.getMatchedStylesForNode', { nodeId });
  const rows = [];
  for (const entry of m.matchedCSSRules) {
    const sel = entry.rule.selectorList.text;
    for (const prop of entry.rule.style.cssProperties) {
      if (/^padding/.test(prop.name) && prop.value) rows.push({ sel, name: prop.name, value: prop.value, important: prop.important, sheet: entry.rule.origin });
    }
  }
  console.log(JSON.stringify(rows, null, 2));
  await b.close();
})();
