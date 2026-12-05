--
-- PostgreSQL database dump
--

\restrict twvhoyd4iulaK7KZ59EWK75yGMSQ6cyWHZO6vBmPP9CAtMVx1T5si0VAesjSVfU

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

\unrestrict twvhoyd4iulaK7KZ59EWK75yGMSQ6cyWHZO6vBmPP9CAtMVx1T5si0VAesjSVfU

