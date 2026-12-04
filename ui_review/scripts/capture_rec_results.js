// One-off: capture the Recommendation page with results rendered
// (selecting a filter triggers POST /api/v1/recommendations/search, which the
// harness serves from the repo's captured real payload).
const path = require('node:path');
const { chromium } = require('playwright-core');
const { installHarnessSession } = require(path.join(__dirname, '..', '..', 'fyp_jaspr_web', 'tool', 'session_harness.js'));
const { installReviewFixtures } = require('./review_fixtures.js');

const EXE = 'C:/Users/Lenovo/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe';
const OUT = path.join(__dirname, '..', 'shots', 'current');
const BASE = 'http://127.0.0.1:8090';

(async () => {
  const browser = await chromium.launch({ executablePath: EXE, args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  await installHarnessSession(page, { role: 'entrepreneur' });
  await installReviewFixtures(page);
  await page.goto(BASE + '/entrepreneur/recommendations', { waitUntil: 'networkidle', timeout: 30000 });
  await page.waitForTimeout(2500);
  // Select "Selangor" in the State filter — dynamic filtering, no code change.
  const state = page.locator('select').first();
  await state.selectOption({ label: 'Selangor' }).catch(() => {});
  await page.waitForTimeout(3500);
  await page.screenshot({ path: path.join(OUT, 'ent_recommendations_results_1366x768.png'), fullPage: true });
  await page.screenshot({ path: path.join(OUT, 'ent_recommendations_results_vp_1366x768.png') });
  const m = await page.evaluate(() => ({
    docH: document.documentElement.scrollHeight,
    texts: [...document.querySelectorAll('h3, h2')].slice(0, 12).map((e) => e.textContent.trim().slice(0, 60)),
  }));
  console.log('rec results docH', m.docH, JSON.stringify(m.texts));
  await browser.close();
})();
