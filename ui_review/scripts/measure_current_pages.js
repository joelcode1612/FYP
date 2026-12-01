// Read-only: measures current-app document heights for the pages mirrored in
// the prototype, at the acceptance viewports. Installs the same fixture stack
// as scripts/inspect.js. Touches no application source.
const path = require('node:path');
const { chromium } = require('playwright-core');
const { installHarnessSession } = require(path.join(__dirname, '..', '..', 'fyp_jaspr_web', 'tool', 'session_harness.js'));
const { installReviewFixtures } = require('./review_fixtures.js');

const CHROME = 'C:/Users/Lenovo/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe';
const BASE = 'http://127.0.0.1:8090';

const ROUTES = {
  'dashboard': '/entrepreneur',
  'recommendations': '/entrepreneur/recommendations',
  'listing': '/entrepreneur/listing',
  'property': '/entrepreneur/property-detail?id=EP-01051',
  'assessments': '/entrepreneur/assessments',
  'history': '/entrepreneur/activity-history',
  'admin': '/admin',
  'admin-listings': '/admin/listings',
  'login': '/login',
};
const VIEWPORTS = [[1366, 768], [1280, 650]];

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME });
  const out = {};
  for (const [w, h] of VIEWPORTS) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    await installHarnessSession(ctx);
    await installReviewFixtures(ctx);
    for (const [name, url] of Object.entries(ROUTES)) {
      await page.goto(BASE + url, { waitUntil: 'networkidle' }).catch(() => {});
      await page.waitForTimeout(3500);
      await page.screenshot({ path: path.join(__dirname, '..', 'shots', 'current', 'verify_' + name + '_' + w + 'x' + h + '.png') });
      const m = await page.evaluate(() => ({
        scrollH: document.documentElement.scrollHeight,
        scrollW: document.documentElement.scrollWidth,
        overflowX: document.documentElement.scrollWidth > window.innerWidth,
        vh: window.innerHeight,
      }));
      out[name] = out[name] || {};
      out[name][w + 'x' + h] = m;
      console.log(name.padEnd(18), w + 'x' + h, 'scrollH=', m.scrollH, m.scrollH > h ? '(scrolls)' : '(fits)', m.overflowX ? '[X-OVERFLOW]' : '');
    }
    await ctx.close();
  }
  require('fs').writeFileSync(path.join(__dirname, '..', 'metrics_current_pages.json'), JSON.stringify(out, null, 2));
  await browser.close();
  console.log('done');
})();
