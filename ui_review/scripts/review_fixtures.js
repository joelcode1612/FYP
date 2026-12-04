// Review fixtures for the SiteWise UI investigation (read-only task).
//
// The repo's tool/session_harness.js serves the catalogue and the captured
// recommendation payloads, but not the assessment endpoints — so the dashboard,
// assessments list and history render their failure branches and cannot be
// reviewed. This module adds those endpoints on top of the harness, using the
// exact response shapes parsed in lib/features/assessment/data/assessment_api.dart.
//
// ILLUSTRATIVE DATA: assessment records, saved rows and preferences below are
// representative stand-ins (the account's real records are behind Supabase auth).
// Catalogue rows, evidence and recommendation payloads come from the repo's
// captured real fixtures (test/.data/*).
const fs = require('node:fs');
const path = require('node:path');

const DATA = path.join(__dirname, '..', '..', 'test', '.data');
const catalogRows = JSON.parse(
  fs.readFileSync(path.join(DATA, 'jaspr_catalog_fixture.json'), 'utf8'),
).rows;
const evidenceCaptured = JSON.parse(
  fs.readFileSync(path.join(DATA, 'evidence_captured_fixture.json'), 'utf8'),
);

const heroRow = catalogRows.find((r) => r.id === 'EP-01051') || catalogRows[0];
const heroRow2 = catalogRows.find((r) => r.id === 'EP-01058') || catalogRows[1];

function stages(current, completedKeys) {
  const defs = [
    ['select_property', 1, 'Select property'],
    ['business_requirements', 2, 'Business requirements'],
    ['location_evidence', 3, 'Location evidence'],
    ['ai_explanation', 4, 'AI explanation'],
    ['assessment_report', 5, 'Assessment report'],
  ];
  return defs.map(([key, number, title]) => ({
    key,
    number,
    title,
    status: completedKeys.includes(key) ? 'complete' : number === current ? 'current' : 'incomplete',
    completed_at: completedKeys.includes(key) ? '2026-11-28T09:24:00Z' : null,
    unavailable_reason: null,
  }));
}

// Two representative records: one in progress, one completed with report —
// matching the "two assessment records" the dashboard should show.
const recordInProgress = {
  assessment_id: 'ASMT-DEMO-01',
  property_id: heroRow.id,
  status: 'in_progress',
  current_stage: 3,
  current_stage_key: 'location_evidence',
  completed_stages: 2,
  total_stages: 5,
  progress_percent: 40,
  report_available: false,
  respondent_count: null,
  response_count: null,
  external_source_count: null,
  requirements: {
    property_type: 'Shop lot',
    business_type: 'Café',
    monthly_rental_min: 1500,
    monthly_rental_max: 3500,
    min_size_sqft: 800,
    max_size_sqft: 1600,
    target_market: 'Students & young professionals',
    preferred_areas: ['George Town', 'Bayan Lepas'],
    seating_model: 'Casual dine-in',
  },
  requirements_version: 1,
  stages: stages(3, ['select_property', 'business_requirements']),
  capabilities: {
    model: { available: true, reason: null, model_version: 'Expanded64_v2' },
    explanation: { available: true, reason: null, model_version: 'Expanded64_v2' },
    report: { available: true, reason: null, model_version: null },
  },
  next_action: { kind: 'continue', stage_key: 'location_evidence', label: 'Continue assessment', reason: null },
  property: heroRow,
  created_at: '2026-11-26T02:10:00Z',
  updated_at: '2026-11-28T09:24:00Z',
};

const recordCompleted = {
  assessment_id: 'ASMT-DEMO-02',
  property_id: heroRow2.id,
  status: 'completed',
  current_stage: 5,
  current_stage_key: 'assessment_report',
  completed_stages: 5,
  total_stages: 5,
  progress_percent: 100,
  report_available: true,
  respondent_count: 12,
  response_count: 9,
  external_source_count: 3,
  requirements: {
    property_type: 'Shop lot',
    business_type: 'Bakery',
    monthly_rental_min: 2000,
    monthly_rental_max: 4500,
    min_size_sqft: 900,
    max_size_sqft: 2000,
    target_market: 'Families',
    preferred_areas: ['Tanjung Bungah'],
    seating_model: 'Grab-and-go',
  },
  requirements_version: 1,
  stages: stages(5, ['select_property', 'business_requirements', 'location_evidence', 'ai_explanation', 'assessment_report']),
  capabilities: {
    model: { available: true, reason: null, model_version: 'Expanded64_v2' },
    explanation: { available: true, reason: null, model_version: 'Expanded64_v2' },
    report: { available: true, reason: null, model_version: null },
  },
  next_action: { kind: 'view_report', stage_key: 'assessment_report', label: 'View report', reason: null },
  property: heroRow2,
  created_at: '2026-11-10T01:30:00Z',
  updated_at: '2026-11-21T08:00:00Z',
};

const historyEnvelope = {
  data: [recordInProgress, recordCompleted],
  meta: { total: 2, reports_total: 1 },
};

const savedEnvelope = {
  saved: [
    { favorite_id: 'FAV-01', property_ref: heroRow.id, created_at: '2026-11-27T03:00:00Z' },
    { favorite_id: 'FAV-02', property_ref: heroRow2.id, created_at: '2026-11-22T03:00:00Z' },
    { favorite_id: 'FAV-03', property_ref: 'EP-01062', created_at: '2026-11-20T03:00:00Z' },
  ],
  unresolved: [],
};

const preferencesEnvelope = {
  saved: true,
  updated_at: '2026-11-26T02:10:00Z',
  preferences: {
    property_type: 'Shop lot',
    business_type: 'Café',
    monthly_rental_min: 1500,
    monthly_rental_max: 3500,
    min_size_sqft: 800,
    max_size_sqft: 1600,
    target_market: 'Students & young professionals',
    preferred_areas: ['George Town', 'Bayan Lepas'],
    requirements: ['High foot traffic', 'Near public transport'],
    seating_model: 'Casual dine-in',
  },
};

/**
 * Register review fixtures on a page that already has installHarnessSession().
 * Playwright matches the LAST registered route first, so these specific
 * handlers win over the harness's broad `/api/**` handler.
 */
async function installReviewFixtures(page) {
  const json = (route, body) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      headers: { 'Access-Control-Allow-Origin': '*' },
      body: JSON.stringify(body),
    });

  await page.route('**/api/v1/catalog/properties/count', (r) => json(r, { meta: { total: catalogRows.length } }));

  await page.route('**/api/v1/assessments/me/current', (r) => json(r, { assessment: recordInProgress }));

  await page.route('**/api/v1/assessments/me*', (r) => {
    const url = new URL(r.request().url());
    if (url.pathname.endsWith('/current')) return json(r, { assessment: recordInProgress });
    return json(r, historyEnvelope);
  });

  await page.route('**/api/v1/assessments/by-property/*', (r) => json(r, { assessment: recordInProgress }));

  // Property detail: the real backend answers the catalogue detail BARE (see
  // tool/probe_property_detail_nearby.js) and the evidence from a captured
  // payload for real property EP-01051.
  await page.route(`**/api/v1/catalog/properties/${heroRow.id}/evidence`, (r) => json(r, evidenceCaptured));
  await page.route(`**/api/v1/catalog/properties/${heroRow.id}`, (r) => json(r, heroRow));

  await page.route('**/api/v1/saved-properties/me', (r) => json(r, savedEnvelope));
  await page.route('**/api/v1/preferences/me', (r) => json(r, preferencesEnvelope));
  await page.route('**/api/v1/catalog/property-types', (r) =>
    json(r, {
      data: [
        { value: 'Shop lot', total: 412 },
        { value: 'Retail lot', total: 188 },
        { value: 'Office lot', total: 96 },
        { value: 'Food court lot', total: 54 },
      ],
    }),
  );
  // The 360 panorama read is optional chrome on the detail page.
  await page.route('**/api/v1/360/**', (r) =>
    json(r, { available: false, reason: 'No published panorama for this property.' }),
  );

  // ---- Administrator workspace (illustrative staff records) -----------------
  // Shapes mirror lib/features/administration/data/admin_api.dart and the
  // dashboard page's `_analytics` key list.
  const agentRow = (i, name, email, status) => ({
    user_id: `AGENT-${i}`,
    full_name: name,
    email,
    phone_number: `+60 12-345 678${i}`,
    role: 'agent',
    account_status: status,
    company_name: i % 2 ? 'SiteWise Inspections Sdn Bhd' : '',
    company_id: i % 2 ? 'CO-1' : null,
    created_at: '2026-09-0' + ((i % 8) + 1) + 'T02:00:00Z',
    invitation_status: 'accepted',
    invitation_id: `INV-${i}`,
    agent_profile: { verification_badge: i % 3 === 0 ? 'senior' : 'standard' },
    assigned_properties: [
      { id: 'EP-01051', name: 'Uptown Damansara Corner Mezzanine Shop Office to Let', status: 'pending_review' },
    ],
  });

  const agents = [
    agentRow(1, 'Aina Rahman', 'aina@jaspr.local', 'active'),
    agentRow(2, 'Daniel Tan', 'daniel@jaspr.local', 'active'),
    agentRow(3, 'Mei Ling Ong', 'meiling@jaspr.local', 'pending'),
    agentRow(4, 'Ravi Kumar', 'ravi@jaspr.local', 'active'),
    agentRow(5, 'Farah Idris', 'farah@jaspr.local', 'suspended'),
  ];

  const invitations = [
    {
      invitation_id: 'INV-101', invited_role: 'agent', invited_email: 'newagent@jaspr.local',
      invitation_status: 'pending', created_at: '2026-11-25T02:00:00Z', sent_at: '2026-11-25T02:01:00Z',
      expires_at: '2026-12-02T02:01:00Z', invited_by_user_id: 'harness-admin', invited_user_id: '', accepted_at: null,
    },
    {
      invitation_id: 'INV-102', invited_role: 'owner', invited_email: 'owner2@jaspr.local',
      invitation_status: 'accepted', created_at: '2026-11-18T02:00:00Z', sent_at: '2026-11-18T02:01:00Z',
      expires_at: '2026-11-25T02:01:00Z', invited_by_user_id: 'harness-admin', invited_user_id: 'OWNER-9', accepted_at: '2026-11-19T07:00:00Z',
    },
  ];

  const auditRows = [
    {
      action: 'role_change', affected_email: 'aina@jaspr.local', affected_user_id: 'AGENT-1',
      performed_by_email: 'admin@jaspr.local', created_at: '2026-11-30T01:12:00Z',
      previous_role: 'entrepreneur', new_role: 'agent', previous_status: null, new_status: null, details: null,
    },
    {
      action: 'status_change', affected_email: 'farah@jaspr.local', affected_user_id: 'AGENT-5',
      performed_by_email: 'admin@jaspr.local', created_at: '2026-11-29T09:40:00Z',
      previous_role: null, new_role: null, previous_status: 'active', new_status: 'suspended', details: { reason: 'Missed two inspections' },
    },
    {
      action: 'invitation_sent', affected_email: 'newagent@jaspr.local', affected_user_id: '',
      performed_by_email: 'admin@jaspr.local', created_at: '2026-11-25T02:01:00Z',
      previous_role: null, new_role: 'agent', previous_status: null, new_status: null, details: null,
    },
  ];

  const staffDashboard = {
    total_properties: 955,
    published: 612,
    pending_reviews: 23,
    registered_users: 486,
    verification: {
      not_submitted: 240, pending: 40, under_review: 18,
      verified: 612, information_requested: 31, rejected: 14,
    },
    states: {
      Selangor: 117, 'Pulau Pinang': 93, Johor: 83, 'W.P. Kuala Lumpur': 58,
      Perak: 44, 'Negeri Sembilan': 31, Melaka: 27, Kedah: 19,
    },
    types: { 'Shop lot': 412, 'Retail lot': 188, 'Office lot': 96, 'Food court lot': 54 },
    roles: { entrepreneur: 300, owner: 120, agent: 40, admin: 6, unknown: 20 },
    workload_available: true,
    workload: [
      { name: 'Aina Rahman', requested: 3, ongoing: 2, needs_correction: 1, pending_review: 2, completed: 18 },
      { name: 'Daniel Tan', requested: 1, ongoing: 3, needs_correction: 0, pending_review: 1, completed: 22 },
      { name: 'Ravi Kumar', requested: 2, ongoing: 1, needs_correction: 2, pending_review: 0, completed: 15 },
      { name: 'Farah Idris', requested: 0, ongoing: 0, needs_correction: 0, pending_review: 1, completed: 9 },
    ],
    reviews: [
      { id: 'EP-01051', name: 'Uptown Damansara Corner Mezzanine Shop Office to Let', city: 'Petaling Jaya', state: 'Selangor', agent: 'Aina Rahman', status: 'under_review' },
      { id: 'EP-01058', name: '1st Floor shop office for rent at Taipan USJ 10', city: 'Subang Jaya', state: 'Selangor', agent: 'Unassigned', status: 'pending' },
      { id: 'EP-01062', name: 'Ground Floor Shop High Visibility Juru Shop Lot', city: 'Juru', state: 'Pulau Pinang', agent: 'Daniel Tan', status: 'pending' },
    ],
  };

  await page.route('**/api/v1/staff/dashboard', (r) => json(r, staffDashboard));
  await page.route('**/api/v1/staff/audit', (r) => json(r, auditRows));
  await page.route('**/api/v1/staff/audit/security', (r) =>
    json(r, {
      administrative: { available: true, events: [] },
      authentication: { available: true, events: [] },
      mfa: { available: true, events: [] },
      events: [],
    }),
  );
  await page.route('**/api/v1/staff/agents', (r) => json(r, agents));
  await page.route('**/api/v1/staff/invitations', (r) => json(r, invitations));
  await page.route('**/api/v1/staff/summary', (r) =>
    json(r, { total_agents: 5, active_agents: 3, pending_agents: 1, suspended_agents: 1, open_invitations: 1, invitations: 2, companies: 1 }),
  );
  await page.route('**/api/v1/staff/companies', (r) =>
    json(r, [{ company_id: 'CO-1', company_name: 'SiteWise Inspections Sdn Bhd', created_at: '2026-08-01T00:00:00Z' }]),
  );
  await page.route('**/api/v1/staff/overview', (r) =>
    json(r, {
      agents,
      companies: [{ company_id: 'CO-1', company_name: 'SiteWise Inspections Sdn Bhd', created_at: '2026-08-01T00:00:00Z' }],
      invitations,
      summary: { total_agents: 5, active_agents: 3, pending_agents: 1, suspended_agents: 1, open_invitations: 1, invitations: 2, companies: 1 },
    }),
  );
  await page.route('**/api/v1/staff/change-requests', (r) => json(r, []));
  await page.route('**/api/v1/staff/assignments', (r) => json(r, []));
  await page.route('**/api/v1/staff/owners', (r) => json(r, []));
  await page.route('**/api/v1/staff/listings/**', (r) => json(r, { ok: true, data: [] }));
}

module.exports = { installReviewFixtures, recordInProgress, recordCompleted, historyEnvelope };
