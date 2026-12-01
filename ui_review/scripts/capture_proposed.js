// Captures proposed-UI prototype at the same viewports as the current-state
// review shots, and records document/viewport metrics for the acceptance table.
// The prototype page-switcher is hidden in screenshots so before/after pairs
// are visually comparable.
const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');

const CHROME = 'C:/Users/Lenovo/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe';
const ROOT = 'C:/Users/Lenovo/AndroidStudioProjects/FYP/ui_review';
const PROTO = 'file:///' + ROOT + '/prototype/sitewise_proposed_ui.html';

const PAGES = ['dashboard','recommendations','listing','property','assessments','history','admin','admin-listings','login'];
const VIEWPORTS = [[1920,1080],[1440,900],[1366,768],[1280,720],[1280,650],[1024,768],[768,1024],[390,844]];

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME });
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const metrics = {};

  const hideSwitcher = async (hide) =>
    page.evaluate((h) => { document.getElementById('switcher').style.display = h ? 'none' : ''; }, hide);

  for (const p of PAGES) {
    await page.goto(PROTO + '#' + p);
    await page.waitForTimeout(350);
    metrics[p] = {};
    for (const [w, h] of VIEWPORTS) {
      await page.setViewportSize({ width: w, height: h });
      await page.waitForTimeout(200);
      const m = await page.evaluate(() => ({
        vw: window.innerWidth, vh: window.innerHeight,
        docH: document.documentElement.scrollHeight,
        docW: document.documentElement.scrollWidth,
        overflowX: document.documentElement.scrollWidth > window.innerWidth,
      }));
      metrics[p][w + 'x' + h] = { ...m, scrolls: m.docH > h };
    }
    // viewport screenshots at the two acceptance viewports (before/after pairs)
    for (const [w, h] of [[1366, 768], [1280, 650]]) {
      await page.setViewportSize({ width: w, height: h });
      await page.waitForTimeout(250);
      await hideSwitcher(true);
      await page.screenshot({ path: path.join(ROOT, 'shots', 'proposed', `${p}_${w}x${h}.png`) });
      await hideSwitcher(false);
    }
    // full-page screenshot at 1366x768
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.waitForTimeout(250);
    await hideSwitcher(true);
    await page.screenshot({ path: path.join(ROOT, 'shots', 'proposed', `${p}_full.png`), fullPage: true });
    await hideSwitcher(false);
    console.log(p, 'doc@1366x768 =', metrics[p]['1366x768'].docH);
  }

  // tablet & mobile adaptations of the key pages
  for (const p of ['dashboard', 'recommendations', 'property', 'admin']) {
    for (const [w, h] of [[768, 1024], [390, 844]]) {
      await page.setViewportSize({ width: w, height: h });
      await page.goto(PROTO + '#' + p);
      await page.waitForTimeout(300);
      await hideSwitcher(true);
      await page.screenshot({ path: path.join(ROOT, 'shots', 'proposed', `${p}_${w}x${h}.png`) });
      await hideSwitcher(false);
    }
  }

  fs.writeFileSync(path.join(ROOT, 'metrics_proposed.json'), JSON.stringify(metrics, null, 2));
  await browser.close();
  console.log('done');
})();
