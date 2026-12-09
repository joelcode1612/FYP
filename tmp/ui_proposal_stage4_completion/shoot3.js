const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
const base = 'file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/ui_proposal_stage4_completion/';

(async () => {
  const b = await chromium.launch();

  // Desktop
  const d = await b.newPage({ viewport: { width: 1040, height: 900 }, deviceScaleFactor: 2 });
  for (const f of ['before', 'after']) {
    await d.goto(base + f + '.html', { waitUntil: 'networkidle' });
    await d.evaluate(() => document.fonts.ready);
    await d.waitForTimeout(900);
  }
  await d.goto(base + 'before.html', { waitUntil: 'networkidle' });
  await d.evaluate(() => document.fonts.ready); await d.waitForTimeout(700);
  await d.locator('.s4d').first().screenshot({ path: 'v1-before-desktop.png' });

  await d.goto(base + 'after.html', { waitUntil: 'networkidle' });
  await d.evaluate(() => document.fonts.ready); await d.waitForTimeout(700);
  await d.locator('.s4d').nth(0).screenshot({ path: 'v2-after-desktop.png' });
  await d.locator('.s4d').nth(1).screenshot({ path: 'v3-eight-states-desktop.png' });
  await d.locator('.s4d').nth(2).screenshot({ path: 'v4-expanded-desktop.png' });

  // Mobile
  const m = await b.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  await m.goto(base + 'after.html', { waitUntil: 'networkidle' });
  await m.evaluate(() => document.fonts.ready); await m.waitForTimeout(900);
  await m.locator('.s4d').nth(0).screenshot({ path: 'v5-after-mobile.png' });
  await m.locator('.s4d').nth(1).screenshot({ path: 'v6-eight-states-mobile.png' });

  // overflow + padding checks
  const check = await d.evaluate(() => {
    const out = [];
    document.querySelectorAll('.s4d-dash__section').forEach((c) => {
      const cs = getComputedStyle(c);
      const cr = c.getBoundingClientRect();
      const st = c.querySelector('.s4d-dash__summary-state');
      const sr = st && st.getBoundingClientRect();
      out.push({
        pad: cs.padding,
        overflowRight: sr ? Math.round((sr.right - (cr.right - parseFloat(cs.paddingRight))) * 10) / 10 : null,
      });
    });
    return { out, scrollW: document.documentElement.scrollWidth, clientW: document.documentElement.clientWidth };
  });
  console.log(JSON.stringify(check));

  const mcheck = await m.evaluate(() => ({
    scrollW: document.documentElement.scrollWidth,
    clientW: document.documentElement.clientWidth,
  }));
  console.log('mobile', JSON.stringify(mcheck));

  await b.close();
})();
