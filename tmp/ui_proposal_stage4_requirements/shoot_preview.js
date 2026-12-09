const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
const path = require('path');
const base = 'file:///' + path.resolve(__dirname).replace(/\\/g, '/') + '/';

const cases = [
  ['design-complete', 'p1-design-completed.png'],
  ['awaiting-adoption', 'p2-awaiting-adoption.png'],
  ['fresh-consent', 'p3-fresh-consent.png'],
  ['policy-adopted', 'p4-policy-adopted.png'],
];

(async () => {
  const b = await chromium.launch();
  const d = await b.newPage({ viewport: { width: 1040, height: 900 }, deviceScaleFactor: 2 });
  await d.goto(base + 'preview.html', { waitUntil: 'networkidle' });
  await d.evaluate(() => document.fonts.ready);
  await d.waitForTimeout(800);

  for (const [value, file] of cases) {
    await d.selectOption('#cond', value);
    await d.waitForTimeout(220);
    await d.locator('.shell').screenshot({ path: path.join(__dirname, file) });
  }

  const m = await b.newPage({ viewport: { width: 390, height: 800 }, deviceScaleFactor: 2 });
  await m.goto(base + 'preview.html', { waitUntil: 'networkidle' });
  await m.evaluate(() => document.fonts.ready);
  await m.waitForTimeout(700);
  await m.selectOption('#cond', 'awaiting-adoption');
  await m.waitForTimeout(220);
  await m.locator('.shell').screenshot({ path: path.join(__dirname, 'p5-mobile-awaiting.png') });

  console.log('desktop', JSON.stringify(await d.evaluate(() => ({
    scrollW: document.documentElement.scrollWidth, clientW: document.documentElement.clientWidth }))));
  console.log('mobile', JSON.stringify(await m.evaluate(() => ({
    scrollW: document.documentElement.scrollWidth, clientW: document.documentElement.clientWidth }))));

  await b.close();
})();
