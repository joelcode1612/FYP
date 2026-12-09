const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1100, height: 900 } });
  await p.goto('file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/ui_proposal_stage4_completion/index.html', { waitUntil: 'networkidle' });
  const out = await p.evaluate(() => {
    const hits = [];
    for (const sheet of document.styleSheets) {
      let rules;
      try { rules = sheet.cssRules; } catch { continue; }
      const walk = (list) => {
        for (const r of list) {
          if (r.cssRules) { walk(r.cssRules); continue; }
          if (r.selectorText && /s4d-dash__section|(^|,)\s*details\b|(^|,)\s*summary\b/.test(r.selectorText)) {
            hits.push({ sheet: sheet.href ? sheet.href.split('/').pop() : 'inline', sel: r.selectorText, css: r.style.cssText.slice(0, 200) });
          }
        }
      };
      walk(rules);
    }
    const el = document.querySelector('.s4d-dash__section');
    return { hits, computedPadding: getComputedStyle(el).padding, sheets: [...document.styleSheets].map(s => s.href && s.href.split('/').pop()) };
  });
  console.log(JSON.stringify(out, null, 2));
  await b.close();
})();
