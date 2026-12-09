const { chromium } = require('C:/Users/Lenovo/AppData/Local/npm-cache/_npx/2f89ca0291f0290a/node_modules/playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1100, height: 900 } });
  await p.goto('file:///C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/ui_proposal_stage4_completion/index.html', { waitUntil: 'networkidle' });
  const out = await p.evaluate(() => {
    const res = [];
    const cards = [...document.querySelectorAll('.s4d-dash__section')];
    cards.slice(0, 6).forEach((c, i) => {
      const s = c.querySelector('summary');
      const st = c.querySelector('.s4d-dash__summary-state');
      const cs = getComputedStyle(c), ss = getComputedStyle(s), sts = st && getComputedStyle(st);
      const r = (e) => e ? e.getBoundingClientRect() : null;
      const cr = r(c), sr = r(s), str = r(st);
      res.push({
        i,
        card: [Math.round(cr.left), Math.round(cr.right), Math.round(cr.width)],
        cardPad: cs.paddingLeft + '/' + cs.paddingRight,
        cardOverflow: cs.overflow,
        summary: [Math.round(sr.left), Math.round(sr.right), Math.round(sr.width)],
        summaryDisplay: ss.display,
        summaryOverflow: ss.overflow,
        state: str && [Math.round(str.left), Math.round(str.right), Math.round(str.width)],
        stateRightOverflow: str && sts ? Math.round(str.right - (cr.right - parseFloat(cs.paddingRight))) : null,
      });
    });
    return res;
  });
  console.log(JSON.stringify(out, null, 2));
  await b.close();
})();
