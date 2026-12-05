--
-- PostgreSQL database dump
--

\restrict ZrHKouONCCGka9XilRO12T1Fci407PbcJPjdDGCfoBLIlKnEpyMy7W7FAO629Ub

-- Dumped from database version 18.4
-- Dumped by pg_dump version 18.4

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: cq_immutable_record(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_immutable_record() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN RAISE EXCEPTION 'Versioned CQ records are append-only' USING ERRCODE='55000'; END $$;


--
-- Name: cq_session_update_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_session_update_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF ROW(NEW.id,NEW.campaign_id,NEW.release_id,NEW.respondent_user_id,NEW.locale,NEW.created_at)
    IS DISTINCT FROM ROW(OLD.id,OLD.campaign_id,OLD.release_id,OLD.respondent_user_id,OLD.locale,OLD.created_at)
    OR NEW.revision!=OLD.revision+1
    OR (OLD.state!='ACTIVE' AND NEW.state NOT IN (OLD.state,'WITHDRAWN')) THEN
  RAISE EXCEPTION 'CQ identity is immutable and revision transitions are controlled' USING ERRCODE='55000';
 END IF;
 RETURN NEW;
END $$;


--
-- Name: ee01_source_binding_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.ee01_source_binding_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE snap ee01_measurement_snapshots; BEGIN
 SELECT * INTO snap FROM ee01_measurement_snapshots WHERE id=NEW.snapshot_id;
 IF snap.id IS NULL OR NOT EXISTS(SELECT 1 FROM cq_sessions s WHERE s.id=NEW.session_id AND s.campaign_id=snap.campaign_id)
 OR (NEW.render_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM cq_render_events r WHERE r.id=NEW.render_id AND r.session_id=NEW.session_id AND r.slot_id=snap.slot_id))
 OR (NEW.answer_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM cq_answer_revisions a WHERE a.id=NEW.answer_id AND a.session_id=NEW.session_id AND a.slot_id=snap.slot_id))
 OR (NEW.rejected_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM cq_rejected_answer_events a WHERE a.id=NEW.rejected_id AND a.session_id=NEW.session_id AND a.slot_id=snap.slot_id)) THEN
  RAISE EXCEPTION 'EE01 source binding mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;


--
-- Name: m2_bcb_freeze_definition(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_bcb_freeze_definition() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public'
    AS $$
DECLARE inst uuid;
BEGIN
  IF TG_TABLE_NAME='m2_item_versions' THEN
    IF TG_OP='INSERT' THEN inst:=NEW.instrument_id; ELSE inst:=OLD.instrument_id; END IF;
  ELSE inst:=OLD.id; END IF;
  IF EXISTS(SELECT 1 FROM public.m2_assessments WHERE instrument_id=inst) THEN
    -- Instrument withdrawal may change approval_state; wording/codebooks stay immutable.
    IF TG_OP='UPDATE' AND TG_TABLE_NAME='m2_instrument_versions'
       AND to_jsonb(NEW)-'approval_state'=to_jsonb(OLD)-'approval_state' THEN RETURN NEW; END IF;
    RAISE EXCEPTION 'An in-use M2 definition is immutable; create a new instrument version' USING ERRCODE='55000';
  END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;


--
-- Name: m2_bcb_initialize_status(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_bcb_initialize_status() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public'
    AS $$
BEGIN
  INSERT INTO public.m2_business_context_builds(confirmation_id,assessment_id,owner_user_id,assessment_revision,status)
    VALUES(NEW.id,NEW.assessment_id,NEW.actor_user_id,NEW.assessment_revision,'PENDING');
  RETURN NEW;
END $$;


--
-- Name: m2_bcb_reject_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_bcb_reject_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN RAISE EXCEPTION 'Versioned M2/BCB source records are append-only' USING ERRCODE='55000'; END $$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: cq_answer_revisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_answer_revisions (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    slot_id character varying(100) NOT NULL,
    revision integer NOT NULL,
    request_id uuid NOT NULL,
    request_hash character varying(64) NOT NULL,
    display_id uuid NOT NULL,
    state character varying(32) NOT NULL,
    value_json jsonb,
    context_digest character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_answer_revisions_check CHECK ((((state)::text <> 'SKIPPED'::text) OR (value_json IS NULL) OR (value_json = 'null'::jsonb) OR (value_json = '[]'::jsonb))),
    CONSTRAINT cq_answer_revisions_state_check CHECK (((state)::text = ANY ((ARRAY['SKIPPED'::character varying, 'REFUSED'::character varying, 'ANSWERED_SUBSTANTIVE'::character varying, 'ANSWERED_NON_SUBSTANTIVE'::character varying])::text[])))
);


--
-- Name: cq_bank_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_bank_versions (
    version character varying(100) NOT NULL,
    content_hash character varying(64) NOT NULL,
    questions_json jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_bank_versions_content_hash_check CHECK (((content_hash)::text ~ '^[0-9a-f]{64}$'::text))
);


--
-- Name: cq_campaigns; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_campaigns (
    id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    release_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_consent_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_consent_events (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    revision integer NOT NULL,
    request_id uuid NOT NULL,
    request_hash character varying(64) NOT NULL,
    consented boolean NOT NULL,
    version character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_effective_answers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_effective_answers (
    session_id uuid NOT NULL,
    slot_id character varying(100) NOT NULL,
    answer_event_id uuid,
    state character varying(32) NOT NULL,
    context_digest character varying(64) NOT NULL,
    revision integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_effective_answers_check CHECK ((((state)::text = ANY ((ARRAY['NOT_SHOWN'::character varying, 'PENDING'::character varying])::text[])) = (answer_event_id IS NULL))),
    CONSTRAINT cq_effective_answers_state_check CHECK (((state)::text = ANY ((ARRAY['PENDING'::character varying, 'NOT_SHOWN'::character varying, 'SKIPPED'::character varying, 'REFUSED'::character varying, 'ANSWERED_SUBSTANTIVE'::character varying, 'ANSWERED_NON_SUBSTANTIVE'::character varying])::text[])))
);


--
-- Name: cq_lifecycle_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_lifecycle_events (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    revision integer NOT NULL,
    request_id uuid NOT NULL,
    request_hash character varying(64) NOT NULL,
    action character varying(8) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_lifecycle_events_action_check CHECK (((action)::text = ANY ((ARRAY['PAUSE'::character varying, 'RESUME'::character varying])::text[])))
);


--
-- Name: cq_manifest_releases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_manifest_releases (
    id uuid NOT NULL,
    manifest_hash character varying(64) NOT NULL,
    policy_hash character varying(64) NOT NULL,
    manifest_json jsonb NOT NULL,
    policy_json jsonb NOT NULL,
    source_class character varying(32) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_manifest_releases_check CHECK ((((manifest_hash)::text ~ '^[0-9a-f]{64}$'::text) AND ((policy_hash)::text ~ '^[0-9a-f]{64}$'::text))),
    CONSTRAINT cq_manifest_releases_source_class_check CHECK (((source_class)::text = ANY ((ARRAY['ADOPTED'::character varying, 'CANDIDATE'::character varying, 'SYNTHETIC_FIXTURE'::character varying])::text[])))
);


--
-- Name: cq_participants; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_participants (
    campaign_id uuid NOT NULL,
    respondent_user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_presentations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_presentations (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    revision integer NOT NULL,
    slot_id character varying(100) NOT NULL,
    context_digest character varying(64) NOT NULL,
    decision_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_question_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_question_assignments (
    release_id uuid NOT NULL,
    slot_id character varying(100) NOT NULL,
    question_id character varying(3) NOT NULL,
    question_version character varying(100) NOT NULL,
    bank_version character varying(100) NOT NULL,
    content_hash character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_question_assignments_question_id_check CHECK (((question_id)::text ~ '^Q(0[1-9]|1[0-3])$'::text))
);


--
-- Name: cq_rejected_answer_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_rejected_answer_events (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    display_id uuid NOT NULL,
    revision integer NOT NULL,
    request_id uuid NOT NULL,
    request_hash character varying(64) NOT NULL,
    slot_id character varying(100) NOT NULL,
    raw_value jsonb,
    reason character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_render_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_render_events (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    display_id uuid NOT NULL,
    slot_id character varying(100) NOT NULL,
    revision integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_routing_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_routing_decisions (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    revision integer NOT NULL,
    decision_json jsonb NOT NULL,
    decision_hash character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_schema_migrations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_schema_migrations (
    version text NOT NULL,
    migration_sha256 character varying(64) NOT NULL,
    receipt text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_session_controls; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_session_controls (
    session_id uuid NOT NULL,
    research_mode character varying(32) NOT NULL,
    eligibility character varying(24) NOT NULL,
    qualification_version text NOT NULL,
    source_json jsonb NOT NULL,
    source_hash character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_session_controls_eligibility_check CHECK (((eligibility)::text = ANY ((ARRAY['UNRESOLVED'::character varying, 'ELIGIBLE'::character varying, 'INELIGIBLE'::character varying])::text[]))),
    CONSTRAINT cq_session_controls_research_mode_check CHECK (((research_mode)::text = ANY ((ARRAY['COGNITIVE_PRETEST'::character varying, 'CUSTOMER_DEMAND_SURVEY'::character varying, 'DEVELOPER_PREVIEW'::character varying])::text[]))),
    CONSTRAINT cq_session_controls_source_hash_check CHECK (((source_hash)::text ~ '^[0-9a-f]{64}$'::text))
);


--
-- Name: cq_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_sessions (
    id uuid NOT NULL,
    campaign_id uuid NOT NULL,
    release_id uuid NOT NULL,
    respondent_user_id uuid NOT NULL,
    locale character varying(2) NOT NULL,
    revision integer NOT NULL,
    state character varying(24) NOT NULL,
    consented boolean DEFAULT false NOT NULL,
    consent_version character varying(100),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_sessions_check CHECK (((NOT consented) OR (consent_version IS NOT NULL))),
    CONSTRAINT cq_sessions_check1 CHECK ((((state)::text <> 'WITHDRAWN'::text) OR (NOT consented))),
    CONSTRAINT cq_sessions_revision_check CHECK ((revision >= 0)),
    CONSTRAINT cq_sessions_state_check CHECK (((state)::text = ANY ((ARRAY['ACTIVE'::character varying, 'SUBMITTED'::character varying, 'WITHDRAWN'::character varying])::text[])))
);


--
-- Name: cq_stimulus_deliveries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_stimulus_deliveries (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    revision integer NOT NULL,
    kind character varying(20) NOT NULL,
    stimulus_hash character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cq_submission_receipts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_submission_receipts (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    request_id uuid NOT NULL,
    request_hash character varying(64) NOT NULL,
    revision integer NOT NULL,
    receipt_hash character varying(64) NOT NULL,
    payload_json jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_submission_receipts_check CHECK (((((payload_json ->> 'session_id'::text) = (session_id)::text) AND ((payload_json ->> 'receipt_id'::text) = (id)::text) AND ((payload_json ->> 'receipt_hash'::text) = (receipt_hash)::text)) IS TRUE))
);


--
-- Name: ee01_category_cells; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ee01_category_cells (
    snapshot_id uuid NOT NULL,
    code text NOT NULL,
    x integer NOT NULL,
    v integer NOT NULL,
    percentage numeric(12,6),
    diagnostic_percentage numeric(12,6),
    status text NOT NULL,
    CONSTRAINT ee01_category_cells_check CHECK (((0 <= x) AND (x <= v))),
    CONSTRAINT ee01_category_cells_diagnostic_percentage_check CHECK (((diagnostic_percentage IS NULL) OR ((diagnostic_percentage >= (0)::numeric) AND (diagnostic_percentage <= (100)::numeric)))),
    CONSTRAINT ee01_category_cells_percentage_check CHECK ((percentage IS NULL)),
    CONSTRAINT ee01_category_cells_status_check CHECK ((status = ANY (ARRAY['WITHHELD_NOT_AUTHORIZED'::text, 'NOT_ESTIMABLE'::text, 'NOT_SHOWN'::text])))
);

ALTER TABLE ONLY public.ee01_category_cells FORCE ROW LEVEL SECURITY;


--
-- Name: ee01_measurement_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ee01_measurement_snapshots (
    id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    campaign_id uuid NOT NULL,
    release_id uuid NOT NULL,
    slot_id character varying(100) NOT NULL,
    question_version character varying(100) NOT NULL,
    cutoff timestamp with time zone NOT NULL,
    fingerprint character varying(64) NOT NULL,
    rules_hash character varying(64) NOT NULL,
    source_hash character varying(64) NOT NULL,
    scope text NOT NULL,
    status text NOT NULL,
    q integer NOT NULL,
    s integer NOT NULL,
    a integer NOT NULL,
    v integer NOT NULL,
    metadata_json jsonb NOT NULL,
    counts_json jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ee01_measurement_snapshots_check CHECK (((0 <= v) AND (v <= a) AND (a <= s) AND (s <= q))),
    CONSTRAINT ee01_measurement_snapshots_scope_check CHECK ((scope = ANY (ARRAY['ISOLATED_TEST'::text, 'PRODUCTION'::text]))),
    CONSTRAINT ee01_measurement_snapshots_status_check CHECK ((status = ANY (ARRAY['WITHHELD_NOT_AUTHORIZED'::text, 'NOT_ESTIMABLE'::text, 'NOT_SHOWN'::text])))
);

ALTER TABLE ONLY public.ee01_measurement_snapshots FORCE ROW LEVEL SECURITY;


--
-- Name: ee01_report_readbacks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ee01_report_readbacks (
    id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    context_hash character varying(64) NOT NULL,
    context_json jsonb NOT NULL,
    status text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ee01_report_readbacks_status_check CHECK ((status = 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE'::text))
);

ALTER TABLE ONLY public.ee01_report_readbacks FORCE ROW LEVEL SECURITY;


--
-- Name: ee01_source_units; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ee01_source_units (
    snapshot_id uuid NOT NULL,
    session_id uuid NOT NULL,
    render_id uuid,
    answer_id uuid,
    rejected_id uuid,
    source_json jsonb NOT NULL,
    source_hash character varying(64) NOT NULL
);

ALTER TABLE ONLY public.ee01_source_units FORCE ROW LEVEL SECURITY;


--
-- Name: m2_answer_revisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_answer_revisions (
    id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    item_version_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    answer_state character varying(32) NOT NULL,
    value_json json,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_m2_answer_revision CHECK ((assessment_revision > 0))
);


--
-- Name: m2_assessments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_assessments (
    id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    instrument_id uuid NOT NULL,
    revision integer NOT NULL,
    confirmed_revision integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_m2_assessment_revision CHECK (((revision >= 0) AND ((confirmed_revision IS NULL) OR ((confirmed_revision >= 0) AND (confirmed_revision <= revision)))))
);


--
-- Name: m2_bdj_evaluations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_bdj_evaluations (
    id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    evaluator_version character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_m2_bdj_evaluation_revision CHECK ((assessment_revision >= 0))
);


--
-- Name: m2_bdj_findings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_bdj_findings (
    id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    rule_id character varying(64) NOT NULL,
    rule_version character varying(32) NOT NULL,
    source_answer_ids json NOT NULL,
    issue_type character varying(48) NOT NULL,
    explanation text NOT NULL,
    not_proven text NOT NULL,
    next_action text NOT NULL,
    review_state character varying(24) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_m2_bdj_finding_revision CHECK ((assessment_revision >= 0))
);


--
-- Name: m2_business_context_builds; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_business_context_builds (
    confirmation_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    status character varying(24) NOT NULL,
    last_code character varying(100),
    context_id uuid,
    attempt_count integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_business_context_builds_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT m2_business_context_builds_attempt_count_check CHECK ((attempt_count >= 0)),
    CONSTRAINT m2_business_context_builds_check CHECK ((((status)::text = 'PERSISTED'::text) = (context_id IS NOT NULL))),
    CONSTRAINT m2_business_context_builds_status_check CHECK (((status)::text = ANY ((ARRAY['PENDING'::character varying, 'HELD'::character varying, 'PERSISTED'::character varying, 'FAILED'::character varying])::text[])))
);


--
-- Name: m2_business_contexts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_business_contexts (
    context_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    schema_version character varying(100) NOT NULL,
    builder_version character varying(100) NOT NULL,
    purpose character varying(64) NOT NULL,
    tenant_id character varying(200) NOT NULL,
    concept_version character varying(200) NOT NULL,
    snapshot_digest character varying(64) NOT NULL,
    packet_hash character varying(64) NOT NULL,
    canonical_body text NOT NULL,
    packet_json jsonb NOT NULL,
    lifecycle_status character varying(24) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_bcb_canonical_packet CHECK (((jsonb_typeof(packet_json) = 'object'::text) AND ((canonical_body)::jsonb = (packet_json - 'packet_hash'::text)))),
    CONSTRAINT ck_bcb_no_downstream_authority CHECK ((((packet_json -> 'permissions'::text) = '{"qg_execution": false, "qj_execution": false, "report_release": false, "report_admission": false}'::jsonb) IS TRUE)),
    CONSTRAINT ck_bcb_packet_digest CHECK ((((encode(sha256(convert_to(canonical_body, 'UTF8'::name)), 'hex'::text) = (packet_hash)::text) AND ((packet_json ->> 'packet_hash'::text) = (packet_hash)::text)) IS TRUE)),
    CONSTRAINT ck_bcb_source_binding CHECK (((((packet_json #>> '{identity,assessment_id}'::text[]) = (assessment_id)::text) AND ((packet_json #>> '{identity,owner_id}'::text[]) = (owner_user_id)::text) AND ((packet_json #>> '{confirmation,id}'::text[]) = (confirmation_id)::text) AND (((packet_json #>> '{confirmation,revision}'::text[]))::integer = assessment_revision) AND ((packet_json #>> '{confirmation,digest}'::text[]) = (snapshot_digest)::text) AND ((packet_json ->> 'schema_version'::text) = (schema_version)::text) AND ((packet_json ->> 'context_version'::text) = (builder_version)::text) AND ((packet_json #>> '{identity,tenant_id}'::text[]) = (tenant_id)::text) AND ((packet_json #>> '{concept,version}'::text[]) = (concept_version)::text) AND ((packet_json #>> '{access,scope,purpose}'::text[]) = (purpose)::text)) IS TRUE)),
    CONSTRAINT m2_business_contexts_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT m2_business_contexts_lifecycle_status_check CHECK (((lifecycle_status)::text = 'PERSISTED'::text)),
    CONSTRAINT m2_business_contexts_packet_hash_check CHECK (((packet_hash)::text ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT m2_business_contexts_snapshot_digest_check CHECK (((snapshot_digest)::text ~ '^[0-9a-f]{64}$'::text))
);


--
-- Name: m2_clarification_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_clarification_events (
    id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    finding_id uuid NOT NULL,
    actor_user_id uuid NOT NULL,
    decision character varying(24) NOT NULL,
    event_sequence integer NOT NULL,
    request_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_clarification_events_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT m2_clarification_events_decision_check CHECK (((decision)::text = ANY ((ARRAY['KEEP_ORIGINAL'::character varying, 'REVIEW_LATER'::character varying])::text[]))),
    CONSTRAINT m2_clarification_events_event_sequence_check CHECK ((event_sequence > 0))
);


--
-- Name: m2_confirmation_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_confirmation_snapshots (
    id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    actor_user_id uuid NOT NULL,
    snapshot_json json NOT NULL,
    snapshot_digest character varying(64) NOT NULL,
    acknowledged_issue_ids json NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_m2_confirmation_revision CHECK ((assessment_revision >= 0))
);


--
-- Name: m2_confirmed_uncertainties; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_confirmed_uncertainties (
    id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    actor_user_id uuid NOT NULL,
    exact_text text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_m2_uncertainty_nonblank CHECK ((length(btrim(exact_text)) > 0))
);


--
-- Name: m2_desired_options; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_desired_options (
    question_version uuid NOT NULL,
    actor_id uuid NOT NULL,
    option_code text NOT NULL
);


--
-- Name: m2_instrument_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_instrument_versions (
    id uuid NOT NULL,
    code character varying(32) NOT NULL,
    version_tag character varying(100) NOT NULL,
    approval_state character varying(24) NOT NULL,
    schema_digest character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: m2_item_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_item_versions (
    id uuid NOT NULL,
    instrument_id uuid NOT NULL,
    item_key character varying(32) NOT NULL,
    question_text text NOT NULL,
    requiredness character varying(24) NOT NULL,
    answer_kind character varying(20) NOT NULL,
    option_values json NOT NULL,
    allowed_states json NOT NULL,
    lifecycle character varying(24) NOT NULL,
    sort_order integer NOT NULL
);


--
-- Name: m2_research_clarifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_research_clarifications (
    objective_id uuid NOT NULL,
    limitation text NOT NULL,
    broader_objective text,
    CONSTRAINT m2_research_clarifications_broader_objective_check CHECK (((length(TRIM(BOTH FROM broader_objective)) >= 1) AND (length(TRIM(BOTH FROM broader_objective)) <= 1000))),
    CONSTRAINT m2_research_clarifications_limitation_check CHECK ((length(TRIM(BOTH FROM limitation)) > 0))
);


--
-- Name: m2_research_objective_sources; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_research_objective_sources (
    objective_id uuid NOT NULL,
    provenance jsonb NOT NULL,
    CONSTRAINT m2_research_objective_sources_provenance_check CHECK ((jsonb_typeof(provenance) = 'object'::text))
);


--
-- Name: m2_research_revisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_research_revisions (
    parent_id uuid NOT NULL,
    child_id uuid NOT NULL,
    action text NOT NULL,
    CONSTRAINT m2_research_revisions_action_check CHECK ((action = ANY (ARRAY['CLARIFY'::text, 'EXPLORE'::text])))
);


--
-- Name: m2_review_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_review_events (
    id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    actor_user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_m2_review_revision CHECK ((assessment_revision >= 0))
);


--
-- Name: m2_review_question_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_review_question_versions (
    id uuid NOT NULL,
    objective_id uuid NOT NULL,
    source_receipt text NOT NULL,
    question text NOT NULL,
    options jsonb NOT NULL,
    supersedes uuid
);


--
-- Name: test_cq_authority; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.test_cq_authority (
    release_id uuid NOT NULL,
    enabled boolean NOT NULL
);


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    user_id uuid NOT NULL,
    full_name character varying,
    email character varying(255) NOT NULL,
    phone_number character varying(20),
    role character varying(20) NOT NULL,
    profile_picture_url character varying,
    account_status character varying(20) NOT NULL,
    email_verified boolean NOT NULL,
    last_login timestamp with time zone,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Data for Name: cq_answer_revisions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_answer_revisions (id, session_id, slot_id, revision, request_id, request_hash, display_id, state, value_json, context_digest, created_at) FROM stdin;
\.


--
-- Data for Name: cq_bank_versions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_bank_versions (version, content_hash, questions_json, created_at) FROM stdin;
SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	da8c5d369a96d4d1faf959c24df5fa6ac42a6a98332b663b763158f60a29c93f	[{"id": "Q01", "type": "multi_select_with_exclusive_terminals", "codes": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH", "RARELY", "NEVER", "NOT_SURE"], "labels": {"BM": {"LIVE": "Saya tinggal di kawasan ini", "WORK": "Saya bekerja di kawasan ini", "NEVER": "Tidak pernah", "STUDY": "Saya belajar di kawasan ini", "RARELY": "Jarang", "NOT_SURE": "Tidak pasti", "PASS_THROUGH": "Saya melalui kawasan ini", "RUN_BUSINESS": "Saya menjalankan perniagaan di kawasan ini", "VISIT_PURPOSE": "Saya datang ke kawasan ini untuk aktiviti atau tujuan lain"}, "EN": {"LIVE": "I live in this area", "WORK": "I work in this area", "NEVER": "Never", "STUDY": "I study in this area", "RARELY": "Rarely", "NOT_SURE": "Not sure", "PASS_THROUGH": "I pass through this area", "RUN_BUSINESS": "I operate a business in this area", "VISIT_PURPOSE": "I visit this area for activities or other purposes"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q01", "wording": {"BM": "Antara yang berikut, yang manakah menerangkan hubungan anda dengan [nama kawasan]? Pilih semua yang berkenaan. Jika tiada yang berkenaan, pilih satu daripada pilihan selebihnya.", "EN": "Which of the following describe your connection to [named area]? Select all that apply. If none apply, select one of: Rarely, Never, Not sure."}, "validation": {"id": "Q01", "stem": "Which of the following describe your connection to [named area]? Select all that apply. If none apply, select one of: Rarely, Never, Not sure.", "type": "multi_select_with_exclusive_terminals", "class": "ESSENTIAL_SCREEN", "codes": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH", "RARELY", "NEVER", "NOT_SURE"], "status": "BLOCKED_MEASUREMENT", "construct": "G01_AREA_AFFILIATION", "disposition": "REWRITE_WITH_ROUTE_OUTS_RESTORED", "display_order": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH", "RARELY", "NEVER", "NOT_SURE"], "max_selections": null, "exclusive_codes": ["RARELY", "NEVER", "NOT_SURE"], "permitted_claim": "Overlapping affiliation counts and the separate counts of RARELY, NEVER and NOT_SURE screen-outs, with I/Q/S/A/V", "report_sections": ["R02", "R08"], "source_original": "CS-01", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Pilih semua keterangan yang berkaitan. 'Jarang', 'Tidak pernah' dan 'Tidak pasti' ialah pilihan berasingan — pilih satu daripadanya jika tiada yang lain sesuai. Memilih lebih daripada satu keterangan tidak mengira anda lebih daripada sekali.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Select all the descriptions that apply. 'Rarely', 'Never' and 'Not sure' are separate choices — pick one of them if none of the others fit. Choosing more than one description does not count you more than once.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q01", "question_id": "Q01", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_6_1", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06", "G07", "G08"], "substantive_codes": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH"], "eligibility_effect": {"note": "PROPOSED_PENDING_SD_A (Scientific + Owner; NOT adopted): single Q01 disposition rule — see eligibility_effect.disposition_rule (the sole rule source). (1) exclusive terminal co-selected with affiliation: terminal wins (RARELY/NEVER -> AREA_OUTSIDE; NOT_SURE -> AREA_UNKNOWN); (2) sole terminal likewise; (3) any code not in `codes` -> REJECT -> answer_state INVALID, Q01_SCREEN SCREEN_INVALID (unknown_code_policy REJECT is the only unknown-code exit; it is NOT AREA_UNKNOWN); (4) empty -> AREA_UNKNOWN; (5) affiliations only -> ELIGIBLE. 'INVALID at Q01 screen' is the subtracted SCREEN_INVALID partition term of the Q_pre/Q_post formula, not a competing route.", "NEVER": "AREA_OUTSIDE", "RARELY": "AREA_OUTSIDE", "default": "ELIGIBLE", "NOT_SURE": "AREA_UNKNOWN", "disposition_rule": {"note": "v0.6 encoded the same terminal-wins choice using adoption language while still leaving three competing clauses in the bytes; v0.6.1 keeps the choice (required for determinism) but deletes every competing clause and re-marks it as a proposal for SD-A.", "rules": [{"n": 1, "case": "exclusive terminal (RARELY, NEVER, NOT_SURE) co-selected with any affiliation code", "disposition": "terminal wins: RARELY/NEVER -> AREA_OUTSIDE; NOT_SURE -> AREA_UNKNOWN; never INVALID, never ELIGIBLE"}, {"n": 2, "case": "sole exclusive terminal", "disposition": "RARELY/NEVER -> AREA_OUTSIDE; NOT_SURE -> AREA_UNKNOWN"}, {"n": 3, "case": "any selected code not in `codes` (unknown code)", "disposition": "REJECT: item answer_state = INVALID; Q01_SCREEN = SCREEN_INVALID; unit leaves the funnel via the SCREEN_INVALID partition term; never AREA_UNKNOWN, never ELIGIBLE (unknown_code_policy REJECT is the single rule)"}, {"n": 4, "case": "empty answer", "disposition": "AREA_UNKNOWN (default_when_empty)"}, {"n": 5, "case": "affiliation codes only (any overlap, all in `codes`)", "disposition": "ELIGIBLE (default)"}], "status": "PROPOSED_PENDING_SD_A (Scientific + Owner; NOT adopted)", "totality": "Every possible Q01 answer set maps to exactly one of {AREA_OUTSIDE, AREA_UNKNOWN, SCREEN_INVALID, ELIGIBLE}; every value of routing_model.route_inputs.Q01_SCREEN has exactly one declared exit (routing_model.screen_value_exits).", "single_rule_source": "items[0]/eligibility_effect/disposition_rule is the ONLY source of the Q01 screen disposition. The general exclusive-conflict->INVALID clauses (denominator_invariants, single_select_and_multi_select_guards, E_EXCLUSIVE_CODE_CONFLICT) and the INVALID answer-state trigger list DO NOT apply to Q01. There is no competing disposition anywhere in this contract."}, "default_when_empty": "AREA_UNKNOWN", "unknown_code_policy": "REJECT"}, "coverage_limitation": "Affiliation categories are proposed; the geographic predicate that turns them into eligibility is not approved (Task B / SD-02 formal).", "forbidden_inference": "Respondent residence; residential totals; demand counts; treating NOT_SURE as eligible or ineligible", "legacy_successor_map": {"rule": "Each code declares whether it is comparable to a legacy CS-01 code. A code with no successor must not be pooled with any other code, and legacy and successor distributions must not be pooled without a declared comparability rule.", "entries": {"LIVE": {"legacy": "CS-01 LIVE", "successor": "LIVE", "comparability": "COMPARABLE"}, "WORK": {"legacy": "CS-01 WORK", "successor": "WORK", "comparability": "COMPARABLE"}, "NEVER": {"class": "SCREEN_OUT_TERMINAL", "legacy": "CS-01 NEVER", "successor": "NEVER", "comparability": "COMPARABLE"}, "STUDY": {"legacy": "CS-01 STUDY", "successor": "STUDY", "comparability": "COMPARABLE"}, "RARELY": {"class": "SCREEN_OUT_TERMINAL", "legacy": "CS-01 RARELY", "successor": "RARELY", "comparability": "COMPARABLE"}, "NOT_SURE": {"class": "SCREEN_OUT_TERMINAL", "legacy": "CS-01 NOT_SURE", "successor": "NOT_SURE", "comparability": "COMPARABLE"}, "PASS_THROUGH": {"legacy": "CS-01 PASS_THROUGH", "successor": "PASS_THROUGH", "comparability": "COMPARABLE"}, "RUN_BUSINESS": {"legacy": "CS-01 RUN_BUSINESS", "successor": "RUN_BUSINESS", "comparability": "COMPARABLE"}, "VISIT_PURPOSE": {"note": "No REGULAR_VISIT counterpart exists anywhere in the candidate. This code is retained as a distinct construct and must never be pooled with PASS_THROUGH or with any other code. A successor concept is a scientific decision, not a documentary one, and is NOT made here.", "action": "RETAIN_AS_DISTINCT", "legacy": "CS-01 VISIT_PURPOSE", "successor": null, "comparability": "NOT_COMPARABLE"}}}, "display_order_version": {"note": "Order is pinned for reproducibility only. The pin itself is an instrument decision (SD-N; A10:272 requires order approval for ALL items); 11 of 13 items declare no pinned order. Any reorder must mint a new display_order_version.", "status": "PROPOSED_PENDING_SD_N (Scientific + instrument; approval OPEN)", "display_order_version": "display_order_v1_P3-01C-VNEXT-0.6.1-CUST-REC"}, "non_substantive_codes": ["NEVER", "NOT_SURE", "RARELY"]}, "feature_ids": [], "dependencies": [], "required_for_answer": true, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q02", "type": "ordinal_single", "codes": ["NONE", "DAYS_1_3", "DAYS_4_10", "DAYS_11_20", "DAYS_GT_20", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"NONE": "0 hari", "DAYS_1_3": "1–3 hari", "DAYS_4_10": "4–10 hari", "DAYS_11_20": "11–20 hari", "DAYS_GT_20": "21–28 hari", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"NONE": "0 days", "DAYS_1_3": "1–3 days", "DAYS_4_10": "4–10 days", "DAYS_11_20": "11–20 days", "DAYS_GT_20": "21–28 days", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q02", "wording": {"BM": "Dalam tempoh empat minggu yang lalu, pada berapa hari yang berbeza anda berada secara fizikal di [nama kawasan]? Kira setiap hari sekali sahaja, walaupun anda datang lebih daripada sekali.", "EN": "In the last four weeks, on how many days were you physically present in [named area]? Please count each day once, even if you were there more than once that day."}, "validation": {"id": "Q02", "stem": "In the last four weeks, on how many days were you physically present in [named area]? Please count each day once, even if you were there more than once that day.", "type": "ordinal_single", "class": "ESSENTIAL_SCREEN", "codes": ["NONE", "DAYS_1_3", "DAYS_4_10", "DAYS_11_20", "DAYS_GT_20", "PREFER_NOT_TO_ANSWER"], "status": "SCIENTIFIC_APPROVAL_PENDING", "construct": "G01_AREA_PRESENCE_FREQUENCY", "disposition": "REWRITE_BLOCKED_SOURCE", "recall_unit": {"unit": "days_present", "disjoint": true, "band_edges": {"NONE": [0, 0], "DAYS_1_3": [1, 3], "DAYS_4_10": [4, 10], "DAYS_11_20": [11, 20], "DAYS_GT_20": [21, 28]}, "exhaustive": true, "counting_rule": "one calendar day counted once regardless of number of separate presences", "reference_period": "last_four_weeks", "reference_period_days": 28, "covers_all_integers_0_to_28": true, "alternative_proposed_NOT_APPLIED": {"unit": "visits_per_four_weeks", "rationale": "Option B of GATE-01. Not applied: it is a different construct and would require a new question version, a comparability note and scientific approval. Recorded so the choice is visible, not implicit.", "authority_required": "WS2 scientific + Owner"}}, "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "note": "Q02 is treated as a pre-screen item under the item_show_gate Q02=ALWAYS staging, which is PROPOSED_PENDING_SD_C_SD_I (Scientific + Owner; NOT adopted); REFUSED is an answer event on the screen but does not affect area eligibility. Single answer state for PREFER_NOT_TO_ANSWER on Q02: REFUSED (via option_to_state_map; see refusal_and_state_semantics.answer_state_precedence_rule). It is NOT an ANSWERED_NON_SUBSTANTIVE event.", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE"}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Four-week days-present band distribution among displayed units, with I/Q/S/A/V, once the band scale is scientifically approved", "report_sections": ["R02", "R08"], "source_original": "CS-02", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Kira hari kalendar berasingan dalam tempoh empat minggu yang dinyatakan; lebih daripada satu lawatan pada satu hari dikira sebagai satu hari.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Count separate calendar days in the stated four-week period; more than one visit on a single day counts as one day.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q02", "question_id": "Q02", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_6", "question_version": "SCIENTIFIC_APPROVAL_PENDING", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G07"], "substantive_codes": ["NONE", "DAYS_1_3", "DAYS_4_10", "DAYS_11_20", "DAYS_GT_20"], "coverage_limitation": "Bands are source-faithful to the recovered CS-02 item. The recall window is four weeks, NOT a calendar month; the two are not interchangeable and no calendar-month figure may be derived from this item. Recall validity over four weeks is untested. Any eligibility use of this item remains SCIENTIFIC_APPROVAL_PENDING: no geographic threshold is created here.", "forbidden_inference": "Calendar-month visit frequency; visits rather than days; dwell time; café footfall; guaranteed local customers; pedestrian counts; any eligibility threshold derived from these bands", "option_to_state_map": {"NONE": "ANSWERED_SUBSTANTIVE", "DAYS_1_3": "ANSWERED_SUBSTANTIVE", "DAYS_4_10": "ANSWERED_SUBSTANTIVE", "DAYS_11_20": "ANSWERED_SUBSTANTIVE", "DAYS_GT_20": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q03", "type": "nominal_single", "codes": ["HOME", "WORKPLACE", "STUDY_LOCATION", "OTHER_ACTIVITY", "VARIES", "DECLINE", "NOT_SURE"], "labels": {"BM": {"HOME": "Rumah", "VARIES": "Berubah-ubah", "DECLINE": "Memilih untuk tidak menjawab", "NOT_SURE": "Tidak pasti", "WORKPLACE": "Tempat kerja", "OTHER_ACTIVITY": "Tempat aktiviti lain", "STUDY_LOCATION": "Tempat belajar"}, "EN": {"HOME": "Home", "VARIES": "It varies", "DECLINE": "Prefer not to answer", "NOT_SURE": "Not sure", "WORKPLACE": "Workplace", "OTHER_ACTIVITY": "Another activity location", "STUDY_LOCATION": "Place of study"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q03", "wording": {"BM": "Jika anda memutuskan untuk mengunjungi kafe yang diterangkan di atas, dari manakah kemungkinan besar anda akan memulakan perjalanan tersebut?", "EN": "If you decided to visit the café described above, where would you most likely begin that journey?"}, "validation": {"id": "Q03", "stem": "If you decided to visit the café described above, where would you most likely begin that journey?", "type": "nominal_single", "class": "ESSENTIAL", "codes": ["HOME", "WORKPLACE", "STUDY_LOCATION", "OTHER_ACTIVITY", "VARIES", "DECLINE", "NOT_SURE"], "status": "BLOCKED_SOURCE", "construct": "GEO_ORIGIN_TYPE_01", "disposition": "NON_EQUIVALENT_REPLACEMENT_BLOCKED_SOURCE", "refusal_route": "DECLINE_OPTION", "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Counts and shares of stated likely origin TYPE among item-valid units, as a hypothetical self-report", "report_sections": ["R08"], "source_original": "CS-11", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini bertanya tentang jenis tempat anda akan memulakan perjalanan — contohnya rumah, tempat kerja atau belajar. Ia soalan hipotetikal tentang jenis asalan, bukan lokasi rumah atau tempat kerja yang disahkan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This asks about the kind of place you would start a journey from — for example home, work or study. It is a hypothetical question about the type of origin, not a verified home or work location.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q03", "question_id": "Q03", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_SOURCE", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G03", "G05"], "substantive_codes": ["HOME", "WORKPLACE", "STUDY_LOCATION", "OTHER_ACTIVITY", "VARIES"], "coverage_limitation": "No A10 construct and no research anchor exist for this construct. GEO v0.2 supplies an identifier and a scope, not a validated construct definition.", "forbidden_inference": "Exact home or work location; actual trips; commute length; individual catchment; journey distance; demand", "option_to_state_map": {"HOME": "ANSWERED_SUBSTANTIVE", "rule": "Option values never appear in answer_state. DECLINE is an option whose recorded answer_state is REFUSED; NOT_SURE is an option whose recorded answer_state is ANSWERED_NON_SUBSTANTIVE. This is what makes REFUSED reachable on this item without conflating an option code with a transport/answer state.", "VARIES": "ANSWERED_SUBSTANTIVE", "DECLINE": "REFUSED", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "WORKPLACE": "ANSWERED_SUBSTANTIVE", "OTHER_ACTIVITY": "ANSWERED_SUBSTANTIVE", "STUDY_LOCATION": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["DECLINE", "NOT_SURE"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept"], "required_for_presentation": true}, {"id": "Q04", "type": "ordinal_single", "codes": ["ZERO", "ONE", "TWO_THREE", "FOUR_SEVEN", "EIGHT_PLUS", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"ONE": "1 kali", "ZERO": "0 kali", "TWO_THREE": "2–3 kali", "EIGHT_PLUS": "8 kali atau lebih", "FOUR_SEVEN": "4–7 kali", "CANNOT_REMEMBER": "Tidak ingat", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"ONE": "1 occasion", "ZERO": "0 occasions", "TWO_THREE": "2–3 occasions", "EIGHT_PLUS": "8 or more occasions", "FOUR_SEVEN": "4–7 occasions", "CANNOT_REMEMBER": "Cannot remember", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q04", "wording": {"BM": "Dalam tempoh 30 hari yang lalu, berapa kali anda membeli makanan atau minuman daripada kafe yang sedia ada?", "EN": "In the past 30 days, on how many occasions have you bought food or a drink from an existing café?"}, "validation": {"id": "Q04", "stem": "In the past 30 days, on how many occasions have you bought food or a drink from an existing café?", "type": "ordinal_single", "class": "ESSENTIAL", "codes": ["ZERO", "ONE", "TWO_THREE", "FOUR_SEVEN", "EIGHT_PLUS", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "D04_EXISTING_USE", "disposition": "NON_EQUIVALENT_REWRITE", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "30-day recall-band distribution with I/Q/S/A/V; no mean reconstructed from bands", "report_sections": ["R06"], "source_original": "CS-03", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Fikirkan kafé sedia ada yang anda benar-benar membeli daripadanya dalam 30 hari lepas. Pesanan yang anda ambil sendiri dikira; pesanan dalam talian sahaja tidak dikira.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Think about existing cafés you actually bought from in the past 30 days. Orders you collected in person count; purely online-only orders do not.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q04", "question_id": "Q04", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G03", "G04", "G05"], "substantive_codes": ["ZERO", "ONE", "TWO_THREE", "FOUR_SEVEN", "EIGHT_PLUS"], "coverage_limitation": "The 30-day window is A10's; the 7-day item was the pre-registered one. Recall validity for 30 days is untested.", "forbidden_inference": "New-café conversion; sales forecast; exact purchase count; pooling with the original 7-day item", "option_to_state_map": {"ONE": "ANSWERED_SUBSTANTIVE", "ZERO": "ANSWERED_SUBSTANTIVE", "TWO_THREE": "ANSWERED_SUBSTANTIVE", "EIGHT_PLUS": "ANSWERED_SUBSTANTIVE", "FOUR_SEVEN": "ANSWERED_SUBSTANTIVE", "CANNOT_REMEMBER": "ANSWERED_NON_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q05", "type": "ordinal_single", "codes": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"DEF_NO": "Pasti tidak akan", "UNSURE": "Tidak pasti", "DEF_YES": "Pasti akan", "PROB_NO": "Mungkin tidak akan", "PROB_YES": "Mungkin akan", "CANNOT_JUDGE": "Tidak dapat menilai berdasarkan penerangan", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"DEF_NO": "Definitely unlikely", "UNSURE": "Unsure", "DEF_YES": "Definitely likely", "PROB_NO": "Probably unlikely", "PROB_YES": "Probably likely", "CANNOT_JUDGE": "Cannot judge from the description", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q05", "wording": {"BM": "Jika kafe yang diterangkan di atas dibuka di [nama kawasan], sejauh manakah kemungkinan anda akan mengunjunginya sekurang-kurangnya sekali dalam tempoh tiga bulan pertama selepas pembukaannya?", "EN": "If the café described in [concept_card_version] opened in [named area], how likely would you be to visit it at least once during its first three months?"}, "validation": {"id": "Q05", "stem": "If the café described in [concept_card_version] opened in [named area], how likely would you be to visit it at least once during its first three months?", "type": "ordinal_single", "class": "ESSENTIAL", "codes": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "D01_CONCEPT_INTENT", "disposition": "REWRITE_COMPOUND", "display_order": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "numerator_rule": {"formula": "100 * (x[DEF_YES] + x[PROB_YES]) / V", "authority": "SCIENTIFIC_APPROVAL_PENDING — predeclared by the correction author, awaiting WS2 review of the first-visit horizon and event interpretation", "denominator": "V for this item, version and stimulus", "predeclared": true, "output_label": "stated first-three-month interest", "expressly_not": ["numeric chance of visiting", "predicted visits", "realised visits", "sales", "population-wide probability"], "applied_only_when": "V > 0", "numerator_categories": ["DEF_YES", "PROB_YES"], "max_single_category_override": null}, "exclusive_codes": [], "ordinal_meaning": {"note": "Display order is presentation. Ordinal meaning is the declared mapping. The two are separate fields so a display-order change cannot silently change the scale.", "DEF_NO": 1, "UNSURE": 3, "DEF_YES": 5, "PROB_NO": 2, "PROB_YES": 4}, "permitted_claim": "Five-category ordinal distribution, plus the predeclared DEF_YES + PROB_YES share of the item-specific V, labelled as stated interest only", "report_sections": ["R03"], "source_original": "CS-06", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "'Tiga bulan pertama' bermaksud 90 hari pertama selepas kafé dibuka. Kami bertanya sejauh mana kemungkinan anda melawat sekurang-kurangnya sekali dalam tempoh itu — bukan sama ada anda akan menjadi pelanggan tetap.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "'First three months' means the first 90 days after the café opens. We ask how likely you are to visit at least once in that window — not whether you will become a regular customer.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q05", "question_id": "Q05", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G03", "G04", "G05", "G06"], "substantive_codes": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES"], "coverage_limitation": "The stem compounds a time horizon with an at-least-once event; which clause drives the answer is untested. UNSURE is substantive per the applicable A10 worked example and is counted in V; CANNOT_JUDGE is not. Horizon and event interpretation are referred to WS2.", "forbidden_inference": "Calibrated probability; predicted visits; customers; revenue; demand score; any conversion to a rate", "option_to_state_map": {"DEF_NO": "ANSWERED_SUBSTANTIVE", "UNSURE": "ANSWERED_SUBSTANTIVE", "DEF_YES": "ANSWERED_SUBSTANTIVE", "PROB_NO": "ANSWERED_SUBSTANTIVE", "PROB_YES": "ANSWERED_SUBSTANTIVE", "CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "stimulus_dependency": {"kind": "CONCEPT_CARD_VERSIONED", "stem_cites": "[concept_card_version]", "asymmetry_with": "Q07 declares stimulus_required=true and stimulus_absent_outcome=NOT_SHOWN; Q05/Q10 cite a stimulus but declared nothing before this correction", "route_consequence": "OPEN_ROUTING_03 — recorded as a disclosure, not applied as a show gate", "stimulus_approved": false}, "display_order_version": {"note": "Order is pinned for reproducibility only. The pin itself is an instrument decision (SD-N; A10:272 requires order approval for ALL items); 11 of 13 items declare no pinned order. Any reorder must mint a new display_order_version.", "status": "PROPOSED_PENDING_SD_N (Scientific + instrument; approval OPEN)", "display_order_version": "display_order_v1_P3-01C-VNEXT-0.6.1-CUST-REC"}, "non_substantive_codes": ["CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "display_order_decision": "NEGATIVE_FIRST adopted deliberately to reduce acquiescence. A10 lists positive-first; the reversal is a recorded decision, not an oversight.", "ordinal_only_rationale": "Only a Juster-type 0-10 scale carries a validated probability interpretation (Juster 1966; Brennan & Esslemont, Marketing Bulletin 1994/95, on accuracy for fast-moving consumer goods). A five-point labelled intention scale does not, so every figure from Q05 is ordinal and sample-scoped.", "display_order_rationale": "Acquiescence and positivity bias inflate agreement when the positive pole is presented first. The order does not change the ordinal structure or the permitted analysis."}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept"], "required_for_presentation": true}, {"id": "Q06", "type": "multi_select", "codes": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"NONE": "Tiada satu pun kategori ini", "RETAIL": "Produk runcit", "DESSERTS": "Pencuci mulut", "NOT_SURE": "Tidak pasti", "NON_COFFEE": "Minuman bukan kopi", "LIGHT_MEALS": "Hidangan ringan", "BAKED_PASTRY": "Produk bakeri dan pastri", "COFFEE_ESPRESSO": "Minuman kopi atau espreso", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab", "UNLISTED_CATEGORY_REPORTED": "Kategori lain yang tidak disenaraikan"}, "EN": {"NONE": "None of these categories", "RETAIL": "Retail products", "DESSERTS": "Desserts", "NOT_SURE": "Not sure", "NON_COFFEE": "Non-coffee drinks", "LIGHT_MEALS": "Light meals", "BAKED_PASTRY": "Baked goods and pastries", "COFFEE_ESPRESSO": "Coffee or espresso drinks", "PREFER_NOT_TO_ANSWER": "Prefer not to answer", "UNLISTED_CATEGORY_REPORTED": "Another category not listed"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q06", "wording": {"BM": "Antara kategori berikut dalam menu kafe yang dicadangkan, yang manakah menarik minat anda? Pilih sehingga tiga kategori.", "EN": "Which of the following categories from this proposed café menu would you be interested in? Select up to three."}, "validation": {"id": "Q06", "stem": "Which of the following categories from this proposed café menu would you be interested in? Select up to three.", "type": "multi_select", "class": "ESSENTIAL", "codes": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "D02_PRODUCT_INTEREST", "disposition": "REWRITE_WITH_RESOLVABLE_OTHER", "cap_semantics": {"cap_set_status": "PROPOSED_PENDING_SD_B (Owner; OD-C-01) — the choice counts_toward_max_selections = substantive set (8 codes incl. UNLISTED_CATEGORY_REPORTED and NONE) is retained from v0.6 for determinism but is NOT adopted; the SD-B alternatives (6-listed-only cap; no cap) remain open in CUST02 §6/§7.", "rule_authority": "AUTHORITY_FREE — forced by already-declared REFUSED semantics and the invariant 'max_selections cap applies to substantive codes only'; no scientific choice made", "residual_for_SD_B": "the respondent remark ('up to three from the list') and REC-A-06 ({3 listed}+UNLISTED -> INVALID) are scientific/Owner questions under SD-B and SD-P; not silently changed here.", "deterministic_rule": "PREFER_NOT_TO_ANSWER is the declared refusal code (answer_state REFUSED via option_to_state_map); a refusal is not a substantive selection, never counts toward max_selections, and is exclusive: combined with any category code the answer is INVALID (E_EXCLUSIVE_CODE_CONFLICT). A sole PNTA answer is a REFUSED event, not a cap violation.", "prefer_not_to_answer_counts_toward_max_selections": false}, "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 3, "exclusive_codes": ["NONE", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "permitted_claim": "Per-category selection counts over V; option shares may sum above 100%", "report_sections": ["R04"], "source_original": "CS-09", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Pilih kategori produk yang anda pertimbangkan. Anda boleh memilih sehingga tiga daripada senarai; 'Tiada' ialah pilihan sendiri.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Choose the product categories you would consider. You may pick up to three from the list; 'None' is its own choice.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q06", "question_id": "Q06", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE"], "coverage_limitation": "M2-06 includes an 'Other' category that cannot be fielded as a closed content code. The content of unlisted interest is not captured; only its presence.", "forbidden_inference": "Sales mix; unit sales; category market share; demand", "option_to_state_map": {"NONE": "ANSWERED_SUBSTANTIVE", "RETAIL": "ANSWERED_SUBSTANTIVE", "DESSERTS": "ANSWERED_SUBSTANTIVE", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "NON_COFFEE": "ANSWERED_SUBSTANTIVE", "LIGHT_MEALS": "ANSWERED_SUBSTANTIVE", "BAKED_PASTRY": "ANSWERED_SUBSTANTIVE", "COFFEE_ESPRESSO": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED", "UNLISTED_CATEGORY_REPORTED": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["NOT_SURE", "PREFER_NOT_TO_ANSWER"], "other_code_resolution": {"status": "PROPOSED_PENDING_APPROVAL", "problem": "v0.1 offered OTHER_CATEGORY while forbidding free text and defining no coding scheme, so the code could not be resolved at analysis time.", "resolution": "Replaced by UNLISTED_CATEGORY_REPORTED, a boolean presence flag with a defined meaning: the respondent reports at least one wanted category outside the six listed. It measures presence, never content.", "fallback_if_rejected": "Remove the flag entirely and disclose that unlisted categories are unmeasurable in this instrument."}, "counts_toward_max_selections": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept", "menu"], "required_for_presentation": true}, {"id": "Q07", "type": "ordinal_single", "codes": ["VERY_UNACCEPTABLE", "SOMEWHAT_UNACCEPTABLE", "NEITHER", "SOMEWHAT_ACCEPTABLE", "VERY_ACCEPTABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"NEITHER": "Berkecuali", "CANNOT_JUDGE": "Tidak dapat menilai", "VERY_ACCEPTABLE": "Sangat boleh diterima", "VERY_UNACCEPTABLE": "Sangat tidak boleh diterima", "SOMEWHAT_ACCEPTABLE": "Agak boleh diterima", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab", "SOMEWHAT_UNACCEPTABLE": "Agak tidak boleh diterima"}, "EN": {"NEITHER": "Neither acceptable nor unacceptable", "CANNOT_JUDGE": "Cannot judge", "VERY_ACCEPTABLE": "Very acceptable", "VERY_UNACCEPTABLE": "Very unacceptable", "SOMEWHAT_ACCEPTABLE": "Somewhat acceptable", "PREFER_NOT_TO_ANSWER": "Prefer not to answer", "SOMEWHAT_UNACCEPTABLE": "Somewhat unacceptable"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q07", "wording": {"BM": "Sejauh manakah harga [harga tepat dalam RM] boleh anda terima untuk [produk, saiz, kuantiti, kaedah perkhidmatan dan caj yang dinyatakan dengan tepat] di kafe yang dicadangkan?", "EN": "How acceptable would paying [exact_rm_price] for [one_exact_product_size_quantity_fulfilment_and_charges] at the proposed café be to you?"}, "validation": {"id": "Q07", "stem": "How acceptable would paying [exact_rm_price] for [one_exact_product_size_quantity_fulfilment_and_charges] at the proposed café be to you?", "type": "ordinal_single", "class": "ESSENTIAL_CONDITIONAL", "codes": ["VERY_UNACCEPTABLE", "SOMEWHAT_UNACCEPTABLE", "NEITHER", "SOMEWHAT_ACCEPTABLE", "VERY_ACCEPTABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "D03A_PRICE_ACCEPT", "show_rule": "NOT_SHOWN unless an approved, versioned exact offer stimulus exists. When the stimulus is absent the item is NOT_SHOWN for every unit and R05 returns UNAVAILABLE_MISSING_APPROVED_STIMULUS.", "disposition": "NON_EQUIVALENT_REPLACEMENT", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Acceptability distribution for one exact offer, if and only if that offer is approved", "report_sections": ["R05"], "source_original": "CS-07", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini memaparkan tawaran kafé sebenar (produk, saiz, harga). Jika tiada tawaran diluluskan dipaparkan, soalan ini tidak muncul dan tiada angka kebolehterimaan harga dihasilkan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This shows the exact café offer (product, size, price). If no approved offer is shown, this question does not appear and no price-acceptability figure is produced.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q07", "question_id": "Q07", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "stimulus_required": true, "substantive_codes": ["VERY_UNACCEPTABLE", "SOMEWHAT_UNACCEPTABLE", "NEITHER", "SOMEWHAT_ACCEPTABLE", "VERY_ACCEPTABLE"], "coverage_limitation": "No approved M2 offer exists. M2-10 admits 'latte/americano' (two products) while CS-07 fixes 'latte'.", "forbidden_inference": "WTP curve; price optimum; revenue; comparison to an incompatible M2 offer; any acceptability figure while the stimulus is absent", "option_to_state_map": {"NEITHER": "ANSWERED_SUBSTANTIVE", "CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "VERY_ACCEPTABLE": "ANSWERED_SUBSTANTIVE", "VERY_UNACCEPTABLE": "ANSWERED_SUBSTANTIVE", "SOMEWHAT_ACCEPTABLE": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED", "SOMEWHAT_UNACCEPTABLE": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "stimulus_absent_outcome": "NOT_SHOWN", "stimulus_absent_error_code": "E_OFFER_STIMULUS_MISSING", "stimulus_absent_report_state": "UNAVAILABLE_MISSING_APPROVED_STIMULUS"}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["offer"], "required_for_presentation": true}, {"id": "Q08", "type": "multi_select", "codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"STUDY": "Semasa belajar atau berehat daripada belajar", "SOCIAL": "Untuk berjumpa atau meluangkan masa bersama orang lain", "ON_THE_GO": "Semasa dalam perjalanan atau melalui kawasan tersebut", "WORK_BREAK": "Semasa waktu rehat bekerja", "CANNOT_REMEMBER": "Tidak ingat", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab", "UNLISTED_OCCASION_REPORTED": "Situasi lain yang tidak disenaraikan"}, "EN": {"STUDY": "While studying or taking a study break", "SOCIAL": "To meet or spend time with others", "ON_THE_GO": "While travelling or passing by", "WORK_BREAK": "During a work break", "CANNOT_REMEMBER": "Cannot remember", "PREFER_NOT_TO_ANSWER": "Prefer not to answer", "UNLISTED_OCCASION_REPORTED": "Another occasion not listed"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q08", "wording": {"BM": "Dengan merujuk hanya kepada kunjungan ke kafe sedia ada yang anda laporkan dalam tempoh 30 hari lalu, dalam situasi manakah anda mengunjungi kafe? Pilih semua yang berkenaan.", "EN": "Thinking only about the existing-café visits you reported in the past 30 days, on which occasions did you visit a café? Select all that apply."}, "validation": {"id": "Q08", "stem": "Thinking only about the existing-café visits you reported in the past 30 days, on which occasions did you visit a café? Select all that apply.", "type": "multi_select", "class": "CONDITIONAL_R07", "codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_SOURCE", "construct": "D05A_PAST_OCCASION", "show_rule": "Shown only to units whose Q04 answer is a substantive code other than ZERO. Units with Q04 = CANNOT_REMEMBER are NOT_SHOWN and are counted under R07_ROUTED_OUT_UNKNOWN_RECALL, never silently dropped.", "disposition": "NEW_ITEM", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": null, "exclusive_codes": ["CANNOT_REMEMBER"], "permitted_claim": "Occasion counts among eligible past purchasers, with its own V", "report_sections": ["R07"], "source_original": null, "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini tentang kejadian sebenar lepas anda membeli daripada kafé sedia ada. Ia muncul hanya jika anda melaporkan sekurang-kurangnya satu kejadian sedemikian.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This is about actual past occasions you bought from an existing café. It appears only if you reported at least one such occasion.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q08", "question_id": "Q08", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_SOURCE", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED"], "coverage_limitation": "The occasion bank is a provisional four-category list with no approved source. Unlisted occasion content is not captured.", "forbidden_inference": "Planned future visits; pooling with Q09; time-of-day demand", "option_to_state_map": {"STUDY": "ANSWERED_SUBSTANTIVE", "SOCIAL": "ANSWERED_SUBSTANTIVE", "ON_THE_GO": "ANSWERED_SUBSTANTIVE", "WORK_BREAK": "ANSWERED_SUBSTANTIVE", "CANNOT_REMEMBER": "ANSWERED_NON_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED", "UNLISTED_OCCASION_REPORTED": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01", "Q04"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q09", "type": "multi_select", "codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "NONE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"NONE": "Tiada satu pun situasi ini", "STUDY": "Semasa belajar atau berehat daripada belajar", "SOCIAL": "Untuk berjumpa atau meluangkan masa bersama orang lain", "ON_THE_GO": "Semasa dalam perjalanan atau melalui kawasan tersebut", "WORK_BREAK": "Semasa waktu rehat bekerja", "CANNOT_JUDGE": "Tidak dapat menilai", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab", "UNLISTED_OCCASION_REPORTED": "Situasi lain yang tidak disenaraikan"}, "EN": {"NONE": "None of these occasions", "STUDY": "While studying or taking a study break", "SOCIAL": "To meet or spend time with others", "ON_THE_GO": "While travelling or passing by", "WORK_BREAK": "During a work break", "CANNOT_JUDGE": "Cannot judge", "PREFER_NOT_TO_ANSWER": "Prefer not to answer", "UNLISTED_OCCASION_REPORTED": "Another occasion not listed"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q09", "wording": {"BM": "Sekiranya anda mengunjungi kafe yang dicadangkan ini, dalam situasi manakah anda mungkin memilih untuk datang? Pilih semua yang berkenaan.", "EN": "If you visited this proposed café, on which occasions might you choose to visit? Select all that apply."}, "validation": {"id": "Q09", "stem": "If you visited this proposed café, on which occasions might you choose to visit? Select all that apply.", "type": "multi_select", "class": "CONDITIONAL_R07", "codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "NONE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_SOURCE", "construct": "D05B_PLANNED_OCCASION", "show_rule": "Shown after the versioned concept card. Independent of Q04.", "disposition": "NEW_ITEM", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": null, "exclusive_codes": ["NONE", "CANNOT_JUDGE"], "permitted_claim": "Hypothetical stated occasion counts among substantive responses", "report_sections": ["R07"], "source_original": null, "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini bertanya tentang kejadian yang anda bayangkan melawat kafé dicadangkan. Ia hipotetikal dan berasingan daripada tingkah laku lepas anda.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This asks about occasions you imagine visiting the proposed café. It is hypothetical and separate from your past behaviour.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q09", "question_id": "Q09", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_SOURCE", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "NONE"], "show_rule_conflict": {"do_not": ["silently rewrite the prose", "silently keep only the prose", "treat the conflict as resolved because one reading is more convenient"], "conflict": "The prose is absolute about independence from Q04. The class groups Q09 with Q08, whose show_rule is explicitly Q04-gated. Both cannot govern.", "decision": "OPEN_ROUTING_01 — WS2 scientific + Owner", "declared_class": "CONDITIONAL_R07", "declared_prose": "Shown after the versioned concept card. Independent of Q04.", "preserved_verbatim": true, "governs_until_decided": "the declared class (CONDITIONAL_R07), because a class is the machine-readable field and the prose is a human note"}, "coverage_limitation": "Same provisional bank as Q08.", "forbidden_inference": "Actual visit frequency; time-of-day demand; pooling with Q08", "option_to_state_map": {"NONE": "ANSWERED_SUBSTANTIVE", "STUDY": "ANSWERED_SUBSTANTIVE", "SOCIAL": "ANSWERED_SUBSTANTIVE", "ON_THE_GO": "ANSWERED_SUBSTANTIVE", "WORK_BREAK": "ANSWERED_SUBSTANTIVE", "CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED", "UNLISTED_OCCASION_REPORTED": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept", "occasion"], "required_for_presentation": true}, {"id": "Q10", "type": "ordinal_matrix", "codes": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT", "NOT_APPLICABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"CANNOT_JUDGE": "Tidak dapat menilai", "NOT_APPLICABLE": "Tidak berkenaan", "VERY_IMPORTANT": "Sangat penting", "SLIGHTLY_IMPORTANT": "Sedikit penting", "EXTREMELY_IMPORTANT": "Amat penting", "MODERATELY_IMPORTANT": "Sederhana penting", "NOT_AT_ALL_IMPORTANT": "Langsung tidak penting", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"CANNOT_JUDGE": "Cannot judge", "NOT_APPLICABLE": "Not applicable", "VERY_IMPORTANT": "Very important", "SLIGHTLY_IMPORTANT": "Slightly important", "EXTREMELY_IMPORTANT": "Extremely important", "MODERATELY_IMPORTANT": "Moderately important", "NOT_AT_ALL_IMPORTANT": "Not at all important", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q10", "wording": {"BM": "Bagi setiap ciri kafe yang diterangkan, sejauh manakah pentingnya ciri tersebut kepada anda sekiranya anda memilih untuk mengunjunginya?", "EN": "For each feature of the described café, how important would that feature be to you if you chose to visit?"}, "validation": {"id": "Q10", "stem": "For each feature of the described café, how important would that feature be to you if you chose to visit?", "type": "ordinal_matrix", "class": "CONDITIONAL_R07", "codes": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT", "NOT_APPLICABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "G06_APPROVAL_PENDING", "ordering": {"rule": "Importance is not rank. A respondent may rate every feature VERY_IMPORTANT. No rank order, no composite score and no weight may be derived from these items.", "ranking": null, "forced_ranking": false}, "construct": "D06_EXPERIENCE_PRIORITY", "disposition": "NEW_ITEM", "feature_bank": {"gate": "G06_APPROVAL_PENDING", "approved_bank": null, "author_proposal": {"note": "R1 F-11: A10 v0.3:344 gives an 'Examples:' list of three, which is a drafted example set, not an approved exhaustive bank. F<=6 is a burden cap proposed by the correction author. Neither is a G06 approval.", "F_max": 6, "status": "AUTHOR_PROPOSAL_NOT_G06_APPROVAL"}, "feature_count_F": null}, "top_two_rule": {"guard": "If the anchor set is relabelled without regenerating this set, the numerator becomes undetectably wrong. The evaluator raises E_TOP_TWO_ANCHOR_MISMATCH.", "formula": "100 * (x[VERY_IMPORTANT] + x[EXTREMELY_IMPORTANT]) / V_feature", "predeclared": true, "top_two_categories": ["VERY_IMPORTANT", "EXTREMELY_IMPORTANT"], "valid_only_under_anchor_set": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT"]}, "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Per-feature ordered distribution with its own V_feature, plus the predeclared top-two share per feature", "report_sections": ["R07"], "source_original": null, "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Bagi setiap ciri yang dipaparkan, nilaikan betapa pentingnya ia kepada keputusan anda untuk melawat. 'Tidak Berkenaan' bermaksud ciri tidak ditawarkan; ia bukan skor rendah.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "For each feature shown, rate how important it would be to your decision to visit. 'Not applicable' means the feature is not offered; it is not a low score.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q10", "question_id": "Q10", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "G06_APPROVAL_PENDING", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "feature_count_max": 6, "gate_dependencies": ["G01", "G06", "G05"], "substantive_codes": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT"], "per_feature_record": {"note": "Each feature carries its own valid denominator. There is no item-level V for Q10 and no pooling of features into one denominator.", "V_field": "V_feature", "record_key": ["feature_id", "feature_version", "answer_event_id"], "independent_per_feature": true}, "coverage_limitation": "Feature bank absent. The A10 v0.3:344 'Examples:' list is a drafted example set, not an approved ceiling; F<=6 is an author burden proposal. M2's product taxonomy is unapproved, so Q06 must not be treated as confirming it. Scale anchors reconciled to A10 v0.3 D06 here; any further relabel voids the predeclared top-two set.", "forbidden_inference": "Composite importance score; preference weights; forced ranking; causal satisfaction; revenue; treating format choice as importance", "option_to_state_map": {"CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "NOT_APPLICABLE": "ANSWERED_NON_SUBSTANTIVE", "VERY_IMPORTANT": "ANSWERED_SUBSTANTIVE", "SLIGHTLY_IMPORTANT": "ANSWERED_SUBSTANTIVE", "EXTREMELY_IMPORTANT": "ANSWERED_SUBSTANTIVE", "MODERATELY_IMPORTANT": "ANSWERED_SUBSTANTIVE", "NOT_AT_ALL_IMPORTANT": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "stimulus_dependency": {"kind": "CONCEPT_CARD_VERSIONED", "stem_cites": "the café described above", "asymmetry_with": "Q07 declares stimulus_required=true and stimulus_absent_outcome=NOT_SHOWN; Q05/Q10 cite a stimulus but declared nothing before this correction", "route_consequence": "OPEN_ROUTING_03 — recorded as a disclosure, not applied as a show gate", "stimulus_approved": false}, "non_substantive_codes": ["NOT_APPLICABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept", "features"], "required_for_presentation": true}, {"id": "Q11", "type": "nominal_single", "codes": ["DINE_IN", "TAKEAWAY", "EITHER_EQUALLY", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"DINE_IN": "Makan atau minum di premis", "TAKEAWAY": "Bawa pulang", "CANNOT_JUDGE": "Tidak dapat menilai", "EITHER_EQUALLY": "Kedua-duanya sama", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"DINE_IN": "Dine-in", "TAKEAWAY": "Takeaway", "CANNOT_JUDGE": "Cannot judge", "EITHER_EQUALLY": "Either equally", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q11", "wording": {"BM": "Bagi tawaran kafe yang dicadangkan, kaedah perkhidmatan yang manakah akan menjadi pilihan utama anda?", "EN": "For the proposed café offer, which service format would you mainly choose?"}, "validation": {"id": "Q11", "stem": "For the proposed café offer, which service format would you mainly choose?", "type": "nominal_single", "class": "OPTIONAL_CONTEXT", "codes": ["DINE_IN", "TAKEAWAY", "EITHER_EQUALLY", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_OWNER", "construct": "FMT01_FORMAT_CHOICE", "disposition": "RESEARCH_ONLY", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "None in a report until the construct is registered and an Owner decision authorises a section", "report_sections": [], "source_original": "CS-08", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Jika format kafé (contohnya dine-in atau bawa pulang) dipaparkan, ini bertanya format mana anda akan gunakan. Ia pilihan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "If the café format (for example dine-in or takeaway) is shown, this asks which format you would use. It is optional.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q11", "question_id": "Q11", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_6_1", "question_version": "BLOCKED_OWNER", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT", "locale_bm_correction_note": "v0.6 IA-D07 claimed 'Updated BM similarly' but left four enumerated formats against two codes (REC-LNG-01). v0.6.1 removed the two unbacked strings ('makan di tempat duduk', 'Ambil-ambil'); whether either is a legitimate synonym is for the translation authority (SD-P), not for this author. All BM text remains PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING."}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["DINE_IN", "TAKEAWAY", "EITHER_EQUALLY"], "report_disposition": "RESEARCH_ONLY_OR_OWNER_DECISION", "coverage_limitation": "No A10 construct. Rendering is suppressed, not annotated.", "forbidden_inference": "Ordered D06 importance; spending; visit frequency", "option_to_state_map": {"DINE_IN": "ANSWERED_SUBSTANTIVE", "TAKEAWAY": "ANSWERED_SUBSTANTIVE", "CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "EITHER_EQUALLY": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q12", "type": "nominal_single", "codes": ["WALK", "MOTORCYCLE", "CAR", "PUBLIC_TRANSPORT", "OTHER", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"CAR": "Kereta", "WALK": "Berjalan kaki", "OTHER": "Lain-lain", "NOT_SURE": "Tidak pasti", "MOTORCYCLE": "Motosikal", "PUBLIC_TRANSPORT": "Pengangkutan awam", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"CAR": "Car", "WALK": "Walking", "OTHER": "Other", "NOT_SURE": "Not sure", "MOTORCYCLE": "Motorcycle", "PUBLIC_TRANSPORT": "Public transport", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q12", "wording": {"BM": "Apakah kaedah pengangkutan yang biasanya anda gunakan untuk pergi ke [nama kawasan]?", "EN": "What is your usual way of travelling to [named area]?"}, "validation": {"id": "Q12", "stem": "What is your usual way of travelling to [named area]?", "type": "nominal_single", "class": "OPTIONAL_CONTEXT", "codes": ["WALK", "MOTORCYCLE", "CAR", "PUBLIC_TRANSPORT", "OTHER", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "GEO_TRANSPORT_TO_AREA_01", "disposition": "OPTIONAL_CONTEXT", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Descriptive travel-to-area mode distribution with a limited-context qualifier", "report_sections": ["R08"], "source_original": "CS-12", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Pilih cara anda akan pergi ke kawasan itu. 'Lain-lain' direkodkan tetapi bukan kategori dalam taburan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Choose how you would travel to the area. 'Other' is recorded but is not a category in the distribution.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q12", "question_id": "Q12", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G07"], "substantive_codes": ["WALK", "MOTORCYCLE", "CAR", "PUBLIC_TRANSPORT"], "coverage_limitation": "Transport to the area is not transport to the café. OTHER has no coding scheme and is not treated as a category.", "forbidden_inference": "Travel time; routing; precise origin; café-trip mode; distance", "option_to_state_map": {"CAR": "ANSWERED_SUBSTANTIVE", "WALK": "ANSWERED_SUBSTANTIVE", "OTHER": "ANSWERED_NON_SUBSTANTIVE", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "MOTORCYCLE": "ANSWERED_SUBSTANTIVE", "PUBLIC_TRANSPORT": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["NOT_SURE", "PREFER_NOT_TO_ANSWER", "OTHER"], "report_scope_qualifier": "LIMITED_CONTEXT", "non_substantive_reasons": {"OTHER": "UNCODABLE_OTHER — the respondent gave an answer that falls outside the approved category set; it is a real answer event (counted in A) but it can never enter a category distribution's valid denominator (never in V)."}}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q13", "type": "ordinal_single", "codes": ["LT_RM8", "RM8_TO_1199", "RM12_TO_1499", "RM15_TO_1799", "GE_RM18", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"LT_RM8": "Kurang daripada RM8", "GE_RM18": "RM18 atau lebih", "NOT_SURE": "Tidak pasti", "RM8_TO_1199": "RM8 hingga RM11.99", "RM12_TO_1499": "RM12 hingga RM14.99", "RM15_TO_1799": "RM15 hingga RM17.99", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"LT_RM8": "Below RM8", "GE_RM18": "RM18 or more", "NOT_SURE": "Not sure", "RM8_TO_1199": "RM8–RM11.99", "RM12_TO_1499": "RM12–RM14.99", "RM15_TO_1799": "RM15–RM17.99", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q13", "wording": {"BM": "Berapakah harga yang anda jangkakan untuk [latte saiz sederhana yang diminum di premis seperti yang ditakrifkan]?", "EN": "What would you expect to pay for [defined item: medium latte, dine-in]?"}, "validation": {"id": "Q13", "stem": "What would you expect to pay for [defined item: medium latte, dine-in]?", "type": "ordinal_single", "class": "OPTIONAL_CONTEXT", "codes": ["LT_RM8", "RM8_TO_1199", "RM12_TO_1499", "RM15_TO_1799", "GE_RM18", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_OWNER", "construct": "EXP01_PRICE_EXPECTATION", "rationale": "P3IR-07. The original CS-07 was the only price measure ever classified DESCRIPTIVE in the research trace. Removing it entirely destroyed that signal; restoring it as a SEPARATE construct preserves the measurement without mislabelling it as R05.", "disposition": "RESTORED_FROM_ORIGINAL_AS_SEPARATE_CONSTRUCT", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Banded price expectation, upper-bound language mandatory, only if an Owner decision authorises a section", "report_sections": [], "source_original": "CS-07", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini bertanya harga yang anda jangka bayar untuk item tertentu. Ia penyelidikan sahaja dan bukan soalan kebolehterimaan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This asks the price you would expect to pay for a defined item. It is research-only and is not the same as the acceptability question.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q13", "question_id": "Q13", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_OWNER", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["LT_RM8", "RM8_TO_1199", "RM12_TO_1499", "RM15_TO_1799", "GE_RM18"], "report_disposition": "RESEARCH_ONLY_OR_OWNER_DECISION", "coverage_limitation": "Upper-bound language is mandatory. Hypothetical bias is unquantified.", "forbidden_inference": "Any identification with D03A or R05; acceptability; WTP; price optimum", "option_to_state_map": {"LT_RM8": "ANSWERED_SUBSTANTIVE", "GE_RM18": "ANSWERED_SUBSTANTIVE", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "RM8_TO_1199": "ANSWERED_SUBSTANTIVE", "RM12_TO_1499": "ANSWERED_SUBSTANTIVE", "RM15_TO_1799": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["NOT_SURE", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}]	2026-12-06 01:00:44.895682+08
\.


--
-- Data for Name: cq_campaigns; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_campaigns (id, assessment_id, owner_user_id, release_id, created_at) FROM stdin;
\.


--
-- Data for Name: cq_consent_events; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_consent_events (id, session_id, revision, request_id, request_hash, consented, version, created_at) FROM stdin;
\.


--
-- Data for Name: cq_effective_answers; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_effective_answers (session_id, slot_id, answer_event_id, state, context_digest, revision, created_at) FROM stdin;
\.


--
-- Data for Name: cq_lifecycle_events; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_lifecycle_events (id, session_id, revision, request_id, request_hash, action, created_at) FROM stdin;
\.


--
-- Data for Name: cq_manifest_releases; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_manifest_releases (id, manifest_hash, policy_hash, manifest_json, policy_json, source_class, created_at) FROM stdin;
60349a63-e3a1-4a19-a323-12462a4c0dd8	da985c927717d68ad6bbaea3f0c13e8f8a89022b85a6ce762bd659b7d971d8ce	a0aad5d7fbf12b39fc2d9cae9a15364d24d76bc5184195d449f2209045de790f	{"lane": "BASELINE", "mode": "C0", "title": "Isolated questionnaire test", "locales": ["EN", "BM"], "stimuli": {}, "version": "SYNTHETIC-b6b36094-f57a-463e-9a33-751e1d32a188", "questions": [{"id": "Q01", "type": "multi_select_with_exclusive_terminals", "codes": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH", "RARELY", "NEVER", "NOT_SURE"], "labels": {"BM": {"LIVE": "Saya tinggal di kawasan ini", "WORK": "Saya bekerja di kawasan ini", "NEVER": "Tidak pernah", "STUDY": "Saya belajar di kawasan ini", "RARELY": "Jarang", "NOT_SURE": "Tidak pasti", "PASS_THROUGH": "Saya melalui kawasan ini", "RUN_BUSINESS": "Saya menjalankan perniagaan di kawasan ini", "VISIT_PURPOSE": "Saya datang ke kawasan ini untuk aktiviti atau tujuan lain"}, "EN": {"LIVE": "I live in this area", "WORK": "I work in this area", "NEVER": "Never", "STUDY": "I study in this area", "RARELY": "Rarely", "NOT_SURE": "Not sure", "PASS_THROUGH": "I pass through this area", "RUN_BUSINESS": "I operate a business in this area", "VISIT_PURPOSE": "I visit this area for activities or other purposes"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q01", "wording": {"BM": "Antara yang berikut, yang manakah menerangkan hubungan anda dengan [nama kawasan]? Pilih semua yang berkenaan. Jika tiada yang berkenaan, pilih satu daripada pilihan selebihnya.", "EN": "Which of the following describe your connection to [named area]? Select all that apply. If none apply, select one of: Rarely, Never, Not sure."}, "validation": {"id": "Q01", "stem": "Which of the following describe your connection to [named area]? Select all that apply. If none apply, select one of: Rarely, Never, Not sure.", "type": "multi_select_with_exclusive_terminals", "class": "ESSENTIAL_SCREEN", "codes": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH", "RARELY", "NEVER", "NOT_SURE"], "status": "BLOCKED_MEASUREMENT", "construct": "G01_AREA_AFFILIATION", "disposition": "REWRITE_WITH_ROUTE_OUTS_RESTORED", "display_order": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH", "RARELY", "NEVER", "NOT_SURE"], "max_selections": null, "exclusive_codes": ["RARELY", "NEVER", "NOT_SURE"], "permitted_claim": "Overlapping affiliation counts and the separate counts of RARELY, NEVER and NOT_SURE screen-outs, with I/Q/S/A/V", "report_sections": ["R02", "R08"], "source_original": "CS-01", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Pilih semua keterangan yang berkaitan. 'Jarang', 'Tidak pernah' dan 'Tidak pasti' ialah pilihan berasingan — pilih satu daripadanya jika tiada yang lain sesuai. Memilih lebih daripada satu keterangan tidak mengira anda lebih daripada sekali.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Select all the descriptions that apply. 'Rarely', 'Never' and 'Not sure' are separate choices — pick one of them if none of the others fit. Choosing more than one description does not count you more than once.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q01", "question_id": "Q01", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_6_1", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06", "G07", "G08"], "substantive_codes": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH"], "eligibility_effect": {"note": "PROPOSED_PENDING_SD_A (Scientific + Owner; NOT adopted): single Q01 disposition rule — see eligibility_effect.disposition_rule (the sole rule source). (1) exclusive terminal co-selected with affiliation: terminal wins (RARELY/NEVER -> AREA_OUTSIDE; NOT_SURE -> AREA_UNKNOWN); (2) sole terminal likewise; (3) any code not in `codes` -> REJECT -> answer_state INVALID, Q01_SCREEN SCREEN_INVALID (unknown_code_policy REJECT is the only unknown-code exit; it is NOT AREA_UNKNOWN); (4) empty -> AREA_UNKNOWN; (5) affiliations only -> ELIGIBLE. 'INVALID at Q01 screen' is the subtracted SCREEN_INVALID partition term of the Q_pre/Q_post formula, not a competing route.", "NEVER": "AREA_OUTSIDE", "RARELY": "AREA_OUTSIDE", "default": "ELIGIBLE", "NOT_SURE": "AREA_UNKNOWN", "disposition_rule": {"note": "v0.6 encoded the same terminal-wins choice using adoption language while still leaving three competing clauses in the bytes; v0.6.1 keeps the choice (required for determinism) but deletes every competing clause and re-marks it as a proposal for SD-A.", "rules": [{"n": 1, "case": "exclusive terminal (RARELY, NEVER, NOT_SURE) co-selected with any affiliation code", "disposition": "terminal wins: RARELY/NEVER -> AREA_OUTSIDE; NOT_SURE -> AREA_UNKNOWN; never INVALID, never ELIGIBLE"}, {"n": 2, "case": "sole exclusive terminal", "disposition": "RARELY/NEVER -> AREA_OUTSIDE; NOT_SURE -> AREA_UNKNOWN"}, {"n": 3, "case": "any selected code not in `codes` (unknown code)", "disposition": "REJECT: item answer_state = INVALID; Q01_SCREEN = SCREEN_INVALID; unit leaves the funnel via the SCREEN_INVALID partition term; never AREA_UNKNOWN, never ELIGIBLE (unknown_code_policy REJECT is the single rule)"}, {"n": 4, "case": "empty answer", "disposition": "AREA_UNKNOWN (default_when_empty)"}, {"n": 5, "case": "affiliation codes only (any overlap, all in `codes`)", "disposition": "ELIGIBLE (default)"}], "status": "PROPOSED_PENDING_SD_A (Scientific + Owner; NOT adopted)", "totality": "Every possible Q01 answer set maps to exactly one of {AREA_OUTSIDE, AREA_UNKNOWN, SCREEN_INVALID, ELIGIBLE}; every value of routing_model.route_inputs.Q01_SCREEN has exactly one declared exit (routing_model.screen_value_exits).", "single_rule_source": "items[0]/eligibility_effect/disposition_rule is the ONLY source of the Q01 screen disposition. The general exclusive-conflict->INVALID clauses (denominator_invariants, single_select_and_multi_select_guards, E_EXCLUSIVE_CODE_CONFLICT) and the INVALID answer-state trigger list DO NOT apply to Q01. There is no competing disposition anywhere in this contract."}, "default_when_empty": "AREA_UNKNOWN", "unknown_code_policy": "REJECT"}, "coverage_limitation": "Affiliation categories are proposed; the geographic predicate that turns them into eligibility is not approved (Task B / SD-02 formal).", "forbidden_inference": "Respondent residence; residential totals; demand counts; treating NOT_SURE as eligible or ineligible", "legacy_successor_map": {"rule": "Each code declares whether it is comparable to a legacy CS-01 code. A code with no successor must not be pooled with any other code, and legacy and successor distributions must not be pooled without a declared comparability rule.", "entries": {"LIVE": {"legacy": "CS-01 LIVE", "successor": "LIVE", "comparability": "COMPARABLE"}, "WORK": {"legacy": "CS-01 WORK", "successor": "WORK", "comparability": "COMPARABLE"}, "NEVER": {"class": "SCREEN_OUT_TERMINAL", "legacy": "CS-01 NEVER", "successor": "NEVER", "comparability": "COMPARABLE"}, "STUDY": {"legacy": "CS-01 STUDY", "successor": "STUDY", "comparability": "COMPARABLE"}, "RARELY": {"class": "SCREEN_OUT_TERMINAL", "legacy": "CS-01 RARELY", "successor": "RARELY", "comparability": "COMPARABLE"}, "NOT_SURE": {"class": "SCREEN_OUT_TERMINAL", "legacy": "CS-01 NOT_SURE", "successor": "NOT_SURE", "comparability": "COMPARABLE"}, "PASS_THROUGH": {"legacy": "CS-01 PASS_THROUGH", "successor": "PASS_THROUGH", "comparability": "COMPARABLE"}, "RUN_BUSINESS": {"legacy": "CS-01 RUN_BUSINESS", "successor": "RUN_BUSINESS", "comparability": "COMPARABLE"}, "VISIT_PURPOSE": {"note": "No REGULAR_VISIT counterpart exists anywhere in the candidate. This code is retained as a distinct construct and must never be pooled with PASS_THROUGH or with any other code. A successor concept is a scientific decision, not a documentary one, and is NOT made here.", "action": "RETAIN_AS_DISTINCT", "legacy": "CS-01 VISIT_PURPOSE", "successor": null, "comparability": "NOT_COMPARABLE"}}}, "display_order_version": {"note": "Order is pinned for reproducibility only. The pin itself is an instrument decision (SD-N; A10:272 requires order approval for ALL items); 11 of 13 items declare no pinned order. Any reorder must mint a new display_order_version.", "status": "PROPOSED_PENDING_SD_N (Scientific + instrument; approval OPEN)", "display_order_version": "display_order_v1_P3-01C-VNEXT-0.6.1-CUST-REC"}, "non_substantive_codes": ["NEVER", "NOT_SURE", "RARELY"]}, "feature_ids": [], "dependencies": [], "required_for_answer": true, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q02", "type": "ordinal_single", "codes": ["NONE", "DAYS_1_3", "DAYS_4_10", "DAYS_11_20", "DAYS_GT_20", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"NONE": "0 hari", "DAYS_1_3": "1–3 hari", "DAYS_4_10": "4–10 hari", "DAYS_11_20": "11–20 hari", "DAYS_GT_20": "21–28 hari", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"NONE": "0 days", "DAYS_1_3": "1–3 days", "DAYS_4_10": "4–10 days", "DAYS_11_20": "11–20 days", "DAYS_GT_20": "21–28 days", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q02", "wording": {"BM": "Dalam tempoh empat minggu yang lalu, pada berapa hari yang berbeza anda berada secara fizikal di [nama kawasan]? Kira setiap hari sekali sahaja, walaupun anda datang lebih daripada sekali.", "EN": "In the last four weeks, on how many days were you physically present in [named area]? Please count each day once, even if you were there more than once that day."}, "validation": {"id": "Q02", "stem": "In the last four weeks, on how many days were you physically present in [named area]? Please count each day once, even if you were there more than once that day.", "type": "ordinal_single", "class": "ESSENTIAL_SCREEN", "codes": ["NONE", "DAYS_1_3", "DAYS_4_10", "DAYS_11_20", "DAYS_GT_20", "PREFER_NOT_TO_ANSWER"], "status": "SCIENTIFIC_APPROVAL_PENDING", "construct": "G01_AREA_PRESENCE_FREQUENCY", "disposition": "REWRITE_BLOCKED_SOURCE", "recall_unit": {"unit": "days_present", "disjoint": true, "band_edges": {"NONE": [0, 0], "DAYS_1_3": [1, 3], "DAYS_4_10": [4, 10], "DAYS_11_20": [11, 20], "DAYS_GT_20": [21, 28]}, "exhaustive": true, "counting_rule": "one calendar day counted once regardless of number of separate presences", "reference_period": "last_four_weeks", "reference_period_days": 28, "covers_all_integers_0_to_28": true, "alternative_proposed_NOT_APPLIED": {"unit": "visits_per_four_weeks", "rationale": "Option B of GATE-01. Not applied: it is a different construct and would require a new question version, a comparability note and scientific approval. Recorded so the choice is visible, not implicit.", "authority_required": "WS2 scientific + Owner"}}, "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "note": "Q02 is treated as a pre-screen item under the item_show_gate Q02=ALWAYS staging, which is PROPOSED_PENDING_SD_C_SD_I (Scientific + Owner; NOT adopted); REFUSED is an answer event on the screen but does not affect area eligibility. Single answer state for PREFER_NOT_TO_ANSWER on Q02: REFUSED (via option_to_state_map; see refusal_and_state_semantics.answer_state_precedence_rule). It is NOT an ANSWERED_NON_SUBSTANTIVE event.", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE"}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Four-week days-present band distribution among displayed units, with I/Q/S/A/V, once the band scale is scientifically approved", "report_sections": ["R02", "R08"], "source_original": "CS-02", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Kira hari kalendar berasingan dalam tempoh empat minggu yang dinyatakan; lebih daripada satu lawatan pada satu hari dikira sebagai satu hari.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Count separate calendar days in the stated four-week period; more than one visit on a single day counts as one day.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q02", "question_id": "Q02", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_6", "question_version": "SCIENTIFIC_APPROVAL_PENDING", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G07"], "substantive_codes": ["NONE", "DAYS_1_3", "DAYS_4_10", "DAYS_11_20", "DAYS_GT_20"], "coverage_limitation": "Bands are source-faithful to the recovered CS-02 item. The recall window is four weeks, NOT a calendar month; the two are not interchangeable and no calendar-month figure may be derived from this item. Recall validity over four weeks is untested. Any eligibility use of this item remains SCIENTIFIC_APPROVAL_PENDING: no geographic threshold is created here.", "forbidden_inference": "Calendar-month visit frequency; visits rather than days; dwell time; café footfall; guaranteed local customers; pedestrian counts; any eligibility threshold derived from these bands", "option_to_state_map": {"NONE": "ANSWERED_SUBSTANTIVE", "DAYS_1_3": "ANSWERED_SUBSTANTIVE", "DAYS_4_10": "ANSWERED_SUBSTANTIVE", "DAYS_11_20": "ANSWERED_SUBSTANTIVE", "DAYS_GT_20": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q03", "type": "nominal_single", "codes": ["HOME", "WORKPLACE", "STUDY_LOCATION", "OTHER_ACTIVITY", "VARIES", "DECLINE", "NOT_SURE"], "labels": {"BM": {"HOME": "Rumah", "VARIES": "Berubah-ubah", "DECLINE": "Memilih untuk tidak menjawab", "NOT_SURE": "Tidak pasti", "WORKPLACE": "Tempat kerja", "OTHER_ACTIVITY": "Tempat aktiviti lain", "STUDY_LOCATION": "Tempat belajar"}, "EN": {"HOME": "Home", "VARIES": "It varies", "DECLINE": "Prefer not to answer", "NOT_SURE": "Not sure", "WORKPLACE": "Workplace", "OTHER_ACTIVITY": "Another activity location", "STUDY_LOCATION": "Place of study"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q03", "wording": {"BM": "Jika anda memutuskan untuk mengunjungi kafe yang diterangkan di atas, dari manakah kemungkinan besar anda akan memulakan perjalanan tersebut?", "EN": "If you decided to visit the café described above, where would you most likely begin that journey?"}, "validation": {"id": "Q03", "stem": "If you decided to visit the café described above, where would you most likely begin that journey?", "type": "nominal_single", "class": "ESSENTIAL", "codes": ["HOME", "WORKPLACE", "STUDY_LOCATION", "OTHER_ACTIVITY", "VARIES", "DECLINE", "NOT_SURE"], "status": "BLOCKED_SOURCE", "construct": "GEO_ORIGIN_TYPE_01", "disposition": "NON_EQUIVALENT_REPLACEMENT_BLOCKED_SOURCE", "refusal_route": "DECLINE_OPTION", "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Counts and shares of stated likely origin TYPE among item-valid units, as a hypothetical self-report", "report_sections": ["R08"], "source_original": "CS-11", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini bertanya tentang jenis tempat anda akan memulakan perjalanan — contohnya rumah, tempat kerja atau belajar. Ia soalan hipotetikal tentang jenis asalan, bukan lokasi rumah atau tempat kerja yang disahkan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This asks about the kind of place you would start a journey from — for example home, work or study. It is a hypothetical question about the type of origin, not a verified home or work location.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q03", "question_id": "Q03", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_SOURCE", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G03", "G05"], "substantive_codes": ["HOME", "WORKPLACE", "STUDY_LOCATION", "OTHER_ACTIVITY", "VARIES"], "coverage_limitation": "No A10 construct and no research anchor exist for this construct. GEO v0.2 supplies an identifier and a scope, not a validated construct definition.", "forbidden_inference": "Exact home or work location; actual trips; commute length; individual catchment; journey distance; demand", "option_to_state_map": {"HOME": "ANSWERED_SUBSTANTIVE", "rule": "Option values never appear in answer_state. DECLINE is an option whose recorded answer_state is REFUSED; NOT_SURE is an option whose recorded answer_state is ANSWERED_NON_SUBSTANTIVE. This is what makes REFUSED reachable on this item without conflating an option code with a transport/answer state.", "VARIES": "ANSWERED_SUBSTANTIVE", "DECLINE": "REFUSED", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "WORKPLACE": "ANSWERED_SUBSTANTIVE", "OTHER_ACTIVITY": "ANSWERED_SUBSTANTIVE", "STUDY_LOCATION": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["DECLINE", "NOT_SURE"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept"], "required_for_presentation": true}, {"id": "Q04", "type": "ordinal_single", "codes": ["ZERO", "ONE", "TWO_THREE", "FOUR_SEVEN", "EIGHT_PLUS", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"ONE": "1 kali", "ZERO": "0 kali", "TWO_THREE": "2–3 kali", "EIGHT_PLUS": "8 kali atau lebih", "FOUR_SEVEN": "4–7 kali", "CANNOT_REMEMBER": "Tidak ingat", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"ONE": "1 occasion", "ZERO": "0 occasions", "TWO_THREE": "2–3 occasions", "EIGHT_PLUS": "8 or more occasions", "FOUR_SEVEN": "4–7 occasions", "CANNOT_REMEMBER": "Cannot remember", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q04", "wording": {"BM": "Dalam tempoh 30 hari yang lalu, berapa kali anda membeli makanan atau minuman daripada kafe yang sedia ada?", "EN": "In the past 30 days, on how many occasions have you bought food or a drink from an existing café?"}, "validation": {"id": "Q04", "stem": "In the past 30 days, on how many occasions have you bought food or a drink from an existing café?", "type": "ordinal_single", "class": "ESSENTIAL", "codes": ["ZERO", "ONE", "TWO_THREE", "FOUR_SEVEN", "EIGHT_PLUS", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "D04_EXISTING_USE", "disposition": "NON_EQUIVALENT_REWRITE", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "30-day recall-band distribution with I/Q/S/A/V; no mean reconstructed from bands", "report_sections": ["R06"], "source_original": "CS-03", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Fikirkan kafé sedia ada yang anda benar-benar membeli daripadanya dalam 30 hari lepas. Pesanan yang anda ambil sendiri dikira; pesanan dalam talian sahaja tidak dikira.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Think about existing cafés you actually bought from in the past 30 days. Orders you collected in person count; purely online-only orders do not.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q04", "question_id": "Q04", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G03", "G04", "G05"], "substantive_codes": ["ZERO", "ONE", "TWO_THREE", "FOUR_SEVEN", "EIGHT_PLUS"], "coverage_limitation": "The 30-day window is A10's; the 7-day item was the pre-registered one. Recall validity for 30 days is untested.", "forbidden_inference": "New-café conversion; sales forecast; exact purchase count; pooling with the original 7-day item", "option_to_state_map": {"ONE": "ANSWERED_SUBSTANTIVE", "ZERO": "ANSWERED_SUBSTANTIVE", "TWO_THREE": "ANSWERED_SUBSTANTIVE", "EIGHT_PLUS": "ANSWERED_SUBSTANTIVE", "FOUR_SEVEN": "ANSWERED_SUBSTANTIVE", "CANNOT_REMEMBER": "ANSWERED_NON_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q05", "type": "ordinal_single", "codes": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"DEF_NO": "Pasti tidak akan", "UNSURE": "Tidak pasti", "DEF_YES": "Pasti akan", "PROB_NO": "Mungkin tidak akan", "PROB_YES": "Mungkin akan", "CANNOT_JUDGE": "Tidak dapat menilai berdasarkan penerangan", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"DEF_NO": "Definitely unlikely", "UNSURE": "Unsure", "DEF_YES": "Definitely likely", "PROB_NO": "Probably unlikely", "PROB_YES": "Probably likely", "CANNOT_JUDGE": "Cannot judge from the description", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q05", "wording": {"BM": "Jika kafe yang diterangkan di atas dibuka di [nama kawasan], sejauh manakah kemungkinan anda akan mengunjunginya sekurang-kurangnya sekali dalam tempoh tiga bulan pertama selepas pembukaannya?", "EN": "If the café described in [concept_card_version] opened in [named area], how likely would you be to visit it at least once during its first three months?"}, "validation": {"id": "Q05", "stem": "If the café described in [concept_card_version] opened in [named area], how likely would you be to visit it at least once during its first three months?", "type": "ordinal_single", "class": "ESSENTIAL", "codes": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "D01_CONCEPT_INTENT", "disposition": "REWRITE_COMPOUND", "display_order": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "numerator_rule": {"formula": "100 * (x[DEF_YES] + x[PROB_YES]) / V", "authority": "SCIENTIFIC_APPROVAL_PENDING — predeclared by the correction author, awaiting WS2 review of the first-visit horizon and event interpretation", "denominator": "V for this item, version and stimulus", "predeclared": true, "output_label": "stated first-three-month interest", "expressly_not": ["numeric chance of visiting", "predicted visits", "realised visits", "sales", "population-wide probability"], "applied_only_when": "V > 0", "numerator_categories": ["DEF_YES", "PROB_YES"], "max_single_category_override": null}, "exclusive_codes": [], "ordinal_meaning": {"note": "Display order is presentation. Ordinal meaning is the declared mapping. The two are separate fields so a display-order change cannot silently change the scale.", "DEF_NO": 1, "UNSURE": 3, "DEF_YES": 5, "PROB_NO": 2, "PROB_YES": 4}, "permitted_claim": "Five-category ordinal distribution, plus the predeclared DEF_YES + PROB_YES share of the item-specific V, labelled as stated interest only", "report_sections": ["R03"], "source_original": "CS-06", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "'Tiga bulan pertama' bermaksud 90 hari pertama selepas kafé dibuka. Kami bertanya sejauh mana kemungkinan anda melawat sekurang-kurangnya sekali dalam tempoh itu — bukan sama ada anda akan menjadi pelanggan tetap.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "'First three months' means the first 90 days after the café opens. We ask how likely you are to visit at least once in that window — not whether you will become a regular customer.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q05", "question_id": "Q05", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G03", "G04", "G05", "G06"], "substantive_codes": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES"], "coverage_limitation": "The stem compounds a time horizon with an at-least-once event; which clause drives the answer is untested. UNSURE is substantive per the applicable A10 worked example and is counted in V; CANNOT_JUDGE is not. Horizon and event interpretation are referred to WS2.", "forbidden_inference": "Calibrated probability; predicted visits; customers; revenue; demand score; any conversion to a rate", "option_to_state_map": {"DEF_NO": "ANSWERED_SUBSTANTIVE", "UNSURE": "ANSWERED_SUBSTANTIVE", "DEF_YES": "ANSWERED_SUBSTANTIVE", "PROB_NO": "ANSWERED_SUBSTANTIVE", "PROB_YES": "ANSWERED_SUBSTANTIVE", "CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "stimulus_dependency": {"kind": "CONCEPT_CARD_VERSIONED", "stem_cites": "[concept_card_version]", "asymmetry_with": "Q07 declares stimulus_required=true and stimulus_absent_outcome=NOT_SHOWN; Q05/Q10 cite a stimulus but declared nothing before this correction", "route_consequence": "OPEN_ROUTING_03 — recorded as a disclosure, not applied as a show gate", "stimulus_approved": false}, "display_order_version": {"note": "Order is pinned for reproducibility only. The pin itself is an instrument decision (SD-N; A10:272 requires order approval for ALL items); 11 of 13 items declare no pinned order. Any reorder must mint a new display_order_version.", "status": "PROPOSED_PENDING_SD_N (Scientific + instrument; approval OPEN)", "display_order_version": "display_order_v1_P3-01C-VNEXT-0.6.1-CUST-REC"}, "non_substantive_codes": ["CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "display_order_decision": "NEGATIVE_FIRST adopted deliberately to reduce acquiescence. A10 lists positive-first; the reversal is a recorded decision, not an oversight.", "ordinal_only_rationale": "Only a Juster-type 0-10 scale carries a validated probability interpretation (Juster 1966; Brennan & Esslemont, Marketing Bulletin 1994/95, on accuracy for fast-moving consumer goods). A five-point labelled intention scale does not, so every figure from Q05 is ordinal and sample-scoped.", "display_order_rationale": "Acquiescence and positivity bias inflate agreement when the positive pole is presented first. The order does not change the ordinal structure or the permitted analysis."}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept"], "required_for_presentation": true}, {"id": "Q06", "type": "multi_select", "codes": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"NONE": "Tiada satu pun kategori ini", "RETAIL": "Produk runcit", "DESSERTS": "Pencuci mulut", "NOT_SURE": "Tidak pasti", "NON_COFFEE": "Minuman bukan kopi", "LIGHT_MEALS": "Hidangan ringan", "BAKED_PASTRY": "Produk bakeri dan pastri", "COFFEE_ESPRESSO": "Minuman kopi atau espreso", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab", "UNLISTED_CATEGORY_REPORTED": "Kategori lain yang tidak disenaraikan"}, "EN": {"NONE": "None of these categories", "RETAIL": "Retail products", "DESSERTS": "Desserts", "NOT_SURE": "Not sure", "NON_COFFEE": "Non-coffee drinks", "LIGHT_MEALS": "Light meals", "BAKED_PASTRY": "Baked goods and pastries", "COFFEE_ESPRESSO": "Coffee or espresso drinks", "PREFER_NOT_TO_ANSWER": "Prefer not to answer", "UNLISTED_CATEGORY_REPORTED": "Another category not listed"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q06", "wording": {"BM": "Antara kategori berikut dalam menu kafe yang dicadangkan, yang manakah menarik minat anda? Pilih sehingga tiga kategori.", "EN": "Which of the following categories from this proposed café menu would you be interested in? Select up to three."}, "validation": {"id": "Q06", "stem": "Which of the following categories from this proposed café menu would you be interested in? Select up to three.", "type": "multi_select", "class": "ESSENTIAL", "codes": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "D02_PRODUCT_INTEREST", "disposition": "REWRITE_WITH_RESOLVABLE_OTHER", "cap_semantics": {"cap_set_status": "PROPOSED_PENDING_SD_B (Owner; OD-C-01) — the choice counts_toward_max_selections = substantive set (8 codes incl. UNLISTED_CATEGORY_REPORTED and NONE) is retained from v0.6 for determinism but is NOT adopted; the SD-B alternatives (6-listed-only cap; no cap) remain open in CUST02 §6/§7.", "rule_authority": "AUTHORITY_FREE — forced by already-declared REFUSED semantics and the invariant 'max_selections cap applies to substantive codes only'; no scientific choice made", "residual_for_SD_B": "the respondent remark ('up to three from the list') and REC-A-06 ({3 listed}+UNLISTED -> INVALID) are scientific/Owner questions under SD-B and SD-P; not silently changed here.", "deterministic_rule": "PREFER_NOT_TO_ANSWER is the declared refusal code (answer_state REFUSED via option_to_state_map); a refusal is not a substantive selection, never counts toward max_selections, and is exclusive: combined with any category code the answer is INVALID (E_EXCLUSIVE_CODE_CONFLICT). A sole PNTA answer is a REFUSED event, not a cap violation.", "prefer_not_to_answer_counts_toward_max_selections": false}, "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 3, "exclusive_codes": ["NONE", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "permitted_claim": "Per-category selection counts over V; option shares may sum above 100%", "report_sections": ["R04"], "source_original": "CS-09", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Pilih kategori produk yang anda pertimbangkan. Anda boleh memilih sehingga tiga daripada senarai; 'Tiada' ialah pilihan sendiri.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Choose the product categories you would consider. You may pick up to three from the list; 'None' is its own choice.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q06", "question_id": "Q06", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE"], "coverage_limitation": "M2-06 includes an 'Other' category that cannot be fielded as a closed content code. The content of unlisted interest is not captured; only its presence.", "forbidden_inference": "Sales mix; unit sales; category market share; demand", "option_to_state_map": {"NONE": "ANSWERED_SUBSTANTIVE", "RETAIL": "ANSWERED_SUBSTANTIVE", "DESSERTS": "ANSWERED_SUBSTANTIVE", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "NON_COFFEE": "ANSWERED_SUBSTANTIVE", "LIGHT_MEALS": "ANSWERED_SUBSTANTIVE", "BAKED_PASTRY": "ANSWERED_SUBSTANTIVE", "COFFEE_ESPRESSO": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED", "UNLISTED_CATEGORY_REPORTED": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["NOT_SURE", "PREFER_NOT_TO_ANSWER"], "other_code_resolution": {"status": "PROPOSED_PENDING_APPROVAL", "problem": "v0.1 offered OTHER_CATEGORY while forbidding free text and defining no coding scheme, so the code could not be resolved at analysis time.", "resolution": "Replaced by UNLISTED_CATEGORY_REPORTED, a boolean presence flag with a defined meaning: the respondent reports at least one wanted category outside the six listed. It measures presence, never content.", "fallback_if_rejected": "Remove the flag entirely and disclose that unlisted categories are unmeasurable in this instrument."}, "counts_toward_max_selections": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept", "menu"], "required_for_presentation": true}, {"id": "Q07", "type": "ordinal_single", "codes": ["VERY_UNACCEPTABLE", "SOMEWHAT_UNACCEPTABLE", "NEITHER", "SOMEWHAT_ACCEPTABLE", "VERY_ACCEPTABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"NEITHER": "Berkecuali", "CANNOT_JUDGE": "Tidak dapat menilai", "VERY_ACCEPTABLE": "Sangat boleh diterima", "VERY_UNACCEPTABLE": "Sangat tidak boleh diterima", "SOMEWHAT_ACCEPTABLE": "Agak boleh diterima", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab", "SOMEWHAT_UNACCEPTABLE": "Agak tidak boleh diterima"}, "EN": {"NEITHER": "Neither acceptable nor unacceptable", "CANNOT_JUDGE": "Cannot judge", "VERY_ACCEPTABLE": "Very acceptable", "VERY_UNACCEPTABLE": "Very unacceptable", "SOMEWHAT_ACCEPTABLE": "Somewhat acceptable", "PREFER_NOT_TO_ANSWER": "Prefer not to answer", "SOMEWHAT_UNACCEPTABLE": "Somewhat unacceptable"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q07", "wording": {"BM": "Sejauh manakah harga [harga tepat dalam RM] boleh anda terima untuk [produk, saiz, kuantiti, kaedah perkhidmatan dan caj yang dinyatakan dengan tepat] di kafe yang dicadangkan?", "EN": "How acceptable would paying [exact_rm_price] for [one_exact_product_size_quantity_fulfilment_and_charges] at the proposed café be to you?"}, "validation": {"id": "Q07", "stem": "How acceptable would paying [exact_rm_price] for [one_exact_product_size_quantity_fulfilment_and_charges] at the proposed café be to you?", "type": "ordinal_single", "class": "ESSENTIAL_CONDITIONAL", "codes": ["VERY_UNACCEPTABLE", "SOMEWHAT_UNACCEPTABLE", "NEITHER", "SOMEWHAT_ACCEPTABLE", "VERY_ACCEPTABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "D03A_PRICE_ACCEPT", "show_rule": "NOT_SHOWN unless an approved, versioned exact offer stimulus exists. When the stimulus is absent the item is NOT_SHOWN for every unit and R05 returns UNAVAILABLE_MISSING_APPROVED_STIMULUS.", "disposition": "NON_EQUIVALENT_REPLACEMENT", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Acceptability distribution for one exact offer, if and only if that offer is approved", "report_sections": ["R05"], "source_original": "CS-07", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini memaparkan tawaran kafé sebenar (produk, saiz, harga). Jika tiada tawaran diluluskan dipaparkan, soalan ini tidak muncul dan tiada angka kebolehterimaan harga dihasilkan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This shows the exact café offer (product, size, price). If no approved offer is shown, this question does not appear and no price-acceptability figure is produced.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q07", "question_id": "Q07", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "stimulus_required": true, "substantive_codes": ["VERY_UNACCEPTABLE", "SOMEWHAT_UNACCEPTABLE", "NEITHER", "SOMEWHAT_ACCEPTABLE", "VERY_ACCEPTABLE"], "coverage_limitation": "No approved M2 offer exists. M2-10 admits 'latte/americano' (two products) while CS-07 fixes 'latte'.", "forbidden_inference": "WTP curve; price optimum; revenue; comparison to an incompatible M2 offer; any acceptability figure while the stimulus is absent", "option_to_state_map": {"NEITHER": "ANSWERED_SUBSTANTIVE", "CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "VERY_ACCEPTABLE": "ANSWERED_SUBSTANTIVE", "VERY_UNACCEPTABLE": "ANSWERED_SUBSTANTIVE", "SOMEWHAT_ACCEPTABLE": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED", "SOMEWHAT_UNACCEPTABLE": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "stimulus_absent_outcome": "NOT_SHOWN", "stimulus_absent_error_code": "E_OFFER_STIMULUS_MISSING", "stimulus_absent_report_state": "UNAVAILABLE_MISSING_APPROVED_STIMULUS"}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["offer"], "required_for_presentation": true}, {"id": "Q08", "type": "multi_select", "codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"STUDY": "Semasa belajar atau berehat daripada belajar", "SOCIAL": "Untuk berjumpa atau meluangkan masa bersama orang lain", "ON_THE_GO": "Semasa dalam perjalanan atau melalui kawasan tersebut", "WORK_BREAK": "Semasa waktu rehat bekerja", "CANNOT_REMEMBER": "Tidak ingat", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab", "UNLISTED_OCCASION_REPORTED": "Situasi lain yang tidak disenaraikan"}, "EN": {"STUDY": "While studying or taking a study break", "SOCIAL": "To meet or spend time with others", "ON_THE_GO": "While travelling or passing by", "WORK_BREAK": "During a work break", "CANNOT_REMEMBER": "Cannot remember", "PREFER_NOT_TO_ANSWER": "Prefer not to answer", "UNLISTED_OCCASION_REPORTED": "Another occasion not listed"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q08", "wording": {"BM": "Dengan merujuk hanya kepada kunjungan ke kafe sedia ada yang anda laporkan dalam tempoh 30 hari lalu, dalam situasi manakah anda mengunjungi kafe? Pilih semua yang berkenaan.", "EN": "Thinking only about the existing-café visits you reported in the past 30 days, on which occasions did you visit a café? Select all that apply."}, "validation": {"id": "Q08", "stem": "Thinking only about the existing-café visits you reported in the past 30 days, on which occasions did you visit a café? Select all that apply.", "type": "multi_select", "class": "CONDITIONAL_R07", "codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_SOURCE", "construct": "D05A_PAST_OCCASION", "show_rule": "Shown only to units whose Q04 answer is a substantive code other than ZERO. Units with Q04 = CANNOT_REMEMBER are NOT_SHOWN and are counted under R07_ROUTED_OUT_UNKNOWN_RECALL, never silently dropped.", "disposition": "NEW_ITEM", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": null, "exclusive_codes": ["CANNOT_REMEMBER"], "permitted_claim": "Occasion counts among eligible past purchasers, with its own V", "report_sections": ["R07"], "source_original": null, "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini tentang kejadian sebenar lepas anda membeli daripada kafé sedia ada. Ia muncul hanya jika anda melaporkan sekurang-kurangnya satu kejadian sedemikian.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This is about actual past occasions you bought from an existing café. It appears only if you reported at least one such occasion.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q08", "question_id": "Q08", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_SOURCE", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED"], "coverage_limitation": "The occasion bank is a provisional four-category list with no approved source. Unlisted occasion content is not captured.", "forbidden_inference": "Planned future visits; pooling with Q09; time-of-day demand", "option_to_state_map": {"STUDY": "ANSWERED_SUBSTANTIVE", "SOCIAL": "ANSWERED_SUBSTANTIVE", "ON_THE_GO": "ANSWERED_SUBSTANTIVE", "WORK_BREAK": "ANSWERED_SUBSTANTIVE", "CANNOT_REMEMBER": "ANSWERED_NON_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED", "UNLISTED_OCCASION_REPORTED": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01", "Q04"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q09", "type": "multi_select", "codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "NONE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"NONE": "Tiada satu pun situasi ini", "STUDY": "Semasa belajar atau berehat daripada belajar", "SOCIAL": "Untuk berjumpa atau meluangkan masa bersama orang lain", "ON_THE_GO": "Semasa dalam perjalanan atau melalui kawasan tersebut", "WORK_BREAK": "Semasa waktu rehat bekerja", "CANNOT_JUDGE": "Tidak dapat menilai", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab", "UNLISTED_OCCASION_REPORTED": "Situasi lain yang tidak disenaraikan"}, "EN": {"NONE": "None of these occasions", "STUDY": "While studying or taking a study break", "SOCIAL": "To meet or spend time with others", "ON_THE_GO": "While travelling or passing by", "WORK_BREAK": "During a work break", "CANNOT_JUDGE": "Cannot judge", "PREFER_NOT_TO_ANSWER": "Prefer not to answer", "UNLISTED_OCCASION_REPORTED": "Another occasion not listed"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q09", "wording": {"BM": "Sekiranya anda mengunjungi kafe yang dicadangkan ini, dalam situasi manakah anda mungkin memilih untuk datang? Pilih semua yang berkenaan.", "EN": "If you visited this proposed café, on which occasions might you choose to visit? Select all that apply."}, "validation": {"id": "Q09", "stem": "If you visited this proposed café, on which occasions might you choose to visit? Select all that apply.", "type": "multi_select", "class": "CONDITIONAL_R07", "codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "NONE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_SOURCE", "construct": "D05B_PLANNED_OCCASION", "show_rule": "Shown after the versioned concept card. Independent of Q04.", "disposition": "NEW_ITEM", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": null, "exclusive_codes": ["NONE", "CANNOT_JUDGE"], "permitted_claim": "Hypothetical stated occasion counts among substantive responses", "report_sections": ["R07"], "source_original": null, "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini bertanya tentang kejadian yang anda bayangkan melawat kafé dicadangkan. Ia hipotetikal dan berasingan daripada tingkah laku lepas anda.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This asks about occasions you imagine visiting the proposed café. It is hypothetical and separate from your past behaviour.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q09", "question_id": "Q09", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_SOURCE", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "NONE"], "show_rule_conflict": {"do_not": ["silently rewrite the prose", "silently keep only the prose", "treat the conflict as resolved because one reading is more convenient"], "conflict": "The prose is absolute about independence from Q04. The class groups Q09 with Q08, whose show_rule is explicitly Q04-gated. Both cannot govern.", "decision": "OPEN_ROUTING_01 — WS2 scientific + Owner", "declared_class": "CONDITIONAL_R07", "declared_prose": "Shown after the versioned concept card. Independent of Q04.", "preserved_verbatim": true, "governs_until_decided": "the declared class (CONDITIONAL_R07), because a class is the machine-readable field and the prose is a human note"}, "coverage_limitation": "Same provisional bank as Q08.", "forbidden_inference": "Actual visit frequency; time-of-day demand; pooling with Q08", "option_to_state_map": {"NONE": "ANSWERED_SUBSTANTIVE", "STUDY": "ANSWERED_SUBSTANTIVE", "SOCIAL": "ANSWERED_SUBSTANTIVE", "ON_THE_GO": "ANSWERED_SUBSTANTIVE", "WORK_BREAK": "ANSWERED_SUBSTANTIVE", "CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED", "UNLISTED_OCCASION_REPORTED": "ANSWERED_SUBSTANTIVE"}, "non_substantive_codes": ["CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept", "occasion"], "required_for_presentation": true}, {"id": "Q10", "type": "ordinal_matrix", "codes": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT", "NOT_APPLICABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"CANNOT_JUDGE": "Tidak dapat menilai", "NOT_APPLICABLE": "Tidak berkenaan", "VERY_IMPORTANT": "Sangat penting", "SLIGHTLY_IMPORTANT": "Sedikit penting", "EXTREMELY_IMPORTANT": "Amat penting", "MODERATELY_IMPORTANT": "Sederhana penting", "NOT_AT_ALL_IMPORTANT": "Langsung tidak penting", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"CANNOT_JUDGE": "Cannot judge", "NOT_APPLICABLE": "Not applicable", "VERY_IMPORTANT": "Very important", "SLIGHTLY_IMPORTANT": "Slightly important", "EXTREMELY_IMPORTANT": "Extremely important", "MODERATELY_IMPORTANT": "Moderately important", "NOT_AT_ALL_IMPORTANT": "Not at all important", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q10", "wording": {"BM": "Bagi setiap ciri kafe yang diterangkan, sejauh manakah pentingnya ciri tersebut kepada anda sekiranya anda memilih untuk mengunjunginya?", "EN": "For each feature of the described café, how important would that feature be to you if you chose to visit?"}, "validation": {"id": "Q10", "stem": "For each feature of the described café, how important would that feature be to you if you chose to visit?", "type": "ordinal_matrix", "class": "CONDITIONAL_R07", "codes": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT", "NOT_APPLICABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "G06_APPROVAL_PENDING", "ordering": {"rule": "Importance is not rank. A respondent may rate every feature VERY_IMPORTANT. No rank order, no composite score and no weight may be derived from these items.", "ranking": null, "forced_ranking": false}, "construct": "D06_EXPERIENCE_PRIORITY", "disposition": "NEW_ITEM", "feature_bank": {"gate": "G06_APPROVAL_PENDING", "approved_bank": null, "author_proposal": {"note": "R1 F-11: A10 v0.3:344 gives an 'Examples:' list of three, which is a drafted example set, not an approved exhaustive bank. F<=6 is a burden cap proposed by the correction author. Neither is a G06 approval.", "F_max": 6, "status": "AUTHOR_PROPOSAL_NOT_G06_APPROVAL"}, "feature_count_F": null}, "top_two_rule": {"guard": "If the anchor set is relabelled without regenerating this set, the numerator becomes undetectably wrong. The evaluator raises E_TOP_TWO_ANCHOR_MISMATCH.", "formula": "100 * (x[VERY_IMPORTANT] + x[EXTREMELY_IMPORTANT]) / V_feature", "predeclared": true, "top_two_categories": ["VERY_IMPORTANT", "EXTREMELY_IMPORTANT"], "valid_only_under_anchor_set": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT"]}, "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Per-feature ordered distribution with its own V_feature, plus the predeclared top-two share per feature", "report_sections": ["R07"], "source_original": null, "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Bagi setiap ciri yang dipaparkan, nilaikan betapa pentingnya ia kepada keputusan anda untuk melawat. 'Tidak Berkenaan' bermaksud ciri tidak ditawarkan; ia bukan skor rendah.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "For each feature shown, rate how important it would be to your decision to visit. 'Not applicable' means the feature is not offered; it is not a low score.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q10", "question_id": "Q10", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "G06_APPROVAL_PENDING", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "feature_count_max": 6, "gate_dependencies": ["G01", "G06", "G05"], "substantive_codes": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT"], "per_feature_record": {"note": "Each feature carries its own valid denominator. There is no item-level V for Q10 and no pooling of features into one denominator.", "V_field": "V_feature", "record_key": ["feature_id", "feature_version", "answer_event_id"], "independent_per_feature": true}, "coverage_limitation": "Feature bank absent. The A10 v0.3:344 'Examples:' list is a drafted example set, not an approved ceiling; F<=6 is an author burden proposal. M2's product taxonomy is unapproved, so Q06 must not be treated as confirming it. Scale anchors reconciled to A10 v0.3 D06 here; any further relabel voids the predeclared top-two set.", "forbidden_inference": "Composite importance score; preference weights; forced ranking; causal satisfaction; revenue; treating format choice as importance", "option_to_state_map": {"CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "NOT_APPLICABLE": "ANSWERED_NON_SUBSTANTIVE", "VERY_IMPORTANT": "ANSWERED_SUBSTANTIVE", "SLIGHTLY_IMPORTANT": "ANSWERED_SUBSTANTIVE", "EXTREMELY_IMPORTANT": "ANSWERED_SUBSTANTIVE", "MODERATELY_IMPORTANT": "ANSWERED_SUBSTANTIVE", "NOT_AT_ALL_IMPORTANT": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "stimulus_dependency": {"kind": "CONCEPT_CARD_VERSIONED", "stem_cites": "the café described above", "asymmetry_with": "Q07 declares stimulus_required=true and stimulus_absent_outcome=NOT_SHOWN; Q05/Q10 cite a stimulus but declared nothing before this correction", "route_consequence": "OPEN_ROUTING_03 — recorded as a disclosure, not applied as a show gate", "stimulus_approved": false}, "non_substantive_codes": ["NOT_APPLICABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": ["concept", "features"], "required_for_presentation": true}, {"id": "Q11", "type": "nominal_single", "codes": ["DINE_IN", "TAKEAWAY", "EITHER_EQUALLY", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"DINE_IN": "Makan atau minum di premis", "TAKEAWAY": "Bawa pulang", "CANNOT_JUDGE": "Tidak dapat menilai", "EITHER_EQUALLY": "Kedua-duanya sama", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"DINE_IN": "Dine-in", "TAKEAWAY": "Takeaway", "CANNOT_JUDGE": "Cannot judge", "EITHER_EQUALLY": "Either equally", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q11", "wording": {"BM": "Bagi tawaran kafe yang dicadangkan, kaedah perkhidmatan yang manakah akan menjadi pilihan utama anda?", "EN": "For the proposed café offer, which service format would you mainly choose?"}, "validation": {"id": "Q11", "stem": "For the proposed café offer, which service format would you mainly choose?", "type": "nominal_single", "class": "OPTIONAL_CONTEXT", "codes": ["DINE_IN", "TAKEAWAY", "EITHER_EQUALLY", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_OWNER", "construct": "FMT01_FORMAT_CHOICE", "disposition": "RESEARCH_ONLY", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "None in a report until the construct is registered and an Owner decision authorises a section", "report_sections": [], "source_original": "CS-08", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Jika format kafé (contohnya dine-in atau bawa pulang) dipaparkan, ini bertanya format mana anda akan gunakan. Ia pilihan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "If the café format (for example dine-in or takeaway) is shown, this asks which format you would use. It is optional.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q11", "question_id": "Q11", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_6_1", "question_version": "BLOCKED_OWNER", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT", "locale_bm_correction_note": "v0.6 IA-D07 claimed 'Updated BM similarly' but left four enumerated formats against two codes (REC-LNG-01). v0.6.1 removed the two unbacked strings ('makan di tempat duduk', 'Ambil-ambil'); whether either is a legitimate synonym is for the translation authority (SD-P), not for this author. All BM text remains PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING."}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["DINE_IN", "TAKEAWAY", "EITHER_EQUALLY"], "report_disposition": "RESEARCH_ONLY_OR_OWNER_DECISION", "coverage_limitation": "No A10 construct. Rendering is suppressed, not annotated.", "forbidden_inference": "Ordered D06 importance; spending; visit frequency", "option_to_state_map": {"DINE_IN": "ANSWERED_SUBSTANTIVE", "TAKEAWAY": "ANSWERED_SUBSTANTIVE", "CANNOT_JUDGE": "ANSWERED_NON_SUBSTANTIVE", "EITHER_EQUALLY": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q12", "type": "nominal_single", "codes": ["WALK", "MOTORCYCLE", "CAR", "PUBLIC_TRANSPORT", "OTHER", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"CAR": "Kereta", "WALK": "Berjalan kaki", "OTHER": "Lain-lain", "NOT_SURE": "Tidak pasti", "MOTORCYCLE": "Motosikal", "PUBLIC_TRANSPORT": "Pengangkutan awam", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"CAR": "Car", "WALK": "Walking", "OTHER": "Other", "NOT_SURE": "Not sure", "MOTORCYCLE": "Motorcycle", "PUBLIC_TRANSPORT": "Public transport", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q12", "wording": {"BM": "Apakah kaedah pengangkutan yang biasanya anda gunakan untuk pergi ke [nama kawasan]?", "EN": "What is your usual way of travelling to [named area]?"}, "validation": {"id": "Q12", "stem": "What is your usual way of travelling to [named area]?", "type": "nominal_single", "class": "OPTIONAL_CONTEXT", "codes": ["WALK", "MOTORCYCLE", "CAR", "PUBLIC_TRANSPORT", "OTHER", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_MEASUREMENT", "construct": "GEO_TRANSPORT_TO_AREA_01", "disposition": "OPTIONAL_CONTEXT", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Descriptive travel-to-area mode distribution with a limited-context qualifier", "report_sections": ["R08"], "source_original": "CS-12", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Pilih cara anda akan pergi ke kawasan itu. 'Lain-lain' direkodkan tetapi bukan kategori dalam taburan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "Choose how you would travel to the area. 'Other' is recorded but is not a category in the distribution.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q12", "question_id": "Q12", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_MEASUREMENT", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G07"], "substantive_codes": ["WALK", "MOTORCYCLE", "CAR", "PUBLIC_TRANSPORT"], "coverage_limitation": "Transport to the area is not transport to the café. OTHER has no coding scheme and is not treated as a category.", "forbidden_inference": "Travel time; routing; precise origin; café-trip mode; distance", "option_to_state_map": {"CAR": "ANSWERED_SUBSTANTIVE", "WALK": "ANSWERED_SUBSTANTIVE", "OTHER": "ANSWERED_NON_SUBSTANTIVE", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "MOTORCYCLE": "ANSWERED_SUBSTANTIVE", "PUBLIC_TRANSPORT": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["NOT_SURE", "PREFER_NOT_TO_ANSWER", "OTHER"], "report_scope_qualifier": "LIMITED_CONTEXT", "non_substantive_reasons": {"OTHER": "UNCODABLE_OTHER — the respondent gave an answer that falls outside the approved category set; it is a real answer event (counted in A) but it can never enter a category distribution's valid denominator (never in V)."}}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}, {"id": "Q13", "type": "ordinal_single", "codes": ["LT_RM8", "RM8_TO_1199", "RM12_TO_1499", "RM15_TO_1799", "GE_RM18", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "labels": {"BM": {"LT_RM8": "Kurang daripada RM8", "GE_RM18": "RM18 atau lebih", "NOT_SURE": "Tidak pasti", "RM8_TO_1199": "RM8 hingga RM11.99", "RM12_TO_1499": "RM12 hingga RM14.99", "RM15_TO_1799": "RM15 hingga RM17.99", "PREFER_NOT_TO_ANSWER": "Memilih untuk tidak menjawab"}, "EN": {"LT_RM8": "Below RM8", "GE_RM18": "RM18 or more", "NOT_SURE": "Not sure", "RM8_TO_1199": "RM8–RM11.99", "RM12_TO_1499": "RM12–RM14.99", "RM15_TO_1799": "RM15–RM17.99", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}, "version": "SYNTHETIC-LANGUAGE-CANDIDATE-01:Q13", "wording": {"BM": "Berapakah harga yang anda jangkakan untuk [latte saiz sederhana yang diminum di premis seperti yang ditakrifkan]?", "EN": "What would you expect to pay for [defined item: medium latte, dine-in]?"}, "validation": {"id": "Q13", "stem": "What would you expect to pay for [defined item: medium latte, dine-in]?", "type": "ordinal_single", "class": "OPTIONAL_CONTEXT", "codes": ["LT_RM8", "RM8_TO_1199", "RM12_TO_1499", "RM15_TO_1799", "GE_RM18", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "status": "BLOCKED_OWNER", "construct": "EXP01_PRICE_EXPECTATION", "rationale": "P3IR-07. The original CS-07 was the only price measure ever classified DESCRIPTIVE in the research trace. Removing it entirely destroyed that signal; restoring it as a SEPARATE construct preserves the measurement without mislabelling it as R05.", "disposition": "RESTORED_FROM_ORIGINAL_AS_SEPARATE_CONSTRUCT", "refusal_route": {"code": "PREFER_NOT_TO_ANSWER", "reachable": true, "consequence": "answer_state = REFUSED; counted in A as an answer event; never in V; never converted to SKIPPED; never converted to AREA_OUTSIDE", "question_necessity_note": "The route exists on evidence-bearing items only. Q01-Q03 are screening/context and carry NOT_SURE or their own non-substantive terminal instead."}, "max_selections": 1, "exclusive_codes": [], "permitted_claim": "Banded price expectation, upper-bound language mandatory, only if an Owner decision authorises a section", "report_sections": [], "source_original": "CS-07", "candidate_remark": {"note": "Candidate draft only. WS2-NEW-16 records that no option display labels exist anywhere in the package; these EN/BM strings are proposed wording, not the validated instrument. BM translation requires independent review (prior A03 recorded the UNSURE/NOT_SURE BM collision hazard).", "locale_bm": {"text": "Ini bertanya harga yang anda jangka bayar untuk item tertentu. Ia penyelidikan sahaja dan bukan soalan kebolehterimaan.", "review_status": "PROPOSED_NON_AUTHORITATIVE_BM_TRANSLATION_REVIEW_PENDING"}, "locale_en": {"text": "This asks the price you would expect to pay for a defined item. It is research-only and is not the same as the acceptability question.", "review_status": "PROPOSED_NON_AUTHORITATIVE"}, "remark_id": "RM-Q13", "question_id": "Q13", "review_status": "PENDING_SCIENTIFIC_TRANSLATION_ACCESSIBILITY_ETHICS", "remark_version": "candidate_draft_v0_5", "question_version": "BLOCKED_OWNER", "authority_to_activate": "NONE_GRANTED_BY_THIS_DOCUMENT"}, "gate_dependencies": ["G01", "G06"], "substantive_codes": ["LT_RM8", "RM8_TO_1199", "RM12_TO_1499", "RM15_TO_1799", "GE_RM18"], "report_disposition": "RESEARCH_ONLY_OR_OWNER_DECISION", "coverage_limitation": "Upper-bound language is mandatory. Hypothetical bias is unquantified.", "forbidden_inference": "Any identification with D03A or R05; acceptability; WTP; price optimum", "option_to_state_map": {"LT_RM8": "ANSWERED_SUBSTANTIVE", "GE_RM18": "ANSWERED_SUBSTANTIVE", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "RM8_TO_1199": "ANSWERED_SUBSTANTIVE", "RM12_TO_1499": "ANSWERED_SUBSTANTIVE", "RM15_TO_1799": "ANSWERED_SUBSTANTIVE", "PREFER_NOT_TO_ANSWER": "REFUSED"}, "non_substantive_codes": ["NOT_SURE", "PREFER_NOT_TO_ANSWER"]}, "feature_ids": [], "dependencies": ["Q01"], "required_for_answer": false, "stimulus_dependencies": [], "required_for_presentation": true}], "q02_policy": "SHOW_ALL", "policy_hash": "a0aad5d7fbf12b39fc2d9cae9a15364d24d76bc5184195d449f2209045de790f", "source_hash": "ec2b5494ecf82447076e0d7a2bfb57599a24f049bbcc925a9ecbea6e833bce59", "bank_version": "SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3", "consent_text": {"BM": "Ujian sintetik sahaja.", "EN": "Synthetic isolated test. No customer fielding."}, "policy_version": "CUST03-C0C1-CANDIDATE-20261107.1", "stimulus_order": [], "consent_version": "SYNTHETIC-CONSENT-1", "contract_version": "cq-manifest/1", "optional_context": true, "authorized_question_ids": ["Q01", "Q02", "Q04"]}	{"gate": {"token_predicates": {"MENU": {"clauses": [{"op": "eq", "lhs": "Q01_SCREEN", "rhs": "ELIGIBLE"}, {"op": "is_true", "lhs": "CONCEPT_READY"}, {"op": "is_true", "lhs": "MENU_READY"}]}, "ALWAYS": {"clauses": [{"op": "const", "value": true}]}, "CONCEPT": {"clauses": [{"op": "eq", "lhs": "Q01_SCREEN", "rhs": "ELIGIBLE"}, {"op": "is_true", "lhs": "CONCEPT_READY"}]}, "FEATURES": {"clauses": [{"op": "eq", "lhs": "Q01_SCREEN", "rhs": "ELIGIBLE"}, {"op": "is_true", "lhs": "CONCEPT_READY"}, {"op": "is_true", "lhs": "FEATURE_BANK_READY"}]}, "Q02_POLICY": {"clauses": [{"op": "is_true", "lhs": "Q01_COMPLETED"}, {"op": "is_true", "lhs": "Q02_VISIBLE"}]}, "Q01_ELIGIBLE": {"clauses": [{"op": "eq", "lhs": "Q01_SCREEN", "rhs": "ELIGIBLE"}]}, "FUTURE_OCCASION": {"clauses": [{"op": "eq", "lhs": "Q01_SCREEN", "rhs": "ELIGIBLE"}, {"op": "is_true", "lhs": "CONCEPT_READY"}, {"op": "is_true", "lhs": "OCCASION_READY"}]}, "OPEN_ROUTING_01": {"owner": "WS2 scientific + Owner", "undecided": true, "reason_code": "NO_PREDICATE_IN_CONTRACT", "corresponds_to": "routing_model.open_decisions.ROUTING-01 (Q09)"}, "OPEN_ROUTING_02": {"owner": "WS2 scientific + Owner", "undecided": true, "reason_code": "NO_PREDICATE_IN_CONTRACT", "corresponds_to": "routing_model.open_decisions.ROUTING-02 (Q10)"}, "Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO": {"clauses": [{"op": "eq", "lhs": "Q01_SCREEN", "rhs": "ELIGIBLE"}, {"op": "eq", "lhs": "Q04_ANSWER", "rhs": "SUBSTANTIVE_NONZERO"}]}, "Q01_ELIGIBLE_AND_OPTIONAL_CONTEXT_ENABLED": {"clauses": [{"op": "eq", "lhs": "Q01_SCREEN", "rhs": "ELIGIBLE"}, {"op": "is_true", "lhs": "OPTIONAL_CONTEXT_ENABLED"}]}, "Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS": {"clauses": [{"op": "eq", "lhs": "Q01_SCREEN", "rhs": "ELIGIBLE"}, {"op": "is_true", "lhs": "APPROVED_EXACT_OFFER_STIMULUS"}]}}, "gate_table_source": "routing_model.item_show_gate, read PER ITEM at run time", "forbidden_behaviours": ["default_true", "treat_undefined_as_zero", "treat_undefined_as_refusal", "treat_undefined_as_not_yet_answered", "author_declared_boolean_per_headline"], "class_to_gate_mapping": {"consequence": "items[8].show_rule_conflict.governs_until_decided ('the declared class governs') is NOT_SUPPORTED as a documentary tie-break and is NOT implemented by this spec", "verified_by": "t00_source_assertions.py (exhaustive key/string search of the sealed bytes)", "exists_in_contract": false}, "undecided_input_policy": "NOT_SHOWN", "unresolved_token_policy": "NOT_SHOWN", "input_values_today_source": "routing_model.input_values_today", "source_dependence_requirement": {"rule": "for every item, changing routing_model.item_show_gate[item] to a token with different semantics MUST change at least one route verdict; changing a gate input value in input_values_today MUST change at least one verdict for an item whose gate names that input", "test": "t03_gate_source_dependence.py", "a_gate_that_does_not_move_when_its_source_changes": "DEFECT_NON_SOURCE_DEPENDENT"}, "undecided_input_policy_status": "IMPLEMENTATION_CHOICE_NOT_CONTRACT_REQUIREMENT", "route_input_enumeration_source": "routing_model.route_inputs", "unresolved_token_policy_status": "IMPLEMENTATION_CHOICE_NOT_CONTRACT_REQUIREMENT"}, "status": "PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED", "changes": {"Q01": "Reject terminal plus affiliation and all multiple-terminal submissions; no terminal-wins normalization.", "Q02": "Explicit synthetic SHOW_ALL versus ELIGIBLE_ONLY; UNDECIDED withholds. No eligibility threshold.", "Q03": "Additional conservative proposal: require concept exposure.", "Q05": "Require version/hash-bound concept stimulus review record.", "Q06": "Additional conservative proposal: require concept exposure plus menu bank bound to that concept.", "Q09": "Eligible + concept + occasion bank. Independent of Q04 and Q05 positivity.", "Q10": "Eligible + concept + nonempty version/hash-bound feature bank; per-feature states only."}, "version": "CUST03-C0C1-CANDIDATE-20261107.1", "q01_policy": "STRICT_TERMINAL_MUTUAL_EXCLUSION_PROPOSED_SD_A", "source_sha256": "ec2b5494ecf82447076e0d7a2bfb57599a24f049bbcc925a9ecbea6e833bce59", "item_show_gate": {"Q01": "ALWAYS", "Q02": "Q02_POLICY", "Q03": "CONCEPT", "Q04": "Q01_ELIGIBLE", "Q05": "CONCEPT", "Q06": "MENU", "Q07": "Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS", "Q08": "Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO", "Q09": "FUTURE_OCCASION", "Q10": "FEATURES", "Q11": "Q01_ELIGIBLE_AND_OPTIONAL_CONTEXT_ENABLED", "Q12": "Q01_ELIGIBLE_AND_OPTIONAL_CONTEXT_ENABLED", "Q13": "Q01_ELIGIBLE_AND_OPTIONAL_CONTEXT_ENABLED"}, "execution_scope": "SYNTHETIC_IN_MEMORY_ONLY", "decisions_pending": ["OD-CQ-01", "OD-CQ-02", "OD-CQ-03", "OD-CQ-04", "OD-CQ-05", "OD-CQ-06", "OD-CQ-07", "OD-CQ-08", "OD-CQ-09", "OD-CQ-10", "OD-CQ-11", "OD-CQ-12"], "q02_policy_choices": ["UNDECIDED", "SHOW_ALL", "ELIGIBLE_ONLY"], "q02_policy_default": "UNDECIDED", "structured_pretest": {"Q01": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["LIVE", "WORK", "STUDY", "RUN_BUSINESS", "VISIT_PURPOSE", "PASS_THROUGH", "RARELY", "NEVER", "NOT_SURE"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-01", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q01", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q02": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION", "DISTINCT_DAYS_NOT_VISITS"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["NONE", "DAYS_1_3", "DAYS_4_10", "DAYS_11_20", "DAYS_GT_20", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-02", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q02", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q03": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["HOME", "WORKPLACE", "STUDY_LOCATION", "OTHER_ACTIVITY", "VARIES", "DECLINE", "NOT_SURE"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-11", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q03", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q04": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["ZERO", "ONE", "TWO_THREE", "FOUR_SEVEN", "EIGHT_PLUS", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-03", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q04", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q05": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["DEF_NO", "PROB_NO", "UNSURE", "PROB_YES", "DEF_YES", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-06", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q05", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q06": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["COFFEE_ESPRESSO", "NON_COFFEE", "BAKED_PASTRY", "LIGHT_MEALS", "DESSERTS", "RETAIL", "UNLISTED_CATEGORY_REPORTED", "NONE", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-09", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q06", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q07": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["VERY_UNACCEPTABLE", "SOMEWHAT_UNACCEPTABLE", "NEITHER", "SOMEWHAT_ACCEPTABLE", "VERY_ACCEPTABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-07", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q07", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q08": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "CANNOT_REMEMBER", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": null, "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q08", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q09": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["WORK_BREAK", "STUDY", "SOCIAL", "ON_THE_GO", "UNLISTED_OCCASION_REPORTED", "NONE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": null, "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q09", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q10": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION", "FEATURE_ROW_COMPREHENSION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["NOT_AT_ALL_IMPORTANT", "SLIGHTLY_IMPORTANT", "MODERATELY_IMPORTANT", "VERY_IMPORTANT", "EXTREMELY_IMPORTANT", "NOT_APPLICABLE", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": null, "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q10", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q11": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["DINE_IN", "TAKEAWAY", "EITHER_EQUALLY", "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-08", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q11", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q12": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["WALK", "MOTORCYCLE", "CAR", "PUBLIC_TRANSPORT", "OTHER", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-12", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q12", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}, "Q13": {"checks": ["MEANING_MATCH", "RECALL_WINDOW", "OPTION_COMPREHENSION", "REFUSAL", "ROUTE_EXPECTATION"], "method": "STRUCTURED_CLOSED_ENDED_ONLY", "locales": ["EN", "BM"], "option_codes": ["LT_RM8", "RM8_TO_1199", "RM12_TO_1499", "RM15_TO_1799", "GE_RM18", "NOT_SURE", "PREFER_NOT_TO_ANSWER"], "human_results": "NOT_EXECUTED", "result_choices": ["CORRECT", "INCORRECT", "UNSURE", "NOT_APPLICABLE"], "source_original": "CS-07", "en_review_status": "PENDING", "question_version": "CUST03-C0C1-CANDIDATE-20261107.1:Q13", "bm_translation_status": "MISSING_NOT_APPROVED", "source_question_version": "P3-01C-VNEXT-0.6.1-CUST-REC"}}, "fielding_authorized": false, "q01_option_state_map": {"LIVE": "ANSWERED_SUBSTANTIVE", "WORK": "ANSWERED_SUBSTANTIVE", "NEVER": "ANSWERED_NON_SUBSTANTIVE", "STUDY": "ANSWERED_SUBSTANTIVE", "RARELY": "ANSWERED_NON_SUBSTANTIVE", "NOT_SURE": "ANSWERED_NON_SUBSTANTIVE", "PASS_THROUGH": "ANSWERED_SUBSTANTIVE", "RUN_BUSINESS": "ANSWERED_SUBSTANTIVE", "VISIT_PURPOSE": "ANSWERED_SUBSTANTIVE"}, "q02_distinct_day_labels": {"NONE": "0 days", "DAYS_1_3": "1–3 days", "DAYS_4_10": "4–10 days", "DAYS_11_20": "11–20 days", "DAYS_GT_20": "21–28 days", "PREFER_NOT_TO_ANSWER": "Prefer not to answer"}}	SYNTHETIC_FIXTURE	2026-12-06 01:00:44.895682+08
\.


--
-- Data for Name: cq_participants; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_participants (campaign_id, respondent_user_id, created_at) FROM stdin;
\.


--
-- Data for Name: cq_presentations; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_presentations (id, session_id, revision, slot_id, context_digest, decision_id, created_at) FROM stdin;
\.


--
-- Data for Name: cq_question_assignments; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_question_assignments (release_id, slot_id, question_id, question_version, bank_version, content_hash, created_at) FROM stdin;
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q01	Q01	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q01	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	9646fe0fe42e905585d6c1fc99bfb0d635ba5aa65360b6adcc7527f3fd346518	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q02	Q02	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q02	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	f9743952b09f2f7875d5ff0e03f45195921dc76639217feecc3927166b4a9bf9	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q03	Q03	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q03	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	b5c1a60cb6765479c80ad19b54dd9058614f429f100e27c8191391b79dd4e6d2	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q04	Q04	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q04	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	2cfe434cf1b95bbecf6493f7d0777c00d92076f44b52f37f684a81d20c2a5fb3	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q05	Q05	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q05	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	5d2fb5a8e08b7483586e3e2fa78a225f3cb5f44dfe1bfbb7c00cb1ae56baca96	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q06	Q06	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q06	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	b9ace6f1284a6bdfed9bbe318fbc125e52fa48b8ddbba3a7499a1bcdb01f7fa6	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q07	Q07	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q07	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	f0a3c95d158bb4ed77234fab7e08b861cac0e067a46ab87be0a96ac9589c8859	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q08	Q08	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q08	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	78101b03dea414e11290a6cc0c356aa0b1008deaa4d6a6cbcd10febb3360c45c	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q09	Q09	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q09	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	87872f7c64f340072bc2b720bb5ffa4a21f44dd3ec844a8328558cb89ee41aae	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q10	Q10	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q10	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	849ec6cf80d6d45ef7175634ee6d73bdb1923e7d8af7cddd6c827514b849ed67	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q11	Q11	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q11	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	9e802626559340780047e2c602499d87d03721851b182730f38d1f95e115e1ec	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q12	Q12	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q12	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	a3c44ac8cf90a13d4c009c662e5855b32ae735a984e8c89c34291bf0b1510ccb	2026-12-06 01:00:44.895682+08
60349a63-e3a1-4a19-a323-12462a4c0dd8	Q13	Q13	SYNTHETIC-LANGUAGE-CANDIDATE-01:Q13	SYNTHETIC-BANK-3b2503c7-3711-4ffd-a00f-dc7ee7247ca3	12289a810358aa66877e69963cb468168efa006208a185f13983170bdd71dfa8	2026-12-06 01:00:44.895682+08
\.


--
-- Data for Name: cq_rejected_answer_events; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_rejected_answer_events (id, session_id, display_id, revision, request_id, request_hash, slot_id, raw_value, reason, created_at) FROM stdin;
\.


--
-- Data for Name: cq_render_events; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_render_events (id, session_id, display_id, slot_id, revision, created_at) FROM stdin;
\.


--
-- Data for Name: cq_routing_decisions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_routing_decisions (id, session_id, revision, decision_json, decision_hash, created_at) FROM stdin;
\.


--
-- Data for Name: cq_schema_migrations; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_schema_migrations (version, migration_sha256, receipt, created_at) FROM stdin;
20261116_01	7a01e6385df3ab04083b31497dc2756f21b5d188334d2a49a15a30719896a314	SYNTHETIC-LIFECYCLE	2026-12-06 01:00:33.983327+08
20261116_02	fabb11ca9ced8dda901f22b14e62a82ae446d045bdcccd76e1d7b06bc886a9b0	SYNTHETIC-EE01	2026-12-06 01:00:34.505298+08
\.


--
-- Data for Name: cq_session_controls; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_session_controls (session_id, research_mode, eligibility, qualification_version, source_json, source_hash, created_at) FROM stdin;
\.


--
-- Data for Name: cq_sessions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_sessions (id, campaign_id, release_id, respondent_user_id, locale, revision, state, consented, consent_version, created_at) FROM stdin;
\.


--
-- Data for Name: cq_stimulus_deliveries; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_stimulus_deliveries (id, session_id, revision, kind, stimulus_hash, created_at) FROM stdin;
\.


--
-- Data for Name: cq_submission_receipts; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.cq_submission_receipts (id, session_id, request_id, request_hash, revision, receipt_hash, payload_json, created_at) FROM stdin;
\.


--
-- Data for Name: ee01_category_cells; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.ee01_category_cells (snapshot_id, code, x, v, percentage, diagnostic_percentage, status) FROM stdin;
\.


--
-- Data for Name: ee01_measurement_snapshots; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.ee01_measurement_snapshots (id, owner_user_id, assessment_id, campaign_id, release_id, slot_id, question_version, cutoff, fingerprint, rules_hash, source_hash, scope, status, q, s, a, v, metadata_json, counts_json, created_at) FROM stdin;
\.


--
-- Data for Name: ee01_report_readbacks; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.ee01_report_readbacks (id, snapshot_id, context_hash, context_json, status, created_at) FROM stdin;
\.


--
-- Data for Name: ee01_source_units; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.ee01_source_units (snapshot_id, session_id, render_id, answer_id, rejected_id, source_json, source_hash) FROM stdin;
\.


--
-- Data for Name: m2_answer_revisions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_answer_revisions (id, assessment_id, item_version_id, assessment_revision, answer_state, value_json, created_at) FROM stdin;
\.


--
-- Data for Name: m2_assessments; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_assessments (id, owner_user_id, instrument_id, revision, confirmed_revision, created_at) FROM stdin;
14d0d6f9-bcf0-4639-972e-cdaa13777c3a	d0760b51-1cf3-4ee8-b35f-e7e5dedf5f97	0c6c9d56-a04f-4320-8e49-5f80129bd453	0	\N	2026-12-06 01:00:45.025645+08
\.


--
-- Data for Name: m2_bdj_evaluations; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_bdj_evaluations (id, assessment_id, assessment_revision, evaluator_version, created_at) FROM stdin;
\.


--
-- Data for Name: m2_bdj_findings; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_bdj_findings (id, assessment_id, assessment_revision, rule_id, rule_version, source_answer_ids, issue_type, explanation, not_proven, next_action, review_state, created_at) FROM stdin;
\.


--
-- Data for Name: m2_business_context_builds; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_business_context_builds (confirmation_id, assessment_id, owner_user_id, assessment_revision, status, last_code, context_id, attempt_count, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: m2_business_contexts; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_business_contexts (context_id, assessment_id, owner_user_id, confirmation_id, assessment_revision, schema_version, builder_version, purpose, tenant_id, concept_version, snapshot_digest, packet_hash, canonical_body, packet_json, lifecycle_status, created_at) FROM stdin;
\.


--
-- Data for Name: m2_clarification_events; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_clarification_events (id, assessment_id, assessment_revision, finding_id, actor_user_id, decision, event_sequence, request_id, created_at) FROM stdin;
\.


--
-- Data for Name: m2_confirmation_snapshots; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_confirmation_snapshots (id, assessment_id, assessment_revision, actor_user_id, snapshot_json, snapshot_digest, acknowledged_issue_ids, created_at) FROM stdin;
\.


--
-- Data for Name: m2_confirmed_uncertainties; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_confirmed_uncertainties (id, confirmation_id, actor_user_id, exact_text, created_at) FROM stdin;
\.


--
-- Data for Name: m2_desired_options; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_desired_options (question_version, actor_id, option_code) FROM stdin;
\.


--
-- Data for Name: m2_instrument_versions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_instrument_versions (id, code, version_tag, approval_state, schema_digest, created_at) FROM stdin;
0c6c9d56-a04f-4320-8e49-5f80129bd453	SYNTHETIC-CQ	TEST-ONLY	DRAFT	0000000000000000000000000000000000000000000000000000000000000000	2026-12-06 01:00:42.864058+08
\.


--
-- Data for Name: m2_item_versions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_item_versions (id, instrument_id, item_key, question_text, requiredness, answer_kind, option_values, allowed_states, lifecycle, sort_order) FROM stdin;
\.


--
-- Data for Name: m2_research_clarifications; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_research_clarifications (objective_id, limitation, broader_objective) FROM stdin;
\.


--
-- Data for Name: m2_research_objective_sources; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_research_objective_sources (objective_id, provenance) FROM stdin;
\.


--
-- Data for Name: m2_research_revisions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_research_revisions (parent_id, child_id, action) FROM stdin;
\.


--
-- Data for Name: m2_review_events; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_review_events (id, assessment_id, assessment_revision, actor_user_id, created_at) FROM stdin;
\.


--
-- Data for Name: m2_review_question_versions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.m2_review_question_versions (id, objective_id, source_receipt, question, options, supersedes) FROM stdin;
\.


--
-- Data for Name: test_cq_authority; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.test_cq_authority (release_id, enabled) FROM stdin;
60349a63-e3a1-4a19-a323-12462a4c0dd8	t
\.


--
-- Data for Name: users; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.users (user_id, full_name, email, phone_number, role, profile_picture_url, account_status, email_verified, last_login, created_at, updated_at) FROM stdin;
d0760b51-1cf3-4ee8-b35f-e7e5dedf5f97	\N	d0760b51-1cf3-4ee8-b35f-e7e5dedf5f97@test.invalid	\N	entrepreneur	\N	active	t	\N	2026-12-06 01:00:42.863729+08	2026-12-06 01:00:42.863735+08
4a90bca3-d4d5-4a70-a67e-51c83a16347f	\N	4a90bca3-d4d5-4a70-a67e-51c83a16347f@test.invalid	\N	entrepreneur	\N	active	t	\N	2026-12-06 01:00:42.874708+08	2026-12-06 01:00:42.874712+08
f0c32b26-0660-48ac-991b-be2d1c44ccdb	\N	f0c32b26-0660-48ac-991b-be2d1c44ccdb@test.invalid	\N	entrepreneur	\N	active	t	\N	2026-12-06 01:00:42.87545+08	2026-12-06 01:00:42.875454+08
c40bb244-a358-4635-ad2b-2c5ec527ca2b	\N	c40bb244-a358-4635-ad2b-2c5ec527ca2b@test.invalid	\N	entrepreneur	\N	suspended	t	\N	2026-12-06 01:00:42.876005+08	2026-12-06 01:00:42.876007+08
c6ac4cad-51c1-414b-918f-3be1c5d71f07	\N	c6ac4cad-51c1-414b-918f-3be1c5d71f07@test.invalid	\N	owner	\N	active	t	\N	2026-12-06 01:00:42.876482+08	2026-12-06 01:00:42.876484+08
\.


--
-- Name: cq_answer_revisions cq_answer_revisions_id_session_id_slot_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_answer_revisions
    ADD CONSTRAINT cq_answer_revisions_id_session_id_slot_id_key UNIQUE (id, session_id, slot_id);


--
-- Name: cq_answer_revisions cq_answer_revisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_answer_revisions
    ADD CONSTRAINT cq_answer_revisions_pkey PRIMARY KEY (id);


--
-- Name: cq_answer_revisions cq_answer_revisions_session_id_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_answer_revisions
    ADD CONSTRAINT cq_answer_revisions_session_id_request_id_key UNIQUE (session_id, request_id);


--
-- Name: cq_answer_revisions cq_answer_revisions_session_id_revision_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_answer_revisions
    ADD CONSTRAINT cq_answer_revisions_session_id_revision_key UNIQUE (session_id, revision);


--
-- Name: cq_bank_versions cq_bank_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_bank_versions
    ADD CONSTRAINT cq_bank_versions_pkey PRIMARY KEY (version);


--
-- Name: cq_campaigns cq_campaigns_assessment_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_campaigns
    ADD CONSTRAINT cq_campaigns_assessment_id_key UNIQUE (assessment_id);


--
-- Name: cq_campaigns cq_campaigns_id_release_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_campaigns
    ADD CONSTRAINT cq_campaigns_id_release_id_key UNIQUE (id, release_id);


--
-- Name: cq_campaigns cq_campaigns_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_campaigns
    ADD CONSTRAINT cq_campaigns_pkey PRIMARY KEY (id);


--
-- Name: cq_consent_events cq_consent_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_consent_events
    ADD CONSTRAINT cq_consent_events_pkey PRIMARY KEY (id);


--
-- Name: cq_consent_events cq_consent_events_session_id_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_consent_events
    ADD CONSTRAINT cq_consent_events_session_id_request_id_key UNIQUE (session_id, request_id);


--
-- Name: cq_consent_events cq_consent_events_session_id_revision_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_consent_events
    ADD CONSTRAINT cq_consent_events_session_id_revision_key UNIQUE (session_id, revision);


--
-- Name: cq_effective_answers cq_effective_answers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_effective_answers
    ADD CONSTRAINT cq_effective_answers_pkey PRIMARY KEY (session_id, slot_id);


--
-- Name: cq_lifecycle_events cq_lifecycle_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_lifecycle_events
    ADD CONSTRAINT cq_lifecycle_events_pkey PRIMARY KEY (id);


--
-- Name: cq_lifecycle_events cq_lifecycle_events_session_id_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_lifecycle_events
    ADD CONSTRAINT cq_lifecycle_events_session_id_request_id_key UNIQUE (session_id, request_id);


--
-- Name: cq_lifecycle_events cq_lifecycle_events_session_id_revision_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_lifecycle_events
    ADD CONSTRAINT cq_lifecycle_events_session_id_revision_key UNIQUE (session_id, revision);


--
-- Name: cq_manifest_releases cq_manifest_releases_manifest_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_manifest_releases
    ADD CONSTRAINT cq_manifest_releases_manifest_hash_key UNIQUE (manifest_hash);


--
-- Name: cq_manifest_releases cq_manifest_releases_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_manifest_releases
    ADD CONSTRAINT cq_manifest_releases_pkey PRIMARY KEY (id);


--
-- Name: cq_participants cq_participants_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_participants
    ADD CONSTRAINT cq_participants_pkey PRIMARY KEY (campaign_id, respondent_user_id);


--
-- Name: cq_presentations cq_presentations_id_session_id_slot_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_presentations
    ADD CONSTRAINT cq_presentations_id_session_id_slot_id_key UNIQUE (id, session_id, slot_id);


--
-- Name: cq_presentations cq_presentations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_presentations
    ADD CONSTRAINT cq_presentations_pkey PRIMARY KEY (id);


--
-- Name: cq_presentations cq_presentations_session_id_revision_slot_id_context_digest_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_presentations
    ADD CONSTRAINT cq_presentations_session_id_revision_slot_id_context_digest_key UNIQUE (session_id, revision, slot_id, context_digest);


--
-- Name: cq_question_assignments cq_question_assignments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_question_assignments
    ADD CONSTRAINT cq_question_assignments_pkey PRIMARY KEY (release_id, slot_id);


--
-- Name: cq_rejected_answer_events cq_rejected_answer_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_rejected_answer_events
    ADD CONSTRAINT cq_rejected_answer_events_pkey PRIMARY KEY (id);


--
-- Name: cq_rejected_answer_events cq_rejected_answer_events_session_id_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_rejected_answer_events
    ADD CONSTRAINT cq_rejected_answer_events_session_id_request_id_key UNIQUE (session_id, request_id);


--
-- Name: cq_render_events cq_render_events_display_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_render_events
    ADD CONSTRAINT cq_render_events_display_id_key UNIQUE (display_id);


--
-- Name: cq_render_events cq_render_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_render_events
    ADD CONSTRAINT cq_render_events_pkey PRIMARY KEY (id);


--
-- Name: cq_routing_decisions cq_routing_decisions_id_session_id_revision_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_routing_decisions
    ADD CONSTRAINT cq_routing_decisions_id_session_id_revision_key UNIQUE (id, session_id, revision);


--
-- Name: cq_routing_decisions cq_routing_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_routing_decisions
    ADD CONSTRAINT cq_routing_decisions_pkey PRIMARY KEY (id);


--
-- Name: cq_routing_decisions cq_routing_decisions_session_id_revision_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_routing_decisions
    ADD CONSTRAINT cq_routing_decisions_session_id_revision_key UNIQUE (session_id, revision);


--
-- Name: cq_schema_migrations cq_schema_migrations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_schema_migrations
    ADD CONSTRAINT cq_schema_migrations_pkey PRIMARY KEY (version);


--
-- Name: cq_session_controls cq_session_controls_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_session_controls
    ADD CONSTRAINT cq_session_controls_pkey PRIMARY KEY (session_id);


--
-- Name: cq_sessions cq_sessions_campaign_id_respondent_user_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_sessions
    ADD CONSTRAINT cq_sessions_campaign_id_respondent_user_id_key UNIQUE (campaign_id, respondent_user_id);


--
-- Name: cq_sessions cq_sessions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_sessions
    ADD CONSTRAINT cq_sessions_pkey PRIMARY KEY (id);


--
-- Name: cq_stimulus_deliveries cq_stimulus_deliveries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_stimulus_deliveries
    ADD CONSTRAINT cq_stimulus_deliveries_pkey PRIMARY KEY (id);


--
-- Name: cq_stimulus_deliveries cq_stimulus_deliveries_session_id_kind_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_stimulus_deliveries
    ADD CONSTRAINT cq_stimulus_deliveries_session_id_kind_key UNIQUE (session_id, kind);


--
-- Name: cq_submission_receipts cq_submission_receipts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_submission_receipts
    ADD CONSTRAINT cq_submission_receipts_pkey PRIMARY KEY (id);


--
-- Name: cq_submission_receipts cq_submission_receipts_session_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_submission_receipts
    ADD CONSTRAINT cq_submission_receipts_session_id_key UNIQUE (session_id);


--
-- Name: ee01_category_cells ee01_category_cells_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_category_cells
    ADD CONSTRAINT ee01_category_cells_pkey PRIMARY KEY (snapshot_id, code);


--
-- Name: ee01_measurement_snapshots ee01_measurement_snapshots_fingerprint_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_measurement_snapshots
    ADD CONSTRAINT ee01_measurement_snapshots_fingerprint_key UNIQUE (fingerprint);


--
-- Name: ee01_measurement_snapshots ee01_measurement_snapshots_id_owner_user_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_measurement_snapshots
    ADD CONSTRAINT ee01_measurement_snapshots_id_owner_user_id_key UNIQUE (id, owner_user_id);


--
-- Name: ee01_measurement_snapshots ee01_measurement_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_measurement_snapshots
    ADD CONSTRAINT ee01_measurement_snapshots_pkey PRIMARY KEY (id);


--
-- Name: ee01_report_readbacks ee01_report_readbacks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_report_readbacks
    ADD CONSTRAINT ee01_report_readbacks_pkey PRIMARY KEY (id);


--
-- Name: ee01_report_readbacks ee01_report_readbacks_snapshot_id_context_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_report_readbacks
    ADD CONSTRAINT ee01_report_readbacks_snapshot_id_context_hash_key UNIQUE (snapshot_id, context_hash);


--
-- Name: ee01_source_units ee01_source_units_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_source_units
    ADD CONSTRAINT ee01_source_units_pkey PRIMARY KEY (snapshot_id, session_id);


--
-- Name: m2_answer_revisions m2_answer_revisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_answer_revisions
    ADD CONSTRAINT m2_answer_revisions_pkey PRIMARY KEY (id);


--
-- Name: m2_assessments m2_assessments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessments
    ADD CONSTRAINT m2_assessments_pkey PRIMARY KEY (id);


--
-- Name: m2_bdj_evaluations m2_bdj_evaluations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_evaluations
    ADD CONSTRAINT m2_bdj_evaluations_pkey PRIMARY KEY (id);


--
-- Name: m2_bdj_findings m2_bdj_findings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_findings
    ADD CONSTRAINT m2_bdj_findings_pkey PRIMARY KEY (id);


--
-- Name: m2_business_context_builds m2_business_context_builds_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_context_builds
    ADD CONSTRAINT m2_business_context_builds_pkey PRIMARY KEY (confirmation_id);


--
-- Name: m2_business_contexts m2_business_contexts_packet_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_contexts
    ADD CONSTRAINT m2_business_contexts_packet_hash_key UNIQUE (packet_hash);


--
-- Name: m2_business_contexts m2_business_contexts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_contexts
    ADD CONSTRAINT m2_business_contexts_pkey PRIMARY KEY (context_id);


--
-- Name: m2_clarification_events m2_clarification_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_clarification_events
    ADD CONSTRAINT m2_clarification_events_pkey PRIMARY KEY (id);


--
-- Name: m2_confirmation_snapshots m2_confirmation_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmation_snapshots
    ADD CONSTRAINT m2_confirmation_snapshots_pkey PRIMARY KEY (id);


--
-- Name: m2_confirmed_uncertainties m2_confirmed_uncertainties_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmed_uncertainties
    ADD CONSTRAINT m2_confirmed_uncertainties_pkey PRIMARY KEY (id);


--
-- Name: m2_desired_options m2_desired_options_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_desired_options
    ADD CONSTRAINT m2_desired_options_pkey PRIMARY KEY (question_version);


--
-- Name: m2_instrument_versions m2_instrument_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_instrument_versions
    ADD CONSTRAINT m2_instrument_versions_pkey PRIMARY KEY (id);


--
-- Name: m2_item_versions m2_item_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_item_versions
    ADD CONSTRAINT m2_item_versions_pkey PRIMARY KEY (id);


--
-- Name: m2_research_clarifications m2_research_clarifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_research_clarifications
    ADD CONSTRAINT m2_research_clarifications_pkey PRIMARY KEY (objective_id);


--
-- Name: m2_research_objective_sources m2_research_objective_sources_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_research_objective_sources
    ADD CONSTRAINT m2_research_objective_sources_pkey PRIMARY KEY (objective_id);


--
-- Name: m2_research_revisions m2_research_revisions_child_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_research_revisions
    ADD CONSTRAINT m2_research_revisions_child_id_key UNIQUE (child_id);


--
-- Name: m2_research_revisions m2_research_revisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_research_revisions
    ADD CONSTRAINT m2_research_revisions_pkey PRIMARY KEY (parent_id);


--
-- Name: m2_review_events m2_review_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_events
    ADD CONSTRAINT m2_review_events_pkey PRIMARY KEY (id);


--
-- Name: m2_review_question_versions m2_review_question_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_question_versions
    ADD CONSTRAINT m2_review_question_versions_pkey PRIMARY KEY (id);


--
-- Name: m2_review_question_versions m2_review_question_versions_supersedes_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_question_versions
    ADD CONSTRAINT m2_review_question_versions_supersedes_key UNIQUE (supersedes);


--
-- Name: test_cq_authority test_cq_authority_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.test_cq_authority
    ADD CONSTRAINT test_cq_authority_pkey PRIMARY KEY (release_id);


--
-- Name: m2_business_contexts uq_bcb_full_source; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_contexts
    ADD CONSTRAINT uq_bcb_full_source UNIQUE (context_id, confirmation_id, assessment_id, assessment_revision, owner_user_id);


--
-- Name: m2_answer_revisions uq_m2_answer_revision; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_answer_revisions
    ADD CONSTRAINT uq_m2_answer_revision UNIQUE (assessment_id, item_version_id, assessment_revision);


--
-- Name: m2_assessments uq_m2_assessment_owner; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessments
    ADD CONSTRAINT uq_m2_assessment_owner UNIQUE (id, owner_user_id);


--
-- Name: m2_bdj_evaluations uq_m2_bdj_evaluation; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_evaluations
    ADD CONSTRAINT uq_m2_bdj_evaluation UNIQUE (assessment_id, assessment_revision, evaluator_version);


--
-- Name: m2_bdj_findings uq_m2_bdj_rule_revision; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_findings
    ADD CONSTRAINT uq_m2_bdj_rule_revision UNIQUE (assessment_id, assessment_revision, rule_id, rule_version);


--
-- Name: m2_clarification_events uq_m2_clarification_request; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_clarification_events
    ADD CONSTRAINT uq_m2_clarification_request UNIQUE (assessment_id, request_id);


--
-- Name: m2_clarification_events uq_m2_clarification_sequence; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_clarification_events
    ADD CONSTRAINT uq_m2_clarification_sequence UNIQUE (assessment_id, assessment_revision, event_sequence);


--
-- Name: m2_confirmation_snapshots uq_m2_confirmation_revision; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmation_snapshots
    ADD CONSTRAINT uq_m2_confirmation_revision UNIQUE (assessment_id, assessment_revision);


--
-- Name: m2_confirmation_snapshots uq_m2_confirmation_source; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmation_snapshots
    ADD CONSTRAINT uq_m2_confirmation_source UNIQUE (id, assessment_id, assessment_revision, actor_user_id);


--
-- Name: m2_bdj_findings uq_m2_finding_source; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_findings
    ADD CONSTRAINT uq_m2_finding_source UNIQUE (id, assessment_id, assessment_revision);


--
-- Name: m2_instrument_versions uq_m2_instrument_code_version; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_instrument_versions
    ADD CONSTRAINT uq_m2_instrument_code_version UNIQUE (code, version_tag);


--
-- Name: m2_item_versions uq_m2_item_instrument_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_item_versions
    ADD CONSTRAINT uq_m2_item_instrument_key UNIQUE (instrument_id, item_key);


--
-- Name: m2_review_events uq_m2_review_revision; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_events
    ADD CONSTRAINT uq_m2_review_revision UNIQUE (assessment_id, assessment_revision);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (user_id);


--
-- Name: ix_bcb_owner_assessment; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bcb_owner_assessment ON public.m2_business_contexts USING btree (owner_user_id, assessment_id, created_at);


--
-- Name: ix_cq_answer_history; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cq_answer_history ON public.cq_answer_revisions USING btree (session_id, revision);


--
-- Name: ix_cq_lifecycle_cutoff; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cq_lifecycle_cutoff ON public.cq_lifecycle_events USING btree (session_id, created_at, revision);


--
-- Name: ix_cq_participant; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cq_participant ON public.cq_participants USING btree (respondent_user_id, campaign_id);


--
-- Name: ix_cq_rejected_cutoff; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cq_rejected_cutoff ON public.cq_rejected_answer_events USING btree (session_id, slot_id, created_at);


--
-- Name: ix_cq_render_cutoff; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cq_render_cutoff ON public.cq_render_events USING btree (session_id, slot_id, created_at);


--
-- Name: ix_ee01_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ee01_scope ON public.ee01_measurement_snapshots USING btree (owner_user_id, assessment_id, campaign_id, cutoff);


--
-- Name: ix_m2_answer_revisions_assessment_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_answer_revisions_assessment_id ON public.m2_answer_revisions USING btree (assessment_id);


--
-- Name: ix_m2_assessments_owner_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_assessments_owner_user_id ON public.m2_assessments USING btree (owner_user_id);


--
-- Name: ix_m2_confirmation_assessment_revision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_confirmation_assessment_revision ON public.m2_confirmation_snapshots USING btree (assessment_id, assessment_revision);


--
-- Name: ix_m2_evaluations_assessment_revision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_evaluations_assessment_revision ON public.m2_bdj_evaluations USING btree (assessment_id, assessment_revision);


--
-- Name: ix_m2_findings_assessment_revision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_findings_assessment_revision ON public.m2_bdj_findings USING btree (assessment_id, assessment_revision);


--
-- Name: ix_m2_review_events_assessment_revision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_review_events_assessment_revision ON public.m2_review_events USING btree (assessment_id, assessment_revision);


--
-- Name: ix_m2_uncertainties_confirmation_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_uncertainties_confirmation_id ON public.m2_confirmed_uncertainties USING btree (confirmation_id);


--
-- Name: cq_answer_revisions cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_answer_revisions FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_bank_versions cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_bank_versions FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_campaigns cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_campaigns FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_consent_events cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_consent_events FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_lifecycle_events cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_lifecycle_events FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_manifest_releases cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_manifest_releases FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_participants cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_participants FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_presentations cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_presentations FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_question_assignments cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_question_assignments FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_rejected_answer_events cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_rejected_answer_events FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_render_events cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_render_events FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_routing_decisions cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_routing_decisions FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_session_controls cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_session_controls FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_stimulus_deliveries cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_stimulus_deliveries FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_submission_receipts cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_submission_receipts FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: ee01_category_cells cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.ee01_category_cells FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: ee01_measurement_snapshots cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.ee01_measurement_snapshots FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: ee01_report_readbacks cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.ee01_report_readbacks FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: ee01_source_units cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.ee01_source_units FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_sessions cq_session_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_session_guard BEFORE UPDATE ON public.cq_sessions FOR EACH ROW EXECUTE FUNCTION public.cq_session_update_guard();


--
-- Name: ee01_source_units ee01_source_binding; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER ee01_source_binding BEFORE INSERT ON public.ee01_source_units FOR EACH ROW EXECUTE FUNCTION public.ee01_source_binding_guard();


--
-- Name: m2_answer_revisions m2_bcb_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_append_only BEFORE DELETE OR UPDATE ON public.m2_answer_revisions FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_bdj_evaluations m2_bcb_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_append_only BEFORE DELETE OR UPDATE ON public.m2_bdj_evaluations FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_bdj_findings m2_bcb_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_append_only BEFORE DELETE OR UPDATE ON public.m2_bdj_findings FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_business_contexts m2_bcb_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_append_only BEFORE DELETE OR UPDATE ON public.m2_business_contexts FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_clarification_events m2_bcb_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_append_only BEFORE DELETE OR UPDATE ON public.m2_clarification_events FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_confirmation_snapshots m2_bcb_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_append_only BEFORE DELETE OR UPDATE ON public.m2_confirmation_snapshots FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_confirmed_uncertainties m2_bcb_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_append_only BEFORE DELETE OR UPDATE ON public.m2_confirmed_uncertainties FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_review_events m2_bcb_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_append_only BEFORE DELETE OR UPDATE ON public.m2_review_events FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_confirmation_snapshots m2_bcb_confirmation_status; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_confirmation_status AFTER INSERT ON public.m2_confirmation_snapshots FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_initialize_status();


--
-- Name: m2_instrument_versions m2_bcb_instrument_version; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_instrument_version BEFORE DELETE OR UPDATE ON public.m2_instrument_versions FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_freeze_definition();


--
-- Name: m2_item_versions m2_bcb_item_version; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bcb_item_version BEFORE INSERT OR DELETE OR UPDATE ON public.m2_item_versions FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_freeze_definition();


--
-- Name: m2_research_clarifications m2_clarification_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_clarification_append_only BEFORE DELETE OR UPDATE ON public.m2_research_clarifications FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_research_objective_sources m2_objective_source_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_objective_source_append_only BEFORE DELETE OR UPDATE ON public.m2_research_objective_sources FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_review_question_versions m2_question_version_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_question_version_append_only BEFORE DELETE OR UPDATE ON public.m2_review_question_versions FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_research_revisions m2_revision_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_revision_append_only BEFORE DELETE OR UPDATE ON public.m2_research_revisions FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: cq_answer_revisions cq_answer_revisions_display_id_session_id_slot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_answer_revisions
    ADD CONSTRAINT cq_answer_revisions_display_id_session_id_slot_id_fkey FOREIGN KEY (display_id, session_id, slot_id) REFERENCES public.cq_presentations(id, session_id, slot_id);


--
-- Name: cq_answer_revisions cq_answer_revisions_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_answer_revisions
    ADD CONSTRAINT cq_answer_revisions_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_campaigns cq_campaigns_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_campaigns
    ADD CONSTRAINT cq_campaigns_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: cq_campaigns cq_campaigns_owner_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_campaigns
    ADD CONSTRAINT cq_campaigns_owner_user_id_fkey FOREIGN KEY (owner_user_id) REFERENCES public.users(user_id);


--
-- Name: cq_campaigns cq_campaigns_release_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_campaigns
    ADD CONSTRAINT cq_campaigns_release_id_fkey FOREIGN KEY (release_id) REFERENCES public.cq_manifest_releases(id);


--
-- Name: cq_consent_events cq_consent_events_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_consent_events
    ADD CONSTRAINT cq_consent_events_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_effective_answers cq_effective_answers_answer_event_id_session_id_slot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_effective_answers
    ADD CONSTRAINT cq_effective_answers_answer_event_id_session_id_slot_id_fkey FOREIGN KEY (answer_event_id, session_id, slot_id) REFERENCES public.cq_answer_revisions(id, session_id, slot_id);


--
-- Name: cq_effective_answers cq_effective_answers_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_effective_answers
    ADD CONSTRAINT cq_effective_answers_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_lifecycle_events cq_lifecycle_events_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_lifecycle_events
    ADD CONSTRAINT cq_lifecycle_events_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_participants cq_participants_campaign_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_participants
    ADD CONSTRAINT cq_participants_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.cq_campaigns(id);


--
-- Name: cq_participants cq_participants_respondent_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_participants
    ADD CONSTRAINT cq_participants_respondent_user_id_fkey FOREIGN KEY (respondent_user_id) REFERENCES public.users(user_id);


--
-- Name: cq_presentations cq_presentations_decision_id_session_id_revision_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_presentations
    ADD CONSTRAINT cq_presentations_decision_id_session_id_revision_fkey FOREIGN KEY (decision_id, session_id, revision) REFERENCES public.cq_routing_decisions(id, session_id, revision);


--
-- Name: cq_presentations cq_presentations_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_presentations
    ADD CONSTRAINT cq_presentations_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_question_assignments cq_question_assignments_bank_version_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_question_assignments
    ADD CONSTRAINT cq_question_assignments_bank_version_fkey FOREIGN KEY (bank_version) REFERENCES public.cq_bank_versions(version);


--
-- Name: cq_question_assignments cq_question_assignments_release_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_question_assignments
    ADD CONSTRAINT cq_question_assignments_release_id_fkey FOREIGN KEY (release_id) REFERENCES public.cq_manifest_releases(id);


--
-- Name: cq_rejected_answer_events cq_rejected_answer_events_display_id_session_id_slot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_rejected_answer_events
    ADD CONSTRAINT cq_rejected_answer_events_display_id_session_id_slot_id_fkey FOREIGN KEY (display_id, session_id, slot_id) REFERENCES public.cq_presentations(id, session_id, slot_id);


--
-- Name: cq_rejected_answer_events cq_rejected_answer_events_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_rejected_answer_events
    ADD CONSTRAINT cq_rejected_answer_events_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_render_events cq_render_events_display_id_session_id_slot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_render_events
    ADD CONSTRAINT cq_render_events_display_id_session_id_slot_id_fkey FOREIGN KEY (display_id, session_id, slot_id) REFERENCES public.cq_presentations(id, session_id, slot_id);


--
-- Name: cq_render_events cq_render_events_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_render_events
    ADD CONSTRAINT cq_render_events_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_routing_decisions cq_routing_decisions_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_routing_decisions
    ADD CONSTRAINT cq_routing_decisions_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_session_controls cq_session_controls_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_session_controls
    ADD CONSTRAINT cq_session_controls_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_sessions cq_sessions_campaign_id_release_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_sessions
    ADD CONSTRAINT cq_sessions_campaign_id_release_id_fkey FOREIGN KEY (campaign_id, release_id) REFERENCES public.cq_campaigns(id, release_id);


--
-- Name: cq_sessions cq_sessions_campaign_id_respondent_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_sessions
    ADD CONSTRAINT cq_sessions_campaign_id_respondent_user_id_fkey FOREIGN KEY (campaign_id, respondent_user_id) REFERENCES public.cq_participants(campaign_id, respondent_user_id);


--
-- Name: cq_stimulus_deliveries cq_stimulus_deliveries_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_stimulus_deliveries
    ADD CONSTRAINT cq_stimulus_deliveries_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_submission_receipts cq_submission_receipts_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_submission_receipts
    ADD CONSTRAINT cq_submission_receipts_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: ee01_category_cells ee01_category_cells_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_category_cells
    ADD CONSTRAINT ee01_category_cells_snapshot_id_fkey FOREIGN KEY (snapshot_id) REFERENCES public.ee01_measurement_snapshots(id);


--
-- Name: ee01_measurement_snapshots ee01_measurement_snapshots_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_measurement_snapshots
    ADD CONSTRAINT ee01_measurement_snapshots_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: ee01_measurement_snapshots ee01_measurement_snapshots_campaign_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_measurement_snapshots
    ADD CONSTRAINT ee01_measurement_snapshots_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.cq_campaigns(id);


--
-- Name: ee01_measurement_snapshots ee01_measurement_snapshots_owner_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_measurement_snapshots
    ADD CONSTRAINT ee01_measurement_snapshots_owner_user_id_fkey FOREIGN KEY (owner_user_id) REFERENCES public.users(user_id);


--
-- Name: ee01_measurement_snapshots ee01_measurement_snapshots_release_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_measurement_snapshots
    ADD CONSTRAINT ee01_measurement_snapshots_release_id_fkey FOREIGN KEY (release_id) REFERENCES public.cq_manifest_releases(id);


--
-- Name: ee01_measurement_snapshots ee01_measurement_snapshots_release_id_slot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_measurement_snapshots
    ADD CONSTRAINT ee01_measurement_snapshots_release_id_slot_id_fkey FOREIGN KEY (release_id, slot_id) REFERENCES public.cq_question_assignments(release_id, slot_id);


--
-- Name: ee01_report_readbacks ee01_report_readbacks_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_report_readbacks
    ADD CONSTRAINT ee01_report_readbacks_snapshot_id_fkey FOREIGN KEY (snapshot_id) REFERENCES public.ee01_measurement_snapshots(id);


--
-- Name: ee01_source_units ee01_source_units_answer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_source_units
    ADD CONSTRAINT ee01_source_units_answer_id_fkey FOREIGN KEY (answer_id) REFERENCES public.cq_answer_revisions(id);


--
-- Name: ee01_source_units ee01_source_units_rejected_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_source_units
    ADD CONSTRAINT ee01_source_units_rejected_id_fkey FOREIGN KEY (rejected_id) REFERENCES public.cq_rejected_answer_events(id);


--
-- Name: ee01_source_units ee01_source_units_render_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_source_units
    ADD CONSTRAINT ee01_source_units_render_id_fkey FOREIGN KEY (render_id) REFERENCES public.cq_render_events(id);


--
-- Name: ee01_source_units ee01_source_units_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_source_units
    ADD CONSTRAINT ee01_source_units_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: ee01_source_units ee01_source_units_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ee01_source_units
    ADD CONSTRAINT ee01_source_units_snapshot_id_fkey FOREIGN KEY (snapshot_id) REFERENCES public.ee01_measurement_snapshots(id);


--
-- Name: m2_business_contexts fk_bcb_confirmation_source; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_contexts
    ADD CONSTRAINT fk_bcb_confirmation_source FOREIGN KEY (confirmation_id, assessment_id, assessment_revision, owner_user_id) REFERENCES public.m2_confirmation_snapshots(id, assessment_id, assessment_revision, actor_user_id);


--
-- Name: m2_confirmation_snapshots fk_m2_confirmation_actor; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmation_snapshots
    ADD CONSTRAINT fk_m2_confirmation_actor FOREIGN KEY (actor_user_id) REFERENCES public.users(user_id) ON DELETE RESTRICT;


--
-- Name: m2_confirmation_snapshots fk_m2_confirmation_owner; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmation_snapshots
    ADD CONSTRAINT fk_m2_confirmation_owner FOREIGN KEY (assessment_id, actor_user_id) REFERENCES public.m2_assessments(id, owner_user_id);


--
-- Name: m2_assessments fk_m2_owner_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessments
    ADD CONSTRAINT fk_m2_owner_user FOREIGN KEY (owner_user_id) REFERENCES public.users(user_id) ON DELETE RESTRICT;


--
-- Name: m2_review_events fk_m2_review_actor; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_events
    ADD CONSTRAINT fk_m2_review_actor FOREIGN KEY (actor_user_id) REFERENCES public.users(user_id) ON DELETE RESTRICT;


--
-- Name: m2_review_events fk_m2_review_owner; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_events
    ADD CONSTRAINT fk_m2_review_owner FOREIGN KEY (assessment_id, actor_user_id) REFERENCES public.m2_assessments(id, owner_user_id);


--
-- Name: m2_confirmed_uncertainties fk_m2_uncertainty_actor; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmed_uncertainties
    ADD CONSTRAINT fk_m2_uncertainty_actor FOREIGN KEY (actor_user_id) REFERENCES public.users(user_id) ON DELETE RESTRICT;


--
-- Name: m2_answer_revisions m2_answer_revisions_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_answer_revisions
    ADD CONSTRAINT m2_answer_revisions_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_answer_revisions m2_answer_revisions_item_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_answer_revisions
    ADD CONSTRAINT m2_answer_revisions_item_version_id_fkey FOREIGN KEY (item_version_id) REFERENCES public.m2_item_versions(id);


--
-- Name: m2_assessments m2_assessments_instrument_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessments
    ADD CONSTRAINT m2_assessments_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES public.m2_instrument_versions(id);


--
-- Name: m2_bdj_evaluations m2_bdj_evaluations_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_evaluations
    ADD CONSTRAINT m2_bdj_evaluations_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_bdj_findings m2_bdj_findings_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_findings
    ADD CONSTRAINT m2_bdj_findings_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_business_context_builds m2_business_context_builds_confirmation_id_assessment_id_a_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_context_builds
    ADD CONSTRAINT m2_business_context_builds_confirmation_id_assessment_id_a_fkey FOREIGN KEY (confirmation_id, assessment_id, assessment_revision, owner_user_id) REFERENCES public.m2_confirmation_snapshots(id, assessment_id, assessment_revision, actor_user_id);


--
-- Name: m2_business_context_builds m2_business_context_builds_context_id_confirmation_id_asse_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_context_builds
    ADD CONSTRAINT m2_business_context_builds_context_id_confirmation_id_asse_fkey FOREIGN KEY (context_id, confirmation_id, assessment_id, assessment_revision, owner_user_id) REFERENCES public.m2_business_contexts(context_id, confirmation_id, assessment_id, assessment_revision, owner_user_id);


--
-- Name: m2_business_context_builds m2_business_context_builds_context_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_context_builds
    ADD CONSTRAINT m2_business_context_builds_context_id_fkey FOREIGN KEY (context_id) REFERENCES public.m2_business_contexts(context_id);


--
-- Name: m2_clarification_events m2_clarification_events_assessment_id_actor_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_clarification_events
    ADD CONSTRAINT m2_clarification_events_assessment_id_actor_user_id_fkey FOREIGN KEY (assessment_id, actor_user_id) REFERENCES public.m2_assessments(id, owner_user_id);


--
-- Name: m2_clarification_events m2_clarification_events_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_clarification_events
    ADD CONSTRAINT m2_clarification_events_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_clarification_events m2_clarification_events_finding_id_assessment_id_assessmen_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_clarification_events
    ADD CONSTRAINT m2_clarification_events_finding_id_assessment_id_assessmen_fkey FOREIGN KEY (finding_id, assessment_id, assessment_revision) REFERENCES public.m2_bdj_findings(id, assessment_id, assessment_revision);


--
-- Name: m2_confirmation_snapshots m2_confirmation_snapshots_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmation_snapshots
    ADD CONSTRAINT m2_confirmation_snapshots_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_confirmed_uncertainties m2_confirmed_uncertainties_confirmation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_confirmed_uncertainties
    ADD CONSTRAINT m2_confirmed_uncertainties_confirmation_id_fkey FOREIGN KEY (confirmation_id) REFERENCES public.m2_confirmation_snapshots(id);


--
-- Name: m2_desired_options m2_desired_options_question_version_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_desired_options
    ADD CONSTRAINT m2_desired_options_question_version_fkey FOREIGN KEY (question_version) REFERENCES public.m2_review_question_versions(id);


--
-- Name: m2_item_versions m2_item_versions_instrument_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_item_versions
    ADD CONSTRAINT m2_item_versions_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES public.m2_instrument_versions(id);


--
-- Name: m2_research_clarifications m2_research_clarifications_objective_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_research_clarifications
    ADD CONSTRAINT m2_research_clarifications_objective_id_fkey FOREIGN KEY (objective_id) REFERENCES public.m2_research_objective_sources(objective_id);


--
-- Name: m2_research_objective_sources m2_research_objective_sources_objective_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_research_objective_sources
    ADD CONSTRAINT m2_research_objective_sources_objective_id_fkey FOREIGN KEY (objective_id) REFERENCES public.m2_confirmed_uncertainties(id);


--
-- Name: m2_research_revisions m2_research_revisions_child_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_research_revisions
    ADD CONSTRAINT m2_research_revisions_child_id_fkey FOREIGN KEY (child_id) REFERENCES public.m2_research_objective_sources(objective_id);


--
-- Name: m2_research_revisions m2_research_revisions_parent_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_research_revisions
    ADD CONSTRAINT m2_research_revisions_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES public.m2_research_clarifications(objective_id);


--
-- Name: m2_review_events m2_review_events_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_events
    ADD CONSTRAINT m2_review_events_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_review_question_versions m2_review_question_versions_objective_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_question_versions
    ADD CONSTRAINT m2_review_question_versions_objective_id_fkey FOREIGN KEY (objective_id) REFERENCES public.m2_research_objective_sources(objective_id);


--
-- Name: m2_review_question_versions m2_review_question_versions_supersedes_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_review_question_versions
    ADD CONSTRAINT m2_review_question_versions_supersedes_fkey FOREIGN KEY (supersedes) REFERENCES public.m2_review_question_versions(id);


--
-- Name: cq_answer_revisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_answer_revisions ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_bank_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_bank_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_campaigns; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_campaigns ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_consent_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_consent_events ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_effective_answers; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_effective_answers ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_lifecycle_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_lifecycle_events ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_manifest_releases; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_manifest_releases ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_participants; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_participants ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_presentations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_presentations ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_question_assignments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_question_assignments ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_rejected_answer_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_rejected_answer_events ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_render_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_render_events ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_routing_decisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_routing_decisions ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_session_controls; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_session_controls ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_sessions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_sessions ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_stimulus_deliveries; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_stimulus_deliveries ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_submission_receipts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_submission_receipts ENABLE ROW LEVEL SECURITY;

--
-- Name: ee01_category_cells ee01_actor; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_actor ON public.ee01_category_cells TO p1_ee01_runtime USING ((snapshot_id IN ( SELECT ee01_measurement_snapshots.id
   FROM public.ee01_measurement_snapshots))) WITH CHECK ((snapshot_id IN ( SELECT ee01_measurement_snapshots.id
   FROM public.ee01_measurement_snapshots)));


--
-- Name: ee01_measurement_snapshots ee01_actor; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_actor ON public.ee01_measurement_snapshots TO p1_ee01_runtime USING (((owner_user_id)::text = current_setting('project1.actor_id'::text, true))) WITH CHECK ((((owner_user_id)::text = current_setting('project1.actor_id'::text, true)) AND (EXISTS ( SELECT 1
   FROM public.cq_campaigns c
  WHERE ((c.id = ee01_measurement_snapshots.campaign_id) AND (c.assessment_id = ee01_measurement_snapshots.assessment_id) AND (c.release_id = ee01_measurement_snapshots.release_id))))));


--
-- Name: ee01_report_readbacks ee01_actor; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_actor ON public.ee01_report_readbacks TO p1_ee01_runtime USING ((snapshot_id IN ( SELECT ee01_measurement_snapshots.id
   FROM public.ee01_measurement_snapshots))) WITH CHECK ((snapshot_id IN ( SELECT ee01_measurement_snapshots.id
   FROM public.ee01_measurement_snapshots)));


--
-- Name: ee01_source_units ee01_actor; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_actor ON public.ee01_source_units TO p1_ee01_runtime USING ((snapshot_id IN ( SELECT ee01_measurement_snapshots.id
   FROM public.ee01_measurement_snapshots))) WITH CHECK ((snapshot_id IN ( SELECT ee01_measurement_snapshots.id
   FROM public.ee01_measurement_snapshots)));


--
-- Name: ee01_category_cells; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ee01_category_cells ENABLE ROW LEVEL SECURITY;

--
-- Name: ee01_measurement_snapshots; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ee01_measurement_snapshots ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_answer_revisions ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_answer_revisions FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_bank_versions ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_bank_versions FOR SELECT TO p1_ee01_runtime USING (((version)::text IN ( SELECT (cq_manifest_releases.manifest_json ->> 'bank_version'::text)
   FROM public.cq_manifest_releases)));


--
-- Name: cq_campaigns ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_campaigns FOR SELECT TO p1_ee01_runtime USING (((owner_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_consent_events ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_consent_events FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_lifecycle_events ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_lifecycle_events FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_manifest_releases ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_manifest_releases FOR SELECT TO p1_ee01_runtime USING ((id IN ( SELECT cq_campaigns.release_id
   FROM public.cq_campaigns)));


--
-- Name: cq_presentations ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_presentations FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_question_assignments ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_question_assignments FOR SELECT TO p1_ee01_runtime USING ((release_id IN ( SELECT cq_campaigns.release_id
   FROM public.cq_campaigns)));


--
-- Name: cq_rejected_answer_events ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_rejected_answer_events FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_render_events ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_render_events FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_session_controls ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_session_controls FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_sessions ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_sessions FOR SELECT TO p1_ee01_runtime USING ((campaign_id IN ( SELECT cq_campaigns.id
   FROM public.cq_campaigns)));


--
-- Name: cq_stimulus_deliveries ee01_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY ee01_owner_read ON public.cq_stimulus_deliveries FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: ee01_report_readbacks; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ee01_report_readbacks ENABLE ROW LEVEL SECURITY;

--
-- Name: ee01_source_units; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ee01_source_units ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_answer_revisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_answer_revisions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_assessments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_assessments ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_bdj_evaluations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_bdj_evaluations ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_bdj_findings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_bdj_findings ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_business_context_builds; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_business_context_builds ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_business_contexts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_business_contexts ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_clarification_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_clarification_events ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_confirmation_snapshots; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_confirmation_snapshots ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_confirmed_uncertainties; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_confirmed_uncertainties ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_desired_options; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_desired_options ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_instrument_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_instrument_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_item_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_item_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_research_clarifications; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_research_clarifications ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_research_objective_sources; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_research_objective_sources ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_research_revisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_research_revisions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_review_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_review_events ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_review_question_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_review_question_versions ENABLE ROW LEVEL SECURITY;

--
-- PostgreSQL database dump complete
--

\unrestrict ZrHKouONCCGka9XilRO12T1Fci407PbcJPjdDGCfoBLIlKnEpyMy7W7FAO629Ub

