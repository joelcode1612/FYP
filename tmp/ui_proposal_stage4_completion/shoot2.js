const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1040, height: 900 }, deviceScaleFactor: 2 });
  await p.goto('file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/ui_proposal_stage4_completion/index.html', { waitUntil: 'networkidle' });
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(1500);

  const grid = p.locator('.pv-grid');
  await grid.nth(0).screenshot({ path: '01-before-after.png' });
  await grid.nth(1).screenshot({ path: '02-padding-decision.png' });
  await p.locator('.s4d').nth(4).screenshot({ path: '03-mixed-progress.png' });
  await p.locator('.pv-states').screenshot({ path: '04-state-vocabulary.png' });
  await p.locator('.s4d').nth(6).screenshot({ path: '05-expanded-sync.png' });
  await p.screenshot({ path: '06-full-page.png', fullPage: true });

  // verify no horizontal overflow anywhere
  const ov = await p.evaluate(() => {
    const bad = [];
    document.querySelectorAll('.s4d-dash__section').forEach((c) => {
      const cr = c.getBoundingClientRect();
      const st = c.querySelector('.s4d-dash__summary-state');
      if (!st) return;
      const sr = st.getBoundingClientRect();
      if (sr.right > cr.right + 0.5 || sr.left < cr.left - 0.5) bad.push({ right: sr.right - cr.right, left: cr.left - sr.left });
    });
    return { bad, scrollW: document.documentElement.scrollWidth, clientW: document.documentElement.clientWidth };
  });
  console.log(JSON.stringify(ov));
  await b.close();
})();
