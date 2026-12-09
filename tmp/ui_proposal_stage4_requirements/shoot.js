const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
const path = require('path');
const base = 'file:///' + path.resolve(__dirname).replace(/\\/g, '/') + '/';

(async () => {
  const b = await chromium.launch();

  const d = await b.newPage({ viewport: { width: 1000, height: 1000 }, deviceScaleFactor: 2 });
  for (const f of ['before', 'proposal', 'scopes']) {
    await d.goto(base + f + '.html', { waitUntil: 'networkidle' });
    await d.evaluate(() => document.fonts.ready);
    await d.waitForTimeout(800);
  }

  // 1 — before, the contradiction
  await d.goto(base + 'before.html', { waitUntil: 'networkidle' });
  await d.evaluate(() => document.fonts.ready); await d.waitForTimeout(600);
  await d.locator('.pv-page').screenshot({ path: path.join(__dirname, 'r1-before-contradiction.png') });

  // 2 — after, current results reused
  await d.goto(base + 'proposal.html', { waitUntil: 'networkidle' });
  await d.evaluate(() => document.fonts.ready); await d.waitForTimeout(600);
  const blocks = d.locator('.pv-page > *');
  await d.locator('.pv-page').screenshot({ path: path.join(__dirname, 'r2-after-full.png') });
  // first panel pair only: heading + sub + wrap
  const firstWrap = d.locator('.pv-wrap').nth(0);
  await firstWrap.screenshot({ path: path.join(__dirname, 'r2b-after-completed.png') });
  const secondWrap = d.locator('.pv-wrap').nth(1);
  await secondWrap.screenshot({ path: path.join(__dirname, 'r3-after-pending-adoption.png') });

  // 3 — scopes page
  await d.goto(base + 'scopes.html', { waitUntil: 'networkidle' });
  await d.evaluate(() => document.fonts.ready); await d.waitForTimeout(600);
  await d.locator('.pv-page').screenshot({ path: path.join(__dirname, 'r4-scopes-full.png') });
  await d.locator('.pv-cols').nth(0).screenshot({ path: path.join(__dirname, 'r5-fix04-read-status.png') });
  await d.locator('.pv-tbl').screenshot({ path: path.join(__dirname, 'r6-fix02-scopes.png') });
  await d.locator('.pv-cols').nth(1).screenshot({ path: path.join(__dirname, 'r7-fix05-independence.png') });

  // Mobile
  const m = await b.newPage({ viewport: { width: 390, height: 900 }, deviceScaleFactor: 2 });
  await m.goto(base + 'proposal.html', { waitUntil: 'networkidle' });
  await m.evaluate(() => document.fonts.ready); await m.waitForTimeout(700);
  await m.locator('.pv-wrap').nth(0).screenshot({ path: path.join(__dirname, 'r8-after-mobile.png') });

  const check = await m.evaluate(() => ({
    scrollW: document.documentElement.scrollWidth,
    clientW: document.documentElement.clientWidth,
  }));
  console.log('mobile', JSON.stringify(check));
  const dcheck = await d.evaluate(() => ({
    scrollW: document.documentElement.scrollWidth,
    clientW: document.documentElement.clientWidth,
  }));
  console.log('desktop', JSON.stringify(dcheck));

  await b.close();
})();
