-- =============================================================================
--  M2V3.sql
--  Standalone migration: M2V3_RESTORED instrument registration
--                        + 14 associated item definitions
-- =============================================================================
--  Source database : Final_Location_Analysis @ localhost:5432 (PostgreSQL 18)
--  Extraction mode : read-only session (default_transaction_read_only = on)
--                    SELECT only; no INSERT/UPDATE/DELETE/DDL on the source
-- -----------------------------------------------------------------------------
--  Parent row  public.m2_instrument_versions  (1 row)
--    id             : 0ec2dd5f-384c-5aae-a3ee-d83bbc885358
--    code           : M2V3_RESTORED
--    version_tag    : M2V3-RESTORED-06c074e10dc6
--    approval_state : AUTHORIZED
--    schema_digest  : 2fc19f3af04c454286b31b36c9b7fae7c86aa2c08ec1b8698e5840030d218c30
--    created_at     : 2026-12-01 17:16:02.342681+08  (rendered here as 09:16:02+00)
--
--  Child rows  public.m2_item_versions  (14 rows, original sort_order preserved)
--    12 diagnostic questions : F1 F2 F3 F4 F5 | A1 A2 A3 A4 A5 A6 | D1
--     2 supplemental records : V3_DETAILS, V3_SETUP  (COMPOSITE / OPTIONAL)
--
--  Content fingerprint (md5 over ordered item projection) :
--    2e6bab8dad6019808c978b54f304497a
-- -----------------------------------------------------------------------------
--  GUARANTEES
--    * Transactional  : single BEGIN ... COMMIT; any failed assertion rolls back
--                       the whole import, leaving the destination unchanged.
--    * Rerunnable     : INSERT ... ON CONFLICT (id) DO NOTHING. A second run
--                       inserts nothing and still passes verification.
--    * Conflict-aware : preflight aborts on natural-key or content divergence
--                       instead of silently overwriting an existing definition.
--    * Self-verifying : post-import SELECTs plus a fingerprint assertion.
--    * Non-invasive   : creates no schema, table, trigger, policy, grant,
--                       default instrument, assessment or marketplace link.
--
--  USAGE
--    psql -v ON_ERROR_STOP=1 -d <destination_database> -f M2V3.sql
--    (role needs INSERT on both tables; superuser or BYPASSRLS if RLS enforced)
--
--  ENCODING
--    File is UTF-8 without BOM. client_encoding is forced to UTF8 below.
--    Two option labels are stored DOUBLE-ENCODED in the source
--    ("CafÃ©" instead of "Café", "RM10â€“19.99" instead of "RM10–19.99").
--    They are reproduced byte-for-byte on purpose. Do not normalise them here;
--    that would change option codes already referenced by stored answers.
-- =============================================================================

BEGIN;

SET LOCAL client_encoding = 'UTF8';
SET LOCAL standard_conforming_strings = on;
SET LOCAL TimeZone = 'UTC';
SET LOCAL DateStyle = 'ISO, YMD';

-- =============================================================================
--  SECTION 1 - PREFLIGHT: dependency and privilege checks (fail fast)
-- =============================================================================
DO $m2v3_preflight$
DECLARE
    v_missing text := '';
BEGIN
    -- 1.1 Required relations
    IF to_regclass('public.m2_instrument_versions') IS NULL THEN
        v_missing := v_missing || ' public.m2_instrument_versions';
    END IF;
    IF to_regclass('public.m2_item_versions') IS NULL THEN
        v_missing := v_missing || ' public.m2_item_versions';
    END IF;
    IF v_missing <> '' THEN
        RAISE EXCEPTION 'M2V3_DEPENDENCY_MISSING: required relation(s) not found:%', v_missing
            USING HINT = 'Provision the destination schema (canonical schema.sql) before importing.';
    END IF;

    -- 1.2 Required columns
    IF (SELECT count(*) FROM information_schema.columns
         WHERE table_schema = 'public' AND table_name = 'm2_instrument_versions'
           AND column_name IN ('id','code','version_tag','approval_state','schema_digest','created_at')) <> 6 THEN
        RAISE EXCEPTION 'M2V3_DEPENDENCY_MISSING: public.m2_instrument_versions lacks one of (id, code, version_tag, approval_state, schema_digest, created_at)';
    END IF;
    IF (SELECT count(*) FROM information_schema.columns
         WHERE table_schema = 'public' AND table_name = 'm2_item_versions'
           AND column_name IN ('id','instrument_id','item_key','question_text','requiredness','answer_kind','option_values','allowed_states','lifecycle','sort_order')) <> 10 THEN
        RAISE EXCEPTION 'M2V3_DEPENDENCY_MISSING: public.m2_item_versions lacks one of (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order)';
    END IF;

    -- 1.3 Trigger dependencies
    --     cp12.write_barrier() reads cp12.operations on every write. If the
    --     trigger exists but the table does not, each INSERT raises 42P01.
    IF EXISTS (SELECT 1 FROM pg_trigger
                WHERE tgrelid = 'public.m2_item_versions'::regclass
                  AND tgname = 'cp12_barrier' AND NOT tgisinternal)
       AND to_regclass('cp12.operations') IS NULL THEN
        RAISE EXCEPTION 'M2V3_DEPENDENCY_MISSING: trigger cp12_barrier is attached but cp12.operations is absent; every INSERT would fail with 42P01.'
            USING HINT = 'Create the cp12 schema (cp12.operations) before import, or import into a database built from the canonical schema.';
    END IF;

    --     m2_bcb_freeze_definition() consults public.m2_assessments.
    IF EXISTS (SELECT 1 FROM pg_trigger
                WHERE tgrelid = 'public.m2_item_versions'::regclass
                  AND tgname = 'm2_bcb_item_version' AND NOT tgisinternal)
       AND to_regclass('public.m2_assessments') IS NULL THEN
        RAISE EXCEPTION 'M2V3_DEPENDENCY_MISSING: trigger m2_bcb_item_version is attached but public.m2_assessments is absent.'
            USING HINT = 'Provision public.m2_assessments (or drop the orphan trigger) before import.';
    END IF;

    -- 1.4 Foreign-key presence (non-blocking: data is ordered parent-first)
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'm2_item_versions_instrument_id_fkey'
                      AND conrelid = 'public.m2_item_versions'::regclass) THEN
        RAISE WARNING 'M2V3_FK_ABSENT: m2_item_versions_instrument_id_fkey not found; referential integrity will not be enforced by the destination.';
    END IF;

    -- 1.5 RLS advisory (non-blocking: superuser / BYPASSRLS roles are unaffected)
    IF (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.m2_item_versions'::regclass)
       AND NOT EXISTS (SELECT 1 FROM pg_roles
                        WHERE rolname = current_user AND (rolsuper OR rolbypassrls)) THEN
        RAISE WARNING 'M2V3_RLS_ENABLED: RLS is active and current_user "%" has no BYPASSRLS. INSERT will be rejected unless an INSERT policy exists for this role.', current_user;
    END IF;

    RAISE NOTICE 'M2V3_PREFLIGHT_OK: destination objects and trigger dependencies satisfied.';
END
$m2v3_preflight$;

-- =============================================================================
--  SECTION 2 - CONFLICT DETECTION (no silent overwrite)
-- =============================================================================
DO $m2v3_conflict$
DECLARE
    v_id      constant uuid := '0ec2dd5f-384c-5aae-a3ee-d83bbc885358';
    v_code    constant text := 'M2V3_RESTORED';
    v_tag     constant text := 'M2V3-RESTORED-06c074e10dc6';
    v_digest  constant text := '2fc19f3af04c454286b31b36c9b7fae7c86aa2c08ec1b8698e5840030d218c30';
    v_state   constant text := 'AUTHORIZED';
    v_issues  text[] := ARRAY[]::text[];
    r         record;
BEGIN
    -- 2.1 Natural key (code, version_tag) bound to a different UUID
    FOR r IN SELECT id, code, version_tag, approval_state, schema_digest
               FROM public.m2_instrument_versions
              WHERE code = v_code AND version_tag = v_tag
    LOOP
        IF r.id <> v_id THEN
            v_issues := v_issues || format(
                'instrument (%s, %s) already bound to id %s, expected %s', r.code, r.version_tag, r.id, v_id);
        ELSIF r.schema_digest <> v_digest THEN
            v_issues := v_issues || format(
                'instrument %s schema_digest differs: existing %s, expected %s', r.id, r.schema_digest, v_digest);
        ELSIF r.approval_state <> v_state THEN
            v_issues := v_issues || format(
                'instrument %s approval_state differs: existing %s, expected %s', r.id, r.approval_state, v_state);
        END IF;
    END LOOP;

    -- 2.2 Natural key (instrument_id, item_key) bound to a different UUID
    FOR r IN
        SELECT e.item_key, e.id AS expected_id, x.id AS actual_id
          FROM (VALUES
                ('F1',        '9e463d39-ab23-5a71-821a-7c2d89263280'::uuid),
                ('F2',        '129aac29-33be-518e-9435-37430f681249'::uuid),
                ('F3',        'd7f2ab05-2a35-5e0f-a32e-2fcd1d136f00'::uuid),
                ('F4',        '8240910a-b39f-532d-a16a-be9c210688d3'::uuid),
                ('F5',        'b5787aff-fe34-5223-816b-bf0afebb27c2'::uuid),
                ('A1',        '7153d66f-7424-5ec1-b79a-f9e938603a67'::uuid),
                ('A2',        '6e629d16-27c7-518b-97e9-c49068d72bc9'::uuid),
                ('A3',        'bef81c98-b65d-5c16-aa0a-9ac1eb165c87'::uuid),
                ('A4',        '0171f6af-9bf9-50bb-8e03-5fe1369ddc20'::uuid),
                ('A5',        'b1c33b1e-eb8d-5c2d-bef4-c905cfee99fc'::uuid),
                ('A6',        'ddf6990a-4106-5e33-806b-45d602371142'::uuid),
                ('D1',        'aaeafadc-3080-5da0-a537-07f1ae4be040'::uuid),
                ('V3_DETAILS','81af6432-1748-5710-8463-75ce3dcddf15'::uuid),
                ('V3_SETUP',  'ff3d336a-c8c8-5bab-88ee-c4d3e9f07761'::uuid)
               ) AS e(item_key, id)
          JOIN public.m2_item_versions x
            ON x.instrument_id = v_id AND x.item_key = e.item_key
         WHERE x.id <> e.id
    LOOP
        v_issues := v_issues || format(
            'item %s already bound to id %s, expected %s', r.item_key, r.actual_id, r.expected_id);
    END LOOP;

    IF array_length(v_issues, 1) > 0 THEN
        RAISE EXCEPTION 'M2V3_CONFLICT: destination already holds divergent M2V3_RESTORED data:%',
            E'\n  - ' || array_to_string(v_issues, E'\n  - ')
            USING HINT = 'Resolve the divergence manually. This script never overwrites an existing definition.';
    END IF;

    RAISE NOTICE 'M2V3_CONFLICT_CHECK_OK: no divergent registration or item rows present.';
END
$m2v3_conflict$;

-- =============================================================================
--  SECTION 3 - DATA: parent row first, then all 14 child rows
-- =============================================================================
INSERT INTO public.m2_instrument_versions (id, code, version_tag, approval_state, schema_digest, created_at) VALUES ('0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'M2V3_RESTORED', 'M2V3-RESTORED-06c074e10dc6', 'AUTHORIZED', '2fc19f3af04c454286b31b36c9b7fae7c86aa2c08ec1b8698e5840030d218c30', '2026-12-01 09:16:02.342681+00'::timestamptz) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('9e463d39-ab23-5a71-821a-7c2d89263280'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'F1', 'Which statement best describes your business experience?', 'REQUIRED', 'SINGLE', '{"options": [{"code": "First F&B business", "label": "First F&B business"}, {"code": "Previous F&B experience", "label": "Previous F&B experience"}, {"code": "Expanding an existing F&B business", "label": "Expanding an existing F&B business"}, {"code": "Experience outside F&B", "label": "Experience outside F&B"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 1) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('129aac29-33be-518e-9435-37430f681249'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'F2', 'What type of F&B business are you planning?', 'REQUIRED', 'SINGLE', '{"options": [{"code": "CafÃ©", "label": "CafÃ©"}, {"code": "Restaurant", "label": "Restaurant"}, {"code": "Fast food", "label": "Fast food"}, {"code": "Bakery, dessert or beverage shop", "label": "Bakery, dessert or beverage shop"}, {"code": "Not decided", "label": "Not decided"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 2) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('d7f2ab05-2a35-5e0f-a32e-2fcd1d136f00'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'F3', 'Who is your main intended customer group?', 'REQUIRED', 'SINGLE', '{"options": [{"code": "Nearby residents", "label": "Nearby residents"}, {"code": "Office workers", "label": "Office workers"}, {"code": "Students", "label": "Students"}, {"code": "Families", "label": "Families"}, {"code": "Visitors", "label": "Visitors"}, {"code": "Not sure", "label": "Not sure"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 3) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('8240910a-b39f-532d-a16a-be9c210688d3'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'F4', 'How much do you expect each customer to spend per visit?', 'REQUIRED', 'SINGLE', '{"options": [{"code": "Below RM10", "label": "Below RM10"}, {"code": "RM10â€“19.99", "label": "RM10â€“19.99"}, {"code": "RM20â€“29.99", "label": "RM20â€“29.99"}, {"code": "RM30â€“49.99", "label": "RM30â€“49.99"}, {"code": "RM50 and above", "label": "RM50 and above"}, {"code": "Not decided", "label": "Not decided"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 4) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('b5787aff-fe34-5223-816b-bf0afebb27c2'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'F5', 'Which preparations have you completed?', 'REQUIRED', 'MULTI', '{"options": [{"code": "Customer demand research", "label": "Customer demand research"}, {"code": "Competitor analysis", "label": "Competitor analysis"}, {"code": "Financial planning", "label": "Financial planning"}, {"code": "Pricing research", "label": "Pricing research"}, {"code": "Site inspection", "label": "Site inspection"}, {"code": "None yet", "label": "None yet"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81", "exclusive": ["None yet"]}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 5) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('7153d66f-7424-5ec1-b79a-f9e938603a67'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'A1', 'Is your stated rental limit flexible?', 'CONDITIONAL', 'SINGLE', '{"options": [{"code": "Strict limit", "label": "Strict limit"}, {"code": "Flexible, but not assessed", "label": "Flexible, but not assessed"}, {"code": "Flexible with financial plan", "label": "Flexible with financial plan"}, {"code": "Not sure", "label": "Not sure"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 6) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('6e629d16-27c7-518b-97e9-c49068d72bc9'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'A2', 'What is the main factor holding back your business concept decision?', 'CONDITIONAL', 'SINGLE', '{"options": [{"code": "Customer demand", "label": "Customer demand"}, {"code": "Competition", "label": "Competition"}, {"code": "Investment cost", "label": "Investment cost"}, {"code": "Not sure", "label": "Not sure"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 7) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('bef81c98-b65d-5c16-aa0a-9ac1eb165c87'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'A3', 'How do you intend to differentiate your business from nearby F&B outlets?', 'CONDITIONAL', 'SINGLE', '{"options": [{"code": "Price", "label": "Price"}, {"code": "Distinct products", "label": "Distinct products"}, {"code": "Experience or convenience", "label": "Experience or convenience"}, {"code": "No clear strategy yet", "label": "No clear strategy yet"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 8) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('b1c33b1e-eb8d-5c2d-bef4-c905cfee99fc'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'A5', 'How do you expect most customers to reach this property?', 'CONDITIONAL', 'SINGLE', '{"options": [{"code": "Walking", "label": "Walking"}, {"code": "Public transport", "label": "Public transport"}, {"code": "Private vehicle", "label": "Private vehicle"}, {"code": "Delivery only", "label": "Delivery only"}, {"code": "Not sure", "label": "Not sure"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 9) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('0171f6af-9bf9-50bb-8e03-5fe1369ddc20'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'A4', 'What evidence supports demand among your intended customers at this property?', 'CONDITIONAL', 'SINGLE', '{"options": [{"code": "Direct customer feedback", "label": "Direct customer feedback"}, {"code": "Comparable outlet observations", "label": "Comparable outlet observations"}, {"code": "Personal expectation only", "label": "Personal expectation only"}, {"code": "No evidence yet", "label": "No evidence yet"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 10) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('ddf6990a-4106-5e33-806b-45d602371142'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'A6', 'What supports your intended spending range?', 'CONDITIONAL', 'SINGLE', '{"options": [{"code": "Local customer feedback", "label": "Local customer feedback"}, {"code": "Competitor price comparison", "label": "Competitor price comparison"}, {"code": "Cost-based estimate", "label": "Cost-based estimate"}, {"code": "Not validated", "label": "Not validated"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 11) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('aaeafadc-3080-5da0-a537-07f1ae4be040'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'D1', 'Have local customers confirmed that they value your proposed competitive advantage?', 'CONDITIONAL', 'SINGLE', '{"options": [{"code": "Yes, direct feedback", "label": "Yes, direct feedback"}, {"code": "Only informal assumptions", "label": "Only informal assumptions"}, {"code": "No research yet", "label": "No research yet"}], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81"}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 12) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('81af6432-1748-5710-8463-75ce3dcddf15'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'V3_DETAILS', 'Supporting business details â€” optional context, not additional diagnostic questions', 'OPTIONAL', 'COMPOSITE', '{"options": [], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81", "supplementary": true}, "value_schema": {"fields": [{"name": "products", "label": "Planned product categories", "type": "MULTI", "values": ["Coffee and tea", "Other beverages", "Bread and pastries", "Cakes and desserts", "Breakfast and light meals", "Main meals", "Snacks", "Other food or drink", "Not decided"]}, {"name": "services", "label": "Planned service formats", "type": "MULTI", "values": ["Dine-in", "Takeaway", "Delivery", "Not decided"]}, {"name": "features", "label": "Planned customer-facing features", "type": "MULTI", "values": ["Comfortable seating", "Workspace / Wi-Fi", "Family-friendly facilities", "Quick collection", "Advance ordering", "None planned", "Not decided"]}, {"name": "occasion", "label": "Intended purchasing occasion", "type": "ENUM", "values": ["Breakfast", "Meal break", "Social visit", "During a usual journey", "Other occasion", "Not decided"]}, {"name": "exact", "label": "I have decided on a specific priced offer (optional)", "type": "ENUM", "values": ["YES", "NO"], "ui_checkbox": true}, {"name": "product", "label": "Product name", "type": "TEXT"}, {"name": "portion", "label": "Quantity / portion", "type": "TEXT"}, {"name": "price", "label": "Total price (RM)", "type": "TEXT"}, {"name": "fulfil", "label": "Service format", "type": "ENUM", "values": ["Dine-in", "Takeaway", "Delivery"]}, {"name": "charges", "label": "Charge condition", "type": "ENUM", "values": ["All charges included", "Additional charges not yet specified", "Not decided"]}]}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 13) ON CONFLICT (id) DO NOTHING;
INSERT INTO public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) VALUES ('ff3d336a-c8c8-5bab-88ee-c4d3e9f07761'::uuid, '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'::uuid, 'V3_SETUP', 'Optional monthly rental limit', 'OPTIONAL', 'COMPOSITE', '{"options": [], "rules": {"restored_v3_source": "06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81", "supplementary": true}, "value_schema": {"fields": [{"name": "budget", "label": "Monthly rental limit (RM)", "type": "AMOUNT_MYR"}]}}'::json, '["ANSWERED", "NOT_PROVIDED"]'::json, 'ACTIVE', 14) ON CONFLICT (id) DO NOTHING;
-- =============================================================================
--  SECTION 4 - POST-IMPORT VERIFICATION (read-only result sets)
-- =============================================================================

-- 4.1 Parent registration row
SELECT 'V1 instrument row' AS check,
       id, code, version_tag, approval_state, schema_digest, created_at
  FROM public.m2_instrument_versions
 WHERE id = '0ec2dd5f-384c-5aae-a3ee-d83bbc885358';

-- 4.2 Row counts by group (expected: DIAGNOSTIC 12, SUPPLEMENTAL 2)
SELECT CASE WHEN item_key IN ('V3_DETAILS','V3_SETUP') THEN 'SUPPLEMENTAL' ELSE 'DIAGNOSTIC' END AS group_name,
       count(*) AS rows,
       min(sort_order) AS first_sort,
       max(sort_order) AS last_sort
  FROM public.m2_item_versions
 WHERE instrument_id = '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'
 GROUP BY 1
 ORDER BY 1;

-- 4.3 Per-item definition listing (order, key, semantics, question hash)
SELECT sort_order, item_key, requiredness, answer_kind, lifecycle,
       length(question_text) AS text_len,
       md5(question_text)    AS question_md5
  FROM public.m2_item_versions
 WHERE instrument_id = '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'
 ORDER BY sort_order;

-- 4.4 Content fingerprint comparison (expected value derived from the source)
SELECT '2e6bab8dad6019808c978b54f304497a' AS expected_fingerprint,
       (SELECT md5(string_agg(
                   i.item_key || '|' || i.id || '|' || i.question_text || '|' ||
                   i.requiredness || '|' || i.answer_kind || '|' ||
                   i.option_values::text || '|' || i.allowed_states::text || '|' ||
                   i.lifecycle || '|' || i.sort_order, E'\n' ORDER BY i.sort_order))
          FROM public.m2_item_versions i
         WHERE i.instrument_id = '0ec2dd5f-384c-5aae-a3ee-d83bbc885358') AS actual_fingerprint,
       CASE WHEN (SELECT md5(string_agg(
                        i.item_key || '|' || i.id || '|' || i.question_text || '|' ||
                        i.requiredness || '|' || i.answer_kind || '|' ||
                        i.option_values::text || '|' || i.allowed_states::text || '|' ||
                        i.lifecycle || '|' || i.sort_order, E'\n' ORDER BY i.sort_order))
                   FROM public.m2_item_versions i
                  WHERE i.instrument_id = '0ec2dd5f-384c-5aae-a3ee-d83bbc885358')
                 = '2e6bab8dad6019808c978b54f304497a'
            THEN 'PASS' ELSE 'FAIL' END AS result;

-- 4.5 Orphan / duplicate integrity
SELECT (SELECT count(*) FROM public.m2_item_versions i
          LEFT JOIN public.m2_instrument_versions v ON v.id = i.instrument_id
         WHERE i.instrument_id = '0ec2dd5f-384c-5aae-a3ee-d83bbc885358' AND v.id IS NULL) AS orphan_items,
       (SELECT count(*) FROM (SELECT code, version_tag FROM public.m2_instrument_versions
                               GROUP BY 1,2 HAVING count(*) > 1) d)                       AS duplicate_instrument_keys,
       (SELECT count(*) FROM (SELECT instrument_id, item_key FROM public.m2_item_versions
                               WHERE instrument_id = '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'
                               GROUP BY 1,2 HAVING count(*) > 1) d)                       AS duplicate_item_keys;

-- 4.6 Downstream reference census (informational; 0 is expected in an empty target)
DO $m2v3_census$
DECLARE
    v_id      constant uuid := '0ec2dd5f-384c-5aae-a3ee-d83bbc885358';
    v_count   bigint;
BEGIN
    IF to_regclass('public.m2_assessments') IS NOT NULL THEN
        EXECUTE 'SELECT count(*) FROM public.m2_assessments WHERE instrument_id = $1' INTO v_count USING v_id;
        RAISE NOTICE 'M2V3_CENSUS: m2_assessments referencing instrument = %', v_count;
    END IF;
    IF to_regclass('public.m2_answer_revisions') IS NOT NULL THEN
        EXECUTE 'SELECT count(*) FROM public.m2_answer_revisions r JOIN public.m2_item_versions i ON i.id = r.item_version_id WHERE i.instrument_id = $1' INTO v_count USING v_id;
        RAISE NOTICE 'M2V3_CENSUS: m2_answer_revisions referencing these items = %', v_count;
    END IF;
    IF to_regclass('public.m2_qg_v7_runs') IS NOT NULL THEN
        EXECUTE 'SELECT count(*) FROM public.m2_qg_v7_runs WHERE instrument_id = $1' INTO v_count USING v_id;
        RAISE NOTICE 'M2V3_CENSUS: m2_qg_v7_runs referencing instrument = %', v_count;
    END IF;
END
$m2v3_census$;

-- =============================================================================
--  SECTION 5 - HARD ASSERTION (aborts the transaction on any mismatch)
-- =============================================================================
DO $m2v3_assert$
DECLARE
    v_id        constant uuid := '0ec2dd5f-384c-5aae-a3ee-d83bbc885358';
    v_code      constant text := 'M2V3_RESTORED';
    v_tag       constant text := 'M2V3-RESTORED-06c074e10dc6';
    v_digest    constant text := '2fc19f3af04c454286b31b36c9b7fae7c86aa2c08ec1b8698e5840030d218c30';
    v_state     constant text := 'AUTHORIZED';
    v_fp        constant text := '2e6bab8dad6019808c978b54f304497a';
    v_items     integer;
    v_diag      integer;
    v_supp      integer;
    v_state_act text;
    v_digest_act text;
    v_fp_act    text;
BEGIN
    SELECT count(*) INTO v_items FROM public.m2_item_versions WHERE instrument_id = v_id;
    SELECT count(*) INTO v_diag  FROM public.m2_item_versions WHERE instrument_id = v_id AND item_key NOT IN ('V3_DETAILS','V3_SETUP');
    SELECT count(*) INTO v_supp  FROM public.m2_item_versions WHERE instrument_id = v_id AND item_key IN ('V3_DETAILS','V3_SETUP');

    SELECT approval_state, schema_digest INTO v_state_act, v_digest_act
      FROM public.m2_instrument_versions WHERE id = v_id;

    SELECT md5(string_agg(
               i.item_key || '|' || i.id || '|' || i.question_text || '|' ||
               i.requiredness || '|' || i.answer_kind || '|' ||
               i.option_values::text || '|' || i.allowed_states::text || '|' ||
               i.lifecycle || '|' || i.sort_order, E'\n' ORDER BY i.sort_order))
      INTO v_fp_act
      FROM public.m2_item_versions i
     WHERE i.instrument_id = v_id;

    IF v_state_act IS NULL THEN
        RAISE EXCEPTION 'M2V3_VERIFY_FAILED: instrument % is absent after import', v_id;
    END IF;
    IF v_state_act <> v_state THEN
        RAISE EXCEPTION 'M2V3_VERIFY_FAILED: approval_state is "%", expected "%"', v_state_act, v_state;
    END IF;
    IF v_digest_act <> v_digest THEN
        RAISE EXCEPTION 'M2V3_VERIFY_FAILED: schema_digest is "%", expected "%"', v_digest_act, v_digest;
    END IF;
    IF v_items <> 14 THEN
        RAISE EXCEPTION 'M2V3_VERIFY_FAILED: expected 14 item versions, found %', v_items;
    END IF;
    IF v_diag <> 12 THEN
        RAISE EXCEPTION 'M2V3_VERIFY_FAILED: expected 12 diagnostic questions, found %', v_diag;
    END IF;
    IF v_supp <> 2 THEN
        RAISE EXCEPTION 'M2V3_VERIFY_FAILED: expected 2 supplemental records (V3_DETAILS, V3_SETUP), found %', v_supp;
    END IF;
    IF v_fp_act IS DISTINCT FROM v_fp THEN
        RAISE EXCEPTION 'M2V3_VERIFY_FAILED: content fingerprint is %, expected %. Existing rows differ from the exported definition; resolve manually.',
            coalesce(v_fp_act, '<null>'), v_fp;
    END IF;

    RAISE NOTICE 'M2V3_VERIFY_OK: % (%) rev % is %; 12 diagnostic + 2 supplemental definitions match fingerprint %.',
        v_code, v_id, v_tag, v_state, v_fp;
END
$m2v3_assert$;

COMMIT;

-- =============================================================================
--  END OF M2V3.sql
-- =============================================================================
