const path = 'C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright';
const { chromium } = require(path);
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 924, height: 900 }, deviceScaleFactor: 2 });
  for (const name of ['before', 'after']) {
    await page.goto('file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/a07_preview/' + name + '.html');
    await page.waitForTimeout(300);
    const el = await page.$('body');
    await el.screenshot({ path: name + '.png' });
    console.log(name, 'ok');
  }
  await browser.close();
})();
