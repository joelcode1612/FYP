const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
const path = require('path');
const dir = __dirname;
const ref = 'file:///' + path.resolve('../stage4_final_design/stage4.html').replace(/\\/g, '/');

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1521, height: 695 }, deviceScaleFactor: 1 });
  await p.goto(ref, { waitUntil: 'networkidle' });
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(500);
  await p.selectOption('#scenario', 'completed');
  await p.waitForTimeout(200);
  await p.screenshot({ path: path.join(dir, 'ref-desktop.png') });

  const html = `<!doctype html><meta charset="utf-8"><style>
    body{margin:0;background:#111;font:13px system-ui;color:#eee;padding:12px}
    h2{font-size:14px;margin:0 0 8px;font-weight:600}
    .pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}
    figure{margin:0;min-width:0}
    img{width:100%;height:auto;display:block;border:1px solid #444}
  </style><div class="pair">
    <figure><h2>Approved reference — 1521 x 695, completed condition</h2><img src="ref-desktop.png"></figure>
    <figure><h2>Implemented app — authenticated, same 1521 x 695 viewport</h2><img src="app-desktop.png"></figure>
  </div>`;
  require('fs').writeFileSync(path.join(dir, 'compare.html'), html);

  const c = await b.newPage({ viewport: { width: 1521, height: 760 }, deviceScaleFactor: 1 });
  await c.goto('file:///' + path.join(dir, 'compare.html').replace(/\\/g, '/'), { waitUntil: 'networkidle' });
  await c.waitForTimeout(300);
  await c.screenshot({ path: path.join(dir, 'side-by-side.png'), fullPage: true });
  console.log('wrote ref-desktop.png and side-by-side.png');
  await b.close();
})();
