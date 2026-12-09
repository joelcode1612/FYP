const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
const path = require('path');
const base = 'file:///' + path.resolve(__dirname).replace(/\\/g, '/') + '/';
const out = (f) => path.join(__dirname, f);

async function sectionClip(page) {
  return await page.evaluate(() => {
    const a = document.getElementById('section-routing').getBoundingClientRect();
    const b = document.getElementById('section-policy').getBoundingClientRect();
    const top = a.top + window.scrollY;
    const bottom = b.bottom + window.scrollY;
    return { x: Math.max(0, a.left - 10), y: Math.max(0, top - 10), width: a.width + 20, height: bottom - top + 20 };
  });
}

(async () => {
  const b = await chromium.launch();

  // ---- full page, headline state
  const d = await b.newPage({ viewport: { width: 1280, height: 1000 }, deviceScaleFactor: 1.5 });
  await d.goto(base + 'stage4.html', { waitUntil: 'networkidle' });
  await d.evaluate(() => document.fonts.ready);
  await d.waitForTimeout(600);
  await d.selectOption('#scenario', 'completed');
  await d.waitForTimeout(300);
  await d.screenshot({ path: out('d1-completed-full.png'), fullPage: true });

  // ---- held: right rail shows Continue disabled
  await d.selectOption('#scenario', 'held');
  await d.waitForTimeout(250);
  await d.locator('aside.panel.sticky').screenshot({ path: out('d7-held-rail.png') });

  // ---- section crops at higher dpi
  const s = await b.newPage({ viewport: { width: 1280, height: 1000 }, deviceScaleFactor: 2 });
  await s.goto(base + 'stage4.html', { waitUntil: 'networkidle' });
  await s.evaluate(() => document.fonts.ready);
  await s.waitForTimeout(600);

  const cases = [
    ['completed', 'd2-sections-completed.png'],
    ['review', 'd3-sections-awaiting-adoption.png'],
    ['new', 'd4-sections-fresh-consent.png'],
    ['prepared', 'd5-sections-prepared.png'],
    ['details', 'd6-sections-details-unavailable.png'],
    ['failed', 'd8-sections-failed.png'],
    ['outdated', 'd9-sections-outdated.png'],
  ];
  for (const [key, file] of cases) {
    await s.selectOption('#scenario', key);
    await s.waitForTimeout(260);
    const clip = await sectionClip(s);
    await s.screenshot({ path: out(file), clip, fullPage: true });
  }

  const size = await s.evaluate(() => ({
    scrollW: document.documentElement.scrollWidth,
    clientW: document.documentElement.clientWidth,
  }));
  console.log('layout', JSON.stringify(size));
  await b.close();
})();
