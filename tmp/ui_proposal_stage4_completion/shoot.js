const path = 'C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright';
const { chromium } = require(path);

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({
    viewport: { width: 1100, height: 900 },
    deviceScaleFactor: 2,
  });
  const url = 'file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/ui_proposal_stage4_completion/index.html';
  await page.goto(url, { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(1200);

  const shots = [
    ['.pv-grid', '01-before-after.png'],
    ['.pv-grid + .pv-note', null],
  ];

  await page.locator('.pv-grid').screenshot({ path: '01-before-after.png' });

  // The mixed-progress block is the second .s4d group inside the page.
  const sections = page.locator('.s4d');
  await sections.nth(2).screenshot({ path: '02-mixed-progress.png' });

  await page.locator('.pv-states').screenshot({ path: '03-state-vocabulary.png' });

  await page.locator('.s4d').nth(3).screenshot({ path: '04-expanded-sync.png' });

  await page.screenshot({ path: '05-full-page.png', fullPage: true });

  const h = await page.evaluate(() => document.body.scrollHeight);
  console.log('full height', h);
  await browser.close();
})();
