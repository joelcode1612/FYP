# SiteWise — Responsive UI Review & Proposed Layout System

**Scope:** read-only review of `fyp_jaspr_web` (branch `joel`, served at `http://127.0.0.1:8090`).
**Constraint honored:** no application source code was modified. All artifacts of this review live
under `ui_review/` (scripts, metrics, screenshots, prototype). Implementation starts only after
explicit approval.

**Baseline disclosure:** the working tree on `joel` contains pre-existing uncommitted changes made
before this review (e.g. a partial `.sw-dash*` compaction in `web/styles.css`,
`entrepreneur_dashboard_page.dart`, `web/sitewise_admin_compact_v2.css`, backend panorama files,
mobile pages — timestamps 09:26–09:28, before the first review artifact at 10:30). The running dev
server serves those changes; every "current" measurement below therefore reflects the real, live
working tree as served. Nothing in this review touched them.

**Data honesty:** screenshots and metrics were captured from the live app with the repo's own
fixture stack (`fyp_jaspr_web/tool/session_harness.js` + `ui_review/scripts/review_fixtures.js`).
Property titles, photos, evidence figures and catalogue counts are the repo's captured real
fixtures (`test/.data/*`, e.g. EP-01051 with real SHAP/evidence). Assessment, staff and account
records are ILLUSTRATIVE stand-ins, labeled as such in the prototype.

---

## 1. Method & artifacts

| Artifact | Path | Purpose |
|---|---|---|
| Route/viewport inspector | `ui_review/scripts/inspect.js` | read-only capture of rendered DOM geometry, computed CSS, screenshots per route × viewport |
| Fixture layer | `ui_review/scripts/review_fixtures.js` | fixture-auth endpoints on top of the session harness (registered after it; route matcher is last-registered-wins) |
| Page measurement | `ui_review/scripts/measure_current_pages.js` | exact document heights for the 9 prototype-mirrored routes at 1366×768 and 1280×650 |
| Prototype capture | `ui_review/scripts/capture_proposed.js` | screenshots + metrics for the prototype at 8 viewports |
| Current metrics | `ui_review/metrics_current.json`, `metrics_current_pages.json` | raw measured values |
| Proposed metrics | `ui_review/metrics_proposed.json` | raw measured values |
| Screenshots | `ui_review/shots/current/` (incl. `verify_*` pairs), `ui_review/shots/proposed/` | before/after at identical viewports |
| **Prototype** | `ui_review/prototype/sitewise_proposed_ui.html` | navigable proposal incl. `#compare` page with before/after pairs and the acceptance table |

Open the prototype by double-clicking `ui_review/prototype/sitewise_proposed_ui.html`; navigate via
the bottom-left switcher or the URL hash. The `#compare` page embeds the before/after screenshots
and the measurable acceptance criteria.

---

## 2. What the current UI actually does (measured)

Document height (content height where the shell pins `min-height:100vh`) in CSS px:

| Page (fixture state) | @1366×768 | @1280×650 | Behavior |
|---|---|---|---|
| Entrepreneur dashboard (2 assessments) | content **709** — 59 px slack | content **640** — 10 px slack | "fits" only barely; one more row / browser chrome = scroll |
| Recommendations (no results) | 1 130 | 1 125 | filter panel alone ≈ 700 px; results invisible below fold |
| Recommendations (20 results rendered) | **8 022** | — | 20 dense rows stacked below the filter wall |
| Property listing | 768 (doc) | 650 (doc) | only "fits" because data hides in **inner scroll containers** |
| Property details (EP-01051) | **2 886** | 2 881 | long by nature, but full of vertical waste |
| Assessments | 1 049 | 1 112 | master + detail stacked full-width |
| Activity history | 1 496 | 1 496 | 7 stacked panels (selector, summary, filters, coverage, timeline, details) |
| Admin dashboard | **1 788** | 1 788 | everything stacked single-column |
| Admin listings | 1 074 | 1 074 | double filter rows + 60 px table rows |
| Login / auth | 768 (fits) | 763 | OK already; minor tightening only |

Typography/computed facts (1366×768): body 15 px / html 16 px; landing hero h1 56 px; auth h1 42 px;
dashboard title `clamp(24px, 2.6vw, 30px)`; panel titles 18 px; controls 48 px tall; table rows
56–60 px; card padding 16–48 px (`--md`16 / `--lg`24 / `--xl`32 spacing scale); admin workspace is
dark-themed (`.app-shell`), entrepreneur/public light-themed — both identities preserved in the
proposal.

---

## 3. Root-cause diagnosis (why it feels oversized)

These are the mechanisms, in order of impact. Page-specific symptoms map onto them in §4.

**A. `min-height:100vh` shell masks the overflow until it's too late.**
`.app-shell` stretches to the viewport, so `scrollHeight` equals the viewport even when content is
709 px tall in a 768 px window. The page has 0–60 px of slack, then suddenly scrolls — which reads
as "this oversized UI forces me to scroll on simple pages". Fixing A alone is not enough; B–E are
the actual bulk.

**B. Vertical rhythm is one scale too large everywhere.**
Page heads render as 3-row blocks (overline + 24–30 px title + separate description row + action
row ≈ 120–150 px before content starts). Section heads (`panel > h2` 18 px, `.sw-dash-section-head`)
each occupy their own row plus 24–32 px gaps. Cards use `--lg/--xl` padding (24–32 px, some 48 px).
Metric/KPI cards ≈ 100 px for one number. Controls and buttons 48 px. Table rows 56–60 px. Each of
these is individually defensible; stacked, they double the height of every page.

**C. One-dimensional stacking of naturally 2D content.**
Admin dashboard: KPI row → donut → bars → states → types → roles → workload → review table all in
one column (1 788 px). Entrepreneur dashboard: Quick Actions and Recent Assessments stack full-width
though both are narrow lists. Recommendations: 8 filter groups stack vertically into a ~700 px wall
above any result. Property detail: map and its metrics stack, warnings sit expanded inline.

**D. List rows sized like hero cards.**
`.rec-item`-style result rows are ~330 px tall (large photo, wrapped button rows, expanded match
box). 20 rows = 8 022 px. Dense comparison data wants ~170 px rows with one action line.

**E. Nested scroll containers ("fits" while data scrolls in boxes).**
Property listing reports doc height = viewport height while its tables/lists scroll inside
themselves. This is the other half of the user complaint: scrolling is *forced* inside invisible
boxes and data is hidden at the same time.

**F. Type scale inflation relative to data density.**
56/42/30 px display type on pages whose purpose is dense comparison. Display type is right for the
marketing landing page and auth hero; workspace pages need a 22 px page title and 15 px section
titles to give data the space back.

---

## 4. Page-by-page problems, causes, and treatment

| Page | Problems seen (screenshots) | Real cause | Proposed treatment |
|---|---|---|---|
| **Entrepreneur dashboard** | KPI cards tall with icon above label; oversized "Current assessment" featured card duplicating Recent Assessments; Quick Actions & Recent stacked; zero slack at 768 | B+C+A: 3-row page head, ~100 px KPI cards, featured card ≈ 200 px, `--lg` gaps | one-row page head (h1 22 px); 72 px KPI cards (icon+label+value inline); current assessment as a single 84 px row card (thumb, title, stage chip, mini progress, actions); Quick Actions \| Recent Assessments **side by side** |
| **Recommendations** | filter panel ~700 px before any result; result cards ~330 px with wrapped button rows; results land far below the fold (8 022 px total) | B+C+D: stacked filter groups, oversized controls (48 px), card-like rows | compact 2-row filter toolbar (auto-fit 150 px controls, 38 px, labels above) ≈ 200 px; summary strip (count, best match, List/Map) 44 px; dense result rows (152 px photo \| info+chips+one action line \| match column) — first 2 results fully visible @1366×768 |
| **Property listing** | "fits" only via inner scroll; cards oversized; toolbar wraps to 2+ rows | E+B | natural page scroll (no nested traps); 3-up compact cards (132 px photo, 2-line title, facts row with rent/area/score, one action row); single 2-row toolbar |
| **Property details** | 2 886 px; summary card padded like a hero; map and metrics stacked; warnings expanded inline; buttons full-width stacked | B+C | 2-col hero (gallery 60 % \| summary 40 % with 3-col fact grid + stacked CTAs); sticky section tabs (Your business match / Why this area score / What's nearby); map \| measured metrics **side by side**; 5-up business-concept strip; "Before you decide" in collapsed `<details>`; ~1 600 px for the same content |
| **Assessments** | master list and detail stacked (1 049); detail meta rows stacked 4-wide strips with big gaps | C+B | master \| detail two-column (0.8 / 1.5); meta as a 4-cell strip; progress + 5-stage strip + 4 input cells in compact grids; notices inline |
| **Activity history** | 7 panels stacked (1 496); coverage and BCB snapshots dominate; filters 2-col full width | C+B | top row: selector+summary \| filters; coverage & BCB snapshots in **collapsed details**; bottom: timeline \| event details side by side; ~784 px |
| **Admin dashboard** | 1 788 px of stacked KPIs, donuts, bars, tables | C+B | 64 px KPI row; 4-up compact chart row (mini donuts + legends / bar lists); 2-up (accounts \| workload); review table \| recent activity side by side (dark theme kept) |
| **Admin listings** | double filter rows (chips + selects); 56–60 px rows; stats strip full-width | B | one toolbar (search+selects) and one chip row; 44 px table rows keeping **all** columns (Property, Location, Source, Listing status, Verification, Submitted, Actions) |
| **Login / auth** | fine already (fits) | — | same two-column auth; slightly tighter form card; all controls preserved (portal segments, Google, fields, remember-me, reset/signup links) |
| **Landing (marketing)** | long by design (4 945 px) | intentional scroll-story | out of scope for compaction; inherits only the tighter topbar |

---

## 5. Proposed responsive layout system

### 5.1 Principles

1. **Identity preserved.** Archivo, blue/white entrepreneur theme, dark admin workspace
   (`.app-shell` token swap), Material Symbols, pill topbar, 10–16 px radii, geo-wash chips,
   role-specific colors. No generic dashboard template.
2. **Compact rhythm, not smaller type.** Body stays ≥ 14 px; no zoom/scale/root-font tricks.
   Space is recovered from padding, gaps, stacking and row heights.
3. **Columns before scroll.** Anything that is naturally 2D (lists vs actions, map vs metrics,
   timeline vs details, table vs activity) sits in columns at desktop widths.
4. **Natural scrolling for genuinely long content** (Property Details, landing). No nested scroll
   traps; no data hidden to fake a fit.
5. **All content, labels, figures, actions and disclaimers preserved**, including legal/evidence
   caveats and verification states.

### 5.2 Token-level changes (CSS only)

| Token / rule | Current | Proposed |
|---|---|---|
| `--page-gutter` | 32 px (varies) | 24 px → 16 px ≤1024 → 12 px ≤480 |
| section gap (`--lg/--xl` usage, `.stack--sections`) | 24–32 px | 16 px (12 px ≤1024) |
| page head (`.page-head`, `.page-head__title/__desc/__actions`) | 3-row block ≈ 120–150 px | single row ≈ 40–56 px: overline + h1 22 px + inline sub + actions right |
| section head (`.panel > h2`, `.sw-dash-section-head`) | 18–22 px own row + margin | 15 px inline row, count + action link on the same line, 8 px gap |
| card padding (`.card`, `.panel`, `.metric-card`) | 16–48 px | 14 px 18 px |
| KPI card (`.kpi`, `.metric-card`) | ≈ 100 px, stacked content | 72 px, icon + label + value inline |
| controls / buttons (`.btn`, inputs, selects) | 48 px | 38 px (primary 40 px) — WCAG 2.2 AA target ≥ 24 px kept |
| table rows (`.table td`) | 56–60 px | 44 px |
| topbar (`.app-pill`) | 54–58 px + big margin | 56 px pill, 12 px inset |

### 5.3 Component specs (in the prototype)

* **Page-head** — one row: overline (10 px, `--action`), h1 22 px/800, sub 12.5 px muted, actions
  right (`btn--sm`). Collapses to column ≤640 px.
* **KPI row** — 4 × 72 px cards; 2-col ≤1024, 1–2 col ≤640.
* **Current-assessment row card** — 72 px thumb, title + address, stage chip, 160 px mini progress,
  `View Rentals` + `Continue`. Stacks (title first) ≤900 px.
* **Quick Actions \| Recent Assessments** — 0.9 / 1.25 grid; items are 44–56 px rows with icon,
  title+desc, chevron / thumb, chip, mini progress. Single column ≤1024.
* **Filter toolbar** — header row (title + "Results update automatically" + comparison count +
  Clear all) + `auto-fit minmax(150px,1fr)` control grid with 10.5 px labels; extra location
  toggles as pill chips. ~200 px total.
* **Dense recommendation row** — `152 px photo | info (title, meta, 4 metrics, matched-requirement
  chips, one action line) | 190 px match column (rent, area, score, note, explain link)`. Full-row
  `≤1024`, photo-on-top `≤640`.
* **Listing cards** — 3-up (`repeat(3,1fr)`), 132 px photo, 2-line title, status chips, facts row
  (rent / area / score) with top border, action row.
* **Property detail** — crumbs + back chip row; 2-col hero (gallery 1.5 / summary 1 with 3-col fact
  grid, source chips, CTA stack); sticky pill section tabs (48 px); map \| metric-list 1.6 / 1;
  5-up concept strip; warnings in collapsed `details.fold`.
* **Assessments** — master \| detail (0.8 / 1.5); meta-strip 4-cell; stage strip 5-cell
  (done/now/todo); inputs-row 4-cell; danger row kept explicit and last.
* **Activity history** — top 1.1 / 1 (selector+summary \| filters), collapsed coverage/BCB details,
  bottom 1.1 / 1 (timeline \| event details), kept "backend-sourced events only" note.
* **Admin (dark)** — 64 px KPI row; 4-up mini charts (donut 104 px + legend, bar lists); 2-up
  accounts/workload; review table \| recent activity; admin listings single toolbar + one chip row +
  44 px rows in an `overflow-x:auto` `.table-scroll` (never a page-level overflow).

### 5.4 Breakpoints & behavior

| Breakpoint | Behavior |
|---|---|
| ≥ 1600 | band capped 1 360–1 400 px; nothing stretches |
| 1 280 | concept strip 5→3 cols; gutters tighten |
| 1 024 | topbar nav → burger; KPI 2-col; all 2-col content (dash cols, hero, map row, asm cols, hist rows, admin bottom, auth) → 1 col; rec rows lose match column to full-width row |
| 900 (hardening) | wrap all nowrap flex rows (actions, chips, buttons); `select/input { min-width:0 }`; featured row card stacks; `overflow-wrap: break-word` on titles; tables inside `.table-scroll` |
| 768 | charts 1-col; stat strips 2-col; inputs 2-col |
| 640 | page head → column; KPI/cards 2-col; rec rows photo-on-top |
| 480 | single column; stage strip 3-col |

Verified in the prototype at 1920×1080, 1440×900, 1366×768, 1280×720, 1280×650, 1024×768,
768×1024, 640×900, 390×844: **no horizontal page overflow and no crushed text columns on any of the
10 pages** (dashboard, recommendations, listing, property, assessments, history, admin,
admin-listings, login, compare).

### 5.5 Proposed document heights (all 8 required viewports)

| Page | 1920×1080 | 1440×900 | 1366×768 | 1280×720 | 1280×650 | 1024×768 | 768×1024 | 390×844 |
|---|---|---|---|---|---|---|---|---|
| dashboard | fits | fits | **fits (768)** | fits | **fits (650)** | 889 | stacked | stacked |
| recommendations | 1 162 | 1 162 | **1 162** | 1 227 | 1 227 | 1 281 | 1 418 | 2 689 |
| listing | fits | 950 | 950 | 950 | 950 | 1 271 | 1 401 | 2 480 |
| property | 1 582 | 1 598 | **1 598** | 1 679 | 1 679 | 2 499 | 2 653 | 3 200 |
| assessments | fits | fits | **781** | 781 | 781 | 1 088 | 1 217 | 1 871 |
| history | fits | fits | **784** | 816 | 816 | 1 253 | 1 318 | 1 784 |
| admin | fits | 955 | **955** | 955 | 955 | 1 381 | 2 067 | 2 462 |
| admin-listings | fits | fits | **805** | 805 | 805 | 851 | 1 161 | 1 800 |
| login | fits | fits | fits | fits | fits | 973 | fits | 1 007 |

("fits" = document height ≤ viewport; raw numbers in `metrics_proposed.json`.)

---

## 6. Acceptance criteria (measurable)

Full table with before/after screenshots at identical viewports: prototype → **`#compare`**.

1. **Dashboard @1366×768 with 2 assessment records: content ≤ 620 px** (current 709) and still
   fitting **@1280×650 with 3 records** (current slack: 10 px with 2 records).
2. **Recommendations @1366×768: first 2 matching results fully visible without scrolling**;
   filters + 3 rows ≤ 1 300 px (current: 0 results above fold; 8 022 px with 20 rows).
3. **Property details ≤ 1 700 px** (current 2 886) with every section and caveat preserved.
4. **Activity history ≤ 850 px** (current 1 496).
5. **Admin dashboard ≤ 1 000 px** (current 1 788).
6. **No nested scroll traps**: listing/table data scrolls only with the page (tables may scroll
   horizontally inside `.table-scroll` at ≤900 px).
7. **No horizontal overflow at 390 px width** on any route (verified in prototype).
8. **Interaction targets ≥ 36 px** height (controls 38 px, primary 40 px), `:focus-visible`
   outlines kept, body text ≥ 14 px, no zoom/scale/root-font tricks.
9. **Zero content loss**: every label, number, action, verification state and disclaimer present.

---

## 7. Implementation plan (after approval)

All phases are CSS-first. No backend, no mobile/Flutter, no business logic.

**Phase 0 — baseline harness (done).** Keep `ui_review/scripts/*` as the verification tool: run
`inspect.js` + `measure_current_pages.js` before/after each phase and diff against §6.

**Phase 1 — shared chrome & tokens** (`fyp_jaspr_web/web/styles.css`):
`:root` gutters/gaps (`--xs…--xl` usage sites), `.app-pill*` (56 px pill), `.app-content /
.app-content__inner` insets (existing uncommitted comments already point this direction —
coordinate with that in-flight work), `.page-head*` (one-row head, ~line 2460), `.section /
.panel*` heads (inline, ~817), `.card` padding (~745), `.metric-card` (~2527), `.kpi` (~2982),
`.btn` heights (~588), form controls, `.table td` row height (~1715), `.topbar__controls`.
Expected effect: every page −25–35 % height with no layout change.

**Phase 2 — per-page layout** (each is an isolated block; can be merged/reverted per page):

| Page | Primary files | Key selectors / changes |
|---|---|---|
| Entrepreneur dashboard | `web/styles.css` (`.sw-dash*` block) | KPI grid rows 72 px; current-assessment → row card; quick-actions \| recent grid; coordinate with existing uncommitted `.sw-dash` edits |
| Recommendations | `styles.css` `.filters*`, `.rec-item`, `.rec-score` | filter toolbar grid; dense rows; summary strip |
| Property listing | `styles.css` explore/listing classes + `web/admin_listings_v2.css` if shared | 3-up cards; kill inner scroll traps |
| Property details | `styles.css` `.score-card*`, `web/sitewise_*.css`, `web/assessment-workflow.css` | 2-col hero, sticky tabs, map row, `details` folds |
| Assessments | `web/assessment-workflow.css` + `styles.css` | master-detail grid, meta-strip, stage strip |
| Activity history | `styles.css` history/timeline classes | 2-col reflow, collapsed details |
| Admin dashboard | `web/sitewise_admin_compact_v2.css` + `styles.css` (dark `.app-shell`) | 4-up/2-up chart grids, bottom 2-col |
| Admin listings | `web/admin_listings_v2.css`, `sitewise_admin_compact_v2.css` | one toolbar, chip row, 44 px rows |
| Login/auth | `styles.css` auth classes | card padding only |

**Phase 3 — responsive breakpoints** (1600/1280/1024/900/768/640/480) + mobile hardening rules
(nonwrapping flex rows get `flex-wrap`, `select/input{min-width:0}`, titles `overflow-wrap`,
`.table-scroll` wrappers — the only markup touches allowed: an optional `<div class="table-scroll">`
around wide tables and `<details>` around existing warning blocks; both optional, CSS-only
fallbacks exist).

**Phase 4 — accessibility & verification.**
Keep `:focus-visible` outlines; verify chip contrast (teal on `--success-wash`, blue on `--geo-wash`);
tab order unchanged; run the harness; capture the `verify_*` screenshot pairs at 1366×768 and
1280×650; require all §6 thresholds to pass before closing.

**Risks & unknowns.** (a) Real data lengths (longest property titles, 303-result pagination) may
need ellipsis rules on titles — capped at 2 lines. (b) The 360° iframe and evidence images may
change hero height on Property Details; the sticky tabs mitigate. (c) In-flight uncommitted `.sw-dash`
work overlaps Phase 2's dashboard item — land or revert that first. (d) Verification states
("Awaiting review", owner declarations vs government approval) must keep their exact wording.

**Rough effort.** Phase 1: 0.5–1 day. Phase 2: ~1 day per page (9 pages, dashboard + recommendations
first). Phase 3: 0.5 day. Phase 4: 0.5 day. CSS-only rollback per phase via git.

---

## 8. How to review the deliverable

1. Open `ui_review/prototype/sitewise_proposed_ui.html` in a browser (no build step).
2. Walk the pages via the bottom-left switcher; resize the window to see tablet/mobile adaptation.
3. Open `#compare` for before/after screenshots at identical viewports and the acceptance table.
4. Raw evidence: `ui_review/shots/current/verify_*` (before), `ui_review/shots/proposed/*` (after),
   `metrics_current_pages.json` / `metrics_proposed.json` (numbers).

Nothing in `fyp_jaspr_web/`, `backend/` or `fyp_mobile_app/` was modified by this review. Say the
word to start Phase 1, or name any page to rework in the prototype first.
