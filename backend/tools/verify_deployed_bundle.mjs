// Verify the *deployed* frontend bundle, not the source tree.
//
// Three questions, because "the source is correct" answers none of them:
//   1. Are the bytes the server sends the bytes the build produced?
//   2. Does that bundle actually execute in a browser without errors?
//   3. Does the served bundle carry the new Stage 3 copy?
//
// A signed-in Stage 3 walk-through still needs an owner session; that is
// reported as NOT_COVERED rather than implied. Everything here is measured.
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { chromium } from 'playwright';

const ROOT = 'C:/Users/HP/OneDrive/Desktop/sport-marketplace/FYP';
const BUILD = join(ROOT, 'fyp_jaspr_web/build/jaspr/main.client.dart.js');
const DIST = join(ROOT, 'backend/var/e2e/frontend/main.client.dart.js');
const OUT_DIR = join(ROOT, 'deliverables/objective_cardinality_9_20261129');
const BASE = 'http://127.0.0.1:8093';

// Copy that exists only in this change. If the deployed bundle is stale, these
// are absent -- which is exactly the failure a source-only review cannot see.
const NEW_COPY = [
  'since your last approval',
  'Generation passes',
  'No · budget spent',
  'fixed (permanent, not proposed here) + ',
  'out of a maximum of ',
  ' applies to the additional group only.',
];

const sha = (buf) => createHash('sha256').update(buf).digest('hex');

const checks = [];
function check(name, ok, evidence) {
  checks.push({ check: name, ok: !!ok, evidence });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}`);
  if (!ok) console.log('      ' + JSON.stringify(evidence).slice(0, 500));
}

const built = readFileSync(BUILD);
const onDisk = readFileSync(DIST);

const response = await fetch(`${BASE}/main.client.dart.js`);
const served = Buffer.from(await response.arrayBuffer());

check('the server returns the bundle', response.status === 200,
  { status: response.status, bytes: served.length });
check('the served bundle is byte-identical to the build output',
  sha(served) === sha(built),
  { served: sha(served).slice(0, 16), built: sha(built).slice(0, 16) });
check('the deployed directory is byte-identical to the build output',
  sha(onDisk) === sha(built),
  { dist: sha(onDisk).slice(0, 16), built: sha(built).slice(0, 16) });

// dart2js escapes non-ASCII in string literals ("\xb7" for the middot), so the
// raw bytes never contain the copy as written. Normalise the escapes before
// searching, otherwise a correctly built bundle looks stale.
const servedText = served.toString('utf8')
  .replace(/\\x([0-9a-fA-F]{2})/g, (_, h) => String.fromCharCode(parseInt(h, 16)));
for (const phrase of NEW_COPY) {
  check(`the served bundle carries: "${phrase}"`, servedText.includes(phrase),
    { present: servedText.includes(phrase) });
}

// The obsolete wording must be gone from the deployed bundle: a stale string is
// how an operator ends up told to "confirm a new revision" again.
check('the retired attempt-limit wording is absent from the served bundle',
  !servedText.includes('three passes used'),
  { absent: !servedText.includes('three passes used') });

const browser = await chromium.launch();
const page = await browser.newPage();
const consoleErrors = [];
const failedRequests = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('requestfailed', (r) => failedRequests.push(`${r.url()} ${r.failure()?.errorText}`));

let booted = false;
let bodyText = '';
try {
  await page.goto(BASE + '/', { waitUntil: 'networkidle', timeout: 45000 });
  await page.waitForTimeout(2500);
  bodyText = (await page.evaluate(() => document.body.innerText)) || '';
  booted = bodyText.trim().length > 0;
} catch (error) {
  consoleErrors.push(`navigation: ${error.message}`);
}

check('the deployed bundle boots in Chromium', booted,
  { charactersRendered: bodyText.trim().length });
check('no uncaught console errors on load', consoleErrors.length === 0,
  { consoleErrors: consoleErrors.slice(0, 5) });
check('no failed asset requests on load', failedRequests.length === 0,
  { failedRequests: failedRequests.slice(0, 5) });

const title = await page.title();
check('the page identifies the application', /sitewise/i.test(title), { title });

await browser.close();

const report = {
  generated_at: new Date().toISOString(),
  base: BASE,
  build: { path: BUILD, bytes: built.length, sha256: sha(built) },
  served: { bytes: served.length, sha256: sha(served) },
  new_copy_expected: NEW_COPY,
  browser: { engine: 'chromium (playwright)', rendered_characters: bodyText.trim().length },
  not_covered: [
    'A signed-in Stage 3 walk-through: the panel requires an owner session, and ' +
    'no session was minted for the browser. The panel contract is covered by the ' +
    'API evidence and by the presence of its copy in the served bundle.',
  ],
  checks,
  passed: checks.every((c) => c.ok),
};
mkdirSync(OUT_DIR, { recursive: true });
writeFileSync(join(OUT_DIR, 'DEPLOYED_BUNDLE.json'), JSON.stringify(report, null, 2));
console.log(`\nevidence: ${join(OUT_DIR, 'DEPLOYED_BUNDLE.json')}`);
console.log(`checks  : ${checks.filter((c) => c.ok).length}/${checks.length} passed`);
process.exit(report.passed ? 0 : 1);
