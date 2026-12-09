const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 390, height: 900 }, deviceScaleFactor: 2 });
  await page.goto('file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/a07_preview/after.html');
  await page.waitForTimeout(300);
  await (await page.$('body')).screenshot({ path: 'after-narrow.png' });
  console.log('narrow ok');
  await browser.close();
})();
