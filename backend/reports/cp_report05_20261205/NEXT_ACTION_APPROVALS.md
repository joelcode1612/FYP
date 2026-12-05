# Next actionable approval package

Authorization update: owner conditionally approved A/B/C on 5 December 2026. See ABC_APPLICATION_STATUS.md for current application conditions and the host socket blocker. The review scopes below remain separate; they do not require repeat approval when unchanged and their prerequisites pass.

Prepared 5 December 2026. **REVIEW ONLY: no SQL, grant, credential change or paid request has been executed.** Existing target: Final_Location_Analysis on port 5432; integrated application port 8090. Recheck latest confirmed revision before execution; last owner-run evidence is Kota Damansara revision 14.

## Separate infrastructure decisions

| Decision | Exact file | Scope |
| --- | --- | --- |
| A: routing principals | ROUTING_RUNTIME_ACCESS_PROPOSAL.sql | Create the absent NOLOGIN sitewise_e2e privilege group and restricted sitewise_routing_connector, with one membership. Credential assignment and enabling connector LOGIN must be explicitly included in provisioning approval and performed privately. No administrator runtime fallback. |
| B: routing persistence | ../../migrations/proposed/20261129_02_routing_design_candidates.sql | Existing proposal creates candidates (bindings/provenance/review), rules (adopted version-bound policy), events (append-only history), supporting ledger/indexes/trigger/function and conditional sitewise_e2e grants. See CP11_ROUTING_MIGRATION_PROPOSAL.md for dependencies, RLS limitations and rollback. |
| C: CP-QG-13B compatibility | ../../migrations/proposed/20261204_01_additional_qg_execution.sql | Revised existing migration preserves v1 and admits exact v2 consent slots for permanent objectives and authorized additional objectives. It retains authority/currentness checks; no new runtime grants. Companion rollback refuses unsafe rollback once new evidence exists. |

Exact SHA-256 identities are in CURRENT_REVIEW_PACKAGE_HASHES.json. Approval of one item does not approve the others or authorize paid execution, policy adoption, synthetic writes, publication or fielding.

Order: recheck database identity/current schema and trigger bodies; approve A/B/C separately; create privilege group before B's conditional grants; apply approved SQL transactionally; provision password privately; configure ROUTING_DATABASE_URL, ROUTING_EXPECTED_DATABASE and ROUTING_EXPECTED_PORT privately; reload the existing backend. Verify restricted effective role, target, commit/rollback identity reset, table access and owner-scoped API behavior before any cloud request. Do not alter existing EE-01/Explanation reader defaults or RLS policies.

Routing source wiring is implemented: dedicated explicit target, fixed SET LOCAL ROLE, transaction-local actor, privilege refusal and storage preflight before cloud dispatch. Routing API and publication routing reads use it. Runtime acceptance remains BLOCKED until approved provisioning/configuration and real database checks. The proposed routing policies use role-wide table access plus service ownership checks; this is not proof of database-level owner isolation. Deferred security acceptance remains outstanding.

## Cloud execution remains a separate decision

The review plan targets 11 question slots: O01-O05 one each, O06 two, AO01 two and AO03 two. O03 is exploration of price information, not unsupported exact-offer price acceptance. Supporting segment/alternative items do not independently satisfy the primary research construct. Validation must reject redundancy and cannot fabricate a guaranteed accepted count.

Retain the thirteen fixed definitions and their authority restrictions; do not build a reuse subsystem as a prerequisite for this small generation run. None is currently an authorized substitute. QG_REVISED_EXECUTION_PROPOSAL.json records at most two recovery rounds per unfilled slot, 33 provider dispatches overall and 4,000 output tokens per dispatch. Use genuine existing cloud provider execution, not mocked live evidence.

The proposed USD 1 budget is NOT authorized or currently enforced by a campaign-wide monetary reservation mechanism. Estimates and token limits are not a billing guarantee. Authorized spend remains USD 0. Refresh the exact executable manifest after schema acceptance and resolve enforceable spending terms before requesting paid consent. QG consent does not authorize adaptive-routing or Explanation LLM requests.

## Milestone status

100 targeted source tests passed in INTEGRATED_WIRING_SOURCE_TESTS.log. These verify connection/actor wiring and existing pool/EGD/transition mechanics; they are not PostgreSQL migration, browser, cloud or live questionnaire acceptance.

CP11: proposal prepared, application blocked by approval. CP12: investigated; generated/confirmed pool remains zero. CP13-CP16: actual design/adoption/release/measurement/explanation acceptance blocked by that pool and infrastructure. RD-01-RD-14 remain PENDING_PREREQUISITES; no full Stage 4/5 reassignment or report refinement was performed.
