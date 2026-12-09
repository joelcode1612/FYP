const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1100, height: 900 } });
  await p.goto('file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/ui_proposal_stage4_completion/index.html', { waitUntil: 'networkidle' });
  const out = await p.evaluate(() => {
    const report = [];
    for (const s of document.styleSheets) {
      let n = -1, err = null;
      try { n = s.cssRules.length; } catch (e) { err = String(e).slice(0, 60); }
      report.push({ href: s.href ? s.href.split('/').pop().slice(0, 60) : 'inline', rules: n, err });
    }
    const el = document.querySelector('.s4d-dash__section');
    const cs = getComputedStyle(el);
    return { report, pad: [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft], border: cs.borderTopWidth, radius: cs.borderTopLeftRadius, bg: cs.backgroundColor, margin: cs.marginTop + ' ' + cs.marginBottom };
  });
  console.log(JSON.stringify(out, null, 2));
  await b.close();
})();
