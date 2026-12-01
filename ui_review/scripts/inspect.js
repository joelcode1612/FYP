// SiteWise UI review — rendered-UI inspection (read-only).
// Runs against the live dev server at http://127.0.0.1:8090. Public pages load
// as-is; role-gated pages use the repo's established fixture harness
// (tool/session_harness.js) so the real UI code renders with fixture data.
// Nothing in the application source is modified.
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright-core');
const { installHarnessSession } = require(path.join(__dirname, '..', '..', 'fyp_jaspr_web', 'tool', 'session_harness.js'));
const { installReviewFixtures } = require('./review_fixtures.js');

const EXE = 'C:/Users/Lenovo/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe';
const BASE = process.argv[2] || 'http://127.0.0.1:8090';
const OUT = path.join(__dirname, '..', 'shots', 'current');
const METRICS = path.join(__dirname, '..', 'metrics_current.json');
fs.mkdirSync(OUT, { recursive: true });

const ROUTES = [
  // --- public ---
  { g: 'public', r: '/home', n: 'landing' },
  { g: 'public', r: '/login', n: 'login' },
  { g: 'public', r: '/signup', n: 'signup' },
  { g: 'public', r: '/forgot', n: 'forgot' },
  { g: 'public', r: '/reset-password', n: 'reset_password' },
  { g: 'public', r: '/staff/signin', n: 'staff_signin' },
  // --- entrepreneur ---
  { g: 'entrepreneur', r: '/entrepreneur', n: 'ent_dashboard' },
  { g: 'entrepreneur', r: '/entrepreneur/listing', n: 'ent_listing' },
  { g: 'entrepreneur', r: '/entrepreneur/property-detail?id=EP-01051', n: 'ent_property_detail' },
  { g: 'entrepreneur', r: '/entrepreneur/recommendations', n: 'ent_recommendations' },
  { g: 'entrepreneur', r: '/entrepreneur/saved', n: 'ent_saved' },
  { g: 'entrepreneur', r: '/entrepreneur/compare', n: 'ent_compare' },
  { g: 'entrepreneur', r: '/entrepreneur/assessments', n: 'ent_assessments' },
  { g: 'entrepreneur', r: '/entrepreneur/assessments/history', n: 'ent_assessment_history' },
  { g: 'entrepreneur', r: '/entrepreneur/reports', n: 'ent_reports' },
  { g: 'entrepreneur', r: '/entrepreneur/cafe-report', n: 'ent_cafe_report_selector' },
  { g: 'entrepreneur', r: '/entrepreneur/activity-history', n: 'ent_activity_history' },
  { g: 'entrepreneur', r: '/entrepreneur/m2-workflow', n: 'ent_m2_workflow' },
  { g: 'entrepreneur', r: '/entrepreneur/preferences', n: 'ent_preferences' },
  { g: 'entrepreneur', r: '/entrepreneur/explore', n: 'ent_explore' },
  { g: 'entrepreneur', r: '/entrepreneur/profile', n: 'ent_profile' },
  // --- admin ---
  { g: 'admin', r: '/admin', n: 'admin_dashboard' },
  { g: 'admin', r: '/admin/listings', n: 'admin_listings' },
  { g: 'admin', r: '/admin/listing-detail?id=EP-03227', n: 'admin_listing_detail' },
  { g: 'admin', r: '/admin/users', n: 'admin_users' },
  { g: 'admin', r: '/admin/user-detail?id=harness-entrepreneur', n: 'admin_user_detail' },
  { g: 'admin', r: '/admin/agents', n: 'admin_agents' },
  { g: 'admin', r: '/admin/activity', n: 'admin_activity' },
  { g: 'admin', r: '/admin/campaigns', n: 'admin_campaigns' },
  { g: 'admin', r: '/admin/surveys', n: 'admin_surveys' },
  { g: 'admin', r: '/admin/profile', n: 'admin_profile' },
  // --- owner ---
  { g: 'owner', r: '/owner', n: 'owner_dashboard' },
  { g: 'owner', r: '/owner/properties', n: 'owner_properties' },
  { g: 'owner', r: '/owner/add-property', n: 'owner_add_property' },
];

const VIEWPORTS = [
  { n: '1366x768', w: 1366, h: 768 },   // primary review viewport
  { n: '1920x1080', w: 1920, h: 1080 },
  { n: '1440x900', w: 1440, h: 900 },
  { n: '1280x720', w: 1280, h: 720 },
  { n: '1280x650', w: 1280, h: 650 },
  { n: '1024x768', w: 1024, h: 768 },
  { n: '768x1024', w: 768, h: 1024 },
  { n: '390x844', w: 390, h: 844 },
];

function metricsScript() {
  const doc = document.documentElement;
  const vw = window.innerWidth, vh = window.innerHeight;
  const scrollH = Math.max(doc.scrollHeight, document.body.scrollHeight);
  const scrollW = Math.max(doc.scrollWidth, document.body.scrollWidth);

  const rect = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
  };
  const cs = (el, props) => {
    if (!el) return null;
    const s = getComputedStyle(el);
    const o = {};
    for (const p of props) o[p] = s[p];
    return o;
  };

  // Navigation / shell candidates.
  const nav = document.querySelector('aside, .app-sidebar, .sidebar, [class*="sidebar"]');
  const topbar = document.querySelector('.app-topbar, .topbar, header, [class*="topbar"], [class*="navbar"]');
  const main = document.querySelector('main, .app-content, .app-content__inner, [class*="content"]');

  // Typography samples.
  const h1 = document.querySelector('h1');
  const h2 = document.querySelector('h2');
  const p = document.querySelector('main p, .app-content p, p');

  // Card sample: up to 8 elements whose class contains "card" or "panel".
  const cards = [...document.querySelectorAll('[class*="card" i], [class*="panel" i]')]
    .filter((el, i, a) => a.indexOf(el) === i)
    .slice(0, 10)
    .map((el) => ({
      cls: (el.className || '').toString().slice(0, 70),
      ...rect(el),
      padding: getComputedStyle(el).padding,
      fontSize: getComputedStyle(el).fontSize,
    }));

  // Nested scrolling containers (overflow auto/scroll with actual overflow).
  const scrollables = [...document.querySelectorAll('*')]
    .filter((el) => {
      const s = getComputedStyle(el);
      return /(auto|scroll)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 4;
    })
    .slice(0, 12)
    .map((el) => ({
      tag: el.tagName,
      cls: (el.className || '').toString().slice(0, 70),
      clientH: el.clientHeight,
      scrollH: el.scrollHeight,
    }));

  // Section rhythm: direct children of main with margins.
  const sections = [...(main ? main.children : [])].slice(0, 25).map((el) => {
    const s = getComputedStyle(el);
    return {
      tag: el.tagName,
      cls: (el.className || '').toString().slice(0, 60),
      ...rect(el),
      marginTop: s.marginTop, marginBottom: s.marginBottom, padding: s.padding,
    };
  });

  return {
    url: location.pathname + location.search,
    viewport: { w: vw, h: vh, dpr: window.devicePixelRatio },
    doc: { scrollW, scrollH, overflowX: scrollW - vw, overflowY: scrollH - vh },
    htmlFont: getComputedStyle(doc).fontSize,
    bodyFont: getComputedStyle(document.body).fontSize,
    nav: nav ? { cls: (nav.className || '').toString().slice(0, 60), ...rect(nav), ...cs(nav, ['position', 'padding', 'fontSize', 'display']) } : null,
    topbar: topbar ? { cls: (topbar.className || '').toString().slice(0, 60), ...rect(topbar), ...cs(topbar, ['position', 'padding', 'fontSize', 'display']) } : null,
    main: main ? { cls: (main.className || '').toString().slice(0, 60), ...rect(main), ...cs(main, ['maxWidth', 'padding', 'margin', 'display', 'gap']) } : null,
    typography: {
      h1: h1 ? { text: h1.innerText.slice(0, 60), fontSize: getComputedStyle(h1).fontSize, ...rect(h1) } : null,
      h2: h2 ? { text: h2.innerText.slice(0, 60), fontSize: getComputedStyle(h2).fontSize } : null,
      p: p ? { fontSize: getComputedStyle(p).fontSize, lineHeight: getComputedStyle(p).lineHeight } : null,
    },
    cards, scrollables, sections,
  };
}

(async () => {
  const browser = await chromium.launch({ executablePath: EXE, args: ['--no-sandbox'] });
  const results = [];
  for (const vp of VIEWPORTS) {
    const only = process.env.ONLY ? process.env.ONLY.split(',') : null;
    for (const item of ROUTES) {
      if (only && !only.includes(item.n)) continue;
      // Multi-viewport pass only for the key pages unless FULL=1.
      if (vp.n !== '1366x768' && process.env.FULL !== '1' && !['ent_dashboard','ent_recommendations','ent_listing','ent_property_detail','admin_dashboard','login','ent_assessments'].includes(item.n)) continue;

      const ctx = await browser.newContext({ viewport: { width: vp.w, height: vp.h }, deviceScaleFactor: 1 });
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', (e) => errors.push('pageerror: ' + e.message));
      try {
        if (item.g !== 'public') await installHarnessSession(page, { role: item.g });
        if (item.g !== 'public') await installReviewFixtures(page);
        await page.goto(BASE + item.r, { waitUntil: 'networkidle', timeout: 30000 });
        await page.waitForTimeout(vp.n === '1366x768' ? 3500 : 2000);
        const m = await page.evaluate(metricsScript);
        m.errors = [...new Set(errors)].slice(0, 5);
        m.page = item.n;
        m.group = item.g;
        m.viewportName = vp.n;
        results.push(m);
        await page.screenshot({ path: path.join(OUT, `${item.n}_${vp.n}.png`), fullPage: false });
        if (vp.n === '1366x768') {
          await page.screenshot({ path: path.join(OUT, `${item.n}_full.png`), fullPage: true });
        }
        console.log(`ok ${item.n} ${vp.n} doc=${m.doc.scrollW}x${m.doc.scrollH} overY=${m.doc.overflowY} overX=${m.doc.overflowX}`);
      } catch (e) {
        console.log(`ERR ${item.n} ${vp.n}: ${e.message.split('\n')[0]}`);
        results.push({ page: item.n, group: item.g, viewportName: vp.n, error: e.message.split('\n')[0] });
      }
      await ctx.close();
    }
  }
  fs.writeFileSync(METRICS, JSON.stringify(results, null, 1));
  console.log('metrics written:', METRICS);
  await browser.close();
})();
