--
-- PostgreSQL database dump
--

\restrict GLa1ihYLS166RPf076pDEVtUZxNPRjQjv4vLhswWwheD6VAjJh3vewY7MA6fTox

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
-- Name: cp12; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA cp12;


--
-- Name: demand_gen; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA demand_gen;


--
-- Name: fnb_a; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA fnb_a;


--
-- Name: fyp; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA fyp;


--
-- Name: SCHEMA fyp; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA fyp IS 'Application schema for F&B geospatial recommendation FYP (Joel Tan Hou Jun 25WMD09957)';


--
-- Name: fyp_features; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA fyp_features;


--
-- Name: mrf_2026_11_06; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA mrf_2026_11_06;


--
-- Name: popfeat; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA popfeat;


--
-- Name: project1; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA project1;


--
-- Name: project1_ai; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA project1_ai;


--
-- Name: rcv_2026_11_09; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA rcv_2026_11_09;


--
-- Name: sitewise_analytics; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA sitewise_analytics;


--
-- Name: topology; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA topology;


--
-- Name: SCHEMA topology; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA topology IS 'PostGIS Topology schema';


--
-- Name: fuzzystrmatch; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS fuzzystrmatch WITH SCHEMA public;


--
-- Name: EXTENSION fuzzystrmatch; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION fuzzystrmatch IS 'determine similarities and distance between strings';


--
-- Name: hstore; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS hstore WITH SCHEMA public;


--
-- Name: EXTENSION hstore; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION hstore IS 'data type for storing sets of (key, value) pairs';


--
-- Name: pgcrypto; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;


--
-- Name: EXTENSION pgcrypto; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION pgcrypto IS 'cryptographic functions';


--
-- Name: postgis; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public;


--
-- Name: EXTENSION postgis; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION postgis IS 'PostGIS geometry and geography spatial types and functions';


--
-- Name: pgrouting; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pgrouting WITH SCHEMA public;


--
-- Name: EXTENSION pgrouting; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION pgrouting IS 'pgRouting Extension';


--
-- Name: postgis_raster; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS postgis_raster WITH SCHEMA public;


--
-- Name: EXTENSION postgis_raster; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION postgis_raster IS 'PostGIS raster types and functions';


--
-- Name: postgis_topology; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS postgis_topology WITH SCHEMA topology;


--
-- Name: EXTENSION postgis_topology; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION postgis_topology IS 'PostGIS topology spatial types and functions';


--
-- Name: actor(); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.actor() RETURNS uuid
    LANGUAGE sql STABLE
    AS $$ SELECT nullif(current_setting('project1.actor_id',true),'')::uuid $$;


--
-- Name: complete(uuid, uuid, text); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.complete(k uuid, a uuid, market_proof text) RETURNS text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public', 'cp12'
    AS $$
DECLARE o record;
BEGIN
 SELECT * INTO o FROM cp12.operations WHERE operation_id=k FOR UPDATE;
 IF NOT FOUND OR o.owner_id IS DISTINCT FROM cp12.actor() OR o.assessment_id<>a THEN RAISE EXCEPTION 'DISCARD_OWNER_OR_KEY_MISMATCH'; END IF;
 IF market_proof IS NULL OR market_proof IS DISTINCT FROM cp12.proof('COMPLETE',k,a,o.owner_id) THEN RAISE EXCEPTION 'DISCARD_HANDOFF_INVALID'; END IF;
 IF o.m2_id IS NOT NULL AND (EXISTS(SELECT FROM public.m2_assessments WHERE id=o.m2_id) OR EXISTS(SELECT FROM public.m2_assessment_links WHERE m2_assessment_id=o.m2_id) OR EXISTS(SELECT FROM public.m2_answer_revisions WHERE assessment_id=o.m2_id)) THEN RAISE EXCEPTION 'DISCARD_DSS_POSTCONDITION'; END IF;
 UPDATE cp12.operations SET phase='COMPLETE',completed_at=coalesce(completed_at,clock_timestamp()) WHERE operation_id=k;
 RETURN 'COMPLETE';
END $$;


--
-- Name: gate_key(); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.gate_key() RETURNS bigint
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
    AS $$ SELECT hashtextextended('cp12.write-gate/1', 12) $$;


--
-- Name: inspect(uuid); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.inspect(a uuid) RETURNS uuid
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public', 'cp12'
    AS $_$
DECLARE l record; m record; t record; n bigint; mid uuid; needles text[]; filter text;
BEGIN
 IF NOT EXISTS(SELECT FROM cp12.handoff_key) THEN RAISE EXCEPTION 'DISCARD_HANDOFF_NOT_PROVISIONED'; END IF;
 IF NOT EXISTS(SELECT FROM cp12.target_reviews WHERE assessment_id=a AND owner_id=cp12.actor()) THEN RAISE EXCEPTION 'DISCARD_TARGET_RETENTION_UNVERIFIED'; END IF;
 IF NOT EXISTS(SELECT FROM cp12.policy WHERE approved AND external_references_verified AND length(btrim(receipt))>0) THEN RAISE EXCEPTION 'DISCARD_RETENTION_OR_EXTERNAL_REFS_UNVERIFIED'; END IF;
 SELECT * INTO l FROM public.m2_assessment_links WHERE marketplace_assessment_id=a AND revoked_at IS NULL;
 IF NOT FOUND THEN
   IF EXISTS(SELECT FROM public.m2_assessment_links WHERE marketplace_assessment_id=a) THEN RAISE EXCEPTION 'DISCARD_HISTORICAL_LINK_PROTECTED'; END IF;
 ELSE
   IF l.user_id IS DISTINCT FROM cp12.actor() THEN RAISE EXCEPTION 'DISCARD_OWNER_MISMATCH'; END IF;
   SELECT * INTO m FROM public.m2_assessments WHERE id=l.m2_assessment_id;
   IF NOT FOUND OR m.owner_user_id IS DISTINCT FROM cp12.actor() THEN RAISE EXCEPTION 'DISCARD_M2_OWNER_MISMATCH'; END IF;
   IF m.confirmed_revision IS NOT NULL THEN RAISE EXCEPTION 'DISCARD_ALREADY_CONFIRMED'; END IF;
   IF (SELECT count(*) FROM public.m2_assessment_links WHERE m2_assessment_id=m.id)<>1 THEN RAISE EXCEPTION 'DISCARD_SHARED_OR_HISTORICAL_LINK'; END IF;
   mid:=m.id;
 END IF;
 SELECT array_agg('%'||ref::text||'%') INTO needles FROM (
   SELECT a ref UNION SELECT mid WHERE mid IS NOT NULL
   UNION SELECT id FROM public.m2_answer_revisions WHERE assessment_id=mid
   UNION SELECT projection_id FROM public.assessment_workflow_projection WHERE assessment_id=mid
   UNION SELECT link_id FROM public.m2_assessment_links WHERE m2_assessment_id=mid) refs;
 FOR t IN SELECT n.nspname,c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname NOT IN ('pg_catalog','information_schema','cp12') AND n.nspname NOT LIKE 'pg_%' AND c.relkind IN ('r','p') LOOP
   IF NOT EXISTS(SELECT FROM cp12.guarded_relations WHERE relation_oid=to_regclass(format('%I.%I',t.nspname,t.relname))) THEN RAISE EXCEPTION 'DISCARD_SCHEMA_INVENTORY_CHANGED'; END IF;
   filter:='true';
   IF t.nspname='public' THEN
     IF t.relname='m2_assessments' THEN filter:='r.id IS DISTINCT FROM $2';
     ELSIF t.relname=ANY(ARRAY['m2_answer_revisions','assessment_workflow_projection']) THEN filter:='r.assessment_id IS DISTINCT FROM $2';
     ELSIF t.relname='m2_assessment_links' THEN filter:='r.m2_assessment_id IS DISTINCT FROM $2'; END IF;
   END IF;
   EXECUTE format('SELECT count(*) FROM %I.%I r WHERE (%s) AND lower(to_jsonb(r)::text) LIKE ANY($1)',t.nspname,t.relname,filter) INTO n USING needles,mid;
   IF n>0 THEN RAISE EXCEPTION 'DISCARD_PROTECTED_OR_UNKNOWN_REFERENCE'; END IF;
 END LOOP;
 RETURN mid;
END $_$;


--
-- Name: market_barrier(); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.market_barrier() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public', 'cp12'
    AS $$
DECLARE v text; o record;
BEGIN
 FOR v IN SELECT DISTINCT x[1] FROM regexp_matches(lower(coalesce(to_jsonb(OLD)::text,'')||coalesce(to_jsonb(NEW)::text,'')),'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})','g') x ORDER BY 1 LOOP
  PERFORM pg_advisory_xact_lock(hashtextextended(v,12));
  SELECT * INTO o FROM cp12.operations WHERE assessment_id=v::uuid;
  IF FOUND AND NOT coalesce(o.cleanup_xid=pg_current_xact_id_if_assigned(),false) THEN RAISE EXCEPTION 'DISCARD_IN_PROGRESS'; END IF;
 END LOOP;
 IF TG_TABLE_SCHEMA='public' AND TG_TABLE_NAME='assessment' AND TG_OP='DELETE' THEN
  IF NOT EXISTS(SELECT FROM cp12.operations WHERE assessment_id=OLD.assessment_id AND cleanup_xid=pg_current_xact_id_if_assigned()) THEN RAISE EXCEPTION 'DISCARD_COORDINATOR_REQUIRED'; END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;


--
-- Name: proof(text, uuid, uuid, uuid); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.proof(stage text, k uuid, a uuid, actor uuid) RETURNS text
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'cp12'
    AS $$
 SELECT encode(public.hmac(convert_to(stage||':'||k::text||':'||a::text||':'||actor::text,'UTF8'),secret,'sha256'),'hex') FROM cp12.handoff_key
$$;


--
-- Name: remove_draft(uuid, uuid, text); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.remove_draft(k uuid, a uuid, market_proof text) RETURNS text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public', 'cp12'
    AS $$
DECLARE mid uuid; o record; v text; t record;
BEGIN
 PERFORM pg_advisory_xact_lock(hashtextextended(a::text,12));
 SELECT * INTO o FROM cp12.operations WHERE operation_id=k FOR UPDATE;
 IF FOUND THEN
   IF o.assessment_id<>a OR o.owner_id IS DISTINCT FROM cp12.actor() THEN RAISE EXCEPTION 'DISCARD_OWNER_OR_KEY_MISMATCH'; END IF;
   IF o.phase IN ('DSS_REMOVED','COMPLETE') THEN RETURN cp12.proof('DSS_REMOVED',k,a,o.owner_id); END IF;
 END IF;
 IF market_proof IS NULL OR market_proof IS DISTINCT FROM cp12.proof('PREPARED',k,a,cp12.actor()) THEN RAISE EXCEPTION 'DISCARD_HANDOFF_INVALID'; END IF;
 -- Hold a short table write barrier while scanning semantic child-ID refs.
 -- Lock timeouts roll back this Dss transaction and preserve recoverable intent.
 PERFORM set_config('lock_timeout','3s',true);
 FOR t IN SELECT n.nspname,c.relname FROM cp12.guarded_relations g JOIN pg_class c ON c.oid=g.relation_oid JOIN pg_namespace n ON n.oid=c.relnamespace ORDER BY n.nspname,c.relname LOOP
  EXECUTE format('LOCK TABLE %I.%I IN SHARE ROW EXCLUSIVE MODE',t.nspname,t.relname);
 END LOOP;
 mid:=cp12.inspect(a);
 IF mid IS NOT NULL THEN PERFORM pg_advisory_xact_lock(hashtextextended(mid::text,12)); PERFORM 1 FROM public.m2_assessments WHERE id=mid FOR UPDATE; mid:=cp12.inspect(a); END IF;
 INSERT INTO cp12.operations(operation_id,assessment_id,owner_id,m2_id,phase,policy_receipt)
 SELECT k,a,cp12.actor(),mid,'PREPARED',receipt FROM cp12.policy ON CONFLICT(operation_id) DO NOTHING;
 UPDATE cp12.operations SET cleanup_xid=pg_current_xact_id() WHERE operation_id=k;
 PERFORM set_config('cp12.operation',k::text,true);
 IF mid IS NOT NULL THEN
   DELETE FROM public.assessment_workflow_projection WHERE assessment_id=mid;
   DELETE FROM public.m2_answer_revisions WHERE assessment_id=mid;
   DELETE FROM public.m2_assessment_links WHERE m2_assessment_id=mid AND marketplace_assessment_id=a AND user_id=cp12.actor();
   DELETE FROM public.m2_assessments WHERE id=mid AND owner_user_id=cp12.actor();
 END IF;
 UPDATE cp12.operations SET phase='DSS_REMOVED' WHERE operation_id=k;
 RETURN cp12.proof('DSS_REMOVED',k,a,cp12.actor());
END $$;


--
-- Name: reserve(uuid, uuid, text); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.reserve(k uuid, a uuid, market_proof text) RETURNS text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public', 'cp12'
    AS $$
DECLARE mid uuid; o record;
BEGIN
 PERFORM pg_advisory_xact_lock(hashtextextended(a::text,12));
 SELECT * INTO o FROM cp12.operations WHERE operation_id=k FOR UPDATE;
 IF FOUND THEN
   IF o.assessment_id<>a OR o.owner_id IS DISTINCT FROM cp12.actor() THEN RAISE EXCEPTION 'DISCARD_OWNER_OR_KEY_MISMATCH'; END IF;
   RETURN o.phase;
 END IF;
 IF market_proof IS NULL OR market_proof IS DISTINCT FROM cp12.proof('PREPARED',k,a,cp12.actor()) THEN RAISE EXCEPTION 'DISCARD_HANDOFF_INVALID'; END IF;
 mid:=cp12.inspect(a);
 IF mid IS NOT NULL THEN
  PERFORM pg_advisory_xact_lock(hashtextextended(mid::text,12));
  PERFORM 1 FROM public.m2_assessments WHERE id=mid FOR UPDATE;
  mid:=cp12.inspect(a);
 END IF;
 INSERT INTO cp12.operations(operation_id,assessment_id,owner_id,m2_id,phase,policy_receipt)
 SELECT k,a,cp12.actor(),mid,'PREPARED',receipt FROM cp12.policy;
 RETURN 'PREPARED';
END $$;


--
-- Name: write_barrier(); Type: FUNCTION; Schema: cp12; Owner: -
--

CREATE FUNCTION cp12.write_barrier() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public', 'cp12'
    AS $$
DECLARE v text; data text; o record;
BEGIN
 data:=lower(coalesce(to_jsonb(OLD)::text,'')||coalesce(to_jsonb(NEW)::text,''));
 FOR v IN SELECT DISTINCT x[1] FROM regexp_matches(data,'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})','g') x ORDER BY 1 LOOP
  PERFORM pg_advisory_xact_lock(hashtextextended(v,12));
  SELECT * INTO o FROM cp12.operations WHERE (m2_id=v::uuid OR assessment_id=v::uuid) AND phase IN ('PREPARED','DSS_REMOVED','COMPLETE') LIMIT 1;
  IF FOUND AND NOT coalesce(o.phase='PREPARED' AND o.cleanup_xid=pg_current_xact_id_if_assigned(),false) THEN RAISE EXCEPTION 'DISCARD_IN_PROGRESS'; END IF;
 END LOOP;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;


--
-- Name: levels_to_num(text); Type: FUNCTION; Schema: popfeat; Owner: -
--

CREATE FUNCTION popfeat.levels_to_num(raw text) RETURNS numeric
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
    AS $$
    SELECT CASE WHEN MAX(t.v) IS NULL THEN NULL
                ELSE LEAST(GREATEST(MAX(t.v), 1), 150) END
    FROM (SELECT ((regexp_matches(raw, '([0-9]+([.][0-9]+)?)', 'g'))[1])::numeric AS v) t
$$;


--
-- Name: rd_immutable_record(); Type: FUNCTION; Schema: project1; Owner: -
--

CREATE FUNCTION project1.rd_immutable_record() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    RAISE EXCEPTION 'routing design lifecycle history is append-only';
END $$;


--
-- Name: bdj_consumption_owner_guard(); Type: FUNCTION; Schema: project1_ai; Owner: -
--

CREATE FUNCTION project1_ai.bdj_consumption_owner_guard() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
DECLARE
    actual_owner  uuid;
    row_expires   timestamptz;
    legacy_spent  timestamptz;
BEGIN
    SELECT m.owner_user_id, a.expires_at, a.consumed_at
      INTO actual_owner, row_expires, legacy_spent
      FROM project1_ai.bdj_real_data_authorizations a
      JOIN public.m2_assessments m ON m.id = a.assessment_id
     WHERE a.id = NEW.authorization_id;

    IF actual_owner IS NULL THEN
        RAISE EXCEPTION 'BDJ_AUTHORIZATION_OWNER_UNRESOLVED'
            USING ERRCODE = '42501';
    END IF;

    IF actual_owner <> NEW.owner_user_id THEN
        RAISE EXCEPTION 'BDJ_AUTHORIZATION_NOT_OWNED_BY_ACTOR'
            USING ERRCODE = '42501';
    END IF;

    -- Expiry is checked here, not only in load(), because this is the only
    -- place that shares a transaction with the attempt reservation.
    --
    -- clock_timestamp(), not now(): now() is the TRANSACTION START time, so a
    -- long-running transaction would compare expiry against a timestamp from
    -- before the row expired and accept it. clock_timestamp() is the actual
    -- wall clock at the moment of the insert.
    IF row_expires IS NULL OR row_expires <= clock_timestamp() THEN
        RAISE EXCEPTION 'BDJ_AUTHORIZATION_EXPIRED'
            USING ERRCODE = '42501';
    END IF;

    -- A row spent before mechanism B existed must not be spendable again
    -- through the new table: that would be a second use of one authorization.
    IF legacy_spent IS NOT NULL THEN
        RAISE EXCEPTION 'BDJ_AUTHORIZATION_ALREADY_CONSUMED'
            USING ERRCODE = '23505';
    END IF;

    RETURN NEW;
END
$$;


--
-- Name: FUNCTION bdj_consumption_owner_guard(); Type: COMMENT; Schema: project1_ai; Owner: -
--

COMMENT ON FUNCTION project1_ai.bdj_consumption_owner_guard() IS 'Refuses a spend when the authorization is not owned by the actor, has expired, or was already spent by the legacy consumed_at mechanism.';


--
-- Name: bdj_real_auth_guard(); Type: FUNCTION; Schema: project1_ai; Owner: -
--

CREATE FUNCTION project1_ai.bdj_real_auth_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  IF NEW.assessment_id IS DISTINCT FROM OLD.assessment_id
     OR NEW.assessment_revision IS DISTINCT FROM OLD.assessment_revision
     OR NEW.source_fingerprint IS DISTINCT FROM OLD.source_fingerprint
     OR NEW.ruleset_version IS DISTINCT FROM OLD.ruleset_version
     OR NEW.rules_sha256 IS DISTINCT FROM OLD.rules_sha256
     OR NEW.prompt_sha256 IS DISTINCT FROM OLD.prompt_sha256
     OR NEW.expires_at IS DISTINCT FROM OLD.expires_at THEN
    RAISE EXCEPTION 'Authorisation binding is immutable; issue a new authorisation'
      USING ERRCODE='55000';
  END IF;
  RETURN NEW;
END $$;


--
-- Name: deny_mutation(); Type: FUNCTION; Schema: project1_ai; Owner: -
--

CREATE FUNCTION project1_ai.deny_mutation() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$ BEGIN
  RAISE EXCEPTION 'Workflow history is append-only';
END $$;


--
-- Name: deny_mutation_qg_explanation(); Type: FUNCTION; Schema: project1_ai; Owner: -
--

CREATE FUNCTION project1_ai.deny_mutation_qg_explanation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    RAISE EXCEPTION
        'QG_EXPLANATION_AUDIT_IS_APPEND_ONLY: % on % is refused; record a new row instead',
        TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END;
$$;


--
-- Name: cp13b_additional_finding_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cp13b_additional_finding_guard() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public'
    AS $_$
BEGIN
 IF NEW.objective_id ~ '^AO0[4-7]$' AND NOT EXISTS (
   SELECT 1 FROM public.m2_business_contexts c,
   LATERAL jsonb_array_elements(c.packet_json->'deterministic_findings') f
   WHERE c.context_id=NEW.context_id AND c.assessment_id=NEW.assessment_id
     AND f->>'id'=NEW.finding_key AND f->>'map'=NEW.objective_id
 ) THEN RAISE EXCEPTION 'Additional approval requires its confirmed finding' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $_$;


--
-- Name: cp13b_restored_authority_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cp13b_restored_authority_guard() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public'
    AS $$
DECLARE actor uuid;
BEGIN
 IF TG_OP='UPDATE' THEN
  IF (to_jsonb(NEW)-'consumed_at'-'revoked_at'-'consumed_candidate_id') IS DISTINCT FROM
     (to_jsonb(OLD)-'consumed_at'-'revoked_at'-'consumed_candidate_id') THEN
   RAISE EXCEPTION 'Restored approval binding is immutable' USING ERRCODE='55000';
  END IF;
  RETURN NEW;
 END IF;
 IF NEW.restored_decision_id IS NULL THEN RETURN NEW; END IF;
 IF TG_TABLE_NAME='m2_qg_v7_execution_consents' THEN actor:=NEW.owner_user_id;
 ELSE actor:=NEW.issued_by; END IF;
 IF NOT EXISTS (
  SELECT 1 FROM public.m2_restored_v3_justification_decisions d
  WHERE d.decision_id=NEW.restored_decision_id AND d.assessment_id=NEW.assessment_id
    AND d.objective_id=NEW.objective_id AND d.decision='APPROVED' AND d.decided_by=actor
    AND NOT EXISTS (SELECT 1 FROM public.m2_restored_v3_justification_decisions newer
      WHERE newer.assessment_id=d.assessment_id AND newer.objective_id=d.objective_id
        AND newer.decided_at>d.decided_at)
 ) THEN RAISE EXCEPTION 'Restored approval is not current or belongs to another scope' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='m2_qg_authorizations' THEN
  IF NOT EXISTS (SELECT 1 FROM public.m2_qg_v7_execution_consents g
    WHERE g.consent_id=NEW.v7_consent_id AND g.restored_decision_id=NEW.restored_decision_id
      AND g.consent_block->>'contract_version'=NEW.consent_version)
  THEN RAISE EXCEPTION 'Restored approval does not match consent' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;


--
-- Name: cq_actor_is_participant(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_actor_is_participant(cid uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.cq_participants p
     WHERE p.campaign_id = cid
       AND p.respondent_user_id::text = current_setting('project1.actor_id', true)
  )
$$;


--
-- Name: cq_assessment_owned_by_actor(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_assessment_owned_by_actor(aid uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.m2_assessments a
     WHERE a.id = aid
       AND a.owner_user_id::text = current_setting('project1.actor_id', true)
  )
$$;


--
-- Name: cq_campaign_owned_by_actor(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_campaign_owned_by_actor(cid uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.cq_campaigns c
     WHERE c.id = cid
       AND c.owner_user_id::text = current_setting('project1.actor_id', true)
  )
$$;


--
-- Name: cq_collection_closed(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_collection_closed(p_campaign_id uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.cq_collection_state
         WHERE campaign_id = p_campaign_id
           AND lifecycle_state = 'ENDED')
$$;


--
-- Name: cq_immutable_record(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_immutable_record() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN RAISE EXCEPTION 'Versioned CQ records are append-only' USING ERRCODE='55000'; END $$;


--
-- Name: cq_is_synthetic_campaign(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_is_synthetic_campaign(cid uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
 SELECT EXISTS(SELECT 1 FROM public.cq_synthetic_import_records
 WHERE table_name='cq_campaigns' AND record_key->>'id'=cid::text);
$$;


--
-- Name: cq_participant_campaign_release(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_participant_campaign_release(cid uuid) RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
  SELECT c.release_id
    FROM public.cq_campaigns c
   WHERE c.id = cid
     AND EXISTS (SELECT 1 FROM public.cq_participants x
                  WHERE x.campaign_id = cid
                    AND x.respondent_user_id::text = current_setting('project1.actor_id', true))
$$;


--
-- Name: cq_publication_manifest_owned(jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_publication_manifest_owned(m jsonb) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.m2_assessments a
     WHERE a.id::text = (m -> 'assignment' ->> 'assessment_id')
       AND a.owner_user_id::text = current_setting('project1.actor_id', true)
  )
$$;


--
-- Name: cq_publication_release_owned(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_publication_release_owned(r uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.cq_manifest_releases x
      JOIN public.m2_assessments a
        ON a.id::text = (x.manifest_json -> 'assignment' ->> 'assessment_id')
     WHERE x.id = r
       AND a.owner_user_id::text = current_setting('project1.actor_id', true)
  )
$$;


--
-- Name: cq_release_authority_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_release_authority_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM public.cq_campaigns c JOIN public.cq_manifest_releases r ON r.id=c.release_id
  WHERE c.id=NEW.campaign_id AND c.release_id=NEW.release_id AND c.assessment_id=NEW.assessment_id
  AND c.owner_user_id=NEW.owner_user_id AND NEW.owner_user_id=public.project1_actor()
  AND r.manifest_hash=NEW.manifest_hash AND (
   r.source_class='ADOPTED' OR (
    r.source_class='SYNTHETIC_FIXTURE' AND NEW.scope='FIELDING'
    AND NEW.policy_json->>'version'='CQ_BOUNDED_HUMAN_DEVELOPMENT_PRETEST/1'
    AND NEW.policy_json->>'development_only'='true'
    AND NEW.policy_json->>'production_fielding_authorized'='false'
    AND NEW.policy_json->>'research_mode'='COGNITIVE_PRETEST'
    AND NEW.policy_json->>'campaign_id'=NEW.campaign_id::text
    AND NEW.policy_json->>'owner_user_id'=NEW.owner_user_id::text
    AND NEW.policy_json->>'release_id'=NEW.release_id::text
    AND NEW.policy_json->>'manifest_hash'=NEW.manifest_hash
    AND NEW.policy_json->>'synthetic_instrument_run_id'=r.manifest_json#>>'{synthetic_test,run_id}'
    AND jsonb_typeof(NEW.policy_json->'respondent_user_ids')='array'
    AND jsonb_array_length(NEW.policy_json->'respondent_user_ids')=1
    AND EXISTS(SELECT 1 FROM public.users u
      WHERE u.user_id::text=NEW.policy_json#>>'{respondent_user_ids,0}'
        AND u.user_id<>NEW.owner_user_id AND u.account_status='active')
    AND (NEW.policy_json->>'expires_at')::timestamptz<=now()+interval '24 hours'
    AND (NEW.action='REVOKE' OR (NEW.policy_json->>'expires_at')::timestamptz>now())
    AND NEW.policy_json#>>'{consent_notice,human_development_pretest}'='true'
    AND NEW.policy_json#>>'{consent_notice,approval_state}'='APPROVED'
    AND NEW.policy_json#>>'{consent_notice,approved_for_scope}'='true'
    AND jsonb_typeof(NEW.policy_json#>'{consent_notice,disclosures}')='array'
    AND jsonb_array_length(NEW.policy_json#>'{consent_notice,disclosures}')>=6
   )))
 THEN RAISE EXCEPTION 'CQ_AUTHORITY_RELEASE_BINDING_INVALID'; END IF;
 RETURN NEW;
END $$;


--
-- Name: cq_session_respondent(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_session_respondent(sid uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
  SELECT EXISTS (
    SELECT 1
      FROM public.cq_sessions s
      JOIN public.cq_participants p
        ON p.campaign_id = s.campaign_id
       AND p.respondent_user_id = s.respondent_user_id
     WHERE s.id = sid
       AND s.respondent_user_id::text = current_setting('project1.actor_id', true)
  )
$$;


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
-- Name: cq_source_bank_immutable_record(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_source_bank_immutable_record() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 RAISE EXCEPTION 'Versioned CQ source banks are append-only' USING ERRCODE='55000';
END $$;


--
-- Name: cq_synthetic_can_execute(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_synthetic_can_execute(sid uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
 SELECT EXISTS(SELECT 1 FROM public.cq_synthetic_cases x JOIN public.cq_synthetic_execution_grants g ON g.run_id=x.run_id
 WHERE x.session_id=sid AND x.session_id::text=current_setting('project1.synthetic_session_id',true)
 AND x.run_id::text=current_setting('project1.synthetic_run_id',true)
 AND g.developer_user_id::text=current_setting('project1.actor_id',true)
 AND NOT EXISTS(SELECT 1 FROM public.cq_synthetic_import_retirements z WHERE z.run_id=x.run_id));
$$;


--
-- Name: cq_synthetic_can_read(text, uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_synthetic_can_read(target_table text, target_id uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
 SELECT EXISTS(SELECT 1 FROM public.cq_synthetic_import_records r
 JOIN public.cq_synthetic_preview_grants g ON g.run_id=r.run_id
 WHERE r.table_name=target_table AND r.record_key->>'id'=target_id::text
 AND g.developer_user_id::text=current_setting('project1.actor_id',true)
 AND NOT EXISTS(SELECT 1 FROM public.cq_synthetic_import_retirements x WHERE x.run_id=r.run_id));
$$;


--
-- Name: cq_synthetic_profile_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cq_synthetic_profile_guard() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
BEGIN
 IF (NEW.account_status<>'suspended' OR NEW.email_verified) AND
 (EXISTS(SELECT 1 FROM public.cq_synthetic_import_records WHERE table_name='users' AND record_key->>'user_id'=NEW.user_id::text)
 OR EXISTS(SELECT 1 FROM public.cq_sessions s JOIN public.cq_synthetic_cases x ON x.session_id=s.id WHERE s.respondent_user_id=NEW.user_id)) THEN
  RAISE EXCEPTION 'SYNTHETIC_PROFILE_NOT_LOGIN_ACCOUNT' USING ERRCODE='42501';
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
-- Name: fn_create_buffer(double precision, double precision, integer); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.fn_create_buffer(p_longitude double precision, p_latitude double precision, p_radius_meters integer DEFAULT 1000) RETURNS TABLE(center_point public.geometry, buffer_geom public.geometry, buffer_radius_meters integer, buffer_area_sqkm double precision)
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF p_longitude NOT BETWEEN -180 AND 180 THEN
        RAISE EXCEPTION 'Longitude must be between -180 and 180.';
    END IF;
    IF p_latitude NOT BETWEEN -90 AND 90 THEN
        RAISE EXCEPTION 'Latitude must be between -90 and 90.';
    END IF;
    IF p_radius_meters <= 0 THEN
        RAISE EXCEPTION 'Radius must be greater than zero.';
    END IF;

    RETURN QUERY
    WITH location AS (
        SELECT ST_SetSRID(ST_MakePoint(p_longitude, p_latitude), 4326) AS geom
    ),
    buffered AS (
        SELECT geom, ST_Buffer(geom::geography, p_radius_meters) AS buffer_geog
        FROM location
    )
    SELECT
        geom,
        ST_SetSRID(buffer_geog::geometry, 4326)::geometry(Polygon,4326),
        p_radius_meters,
        ROUND((ST_Area(buffer_geog) / 1000000.0)::numeric, 4)::double precision
    FROM buffered;
END;
$$;


--
-- Name: fn_get_complete_urban_analysis(public.geometry); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.fn_get_complete_urban_analysis(p_buffer public.geometry) RETURNS TABLE(total_buildings bigint, building_coverage_percentage double precision, avg_building_compactness double precision, residential_building_count bigint, commercial_building_count bigint, industrial_building_count bigint, unclassified_building_count bigint, commercial_ratio double precision, fb_competitors_count bigint, foot_traffic_generators bigint, urban_density_level text)
    LANGUAGE plpgsql
    AS $$
DECLARE
    v_buffer_area_sqm DOUBLE PRECISION;
    v_min_lat DOUBLE PRECISION; v_max_lat DOUBLE PRECISION;
    v_min_lon DOUBLE PRECISION; v_max_lon DOUBLE PRECISION;
BEGIN
    IF p_buffer IS NULL THEN RAISE EXCEPTION 'Buffer cannot be NULL.'; END IF;
    IF NOT ST_IsValid(p_buffer) THEN RAISE EXCEPTION 'Invalid buffer geometry.'; END IF;
    IF ST_SRID(p_buffer) <> 4326 THEN RAISE EXCEPTION 'Buffer must use SRID 4326.'; END IF;

    v_buffer_area_sqm := ST_Area(p_buffer::geography);
    SELECT ST_YMin(p_buffer), ST_YMax(p_buffer), ST_XMin(p_buffer), ST_XMax(p_buffer)
      INTO v_min_lat, v_max_lat, v_min_lon, v_max_lon;

    RETURN QUERY
    WITH bbox_buildings AS (
        SELECT ctid AS row_id, area_in_meters, geom
        FROM open_buildings
        WHERE latitude BETWEEN v_min_lat - 0.01 AND v_max_lat + 0.01
          AND longitude BETWEEN v_min_lon - 0.01 AND v_max_lon + 0.01
    ),
    classified_google_buildings AS (
        SELECT
            ob.row_id,
            ob.area_in_meters,
            ob.geom,
            CASE
                WHEN osm.building IN ('residential','house','apartments','detached','terrace')
                     OR osm.landuse = 'residential' THEN 'Residential'
                WHEN osm.building IN ('commercial','retail','office','supermarket','hotel')
                     OR osm.shop IS NOT NULL
                     OR osm.amenity IN ('bank','marketplace') THEN 'Commercial'
                WHEN osm.building IN ('industrial','warehouse','manufactory')
                     OR osm.landuse = 'industrial' THEN 'Industrial'
                ELSE 'Unclassified'
            END AS building_usage
        FROM bbox_buildings ob
        LEFT JOIN planet_osm_polygon osm
          ON ST_Intersects(osm.way, ST_SetSRID(ob.geom, 4326))
        WHERE ST_Intersects(ST_SetSRID(ob.geom, 4326), p_buffer)
    ),
    building_stats AS (
        SELECT
            COUNT(*)::BIGINT AS total_count,
            COALESCE(SUM(area_in_meters), 0) AS total_area,
            COALESCE(AVG(4 * pi() * area_in_meters / NULLIF(POWER(ST_Perimeter(ST_SetSRID(geom,4326)::geography), 2), 0)), 0) AS avg_compactness,
            COUNT(CASE WHEN building_usage = 'Residential' THEN 1 END)::BIGINT AS res_count,
            COUNT(CASE WHEN building_usage = 'Commercial' THEN 1 END)::BIGINT AS comm_count,
            COUNT(CASE WHEN building_usage = 'Industrial' THEN 1 END)::BIGINT AS ind_count,
            COUNT(CASE WHEN building_usage = 'Unclassified' THEN 1 END)::BIGINT AS unclass_count
        FROM classified_google_buildings
    ),
    osm_poi_stats AS (
        SELECT
            COUNT(CASE WHEN amenity IN ('restaurant','cafe','fast_food','bar','pub','food_court') THEN 1 END)::BIGINT AS competitors,
            COUNT(CASE WHEN amenity IN ('university','college','school')
                            OR office IS NOT NULL
                            OR railway = 'station'
                            OR highway = 'bus_stop' THEN 1 END)::BIGINT AS generators
        FROM planet_osm_point
        WHERE ST_Intersects(way, p_buffer)
    )
    SELECT
        bs.total_count,
        ROUND((bs.total_area / NULLIF(v_buffer_area_sqm, 0))::numeric * 100, 2)::DOUBLE PRECISION AS building_coverage_percentage,
        ROUND(bs.avg_compactness::numeric, 4)::DOUBLE PRECISION,
        bs.res_count,
        bs.comm_count,
        bs.ind_count,
        bs.unclass_count,
        ROUND((bs.comm_count::numeric / NULLIF(bs.res_count + bs.comm_count + bs.ind_count, 0))::numeric * 100, 2)::DOUBLE PRECISION AS commercial_ratio,
        poi.competitors,
        poi.generators,
        CASE
            WHEN (bs.total_area / NULLIF(v_buffer_area_sqm, 0) * 100) < 10.0 THEN 'Low Density Suburban'
            WHEN (bs.total_area / NULLIF(v_buffer_area_sqm, 0) * 100) < 30.0 THEN 'Medium Density Urban'
            ELSE 'High Density Commercial/Downtown'
        END
    FROM building_stats bs
    CROSS JOIN osm_poi_stats poi;
END;
$$;


--
-- Name: fn_get_complete_urban_analysis(double precision, double precision, integer); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.fn_get_complete_urban_analysis(p_latitude double precision, p_longitude double precision, p_radius_meters integer DEFAULT 1000) RETURNS TABLE(total_buildings bigint, building_coverage_percentage double precision, avg_building_compactness double precision, residential_building_count bigint, commercial_building_count bigint, industrial_building_count bigint, unclassified_building_count bigint, commercial_ratio double precision, fb_competitors_count bigint, foot_traffic_generators bigint, urban_density_level text)
    LANGUAGE plpgsql
    AS $$
DECLARE v_buf GEOMETRY(Polygon,4326);
BEGIN
    SELECT buffer_geom INTO v_buf FROM fn_create_buffer(p_longitude, p_latitude, p_radius_meters);
    RETURN QUERY SELECT * FROM fn_get_complete_urban_analysis(v_buf);
END;
$$;


--
-- Name: fn_get_population_analysis(public.geometry); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.fn_get_population_analysis(p_buffer public.geometry) RETURNS TABLE(estimated_population double precision, average_population double precision, minimum_population double precision, maximum_population double precision, populated_pixel_count bigint, buffer_area_sqkm double precision, population_density double precision, population_level text)
    LANGUAGE plpgsql
    AS $$
DECLARE
    v_area_sqkm DOUBLE PRECISION;
BEGIN
    IF p_buffer IS NULL THEN RAISE EXCEPTION 'Buffer cannot be NULL.'; END IF;
    IF NOT ST_IsValid(p_buffer) THEN RAISE EXCEPTION 'Invalid buffer geometry.'; END IF;
    IF ST_SRID(p_buffer) <> 4326 THEN RAISE EXCEPTION 'Buffer must use SRID 4326.'; END IF;

    v_area_sqkm := ST_Area(p_buffer::geography) / 1000000.0;

    RETURN QUERY
    WITH clipped_raster AS (
        SELECT ST_Clip(rast, p_buffer, TRUE) AS rast
        FROM worldpop_2025_constrained
        WHERE ST_Intersects(rast, p_buffer)
    ),
    stats AS (
        SELECT (ST_SummaryStatsAgg(rast,1,TRUE)).*
        FROM clipped_raster
    )
    SELECT
        COALESCE(sum,0),
        COALESCE(mean,0),
        COALESCE(min,0),
        COALESCE(max,0),
        COALESCE(count,0)::BIGINT,
        ROUND(v_area_sqkm::numeric,4)::DOUBLE PRECISION,
        ROUND((COALESCE(sum,0) / NULLIF(v_area_sqkm,0))::numeric, 2)::DOUBLE PRECISION,
        CASE
            WHEN COALESCE(sum,0) < 500 THEN 'Very Low'
            WHEN COALESCE(sum,0) < 2000 THEN 'Low'
            WHEN COALESCE(sum,0) < 5000 THEN 'Medium'
            WHEN COALESCE(sum,0) < 10000 THEN 'High'
            ELSE 'Very High'
        END
    FROM stats
    UNION ALL
    SELECT 0,0,0,0,0, ROUND(v_area_sqkm::numeric,4)::DOUBLE PRECISION, 0, 'Very Low'
    WHERE NOT EXISTS (SELECT 1 FROM stats);
END;
$$;


--
-- Name: fn_get_population_analysis(double precision, double precision, integer); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.fn_get_population_analysis(p_latitude double precision, p_longitude double precision, p_radius_meters integer DEFAULT 1000) RETURNS TABLE(est_population double precision, avg_population double precision, min_population double precision, max_population double precision, pixel_count bigint, area_sqkm double precision, density double precision, level text)
    LANGUAGE plpgsql
    AS $$
DECLARE v_buf GEOMETRY(Polygon,4326);
BEGIN
    SELECT b.buffer_geom INTO v_buf FROM fn_create_buffer(p_longitude, p_latitude, p_radius_meters) b;
    RETURN QUERY
        SELECT r.estimated_population, r.average_population, r.minimum_population,
               r.maximum_population, r.populated_pixel_count, r.buffer_area_sqkm,
               r.population_density, r.population_level
        FROM fn_get_population_analysis(v_buf) r;
END;
$$;


--
-- Name: fn_income_analysis(text, text, date); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.fn_income_analysis(p_district text, p_state text DEFAULT NULL::text, p_date date DEFAULT NULL::date) RETURNS TABLE(district_name text, state_name text, analysis_date date, mean_income numeric, median_income numeric, income_gap numeric, income_gap_ratio numeric, purchasing_power text, income_level text, market_segment text, data_confidence text, data_recency_days integer)
    LANGUAGE plpgsql
    AS $$
DECLARE
    v_latest_date date;
    v_national_mean numeric(12,2);
    v_national_median numeric(12,2);
    v_mean numeric(12,2);
    v_median numeric(12,2);
    v_gap numeric(12,2);
    v_gap_ratio numeric(5,2);
    v_purchasing_power text;
    v_income_level text;
    v_market_segment text;
    v_confidence text;
    v_recency_days integer;
BEGIN
    IF p_date IS NULL THEN
        SELECT MAX(date) INTO v_latest_date
        FROM public.hh_income_district
        WHERE district = p_district
          AND (p_state IS NULL OR state = p_state);
        IF v_latest_date IS NULL THEN
            SELECT MAX(date) INTO v_latest_date FROM public.hh_income_district;
        END IF;
    ELSE
        v_latest_date := p_date;
    END IF;

    SELECT AVG(income_mean)::numeric(12,2), AVG(income_median)::numeric(12,2)
      INTO v_national_mean, v_national_median
      FROM public.hh_income_district WHERE date = v_latest_date;

    SELECT income_mean, income_median
      INTO v_mean, v_median
      FROM public.hh_income_district
      WHERE district = p_district
        AND (p_state IS NULL OR state = p_state)
        AND date = v_latest_date;

    IF v_mean IS NULL THEN
        v_mean := v_national_mean; v_median := v_national_median;
    END IF;

    v_gap := v_mean - v_median;
    v_gap_ratio := CASE WHEN v_median > 0 THEN ROUND((v_mean / v_median)::numeric, 2) ELSE 1.00 END;

    IF v_mean >= 8000 THEN v_purchasing_power := 'High';
    ELSIF v_mean >= 4500 THEN v_purchasing_power := 'Medium';
    ELSE v_purchasing_power := 'Low'; END IF;

    IF v_mean >= v_national_mean * 1.2 THEN v_income_level := 'Top 20%';
    ELSIF v_mean >= v_national_mean * 0.8 THEN v_income_level := 'Middle 60%';
    ELSE v_income_level := 'Bottom 20%'; END IF;

    IF v_mean >= 10000 THEN v_market_segment := 'Premium';
    ELSIF v_mean >= 5000 THEN v_market_segment := 'Mass';
    ELSE v_market_segment := 'Economy'; END IF;

    v_recency_days := (CURRENT_DATE - v_latest_date);
    IF v_recency_days <= 90 THEN v_confidence := 'Recent';
    ELSIF v_recency_days <= 365 THEN v_confidence := 'Moderate';
    ELSE v_confidence := 'Stale'; END IF;

    RETURN QUERY SELECT
        p_district, COALESCE(p_state, 'Unknown'), v_latest_date,
        v_mean, v_median, v_gap, v_gap_ratio,
        v_purchasing_power, v_income_level, v_market_segment,
        v_confidence, v_recency_days;
END;
$$;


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
BEGIN
 IF TG_OP='DELETE' AND TG_TABLE_SCHEMA='public' AND TG_TABLE_NAME IN ('m2_answer_revisions','assessment_workflow_projection')
 AND current_user=pg_get_userbyid((SELECT proowner FROM pg_proc WHERE oid='cp12.remove_draft(uuid,uuid,text)'::regprocedure))
 AND EXISTS(SELECT FROM cp12.operations WHERE operation_id::text=current_setting('cp12.operation',true) AND m2_id=OLD.assessment_id AND phase='PREPARED' AND cleanup_xid=pg_current_xact_id_if_assigned()) THEN RETURN OLD; END IF;
 RAISE EXCEPTION 'Versioned M2/BCB source records are append-only' USING ERRCODE='55000';
END $$;


--
-- Name: m2_bdj_admission_reject_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_bdj_admission_reject_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  RAISE EXCEPTION 'Objective admissions are append-only' USING ERRCODE = '55000';
END $$;


--
-- Name: m2_bdj_proposal_source_binding(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_bdj_proposal_source_binding() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'public', 'pg_temp'
    AS $$
DECLARE
  run_source text;
BEGIN
  IF NEW.run_id IS NULL THEN
    RETURN NEW;
  END IF;
  SELECT source_fingerprint INTO run_source
    FROM project1_ai.runs WHERE id = NEW.run_id;
  IF run_source IS NULL THEN
    -- The run FK will refuse this row; nothing to compare against here.
    RETURN NEW;
  END IF;
  IF btrim(NEW.source_fingerprint) <> run_source THEN
    RAISE EXCEPTION 'BDJ_PROPOSAL_SOURCE_MISMATCH'
      USING HINT = 'A proposal must be written against the source its run recorded.';
  END IF;
  RETURN NEW;
END $$;


--
-- Name: m2_phase3b_reject_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_phase3b_reject_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  RAISE EXCEPTION 'Table % is append-only', TG_TABLE_NAME USING ERRCODE = '55000';
END $$;


--
-- Name: m2_qg_active_question_one_live(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_active_question_one_live() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE
    live_id uuid;
BEGIN
    -- Serialise competing inserts for this objective across sessions. Transaction
    -- scoped: released on commit or rollback, so a refused insert holds no lock.
    PERFORM pg_advisory_xact_lock(
        hashtextextended(NEW.assessment_id::text || ':' || NEW.objective_id, 0));

    SELECT q.selection_id
      INTO live_id
      FROM public.m2_qg_active_question q
     WHERE q.assessment_id = NEW.assessment_id
       AND q.objective_id  = NEW.objective_id
       AND NOT EXISTS (SELECT 1
                         FROM public.m2_qg_active_question s
                        WHERE s.supersedes = q.selection_id)
     LIMIT 1;

    -- Allowed: no live selection, or this insert replaces exactly that one.
    IF live_id IS NOT NULL AND live_id IS DISTINCT FROM NEW.supersedes THEN
        RAISE EXCEPTION
            'QG_ACTIVE_QUESTION_EXISTS: objective % already has an active selected question %',
            NEW.objective_id, live_id
            USING ERRCODE = '23505',
                  HINT = 'Supersede the live selection explicitly, or withdraw it first.';
    END IF;

    RETURN NEW;
END
$$;


--
-- Name: m2_qg_authorization_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_authorization_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'QG authorizations cannot be deleted' USING ERRCODE = '55000';
  END IF;
  IF NEW.authorization_id IS DISTINCT FROM OLD.authorization_id
     OR NEW.assessment_id IS DISTINCT FROM OLD.assessment_id
     OR NEW.confirmation_id IS DISTINCT FROM OLD.confirmation_id
     OR NEW.assessment_revision IS DISTINCT FROM OLD.assessment_revision
     OR NEW.source_fingerprint IS DISTINCT FROM OLD.source_fingerprint
     OR NEW.context_id IS DISTINCT FROM OLD.context_id
     OR NEW.context_packet_hash IS DISTINCT FROM OLD.context_packet_hash
     OR NEW.objective_id IS DISTINCT FROM OLD.objective_id
     OR NEW.objective_admission_id IS DISTINCT FROM OLD.objective_admission_id
     OR NEW.measurement_id IS DISTINCT FROM OLD.measurement_id
     OR NEW.measurement_version IS DISTINCT FROM OLD.measurement_version
     OR NEW.prompt_version IS DISTINCT FROM OLD.prompt_version
     OR NEW.prompt_sha256 IS DISTINCT FROM OLD.prompt_sha256
     OR NEW.issued_at IS DISTINCT FROM OLD.issued_at
     OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
     OR NEW.purpose IS DISTINCT FROM OLD.purpose
     OR NEW.scope IS DISTINCT FROM OLD.scope
     OR NEW.consent_version IS DISTINCT FROM OLD.consent_version
     OR NEW.consent_digest IS DISTINCT FROM OLD.consent_digest
     -- Added by 20261124_05. Without these a caller could re-point a live
     -- authorization at a different approval, which is the defect this
     -- migration exists to close.
     OR NEW.objective_decision_id IS DISTINCT FROM OLD.objective_decision_id
     OR NEW.objective_kind IS DISTINCT FROM OLD.objective_kind
     OR NEW.measurement_basis IS DISTINCT FROM OLD.measurement_basis THEN
    RAISE EXCEPTION 'QG authorization binding columns are immutable'
      USING ERRCODE = '55000';
  END IF;
  IF OLD.consumed_at IS NOT NULL THEN
    RAISE EXCEPTION 'QG authorization already consumed' USING ERRCODE = '55000';
  END IF;
  IF NEW.consumed_at IS NULL THEN
    RAISE EXCEPTION 'The only permitted update is consumption' USING ERRCODE = '55000';
  END IF;
  RETURN NEW;
END
$$;


--
-- Name: m2_qg_consent_consumption_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_consent_consumption_guard() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
DECLARE
    grant_owner uuid;
    grant_scope varchar(64);
    grant_purpose varchar(64);
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'QG consent consumptions are append-only'
            USING ERRCODE = '55000';
    END IF;

    SELECT owner_user_id, scope, purpose
      INTO grant_owner, grant_scope, grant_purpose
      FROM public.m2_qg_consent_grants
     WHERE consent_id = NEW.consent_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'QG consent % does not exist', NEW.consent_id
            USING ERRCODE = '23503';
    END IF;

    IF grant_owner IS DISTINCT FROM NEW.owner_user_id THEN
        RAISE EXCEPTION 'QG consent consumption owner does not own the grant'
            USING ERRCODE = '42501';
    END IF;

    RETURN NEW;
END
$$;


--
-- Name: m2_qg_consent_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_consent_guard() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
DECLARE
    decided    varchar(20);
    decider    uuid;
    snap_rev   integer;
    snap_owner uuid;
    snap_digest varchar(120);
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'QG consent grants cannot be deleted'
            USING ERRCODE = '55000';
    END IF;

    IF TG_OP = 'INSERT' THEN
        -- The authority must be a genuine approval by this owner, on this
        -- confirmation. Python derives the same facts, but a principal holding
        -- INSERT could bypass Python entirely, so the check is repeated here.
        SELECT d.decision, d.decided_by
          INTO decided, decider
          FROM public.m2_bdj_objective_decisions d
         WHERE d.decision_id = NEW.objective_decision_id
           AND d.confirmation_id = NEW.confirmation_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'QG consent names objective decision % which does not '
                            'belong to confirmation %',
                            NEW.objective_decision_id, NEW.confirmation_id
                USING ERRCODE = '23503';
        END IF;

        IF decided IS DISTINCT FROM 'APPROVED' THEN
            -- A refused objective cannot authorise generation, and therefore
            -- cannot carry a consent grant either.
            RAISE EXCEPTION 'QG consent requires an APPROVED objective decision '
                            '(decision is %)', decided
                USING ERRCODE = '23514';
        END IF;

        IF decider IS DISTINCT FROM NEW.owner_user_id THEN
            RAISE EXCEPTION 'QG consent must be granted by the owner who approved '
                            'the objective'
                USING ERRCODE = '42501';
        END IF;

        SELECT s.assessment_revision, s.actor_user_id, s.snapshot_digest
          INTO snap_rev, snap_owner, snap_digest
          FROM public.m2_confirmation_snapshots s
         WHERE s.id = NEW.confirmation_id
           AND s.assessment_id = NEW.assessment_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'confirmation % does not belong to assessment %',
                            NEW.confirmation_id, NEW.assessment_id
                USING ERRCODE = '23503';
        END IF;

        IF snap_rev IS DISTINCT FROM NEW.assessment_revision THEN
            RAISE EXCEPTION 'QG consent revision % does not match confirmed revision %',
                            NEW.assessment_revision, snap_rev
                USING ERRCODE = '23514';
        END IF;

        IF snap_owner IS DISTINCT FROM NEW.owner_user_id THEN
            RAISE EXCEPTION 'QG consent owner does not own the confirmation'
                USING ERRCODE = '42501';
        END IF;

        IF snap_digest IS DISTINCT FROM NEW.bcb_digest THEN
            RAISE EXCEPTION 'QG consent BCB digest does not match confirmation %',
                            NEW.confirmation_id
                USING ERRCODE = '23514';
        END IF;

        RETURN NEW;
    END IF;

    -- UPDATE. Binding columns are immutable; the one permitted transition is
    -- revocation, which records a withdrawal without erasing the grant.
    IF NEW.consent_id <> OLD.consent_id
       OR NEW.assessment_id <> OLD.assessment_id
       OR NEW.assessment_revision <> OLD.assessment_revision
       OR NEW.confirmation_id <> OLD.confirmation_id
       OR NEW.bcb_digest <> OLD.bcb_digest
       OR NEW.objective_decision_id <> OLD.objective_decision_id
       OR NEW.objective_kind IS DISTINCT FROM OLD.objective_kind
       OR NEW.objective_id IS DISTINCT FROM OLD.objective_id
       OR NEW.owner_user_id <> OLD.owner_user_id
       OR NEW.purpose IS DISTINCT FROM OLD.purpose
       OR NEW.scope IS DISTINCT FROM OLD.scope
       OR NEW.disclosure_purpose IS DISTINCT FROM OLD.disclosure_purpose
       OR NEW.disclosure_scope IS DISTINCT FROM OLD.disclosure_scope
       OR NEW.entire_context_packet IS DISTINCT FROM OLD.entire_context_packet
       OR NEW.contract_version IS DISTINCT FROM OLD.contract_version
       OR NEW.provider IS DISTINCT FROM OLD.provider
       OR NEW.model IS DISTINCT FROM OLD.model
       OR NEW.endpoint IS DISTINCT FROM OLD.endpoint
       OR NEW.prompt_version IS DISTINCT FROM OLD.prompt_version
       OR NEW.prompt_sha256 IS DISTINCT FROM OLD.prompt_sha256
       OR NEW.max_attempts IS DISTINCT FROM OLD.max_attempts
       OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
       OR NEW.granted_at IS DISTINCT FROM OLD.granted_at
       OR NEW.request_id IS DISTINCT FROM OLD.request_id
       OR NEW.consent_digest IS DISTINCT FROM OLD.consent_digest
       OR NEW.consent_block IS DISTINCT FROM OLD.consent_block THEN
        RAISE EXCEPTION 'QG consent binding columns are immutable'
            USING ERRCODE = '55000';
    END IF;

    IF OLD.revoked_at IS NOT NULL THEN
        RAISE EXCEPTION 'QG consent already revoked' USING ERRCODE = '55000';
    END IF;

    IF NEW.revoked_at IS NULL THEN
        RAISE EXCEPTION 'The only permitted update is revocation'
            USING ERRCODE = '55000';
    END IF;

    RETURN NEW;
END
$$;


--
-- Name: m2_qg_distinct_count(text[]); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_distinct_count(text[]) RETURNS integer
    LANGUAGE sql IMMUTABLE STRICT
    AS $_$ SELECT count(DISTINCT element)::int FROM unnest($1) AS element $_$;


--
-- Name: m2_qg_live_revision_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_live_revision_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $_$
DECLARE p public.m2_qg_v7_questions; c public.m2_qg_v7_questions; r public.m2_qg_v7_runs;
BEGIN
 IF NEW.correction_kind='CAPTURED_REVALIDATION' THEN
  SELECT * INTO c FROM public.m2_qg_v7_questions WHERE question_row_id=NEW.child_question_id;
  SELECT * INTO r FROM public.m2_qg_v7_runs WHERE run_id=c.run_id;
  IF NEW.parent_question_id IS NOT NULL OR c.question_row_id IS NULL OR r.run_id IS NULL
   OR NEW.owner_user_id<>public.project1_actor() OR c.owner_user_id<>NEW.owner_user_id
   OR c.assessment_id<>NEW.assessment_id OR r.assessment_id<>c.assessment_id
   OR r.owner_user_id<>c.owner_user_id OR r.confirmation_id<>c.confirmation_id
   OR r.assessment_revision<>c.assessment_revision OR r.execution_mode<>'LIVE'
   OR c.state<>'UNDER_REVIEW' OR NEW.parent_sha256<>r.output_sha256
   OR NEW.child_sha256<>c.question_sha256
   OR NEW.validation_json->>'result' IS DISTINCT FROM 'VALID'
   OR NEW.validation_json->>'scope' IS DISTINCT FROM 'CAPTURED_REVALIDATION'
   OR (r.receipt_json->'raw_response' IS NOT NULL AND r.receipt_json->'raw_response'<>'null'::jsonb
       AND NEW.validation_json->'captured_candidate' IS DISTINCT FROM r.receipt_json->'raw_response')
   OR ((r.receipt_json->'raw_response' IS NULL OR r.receipt_json->'raw_response'='null'::jsonb) AND (
      NEW.validation_json->>'source_capture_sha256' IS NULL
      OR NEW.validation_json->>'source_capture_sha256' !~ '^[a-f0-9]{64}$'
      OR NEW.validation_json->>'authorization_id' IS DISTINCT FROM r.qg_authorization_id::text
      OR NEW.validation_json#>>'{provider_verification,found}' IS DISTINCT FROM 'true'
      OR NEW.validation_json#>>'{provider_verification,integrity,ok}' IS DISTINCT FROM 'true'
      OR NEW.validation_json#>>'{provider_verification,integrity,upstream_model}' IS DISTINCT FROM r.model_requested
      OR NEW.validation_json->>'fabricated_bytes' IS DISTINCT FROM '0'))
   OR c.question_json->'legacy_candidate' IS DISTINCT FROM NEW.validation_json->'validated_candidate'
   OR c.question_json->>'stem' IS DISTINCT FROM NEW.validation_json->'captured_candidate'->>'question'
   OR (SELECT jsonb_agg(jsonb_build_object('code',v->>'code','label',v->>'label') ORDER BY n)
        FROM jsonb_array_elements(c.question_json->'options') WITH ORDINALITY AS opts(v,n))
     IS DISTINCT FROM (SELECT jsonb_agg(jsonb_build_object('code',v->>'code','label',v->>'label') ORDER BY n)
        FROM jsonb_array_elements(NEW.validation_json#>'{captured_candidate,fixed_measurement,options}') WITH ORDINALITY AS opts(v,n))
   OR NOT EXISTS(SELECT 1 FROM public.m2_assessments a WHERE a.id=c.assessment_id
      AND a.owner_user_id=public.project1_actor() AND a.revision=c.assessment_revision AND a.confirmed_revision=a.revision)
   OR NOT EXISTS(SELECT 1 FROM public.m2_qg_authorizations a WHERE a.authorization_id=r.qg_authorization_id
      AND a.assessment_id=c.assessment_id AND a.objective_id=c.objective_id
      AND a.issued_by=c.owner_user_id AND a.consumed_at IS NOT NULL)
  THEN RAISE EXCEPTION 'QG_CAPTURED_REVALIDATION_BINDING_INVALID'; END IF;
  RETURN NEW;
 END IF;
 SELECT * INTO p FROM public.m2_qg_v7_questions WHERE question_row_id=NEW.parent_question_id;
 SELECT * INTO c FROM public.m2_qg_v7_questions WHERE question_row_id=NEW.child_question_id;
 IF p.question_row_id IS NULL OR c.question_row_id IS NULL
 OR p.owner_user_id<>public.project1_actor() OR c.owner_user_id<>p.owner_user_id
 OR NEW.owner_user_id<>p.owner_user_id OR NEW.assessment_id<>p.assessment_id
 OR c.assessment_id<>p.assessment_id OR c.confirmation_id<>p.confirmation_id
 OR c.assessment_revision<>p.assessment_revision OR c.objective_id<>p.objective_id
 OR c.run_id<>p.run_id OR c.state<>'UNDER_REVIEW'
 OR p.question_sha256<>NEW.parent_sha256 OR c.question_sha256<>NEW.child_sha256
 OR (CASE WHEN NEW.correction_kind='DERIVED_DENOMINATOR' THEN p.question_json #- '{measurement_rules,denominator_codes}' #- '{measurement_rules,non_substantive_codes}' WHEN NEW.correction_kind='DERIVED_ORDERING' THEN p.question_json-'options' ELSE p.question_json END -'temp_key' #- '{measurement_rules,interpretation}'
      #- '{legacy_candidate,fixed_measurement,interpretation}'
      #- '{legacy_candidate,construct_interpretation}')
    IS DISTINCT FROM
    (CASE WHEN NEW.correction_kind='DERIVED_DENOMINATOR' THEN c.question_json #- '{measurement_rules,denominator_codes}' #- '{measurement_rules,non_substantive_codes}' WHEN NEW.correction_kind='DERIVED_ORDERING' THEN c.question_json-'options' ELSE c.question_json END -'temp_key' #- '{measurement_rules,interpretation}'
      #- '{legacy_candidate,fixed_measurement,interpretation}'
      #- '{legacy_candidate,construct_interpretation}')
 OR NEW.validation_json->>'result' IS DISTINCT FROM 'VALID'
 OR NOT EXISTS(SELECT 1 FROM public.m2_assessments a WHERE a.id=p.assessment_id
   AND a.owner_user_id=public.project1_actor() AND a.revision=p.assessment_revision AND a.confirmed_revision=a.revision)
 OR NOT EXISTS(SELECT 1 FROM public.m2_qg_v7_runs original_run WHERE original_run.run_id=p.run_id AND original_run.execution_mode='LIVE')
 THEN RAISE EXCEPTION 'QG_LIVE_REVISION_BINDING_INVALID'; END IF;
 IF NEW.correction_kind='DERIVED_ORDERING' AND (
    NEW.validation_json->>'scope' IS DISTINCT FROM 'DERIVED_ORDERING'
    OR (SELECT jsonb_agg(value ORDER BY value->>'code') FROM jsonb_array_elements(p.question_json->'options'))
       IS DISTINCT FROM (SELECT jsonb_agg(value ORDER BY value->>'code') FROM jsonb_array_elements(c.question_json->'options'))
 ) THEN RAISE EXCEPTION 'QG_REVISION_OPTION_PERMUTATION_REQUIRED'; END IF;
 IF NEW.correction_kind='DERIVED_DENOMINATOR' AND (
   NEW.validation_json->>'scope' IS DISTINCT FROM 'DERIVED_DENOMINATOR'
   OR jsonb_array_length(c.question_json#>'{measurement_rules,denominator_codes}')=0
   OR EXISTS(SELECT 1 FROM jsonb_array_elements_text(c.question_json#>'{measurement_rules,denominator_codes}') d
      JOIN jsonb_array_elements_text(c.question_json#>'{measurement_rules,non_substantive_codes}') n ON d.value=n.value)
   OR EXISTS((SELECT value->>'code' FROM jsonb_array_elements(c.question_json->'options')) EXCEPT
      (SELECT value FROM jsonb_array_elements_text(c.question_json#>'{measurement_rules,denominator_codes}')
       UNION SELECT value FROM jsonb_array_elements_text(c.question_json#>'{measurement_rules,non_substantive_codes}')))
   OR EXISTS((SELECT value FROM jsonb_array_elements_text(c.question_json#>'{measurement_rules,denominator_codes}')
       UNION SELECT value FROM jsonb_array_elements_text(c.question_json#>'{measurement_rules,non_substantive_codes}')) EXCEPT
      (SELECT value->>'code' FROM jsonb_array_elements(c.question_json->'options')))
 ) THEN RAISE EXCEPTION 'QG_REVISION_DENOMINATOR_PARTITION_INVALID'; END IF;
 RETURN NEW;
END $_$;


--
-- Name: m2_qg_objective_authority_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_objective_authority_guard() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
DECLARE
  row_owner  uuid;
  decision   text;
  decided_by uuid;
BEGIN
  IF NEW.objective_decision_id IS NULL THEN
    RETURN NEW;
  END IF;

  IF TG_TABLE_NAME = 'm2_qg_candidates' THEN
    row_owner := NEW.owner_user_id;
  ELSE
    row_owner := NEW.issued_by;
  END IF;

  SELECT d.decision, d.decided_by
    INTO decision, decided_by
    FROM public.m2_bdj_objective_decisions d
   WHERE d.decision_id = NEW.objective_decision_id;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'objective_decision_id % does not name a decision',
                    NEW.objective_decision_id USING ERRCODE = '23503';
  END IF;
  IF decision IS DISTINCT FROM 'APPROVED' THEN
    RAISE EXCEPTION 'objective decision % is %, not APPROVED: a refused '
                    'objective cannot authorise generation',
                    NEW.objective_decision_id, decision USING ERRCODE = '23514';
  END IF;
  IF decided_by IS DISTINCT FROM row_owner THEN
    RAISE EXCEPTION 'objective decision % was made by another owner; an '
                    'approval authorises only the person who gave it',
                    NEW.objective_decision_id USING ERRCODE = '42501';
  END IF;

  RETURN NEW;
END
$$;


--
-- Name: m2_qg_review_requires_intention(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_review_requires_intention() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE
    candidate_format text;
BEGIN
    IF NEW.decision IS DISTINCT FROM 'APPROVE_FOR_REVIEW' THEN
        RETURN NEW;
    END IF;

    SELECT c.response_format
      INTO candidate_format
      FROM public.m2_qg_candidates c
     WHERE c.candidate_id = NEW.candidate_id;

    -- No candidate row: the foreign key will refuse this write with a clearer
    -- error than this function could.
    IF candidate_format IS NULL THEN
        RETURN NEW;
    END IF;

    IF NEW.expected_option_codes IS NULL
       OR cardinality(NEW.expected_option_codes) = 0 THEN
        RAISE EXCEPTION
            'QG_OWNER_INTENTION_REQUIRED: an approved question must record the '
            'owner''s intended option (candidate %, format %)',
            NEW.candidate_id, candidate_format
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;


--
-- Name: m2_qg_v7_authority_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_v7_authority_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF TG_OP='UPDATE' THEN
  IF NEW.v7_consent_id IS DISTINCT FROM OLD.v7_consent_id THEN
   RAISE EXCEPTION 'V7 authority is immutable' USING ERRCODE='55000'; END IF;
  RETURN NEW;
 END IF;
 IF NEW.v7_consent_id IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM public.m2_qg_v7_execution_consents g
  JOIN public.m2_confirmation_snapshots s ON s.id=g.confirmation_id
  JOIN public.m2_assessments a ON a.id=g.assessment_id AND a.owner_user_id=g.owner_user_id
  JOIN public.m2_business_context_builds b ON b.assessment_id=a.id AND b.confirmation_id=s.id AND b.context_id=g.context_id
  JOIN public.m2_business_contexts c ON c.context_id=g.context_id AND c.assessment_id=a.id AND c.confirmation_id=s.id
  WHERE g.consent_id=NEW.v7_consent_id AND g.owner_user_id=NEW.issued_by
    AND g.assessment_id=NEW.assessment_id AND g.confirmation_id=NEW.confirmation_id
    AND g.assessment_revision=NEW.assessment_revision AND g.context_id=NEW.context_id
    AND g.context_packet_hash=NEW.context_packet_hash AND s.snapshot_digest=NEW.source_fingerprint
    AND g.objective_id=NEW.objective_id AND g.prompt_version=NEW.prompt_version
    AND a.revision=g.assessment_revision AND a.confirmed_revision=a.revision
    AND s.assessment_revision=a.revision AND c.assessment_revision=a.revision
    AND b.assessment_revision=a.revision AND b.status='PERSISTED' AND c.lifecycle_status='PERSISTED'
    AND c.packet_hash=g.context_packet_hash AND c.snapshot_digest=s.snapshot_digest
    AND g.prompt_sha256=NEW.prompt_sha256 AND g.consent_digest=NEW.consent_digest
    AND NEW.consent_version IN ('qg-v7-execution-consent/1','qg-v7-execution-consent/2')
    AND NEW.consent_version=g.consent_block->>'contract_version'
    AND g.consumed_at IS NULL AND g.revoked_at IS NULL AND g.expires_at>now() AND NEW.expires_at<=g.expires_at) THEN
  RAISE EXCEPTION 'V7 execution authority does not match consent' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;


--
-- Name: m2_qg_v7_execution_consent_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_v7_execution_consent_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'V7 consent history is immutable' USING ERRCODE='55000'; END IF;
 IF (to_jsonb(NEW)-'consumed_at'-'revoked_at') IS DISTINCT FROM (to_jsonb(OLD)-'consumed_at'-'revoked_at') THEN
  RAISE EXCEPTION 'V7 consent binding is immutable' USING ERRCODE='55000'; END IF;
 IF NOT ((OLD.consumed_at IS NULL AND NEW.consumed_at IS NOT NULL AND OLD.revoked_at IS NULL
           AND NEW.revoked_at IS NOT DISTINCT FROM OLD.revoked_at)
      OR (OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
           AND NEW.consumed_at IS NOT DISTINCT FROM OLD.consumed_at)) THEN
  RAISE EXCEPTION 'Only one-way consumption or revocation is allowed' USING ERRCODE='55000'; END IF;
 RETURN NEW;
END $$;


--
-- Name: m2_qg_v7_questions_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_v7_questions_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'QG_V7_QUESTION_APPEND_ONLY' USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.run_id <> OLD.run_id
       OR NEW.assessment_id <> OLD.assessment_id
       OR NEW.confirmation_id <> OLD.confirmation_id
       OR NEW.assessment_revision <> OLD.assessment_revision
       OR NEW.objective_id <> OLD.objective_id
       OR NEW.temp_key <> OLD.temp_key
       OR NEW.question_sha256 <> OLD.question_sha256
       OR NEW.question_json <> OLD.question_json THEN
        RAISE EXCEPTION 'QG_V7_QUESTION_IMMUTABLE' USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.state <> 'UNDER_REVIEW' THEN
        -- A decision is taken once. Changing it would rewrite review history.
        RAISE EXCEPTION 'QG_V7_QUESTION_ALREADY_DECIDED' USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.state = 'UNDER_REVIEW' THEN
        RAISE EXCEPTION 'QG_V7_QUESTION_NO_TRANSITION' USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END $$;


--
-- Name: m2_qg_v7_runs_append_only(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_qg_v7_runs_append_only() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    RAISE EXCEPTION 'QG_V7_RUN_APPEND_ONLY' USING ERRCODE = 'restrict_violation';
END $$;


--
-- Name: m2_restored_v3_decisions_immutable(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_restored_v3_decisions_immutable() RETURNS trigger
    LANGUAGE plpgsql
    AS $$ BEGIN
 RAISE EXCEPTION 'Restored V3 justification decisions are append-only';
 END $$;


--
-- Name: m2_workflow_change(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_workflow_change() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
DECLARE rowdata jsonb; aid uuid; uid uuid;
BEGIN
 rowdata:=CASE WHEN TG_OP='DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
 IF TG_TABLE_NAME='m2_assessments' THEN aid:=(rowdata->>'id')::uuid;
 ELSIF rowdata ? 'assessment_id' THEN aid:=(rowdata->>'assessment_id')::uuid;
 ELSE
 uid:=coalesce(rowdata->>'objective_id',rowdata->>'parent_id')::uuid;
 IF uid IS NULL THEN SELECT objective_id INTO uid FROM public.m2_review_question_versions WHERE id=coalesce(rowdata->>'candidate_id',rowdata->>'question_version')::uuid; END IF;
 SELECT c.assessment_id INTO aid FROM public.m2_confirmed_uncertainties u JOIN public.m2_confirmation_snapshots c ON c.id=u.confirmation_id WHERE u.id=uid;
 END IF;
 PERFORM public.refresh_m2_workflow(aid);
 RETURN NULL;
END $$;


--
-- Name: m2_workflow_cq_change(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.m2_workflow_cq_change() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
DECLARE aid uuid; cid uuid;
BEGIN
 IF TG_TABLE_NAME='cq_campaigns' THEN cid:=NEW.id; aid:=NEW.assessment_id;
 ELSIF TG_TABLE_NAME='cq_sessions' THEN cid:=NEW.campaign_id;
 ELSE SELECT campaign_id INTO cid FROM public.cq_sessions WHERE id=NEW.session_id;
 END IF;
 IF public.cq_is_synthetic_campaign(cid) THEN RETURN NULL; END IF;
 IF aid IS NULL THEN SELECT assessment_id INTO aid FROM public.cq_campaigns WHERE id=cid; END IF;
 PERFORM public.refresh_m2_workflow(aid);
 RETURN NULL;
END $$;


--
-- Name: planet_osm_index_bucket(bigint[]); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.planet_osm_index_bucket(bigint[]) RETURNS bigint[]
    LANGUAGE sql IMMUTABLE
    AS $_$  SELECT ARRAY(SELECT DISTINCT    unnest($1) >> 5)$_$;


--
-- Name: planet_osm_member_ids(jsonb, character); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.planet_osm_member_ids(jsonb, character) RETURNS bigint[]
    LANGUAGE sql IMMUTABLE
    AS $_$  SELECT array_agg((el->>'ref')::int8)   FROM jsonb_array_elements($1) AS el    WHERE el->>'type' = $2$_$;


--
-- Name: project1_actor(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.project1_actor() RETURNS uuid
    LANGUAGE sql STABLE
    AS $$ SELECT nullif(current_setting('project1.actor_id', true), '')::uuid $$;


--
-- Name: refresh_m2_workflow(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.refresh_m2_workflow(aid uuid) RETURNS void
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public'
    AS $$
DECLARE s record; prev record; fingerprint text;
BEGIN
 PERFORM 1 FROM public.m2_assessments WHERE id=aid FOR UPDATE;
 SELECT * INTO s FROM public.m2_workflow_summary WHERE assessment_id=aid;
 IF NOT FOUND THEN RETURN; END IF;
 fingerprint:=encode(sha256(convert_to(s.summary::text,'UTF8')),'hex');
 SELECT projection_sequence,source_fingerprint INTO prev FROM public.assessment_workflow_projection
 WHERE assessment_id=aid ORDER BY projection_sequence DESC LIMIT 1;
 IF prev.source_fingerprint IS DISTINCT FROM fingerprint THEN
 INSERT INTO public.assessment_workflow_projection(assessment_id,owner_user_id,assessment_revision,projection_sequence,source_fingerprint,projection_data)
 VALUES(aid,s.owner_user_id,s.revision,coalesce(prev.projection_sequence,0)+1,fingerprint,s.summary);
 END IF;
END $$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: guarded_relations; Type: TABLE; Schema: cp12; Owner: -
--

CREATE TABLE cp12.guarded_relations (
    relation_oid oid NOT NULL
);


--
-- Name: handoff_key; Type: TABLE; Schema: cp12; Owner: -
--

CREATE TABLE cp12.handoff_key (
    singleton boolean DEFAULT true NOT NULL,
    secret bytea NOT NULL,
    CONSTRAINT handoff_key_secret_check CHECK ((octet_length(secret) = 32)),
    CONSTRAINT handoff_key_singleton_check CHECK (singleton)
);


--
-- Name: operations; Type: TABLE; Schema: cp12; Owner: -
--

CREATE TABLE cp12.operations (
    operation_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    m2_id uuid,
    phase text NOT NULL,
    policy_receipt text NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    completed_at timestamp with time zone,
    cleanup_xid xid8,
    CONSTRAINT operations_phase_check CHECK ((phase = ANY (ARRAY['PREPARED'::text, 'DSS_REMOVED'::text, 'COMPLETE'::text])))
);


--
-- Name: original_definition; Type: TABLE; Schema: cp12; Owner: -
--

CREATE TABLE cp12.original_definition (
    body text NOT NULL
);


--
-- Name: policy; Type: TABLE; Schema: cp12; Owner: -
--

CREATE TABLE cp12.policy (
    singleton boolean DEFAULT true NOT NULL,
    approved boolean DEFAULT false NOT NULL,
    receipt text,
    external_references_verified boolean DEFAULT false NOT NULL,
    CONSTRAINT policy_singleton_check CHECK (singleton)
);


--
-- Name: target_reviews; Type: TABLE; Schema: cp12; Owner: -
--

CREATE TABLE cp12.target_reviews (
    assessment_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    retention_receipt text NOT NULL,
    external_inventory_receipt text NOT NULL,
    CONSTRAINT target_reviews_external_inventory_receipt_check CHECK ((length(btrim(external_inventory_receipt)) > 0)),
    CONSTRAINT target_reviews_retention_receipt_check CHECK ((length(btrim(retention_receipt)) > 0))
);


--
-- Name: dedup_audit; Type: TABLE; Schema: demand_gen; Owner: -
--

CREATE TABLE demand_gen.dedup_audit (
    canonical_pk text,
    merged_pk text,
    poi_category text,
    rule text,
    distance_m double precision,
    name_canonical text,
    name_merged text
);


--
-- Name: features; Type: TABLE; Schema: demand_gen; Owner: -
--

CREATE TABLE demand_gen.features (
    subject_id text NOT NULL,
    sample_class text,
    state_dosm text,
    latitude double precision,
    longitude double precision,
    coordinate_quality text,
    operating_status_subject text,
    subject_category text,
    subject_name text,
    office_pois_500m integer,
    schools_count_500m integer,
    universities_colleges_count_500m integer,
    retail_pois_500m integer,
    malls_count_500m integer,
    hospitals_count_500m integer,
    supermarkets_count_500m integer,
    office_pois_1000m integer,
    schools_count_1000m integer,
    universities_colleges_count_1000m integer,
    retail_pois_1000m integer,
    malls_count_1000m integer,
    hospitals_count_1000m integer,
    supermarkets_count_1000m integer,
    office_buildings_500m_qa integer,
    office_buildings_1000m_qa integer,
    nearest_office_m numeric(10,1),
    nearest_school_m numeric(10,1),
    nearest_university_college_m numeric(10,1),
    nearest_retail_m numeric(10,1),
    nearest_mall_m numeric(10,1),
    nearest_hospital_m numeric(10,1),
    nearest_supermarket_m numeric(10,1),
    has_null_coordinates boolean,
    source_coverage_status text,
    analysis_status text,
    feature_calculated_at text,
    feature_version text
);


--
-- Name: pois_master; Type: TABLE; Schema: demand_gen; Owner: -
--

CREATE TABLE demand_gen.pois_master (
    poi_pk text,
    source_platform text,
    element_type text,
    src_id text,
    name text,
    poi_category text,
    poi_subcategory text,
    original_category text,
    brand text,
    operator text,
    tags public.hstore,
    operating_status text,
    geometry_type text,
    longitude double precision,
    latitude double precision,
    rep_geom public.geometry(Point,4326),
    orig_geom public.geometry,
    orig_area_m2 double precision,
    addr_street text,
    addr_num text,
    state_canon text,
    district text,
    full_address text,
    license text,
    source_version text,
    source_observed_at text,
    collected_at text,
    poi_id text,
    dedup_status text,
    merged_source_ids text,
    verification_status text,
    active_for_analysis boolean,
    coordinate_precision text
);


--
-- Name: pois_raw; Type: TABLE; Schema: demand_gen; Owner: -
--

CREATE TABLE demand_gen.pois_raw (
    poi_pk text NOT NULL,
    source_platform text,
    element_type text,
    src_id text,
    name text,
    poi_category text,
    poi_subcategory text,
    original_category text,
    brand text,
    operator text,
    tags public.hstore,
    operating_status text,
    geometry_type text,
    longitude double precision,
    latitude double precision,
    rep_geom public.geometry(Point,4326),
    orig_geom public.geometry,
    orig_area_m2 double precision,
    addr_street text,
    addr_num text,
    state_canon text,
    district text,
    full_address text,
    license text,
    source_version text,
    source_observed_at text,
    collected_at text
);


--
-- Name: states; Type: TABLE; Schema: demand_gen; Owner: -
--

CREATE TABLE demand_gen.states (
    name text,
    way public.geometry(Geometry,4326),
    geom public.geometry(MultiPolygon,4326)
);


--
-- Name: subject_poi_pairs; Type: TABLE; Schema: demand_gen; Owner: -
--

CREATE TABLE demand_gen.subject_poi_pairs (
    subject_id text,
    sample_class text,
    poi_id text,
    poi_name text,
    poi_category text,
    poi_source text,
    poi_verification_status text,
    poi_state text,
    subject_state text,
    distance_m double precision,
    within_500m boolean,
    within_1000m boolean
);


--
-- Name: subjects; Type: TABLE; Schema: demand_gen; Owner: -
--

CREATE TABLE demand_gen.subjects (
    subject_id text NOT NULL,
    sample_class text,
    subject_name text,
    state_dosm text,
    latitude double precision,
    longitude double precision,
    coordinate_source text,
    coordinate_quality text,
    operating_status_subject text,
    subject_category text,
    geom public.geometry(Point,4326),
    in_study_state boolean
);


--
-- Name: candidate_group; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.candidate_group (
    candidate_id bigint NOT NULL,
    group_root bigint NOT NULL
);


--
-- Name: candidates; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.candidates (
    src_table text,
    src_osm_id bigint,
    source_record_id text,
    source_name_raw text,
    name_norm text,
    outlet_category text,
    source_category_raw text,
    source_cuisine_raw text,
    brand text,
    operator text,
    phone text,
    website text,
    opening_hours text,
    check_date text,
    disused_tag text,
    was_amenity_tag text,
    addr_street text,
    addr_number text,
    addr_city text,
    addr_postcode text,
    tags_hstore public.hstore,
    source_tags_raw public.hstore,
    source_primary_tag text,
    geom public.geometry(Point,4326),
    candidate_id bigint NOT NULL,
    collection_timestamp text
);


--
-- Name: candidates_candidate_id_seq; Type: SEQUENCE; Schema: fnb_a; Owner: -
--

CREATE SEQUENCE fnb_a.candidates_candidate_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: candidates_candidate_id_seq; Type: SEQUENCE OWNED BY; Schema: fnb_a; Owner: -
--

ALTER SEQUENCE fnb_a.candidates_candidate_id_seq OWNED BY fnb_a.candidates.candidate_id;


--
-- Name: coord_check; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.coord_check (
    outlet_key bigint,
    longitude double precision,
    latitude double precision,
    coordinate_validation_status text,
    address_coordinate_agreement text,
    spatial_district character varying(22),
    spatial_state character varying(15),
    spatial_district_code character varying(11)
);


--
-- Name: demand_pois; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.demand_pois (
    poi_id bigint,
    generator_type text,
    src_id text,
    geom public.geometry
);


--
-- Name: district_income; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.district_income (
    state_key text,
    district_key text,
    income_mean numeric(12,2),
    income_median numeric(12,2),
    date date
);


--
-- Name: district_population; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.district_population (
    district_code character varying(11),
    population double precision
);


--
-- Name: district_stats; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.district_stats (
    district_code text NOT NULL,
    district_name text,
    state_name text,
    district_key text,
    state_key text,
    area_km2 numeric,
    district_population double precision,
    population_density_district double precision
);


--
-- Name: dup_pairs; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.dup_pairs (
    a_id bigint,
    b_id bigint,
    dist_m double precision,
    a_name text,
    b_name text,
    pair_class text
);


--
-- Name: duplicate_review; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.duplicate_review (
    review_id bigint NOT NULL,
    incoming_source_name text NOT NULL,
    incoming_record_id text NOT NULL,
    candidate_record_id text,
    decision text NOT NULL,
    evidence text,
    score double precision,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    resolution text,
    resolved_at timestamp with time zone
);


--
-- Name: duplicate_review_review_id_seq; Type: SEQUENCE; Schema: fnb_a; Owner: -
--

CREATE SEQUENCE fnb_a.duplicate_review_review_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: duplicate_review_review_id_seq; Type: SEQUENCE OWNED BY; Schema: fnb_a; Owner: -
--

ALTER SEQUENCE fnb_a.duplicate_review_review_id_seq OWNED BY fnb_a.duplicate_review.review_id;


--
-- Name: evidence; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.evidence (
    evidence_id bigint NOT NULL,
    outlet_key bigint NOT NULL,
    source_record_id text,
    provider text NOT NULL,
    provider_class text NOT NULL,
    identity_match_status text DEFAULT 'NOT_CHECKED'::text NOT NULL,
    operating_signal text NOT NULL,
    evidence_reference text NOT NULL,
    evidence_timestamp timestamp with time zone,
    retrieved_at timestamp with time zone DEFAULT now() NOT NULL,
    method text NOT NULL,
    detail jsonb,
    source_licence text,
    usage_class text,
    provenance_version text,
    permitted_for_ml_dataset boolean
);


--
-- Name: evidence_evidence_id_seq; Type: SEQUENCE; Schema: fnb_a; Owner: -
--

CREATE SEQUENCE fnb_a.evidence_evidence_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: evidence_evidence_id_seq; Type: SEQUENCE OWNED BY; Schema: fnb_a; Owner: -
--

ALTER SEQUENCE fnb_a.evidence_evidence_id_seq OWNED BY fnb_a.evidence.evidence_id;


--
-- Name: extraction_batches; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.extraction_batches (
    batch_id bigint NOT NULL,
    stage text NOT NULL,
    source text NOT NULL,
    region text,
    category text,
    records_in integer,
    records_out integer,
    params jsonb,
    dataset_version text NOT NULL,
    pipeline_version text NOT NULL,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    finished_at timestamp with time zone,
    status text DEFAULT 'open'::text NOT NULL
);


--
-- Name: extraction_batches_batch_id_seq; Type: SEQUENCE; Schema: fnb_a; Owner: -
--

CREATE SEQUENCE fnb_a.extraction_batches_batch_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: extraction_batches_batch_id_seq; Type: SEQUENCE OWNED BY; Schema: fnb_a; Owner: -
--

ALTER SEQUENCE fnb_a.extraction_batches_batch_id_seq OWNED BY fnb_a.extraction_batches.batch_id;


--
-- Name: f_competition_counts; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_competition_counts (
    outlet_key bigint,
    competitor_feature_status text,
    fnb_outlet_count_500m integer,
    fnb_outlet_count_1km integer,
    restaurant_count_500m integer,
    restaurant_count_1km integer,
    cafe_count_500m integer,
    cafe_count_1km integer,
    fast_food_count_500m integer,
    fast_food_count_1km integer,
    nearest_fnb_outlet_distance_m double precision,
    nearest_same_category_distance_m double precision
);


--
-- Name: f_competition_scoped; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_competition_scoped (
    outlet_key bigint,
    competitor_feature_status text,
    all_fnb_count_500m integer,
    all_fnb_count_1km integer,
    direct_competitor_count_500m integer,
    direct_competitor_count_1km integer,
    bakery_pastry_500m integer,
    bakery_pastry_1km integer,
    beverage_tea_coffee_500m integer,
    beverage_tea_coffee_1km integer,
    cafe_500m integer,
    cafe_1km integer,
    fast_food_500m integer,
    fast_food_1km integer,
    food_court_500m integer,
    food_court_1km integer,
    ice_cream_dessert_500m integer,
    ice_cream_dessert_1km integer,
    restaurant_500m integer,
    restaurant_1km integer,
    nearest_fnb_distance_m double precision,
    nearest_same_category_distance_m double precision,
    nearest_direct_competitor_distance_m double precision,
    competitor_category_mix text
);


--
-- Name: f_demand; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_demand (
    outlet_key bigint,
    demand_generator_feature_status text,
    mall_count_1km integer,
    education_facility_count_1km integer,
    healthcare_facility_count_1km integer,
    office_count_1km integer,
    tourist_attraction_count_1km integer
);


--
-- Name: f_demand_extra; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_demand_extra (
    outlet_key bigint,
    mall_count_500m bigint,
    education_facility_count_500m bigint,
    healthcare_facility_count_500m bigint,
    office_count_500m bigint,
    tourist_attraction_count_500m bigint,
    demand_generator_count_500m bigint,
    nearest_demand_generator_distance_m double precision
);


--
-- Name: f_population; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_population (
    outlet_key bigint NOT NULL,
    population_500m double precision,
    population_1km double precision,
    population_reachable_5min double precision,
    population_reachable_10min double precision,
    population_reachable_15min double precision,
    population_feature_status text
);


--
-- Name: f_road_class; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_road_class (
    outlet_key bigint,
    nearest_road_class text,
    nearest_road_m double precision
);


--
-- Name: f_roads; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_roads (
    outlet_key bigint,
    road_accessibility_feature_status text,
    road_length_500m_m double precision,
    road_density_500m_km_per_km2 double precision,
    intersection_count_500m integer,
    distance_to_nearest_major_road_m double precision
);


--
-- Name: f_socioeconomic; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_socioeconomic (
    outlet_key bigint,
    socioeconomic_feature_status text,
    matched_district_code character varying(11),
    population_density_district double precision,
    household_income_district numeric(12,2),
    socioeconomic_reference_year integer,
    income_match_method text
);


--
-- Name: f_transit; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.f_transit (
    outlet_key bigint,
    transit_feature_status text,
    bus_stop_count_500m integer,
    bus_stop_count_1km integer,
    rail_station_count_1km integer,
    nearest_bus_stop_m double precision,
    nearest_rail_station_m double precision,
    distance_to_nearest_bus_stop_walk_m double precision,
    travel_time_to_nearest_bus_stop_walk_min double precision,
    distance_to_nearest_rail_station_walk_m double precision,
    travel_time_to_nearest_rail_station_walk_min double precision,
    walk_route_status text
);


--
-- Name: fnb_outlet; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.fnb_outlet (
    outlet_id text NOT NULL,
    outlet_key bigint NOT NULL,
    source_provider text NOT NULL,
    source_licence text NOT NULL,
    usage_class text NOT NULL,
    permitted_for_ml_dataset boolean NOT NULL,
    source_table text,
    source_osm_id bigint,
    source_record_id text,
    outlet_name text NOT NULL,
    outlet_category text NOT NULL,
    source_category_raw text,
    source_cuisine_raw text,
    brand text,
    operator text,
    phone text,
    website text,
    opening_hours text,
    check_date text,
    addr_street text,
    addr_number text,
    addr_city text,
    addr_postcode text,
    latitude double precision,
    longitude double precision,
    geom public.geometry(Point,4326),
    coordinate_validation_status text NOT NULL,
    coordinate_precision text,
    source_geometry_type text,
    spatial_state character varying(15),
    spatial_district character varying(22),
    duplicate_resolution_status text,
    duplicate_group_size integer,
    study_region text,
    in_target_region boolean NOT NULL,
    main_category text,
    main_category_review_reason text,
    in_main_scope boolean,
    scope_version text,
    source_tags jsonb,
    source_collection_timestamp text,
    source_snapshot_at timestamp with time zone NOT NULL,
    source_provenance_version text,
    criteria_version text NOT NULL,
    built_at timestamp with time zone NOT NULL,
    CONSTRAINT fnb_outlet_id_format CHECK ((outlet_id = ('FNB-'::text || lpad((outlet_key)::text, 8, '0'::text)))),
    CONSTRAINT fnb_outlet_srid CHECK ((public.st_srid(geom) = 4326))
);


--
-- Name: TABLE fnb_outlet; Type: COMMENT; Schema: fnb_a; Owner: -
--

COMMENT ON TABLE fnb_a.fnb_outlet IS 'Canonical retrieved F&B outlets (all regions). One row per group_root. Labels and evidence live in separate tables. Source tags retained in source_tags.';


--
-- Name: fnb_outlet_refresh_key_seq; Type: SEQUENCE; Schema: fnb_a; Owner: -
--

CREATE SEQUENCE fnb_a.fnb_outlet_refresh_key_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: fnb_outlet_stage; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.fnb_outlet_stage (
    source_name text NOT NULL,
    source_record_id text NOT NULL,
    name text NOT NULL,
    category text NOT NULL,
    category_raw text,
    latitude double precision NOT NULL,
    longitude double precision NOT NULL,
    operating_status text,
    address text,
    postcode text,
    city text,
    phone text,
    website text,
    source_release text NOT NULL,
    source_snapshot_at timestamp with time zone NOT NULL,
    source_updated_at text,
    source_licence text,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL
);


--
-- Name: graph; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.graph (
    id bigint,
    osm_id bigint,
    source bigint,
    target bigint,
    length_m double precision,
    speed_mps numeric,
    cost_s double precision,
    geom public.geometry(LineString,4326)
);


--
-- Name: graph_nodes; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.graph_nodes (
    node_id bigint,
    geom public.geometry
);


--
-- Name: label_decision_log; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.label_decision_log (
    log_id bigint NOT NULL,
    outlet_key bigint NOT NULL,
    operating_status text,
    pu_label text,
    label_rule_version text NOT NULL,
    reason text,
    evidence_reference text,
    logged_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: label_decision_log_log_id_seq; Type: SEQUENCE; Schema: fnb_a; Owner: -
--

CREATE SEQUENCE fnb_a.label_decision_log_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: label_decision_log_log_id_seq; Type: SEQUENCE OWNED BY; Schema: fnb_a; Owner: -
--

ALTER SEQUENCE fnb_a.label_decision_log_log_id_seq OWNED BY fnb_a.label_decision_log.log_id;


--
-- Name: major_roads; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.major_roads (
    geom public.geometry
);


--
-- Name: net_edges; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.net_edges (
    id bigint,
    highway text,
    layer text,
    bridge text,
    tunnel text,
    no_access integer,
    geom public.geometry(LineString,4326)
);


--
-- Name: net_endpoints; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.net_endpoints (
    edge_id bigint,
    layer text,
    bridge text,
    tunnel text,
    geom public.geometry(Point,4326),
    pos integer,
    np integer
);


--
-- Name: net_ends; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.net_ends (
    edge_id bigint,
    pos integer,
    node_id bigint
);


--
-- Name: net_nodes; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.net_nodes (
    id bigint,
    cid text,
    geom public.geometry(Point,4326)
);


--
-- Name: osm_edit_times; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.osm_edit_times (
    source_record_id text NOT NULL,
    osm_element_type text NOT NULL,
    osm_id bigint NOT NULL,
    osm_last_edit_timestamp timestamp with time zone,
    osm_version integer,
    osm_user text,
    element_present boolean NOT NULL,
    fetched_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: outlet_canonical; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_canonical (
    group_root bigint,
    canonical_candidate_id bigint
);


--
-- Name: outlet_geo; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_geo (
    outlet_key bigint,
    geom public.geometry(Point,4326),
    latitude double precision,
    longitude double precision,
    coordinate_validation_status text,
    address_coordinate_agreement text,
    spatial_district character varying(22),
    spatial_state character varying(15),
    spatial_district_code character varying(11),
    coordinate_precision text,
    source_geometry_type text
);


--
-- Name: outlet_labels; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_labels (
    outlet_key bigint,
    outlet_name text,
    outlet_category text,
    coordinate_validation_status text,
    duplicate_resolution_status text,
    qualifying_n bigint,
    op_recent_n bigint,
    op_match_recent_n bigint,
    closed_provider_n bigint,
    closure_tag_n bigint,
    osm_last_edit_timestamp timestamp with time zone,
    element_present boolean,
    best_provider text,
    best_provider_class text,
    best_identity_match text,
    best_signal text,
    evidence_reference text,
    evidence_timestamp timestamp with time zone,
    best_method text,
    operating_status text,
    source_freshness_status text,
    pu_label text,
    label_reason text,
    label_source text,
    label_verified boolean,
    label_rule_version text,
    review_status text,
    review_reason text,
    exclusion_reason text,
    verification_source text,
    verification_method text,
    verified_at timestamp with time zone,
    data_quality_status text,
    missing_critical_fields text
);


--
-- Name: outlet_labels_v2; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_labels_v2 (
    outlet_key bigint,
    outlet_name text,
    outlet_category text,
    source_primary_tag text,
    duplicate_resolution_status text,
    duplicate_group_size integer,
    latitude double precision,
    longitude double precision,
    coordinate_validation_status text,
    coordinate_precision text,
    spatial_district character varying(22),
    spatial_state character varying(15),
    indep_open_n bigint,
    indep_closed_n bigint,
    indep_temp_n bigint,
    indep_any_n bigint,
    closure_tag_n bigint,
    ov_match_n bigint,
    ov_status text,
    ov_id text,
    ov_dist double precision,
    element_present boolean,
    osm_last_edit timestamp with time zone,
    fnb_classification_label text,
    fnb_classification_evidence text,
    operating_status text,
    operating_status_evidence text,
    pu_label text,
    pu_label_reason text,
    pu_label_confidence text,
    pu_label_source text,
    pu_label_checked_at timestamp with time zone,
    verification_status text,
    verification_reason text,
    label_rule_version text
);


--
-- Name: outlet_members; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_members (
    outlet_key bigint,
    candidate_id bigint,
    source_record_id text,
    src_table text,
    source_name_raw text
);


--
-- Name: outlet_names; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_names (
    candidate_id bigint,
    source_record_id text,
    geom public.geometry(Point,4326),
    name_key text,
    brand_key text,
    phone_key text,
    website_key text,
    outlet_category text
);


--
-- Name: outlet_node; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_node (
    outlet_key bigint,
    node_id bigint,
    snap_m double precision
);


--
-- Name: outlet_positive_label; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_positive_label (
    outlet_id text NOT NULL,
    outlet_key bigint,
    label_outcome text NOT NULL,
    label_reason text NOT NULL,
    is_positive boolean NOT NULL,
    reception_provider text,
    reception_provider_class text,
    reception_reference text,
    reception_evidence_timestamp timestamp with time zone,
    brand_provider text,
    brand_provider_class text,
    brand_reference text,
    brand_evidence_timestamp timestamp with time zone,
    as_of timestamp with time zone NOT NULL,
    criteria_version text NOT NULL,
    rule_id text NOT NULL,
    built_at timestamp with time zone NOT NULL,
    CONSTRAINT outlet_positive_label_evidence_check CHECK (((label_outcome <> 'P_CONFIRMED'::text) OR ((reception_evidence_timestamp IS NOT NULL) AND (brand_evidence_timestamp IS NOT NULL)))),
    CONSTRAINT outlet_positive_label_flag_check CHECK ((is_positive = (label_outcome = 'P_CONFIRMED'::text))),
    CONSTRAINT outlet_positive_label_outcome_check CHECK ((label_outcome = ANY (ARRAY['P_CONFIRMED'::text, 'OPERATING_ONLY'::text, 'REQUIRES_REVIEW'::text, 'U'::text, 'CLOSED'::text, 'EXCLUDED'::text])))
);


--
-- Name: TABLE outlet_positive_label; Type: COMMENT; Schema: fnb_a; Owner: -
--

COMMENT ON TABLE fnb_a.outlet_positive_label IS 'POSITIVE_FNB_SAMPLE outcome per retrieved outlet. P_CONFIRMED requires OPERATING_VERIFIED plus independent customer-reception and brand-positioning evidence. U is unlabeled, never negative. Labels are excluded from pu_features.';


--
-- Name: outlet_scope; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_scope (
    outlet_key bigint,
    outlet_category text,
    spatial_state character varying(15),
    coordinate_validation_status text,
    operating_status text,
    closed_provider_n bigint,
    closure_tag_n bigint,
    pu_label text,
    main_category text,
    main_category_review_reason text,
    in_main_scope boolean,
    study_region text,
    in_target_region boolean,
    verification_status text,
    scope_version text,
    scoped_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: outlet_source_ids; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_source_ids (
    source_provider text NOT NULL,
    source_object_type text NOT NULL,
    source_record_id text NOT NULL,
    outlet_id text NOT NULL,
    confirmed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_sw_outlet_source_type CHECK ((((source_provider = 'OSM'::text) AND (source_object_type = ANY (ARRAY['node'::text, 'way'::text, 'relation'::text]))) OR ((source_provider = 'OVERTURE'::text) AND (source_object_type = 'place'::text))))
);


--
-- Name: outlet_verification; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlet_verification (
    outlet_id text NOT NULL,
    outlet_key bigint,
    verification_status text NOT NULL,
    verification_reason text NOT NULL,
    supporting_provider text,
    supporting_provider_class text,
    supporting_reference text,
    supporting_evidence_timestamp timestamp with time zone,
    as_of timestamp with time zone NOT NULL,
    criteria_version text NOT NULL,
    rule_id text NOT NULL,
    built_at timestamp with time zone NOT NULL,
    CONSTRAINT outlet_verification_status_check CHECK ((verification_status = ANY (ARRAY['OPERATING_VERIFIED'::text, 'CLOSED_VERIFIED'::text, 'OPERATION_STATUS_UNKNOWN'::text, 'LOCATION_REQUIRES_REVIEW'::text, 'CATEGORY_REQUIRES_REVIEW'::text]))),
    CONSTRAINT outlet_verification_support_check CHECK (((verification_status <> ALL (ARRAY['OPERATING_VERIFIED'::text, 'CLOSED_VERIFIED'::text])) OR (supporting_evidence_timestamp IS NOT NULL)))
);


--
-- Name: TABLE outlet_verification; Type: COMMENT; Schema: fnb_a; Owner: -
--

COMMENT ON TABLE fnb_a.outlet_verification IS 'OPERATING_FNB_OUTLET verdict per retrieved outlet. Only provider/manual operational evidence within the rule age can produce OPERATING_VERIFIED or CLOSED_VERIFIED; OSM snapshots never do.';


--
-- Name: outlets; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.outlets (
    group_root bigint,
    candidate_id bigint,
    src_table text,
    src_osm_id bigint,
    source_record_id text,
    source_name_raw text,
    outlet_category text,
    source_category_raw text,
    source_cuisine_raw text,
    brand text,
    operator text,
    phone text,
    website text,
    opening_hours text,
    check_date text,
    disused_tag text,
    was_amenity_tag text,
    addr_street text,
    addr_number text,
    addr_city text,
    addr_postcode text,
    tags_hstore public.hstore,
    source_tags_raw public.hstore,
    source_primary_tag text,
    geom public.geometry(Point,4326),
    collection_timestamp text,
    source_provider text,
    source_geometry_type text,
    coordinate_precision text,
    duplicate_resolution_status text,
    duplicate_group_size integer,
    duplicate_group_reference text,
    duplicate_resolution_reason text,
    source_licence text,
    usage_class text,
    provenance_version text,
    permitted_for_ml_dataset boolean
);


--
-- Name: overture_match; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.overture_match (
    outlet_key bigint NOT NULL,
    overture_id text NOT NULL,
    dist_m double precision NOT NULL,
    name_sim double precision,
    decision text NOT NULL,
    rule text NOT NULL,
    outlet_name text,
    outlet_category text,
    overture_name text,
    overture_brand text,
    overture_category text,
    overture_operating_status text,
    overture_confidence double precision,
    overture_source_dataset text
);


--
-- Name: overture_places; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.overture_places (
    overture_id text NOT NULL,
    name_primary text,
    taxonomy_primary text,
    basic_category text,
    confidence double precision,
    operating_status text,
    longitude double precision,
    latitude double precision,
    fnb_category_normalized text,
    independent_of_osm boolean,
    retrieved_at timestamp with time zone,
    overture_release text,
    overture_licence text,
    in_study_area boolean
);


--
-- Name: prohibited_source_quarantine; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.prohibited_source_quarantine (
    quarantine_id bigint NOT NULL,
    source text NOT NULL,
    artefact text,
    reason text NOT NULL,
    registered_at timestamp with time zone DEFAULT now() NOT NULL,
    dataset_version text NOT NULL
);


--
-- Name: prohibited_source_quarantine_quarantine_id_seq; Type: SEQUENCE; Schema: fnb_a; Owner: -
--

CREATE SEQUENCE fnb_a.prohibited_source_quarantine_quarantine_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: prohibited_source_quarantine_quarantine_id_seq; Type: SEQUENCE OWNED BY; Schema: fnb_a; Owner: -
--

ALTER SEQUENCE fnb_a.prohibited_source_quarantine_quarantine_id_seq OWNED BY fnb_a.prohibited_source_quarantine.quarantine_id;


--
-- Name: property_geospatial_feature; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.property_geospatial_feature (
    property_id text NOT NULL,
    property_key bigint NOT NULL,
    sample_key text NOT NULL,
    kind text NOT NULL,
    outlet_key bigint,
    study_region character varying(255) NOT NULL,
    main_category text,
    verification_status text,
    competitor_feature_status text NOT NULL,
    fnb_competitor_count_500m integer,
    fnb_competitor_count_1km integer,
    cafe_count_500m integer,
    restaurant_count_500m integer,
    fast_food_count_500m integer,
    bakery_dessert_beverage_count_500m integer,
    nearest_fnb_competitor_distance_m double precision,
    population_500m double precision,
    population_1km double precision,
    population_feature_status text NOT NULL,
    demand_generator_count_500m integer,
    demand_generator_count_1km integer,
    demand_feature_status text NOT NULL,
    bus_stop_count_500m integer,
    rail_station_count_1km integer,
    transit_feature_status text NOT NULL,
    road_length_500m_m double precision,
    road_density_500m_km_per_km2 numeric,
    intersection_count_500m integer,
    nearest_major_road_m double precision,
    road_feature_status text NOT NULL,
    contract_version text NOT NULL,
    computed_at timestamp with time zone NOT NULL,
    CONSTRAINT property_geospatial_feature_id_format CHECK ((property_id = ('PROP-'::text || lpad((property_key)::text, 6, '0'::text)))),
    CONSTRAINT property_geospatial_feature_u_check CHECK (((kind = 'U'::text) AND (outlet_key IS NULL)))
);


--
-- Name: TABLE property_geospatial_feature; Type: COMMENT; Schema: fnb_a; Owner: -
--

COMMENT ON TABLE fnb_a.property_geospatial_feature IS 'Shared-contract geospatial features for rental properties in the four target states. Computed by pu_contract._build with the same radii, units, sources and competitor universe as outlet features.';


--
-- Name: pu_competitors; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.pu_competitors (
    outlet_key bigint,
    outlet_category text,
    main_category text,
    geom public.geometry(Point,4326),
    usage_class text,
    permitted_for_ml_dataset boolean
);


--
-- Name: pu_features; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.pu_features (
    sample_key text,
    kind text,
    outlet_key bigint,
    study_region text,
    main_category text,
    verification_status text,
    competitor_feature_status text,
    fnb_competitor_count_500m integer,
    fnb_competitor_count_1km integer,
    cafe_count_500m integer,
    restaurant_count_500m integer,
    fast_food_count_500m integer,
    bakery_dessert_beverage_count_500m integer,
    nearest_fnb_competitor_distance_m double precision,
    population_500m double precision,
    population_1km double precision,
    population_feature_status text,
    demand_generator_count_500m integer,
    demand_generator_count_1km integer,
    demand_feature_status text,
    bus_stop_count_500m integer,
    rail_station_count_1km integer,
    transit_feature_status text,
    road_length_500m_m double precision,
    road_density_500m_km_per_km2 numeric,
    intersection_count_500m integer,
    nearest_major_road_m double precision,
    road_feature_status text,
    contract_version text,
    computed_at timestamp with time zone
);


--
-- Name: pu_points; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.pu_points (
    sample_key text,
    kind text,
    outlet_key bigint,
    geom public.geometry(Point,4326),
    study_region text,
    main_category text,
    verification_status text
);


--
-- Name: refresh_run; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.refresh_run (
    run_id uuid NOT NULL,
    kind text NOT NULL,
    status text NOT NULL,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    finished_at timestamp with time zone,
    metrics jsonb DEFAULT '{}'::jsonb NOT NULL,
    last_error text,
    CONSTRAINT ck_refresh_run_status CHECK ((status = ANY (ARRAY['running'::text, 'success'::text, 'partial'::text, 'failed'::text, 'skipped'::text])))
);


--
-- Name: road_junctions; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.road_junctions (
    geom public.geometry
);


--
-- Name: source_absence; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.source_absence (
    source_name text NOT NULL,
    source_record_id text NOT NULL,
    source_release text NOT NULL,
    observed_at timestamp with time zone DEFAULT now() NOT NULL,
    evidence text DEFAULT 'absent_from_full_snapshot'::text NOT NULL,
    closure_confirmed boolean DEFAULT false NOT NULL
);


--
-- Name: source_snapshot; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.source_snapshot (
    snapshot_id bigint NOT NULL,
    source_name text NOT NULL,
    source_release text NOT NULL,
    source_snapshot_at timestamp with time zone NOT NULL,
    source_licence text,
    checksum text,
    status text DEFAULT 'current'::text NOT NULL,
    records_downloaded integer DEFAULT 0 NOT NULL,
    records_accepted integer DEFAULT 0 NOT NULL,
    records_rejected integer DEFAULT 0 NOT NULL,
    duplicates_detected integer DEFAULT 0 NOT NULL,
    records_inserted integer DEFAULT 0 NOT NULL,
    records_updated integer DEFAULT 0 NOT NULL,
    records_unchanged integer DEFAULT 0 NOT NULL,
    last_error text,
    duration_seconds double precision,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_source_snapshot_status CHECK ((status = ANY (ARRAY['current'::text, 'pending'::text, 'failed'::text, 'superseded'::text])))
);


--
-- Name: source_snapshot_snapshot_id_seq; Type: SEQUENCE; Schema: fnb_a; Owner: -
--

CREATE SEQUENCE fnb_a.source_snapshot_snapshot_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: source_snapshot_snapshot_id_seq; Type: SEQUENCE OWNED BY; Schema: fnb_a; Owner: -
--

ALTER SEQUENCE fnb_a.source_snapshot_snapshot_id_seq OWNED BY fnb_a.source_snapshot.snapshot_id;


--
-- Name: stage_runs; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.stage_runs (
    stage text NOT NULL,
    status text NOT NULL,
    detail text,
    counts jsonb,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    finished_at timestamp with time zone
);


--
-- Name: study_area; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.study_area (
    geom public.geometry(MultiPolygon,4326)
);


--
-- Name: study_area_states; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.study_area_states (
    gid_1 character varying(10),
    name_1 character varying(15),
    geom public.geometry(MultiPolygon,4326)
);


--
-- Name: transit_poi_node; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.transit_poi_node (
    poi_id bigint,
    transit_type text,
    node_id bigint,
    snap_m double precision
);


--
-- Name: transit_pois; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.transit_pois (
    poi_id bigint,
    osm_id bigint,
    way public.geometry(Point,4326),
    transit_type text
);


--
-- Name: union_edges; Type: TABLE; Schema: fnb_a; Owner: -
--

CREATE TABLE fnb_a.union_edges (
    a_id bigint,
    b_id bigint
);


--
-- Name: addresses; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.addresses (
    id bigint NOT NULL,
    address_uuid uuid,
    source_property_id bigint,
    address_line1 character varying(255),
    address_line2 character varying(255),
    district character varying(120),
    city character varying(120),
    state character varying(120),
    postcode character varying(12),
    country_code character varying(4),
    latitude double precision,
    longitude double precision,
    formatted_address text,
    coordinate_status character varying(40),
    review_required boolean DEFAULT false NOT NULL,
    source_url text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    locality character varying(150)
);


--
-- Name: TABLE addresses; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON TABLE fyp.addresses IS 'Normalized address records; canonical contract = Supabase public.addresses (the populated copy).';


--
-- Name: addresses_id_seq; Type: SEQUENCE; Schema: fyp; Owner: -
--

ALTER TABLE fyp.addresses ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME fyp.addresses_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: agent_listing_assignment; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.agent_listing_assignment (
    listing_id bigint NOT NULL,
    agent_id integer NOT NULL,
    assigned_by_user_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    workflow_status text DEFAULT 'requested'::text,
    requested_at timestamp with time zone DEFAULT now(),
    responded_at timestamp with time zone,
    inspection_data jsonb DEFAULT '{}'::jsonb,
    inspection_updated_at timestamp with time zone,
    panorama_id uuid,
    panorama_tour_id uuid,
    panorama_job_id text,
    panorama_uploaded_at timestamp with time zone,
    submitted_at timestamp with time zone,
    decline_reason text
);


--
-- Name: ai_explanation; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.ai_explanation (
    explanation_id uuid NOT NULL,
    property_id integer,
    user_id uuid,
    content character varying NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: assessment; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.assessment (
    assessment_id uuid NOT NULL,
    user_id uuid NOT NULL,
    property_id character varying(64) NOT NULL,
    status character varying(20) NOT NULL,
    property_selected_at timestamp without time zone,
    requirements_saved_at timestamp without time zone,
    evidence_reviewed_at timestamp without time zone,
    explanation_reviewed_at timestamp without time zone,
    report_generated_at timestamp without time zone,
    requirements text,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: capture_frame_images; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.capture_frame_images (
    frame_id uuid NOT NULL,
    image_data bytea NOT NULL,
    checksum_sha256 character varying(64) NOT NULL,
    content_type character varying(80) DEFAULT 'image/jpeg'::character varying NOT NULL,
    size_bytes bigint NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: capture_frame_matches; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.capture_frame_matches (
    session_id uuid NOT NULL,
    target_a integer NOT NULL,
    target_b integer NOT NULL,
    state text NOT NULL,
    inliers integer DEFAULT 0 NOT NULL,
    candidates integer DEFAULT 0 NOT NULL,
    inlier_ratio double precision DEFAULT 0 NOT NULL,
    median_error_px double precision DEFAULT 0 NOT NULL,
    p95_error_px double precision DEFAULT 0 NOT NULL,
    spread_cells integer DEFAULT 0 NOT NULL,
    azimuth_sectors integer DEFAULT 0 NOT NULL,
    confidence double precision DEFAULT 0 NOT NULL,
    reason text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    relative_rotation jsonb,
    detector character varying(8),
    rotation_disagreement_deg double precision,
    a_checksum_sha256 character varying(64),
    b_checksum_sha256 character varying(64),
    a_geometry_sha256 character varying(64),
    b_geometry_sha256 character varying(64),
    match_config_sha256 character varying(64),
    plan_geometry_sha256 character varying(64),
    CONSTRAINT capture_frame_matches_ordered CHECK ((target_a < target_b))
);


--
-- Name: capture_frames; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.capture_frames (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    target_index integer NOT NULL,
    storage_path text NOT NULL,
    checksum_sha256 text,
    uploaded_at timestamp with time zone DEFAULT now() NOT NULL,
    image_width integer,
    image_height integer,
    capture_pose jsonb,
    captured_at timestamp with time zone,
    upload_status text DEFAULT 'confirmed'::text NOT NULL,
    matching_status text,
    matching_confidence double precision,
    coverage_contribution double precision,
    cloud_sync_status character varying(20),
    cloud_synced_at timestamp with time zone,
    cloud_sync_error character varying(500),
    replaced_at timestamp with time zone,
    cloud_sync_retry_count integer DEFAULT 0 NOT NULL,
    CONSTRAINT capture_frames_image_height_check CHECK (((image_height IS NULL) OR (image_height > 0))),
    CONSTRAINT capture_frames_image_width_check CHECK (((image_width IS NULL) OR (image_width > 0))),
    CONSTRAINT capture_frames_target_index_check CHECK ((target_index >= 0))
);


--
-- Name: COLUMN capture_frames.replaced_at; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON COLUMN fyp.capture_frames.replaced_at IS 'Timestamp of the last explicitly authorized photograph replacement for this frame.';


--
-- Name: COLUMN capture_frames.cloud_sync_retry_count; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON COLUMN fyp.capture_frames.cloud_sync_retry_count IS 'Number of failed Supabase synchronization attempts for this original; state lives in PostgreSQL so the sweep survives backend restarts.';


--
-- Name: capture_retention_runs; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.capture_retention_runs (
    id uuid NOT NULL,
    executed_at timestamp with time zone DEFAULT now() NOT NULL,
    policy jsonb NOT NULL,
    frames_examined integer DEFAULT 0 NOT NULL,
    images_purged integer DEFAULT 0 NOT NULL,
    bytes_freed bigint DEFAULT 0 NOT NULL,
    details jsonb
);


--
-- Name: TABLE capture_retention_runs; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON TABLE fyp.capture_retention_runs IS 'Audit log of PostgreSQL BYTEA capture photograph retention sweeps. Canonical frame metadata is always preserved; only binary data whose cloud objects are verified becomes eligible.';


--
-- Name: capture_sessions; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.capture_sessions (
    id uuid NOT NULL,
    property_id text NOT NULL,
    owner_id uuid NOT NULL,
    status text DEFAULT 'capturing'::text NOT NULL,
    expected_frames integer DEFAULT 38 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    capture_mode text DEFAULT 'device_38'::text NOT NULL,
    capture_plan_version text DEFAULT '1'::text NOT NULL,
    plan_geometry jsonb,
    plan_intrinsics jsonb,
    alignment_summary jsonb,
    manifest jsonb,
    selection_state jsonb,
    CONSTRAINT capture_sessions_expected_frames_check CHECK ((expected_frames > 0)),
    CONSTRAINT capture_sessions_status_check CHECK ((status = ANY (ARRAY['capturing'::text, 'pending_upload'::text, 'uploading'::text, 'uploaded'::text, 'processing'::text, 'completed'::text, 'failed'::text, 'cancelled'::text])))
);


--
-- Name: COLUMN capture_sessions.manifest; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON COLUMN fyp.capture_sessions.manifest IS 'Persisted capture session manifest: required target identifiers, target geometry (yaw/pitch), ring assignment and target-scoring weights. NULL for historical sessions, which retain their original geometry.';


--
-- Name: COLUMN capture_sessions.selection_state; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON COLUMN fyp.capture_sessions.selection_state IS 'Persisted deterministic target-selection state for capture resume: completed target set, currently selected target and reference heading.';


--
-- Name: property_photos; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_photos (
    id bigint NOT NULL,
    property_id bigint NOT NULL,
    url text NOT NULL,
    caption character varying(255),
    is_primary boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    local_source_photo_id bigint
);


--
-- Name: rental_properties; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.rental_properties (
    id bigint NOT NULL,
    owner_id bigint,
    listing_id character varying(120),
    name character varying(255) NOT NULL,
    property_type character varying(255) DEFAULT 'Shop'::character varying NOT NULL,
    description text,
    address text,
    city character varying(120),
    state character varying(255),
    latitude double precision,
    longitude double precision,
    geom public.geometry(Point,4326) GENERATED ALWAYS AS (
CASE
    WHEN ((latitude IS NOT NULL) AND (longitude IS NOT NULL)) THEN public.st_setsrid(public.st_makepoint(longitude, latitude), 4326)
    ELSE NULL::public.geometry
END) STORED,
    rental_price numeric(12,2),
    size_sqft numeric(10,2),
    psf numeric(8,2),
    bathrooms numeric(4,1),
    floor_level numeric(5,1),
    frontage_ft numeric(8,2),
    depth_ft numeric(8,2),
    land_area_sqft numeric(12,2),
    built_up_sqft numeric(12,2),
    tenure character varying(255),
    furnishing character varying(255),
    availability character varying(255),
    is_corner_lot smallint DEFAULT 0 NOT NULL,
    has_parking smallint DEFAULT 0,
    is_freehold smallint DEFAULT 0 NOT NULL,
    is_fnb_suitable smallint DEFAULT 0 NOT NULL,
    verification_status character varying(20) DEFAULT 'pending'::character varying NOT NULL,
    rejection_reason text,
    is_published boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    floor_description text,
    unit_position text,
    facing_direction text,
    availability_verified_at timestamp with time zone,
    published_at timestamp with time zone,
    owner_user_id uuid,
    postcode character varying(5),
    address_validation_status character varying(24),
    address_formatted text,
    address_validated_at timestamp with time zone,
    catalogue_id text,
    catalogue_image_url text,
    catalogue_source_url text,
    catalogue_suitability_score double precision,
    catalogue_dataset_validation text,
    catalogue_source_workbook text,
    catalogue_source_sheet text,
    catalogue_source_row integer,
    catalogue_source_data jsonb,
    catalogue_imported_at timestamp with time zone,
    address_id uuid,
    district_id character varying(64),
    company_name character varying(255),
    parking_spaces integer,
    bedrooms smallint,
    year_built smallint,
    status character varying(40),
    lease_duration_months smallint,
    lease_duration_negotiable boolean,
    available_from date,
    rental_deposit_myr numeric(12,2),
    title_type text,
    landlord_fnb_permission text,
    parking_owner_declared boolean,
    draft_request_key uuid,
    reference_image bytea,
    reference_image_mime_type character varying(50),
    CONSTRAINT rental_properties_address_validation_status_check CHECK (((address_validation_status IS NULL) OR ((address_validation_status)::text = ANY ((ARRAY['validated'::character varying, 'partially_validated'::character varying, 'unconfirmed'::character varying])::text[])))),
    CONSTRAINT rental_properties_lease_duration_positive CHECK (((lease_duration_months IS NULL) OR (lease_duration_months > 0))),
    CONSTRAINT rental_properties_rental_deposit_nonnegative CHECK (((rental_deposit_myr IS NULL) OR (rental_deposit_myr >= (0)::numeric))),
    CONSTRAINT rental_properties_verification_status_check CHECK (((verification_status)::text = ANY (ARRAY[('draft'::character varying)::text, ('pending'::character varying)::text, ('approved'::character varying)::text, ('rejected'::character varying)::text])))
);


--
-- Name: COLUMN rental_properties.address_id; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON COLUMN fyp.rental_properties.address_id IS 'Provenance: Supabase fyp.addresses(address_uuid) link, added by database standardization 0014.';


--
-- Name: COLUMN rental_properties.status; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON COLUMN fyp.rental_properties.status IS 'Provenance: legacy mirror status (was public.property.status); non-authoritative.';


--
-- Name: catalogue_properties; Type: VIEW; Schema: fyp; Owner: -
--

CREATE VIEW fyp.catalogue_properties AS
 SELECT COALESCE(catalogue_id, (id)::text) AS id,
    name AS title,
    address,
    city,
    state,
    postcode,
    rental_price AS rental_rm,
    size_sqft,
    latitude,
    longitude,
    property_type,
    COALESCE(NULLIF(btrim(COALESCE(catalogue_image_url, ''::text)), ''::text), ( SELECT ph.url
           FROM fyp.property_photos ph
          WHERE ((ph.property_id = p.id) AND (ph.url IS NOT NULL) AND (btrim(ph.url) <> ''::text))
          ORDER BY ph.is_primary DESC NULLS LAST, ph.id
         LIMIT 1)) AS image_url,
    catalogue_source_url AS source_url,
    catalogue_suitability_score AS suitability_score,
    catalogue_dataset_validation AS dataset_validation,
    catalogue_source_workbook AS source_workbook,
    catalogue_source_sheet AS source_sheet,
    catalogue_source_row AS source_row,
    catalogue_source_data AS source_data,
    catalogue_imported_at AS imported_at,
    id AS rental_property_id,
    COALESCE(catalogue_id, (id)::text) AS public_property_id,
    catalogue_id,
    verification_status,
    is_published,
    published_at
   FROM fyp.rental_properties p
  WHERE (((verification_status)::text = 'approved'::text) AND (is_published IS TRUE));


--
-- Name: district_demographic; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.district_demographic (
    district_id character varying(50) NOT NULL,
    district_name character varying(255) NOT NULL,
    population integer,
    avg_income double precision,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: dosm_flood_impact; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.dosm_flood_impact (
    report_year integer NOT NULL,
    geo_level text NOT NULL,
    state_name text DEFAULT ''::text NOT NULL,
    district_name text DEFAULT ''::text NOT NULL,
    metric text NOT NULL,
    loss_rm_million numeric(16,6) NOT NULL,
    damage_scope text NOT NULL,
    source_url text NOT NULL,
    source_note text NOT NULL,
    imported_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT dosm_flood_impact_check CHECK ((((geo_level = 'national'::text) AND (state_name = ''::text) AND (district_name = ''::text)) OR ((geo_level = 'state'::text) AND (state_name <> ''::text) AND (district_name = ''::text)) OR ((geo_level = 'district'::text) AND (state_name <> ''::text) AND (district_name <> ''::text)))),
    CONSTRAINT dosm_flood_impact_geo_level_check CHECK ((geo_level = ANY (ARRAY['national'::text, 'state'::text, 'district'::text]))),
    CONSTRAINT dosm_flood_impact_loss_rm_million_check CHECK ((loss_rm_million >= (0)::numeric)),
    CONSTRAINT dosm_flood_impact_report_year_check CHECK (((report_year >= 1900) AND (report_year <= 2100)))
);


--
-- Name: TABLE dosm_flood_impact; Type: COMMENT; Schema: fyp; Owner: -
--

COMMENT ON TABLE fyp.dosm_flood_impact IS 'DOSM historical reported flood damage by area and year; not property-level flood hazard.';


--
-- Name: entrepreneur_preferences; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.entrepreneur_preferences (
    preference_id uuid NOT NULL,
    user_id uuid NOT NULL,
    preferences character varying,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: favorite_property; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.favorite_property (
    favorite_id uuid NOT NULL,
    user_id uuid NOT NULL,
    property_id text NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: listing_change_audit; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.listing_change_audit (
    audit_id uuid NOT NULL,
    change_request_id uuid,
    listing_id integer NOT NULL,
    action character varying(40) NOT NULL,
    actor_user_id uuid NOT NULL,
    note character varying(2000),
    created_at timestamp with time zone NOT NULL
);


--
-- Name: listing_change_request; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.listing_change_request (
    change_request_id uuid NOT NULL,
    listing_id integer NOT NULL,
    proposed_by uuid NOT NULL,
    changes jsonb NOT NULL,
    status character varying(24) NOT NULL,
    reason character varying(2000),
    reviewed_by uuid,
    review_note character varying(2000),
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_listing_change_request_status CHECK (((status)::text = ANY ((ARRAY['draft'::character varying, 'pending'::character varying, 'approved'::character varying, 'rejected'::character varying, 'changes_requested'::character varying])::text[])))
);


--
-- Name: ml_explanation_cache; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.ml_explanation_cache (
    cache_key character varying(64) NOT NULL,
    property_id character varying(40) NOT NULL,
    model_name character varying(120) NOT NULL,
    model_version character varying(160),
    artifact_sha256 character varying(64),
    background_sha256 character varying(64),
    method character varying(40) NOT NULL,
    status character varying(16) NOT NULL,
    payload character varying,
    reason character varying,
    attempt_count integer NOT NULL,
    claimed_at timestamp with time zone,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: nearby_competitor; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.nearby_competitor (
    competitor_id uuid NOT NULL,
    property_id integer NOT NULL,
    name character varying(255) NOT NULL,
    address character varying,
    distance numeric,
    price_range character varying(50),
    rating numeric,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: notifications; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.notifications (
    id uuid NOT NULL,
    recipient_user_id uuid NOT NULL,
    property_id integer,
    assignment_id integer,
    event_type character varying(80) NOT NULL,
    event_reference uuid NOT NULL,
    title character varying(180) NOT NULL,
    message character varying(2000) NOT NULL,
    rejected_component character varying(40),
    action_type character varying(60) NOT NULL,
    is_read boolean DEFAULT false NOT NULL,
    read_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: panorama_jobs; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.panorama_jobs (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    status text DEFAULT 'queued'::text NOT NULL,
    output_storage_path text,
    error_message text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    progress smallint DEFAULT 0 NOT NULL,
    processing_stage text,
    retry_count integer DEFAULT 0 NOT NULL,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    claimed_at timestamp with time zone,
    claimed_by text,
    CONSTRAINT panorama_jobs_progress_check CHECK (((progress >= 0) AND (progress <= 100))),
    CONSTRAINT panorama_jobs_status_check CHECK ((status = ANY (ARRAY['queued'::text, 'processing'::text, 'done'::text, 'error'::text])))
);


--
-- Name: panoramas; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.panoramas (
    panorama_id uuid DEFAULT gen_random_uuid() NOT NULL,
    session_id uuid NOT NULL,
    property_id text NOT NULL,
    storage_path text NOT NULL,
    format text DEFAULT 'equirectangular_2_1'::text NOT NULL,
    width integer NOT NULL,
    height integer NOT NULL,
    verification_status text DEFAULT 'pending'::text NOT NULL,
    published_at timestamp with time zone,
    coverage_report jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    reviewed_by uuid,
    reviewed_at timestamp with time zone,
    review_reason text,
    CONSTRAINT panoramas_height_check CHECK ((height > 0)),
    CONSTRAINT panoramas_verification_status_check CHECK ((verification_status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text]))),
    CONSTRAINT panoramas_width_check CHECK ((width > 0))
);


--
-- Name: property_enquiry; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_enquiry (
    enquiry_id bigint NOT NULL,
    property_id bigint NOT NULL,
    enquirer_user_id uuid,
    enquirer_name text NOT NULL,
    enquirer_email text NOT NULL,
    message text NOT NULL,
    status text DEFAULT 'new'::text NOT NULL,
    provider_reply text,
    replied_by uuid,
    replied_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_property_enquiry_status CHECK ((status = ANY (ARRAY['new'::text, 'read'::text, 'replied'::text, 'closed'::text])))
);


--
-- Name: property_enquiry_enquiry_id_seq; Type: SEQUENCE; Schema: fyp; Owner: -
--

CREATE SEQUENCE fyp.property_enquiry_enquiry_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: property_enquiry_enquiry_id_seq; Type: SEQUENCE OWNED BY; Schema: fyp; Owner: -
--

ALTER SEQUENCE fyp.property_enquiry_enquiry_id_seq OWNED BY fyp.property_enquiry.enquiry_id;


--
-- Name: property_enrichment_category; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_enrichment_category (
    property_id bigint NOT NULL,
    category text NOT NULL,
    phase text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    measurement jsonb,
    provenance jsonb,
    coordinate_hash text,
    calculation_version text,
    attempt_count integer DEFAULT 0 NOT NULL,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    last_error text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_pec_category CHECK ((category = ANY (ARRAY['fnb_competitors'::text, 'demand_generators'::text, 'roads_transport'::text, 'parking'::text, 'population'::text, 'age_population'::text, 'expanded64_population'::text, 'expanded64_age'::text, 'expanded64_residential'::text, 'expanded64_demand'::text, 'expanded64_competition'::text, 'expanded64_transit'::text, 'expanded64_network'::text, 'expanded64_parking'::text, 'operational25'::text]))),
    CONSTRAINT ck_pec_phase CHECK ((phase = ANY (ARRAY['postgis'::text, 'population'::text]))),
    CONSTRAINT ck_pec_status CHECK ((status = ANY (ARRAY['pending'::text, 'running'::text, 'current'::text, 'unavailable'::text, 'failed'::text, 'stale'::text])))
);


--
-- Name: property_feature_freshness; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_feature_freshness (
    property_id bigint NOT NULL,
    refresh_status text DEFAULT 'pending'::text NOT NULL,
    calculation_version text,
    features_calculated_at timestamp with time zone,
    last_refresh_attempt_at timestamp with time zone,
    last_successful_refresh_at timestamp with time zone,
    source_release text,
    competitor_source text DEFAULT 'osm'::text NOT NULL,
    last_error text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_property_freshness_status CHECK ((refresh_status = ANY (ARRAY['current'::text, 'stale'::text, 'pending'::text, 'failed'::text, 'unavailable'::text])))
);


--
-- Name: property_features; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_features (
    id bigint NOT NULL,
    property_id bigint NOT NULL,
    suitable_for text,
    nearby_landmarks text,
    amenities jsonb,
    remarks text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: property_features_id_seq; Type: SEQUENCE; Schema: fyp; Owner: -
--

CREATE SEQUENCE fyp.property_features_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: property_features_id_seq; Type: SEQUENCE OWNED BY; Schema: fyp; Owner: -
--

ALTER SEQUENCE fyp.property_features_id_seq OWNED BY fyp.property_features.id;


--
-- Name: property_foot_traffic; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_foot_traffic (
    traffic_id uuid NOT NULL,
    property_id integer NOT NULL,
    traffic_level character varying(50),
    estimated_daily_visitors integer,
    peak_traffic_hours character varying(100),
    weekday_vs_weekend character varying(100),
    last_updated timestamp with time zone NOT NULL
);


--
-- Name: property_geospatial_features; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_geospatial_features (
    id bigint NOT NULL,
    property_id bigint NOT NULL,
    population_500m double precision,
    population_1km double precision,
    population_level character varying(20),
    competitor_count_500m integer,
    competitor_count_1km integer,
    demand_generator_count_500m integer,
    demand_generator_count_1km integer,
    accessibility_road_km_1km double precision,
    accessibility_score double precision,
    nearest_major_road_m double precision,
    district_name character varying(120),
    state_name character varying(120),
    income_median numeric(12,2),
    income_mean numeric(12,2),
    market_segment character varying(40),
    overall_location_score double precision,
    last_calculated_at timestamp with time zone DEFAULT now() NOT NULL,
    parking_facilities_500m integer,
    parking_facilities_1km integer,
    nearest_parking_m double precision,
    transit_stops_500m integer,
    transit_stops_1km integer,
    coordinate_hash text,
    enrichment_status text,
    enrichment_provenance jsonb,
    pop_age_0_14_500m double precision,
    pop_age_15_24_500m double precision,
    pop_age_25_34_500m double precision,
    pop_age_35_49_500m double precision,
    pop_age_50_64_500m double precision,
    pop_age_65_plus_500m double precision,
    pop_age_0_14_1km double precision,
    pop_age_15_24_1km double precision,
    pop_age_25_34_1km double precision,
    pop_age_35_49_1km double precision,
    pop_age_50_64_1km double precision,
    pop_age_65_plus_1km double precision,
    share_age_15_34_500m double precision,
    share_age_15_34_1km double precision,
    age_coverage_500m double precision,
    age_coverage_1km double precision,
    age_data_source text,
    age_data_year integer,
    age_data_status text,
    research_snapshot jsonb,
    research_source_subject_id text,
    research_source_imported_at timestamp with time zone,
    research_snapshot_at timestamp with time zone,
    office_pois_500m integer,
    office_pois_1000m integer,
    schools_count_500m integer,
    schools_count_1000m integer,
    universities_colleges_count_500m integer,
    universities_colleges_count_1000m integer,
    retail_pois_500m integer,
    retail_pois_1000m integer,
    malls_count_500m integer,
    malls_count_1000m integer,
    hospitals_count_500m integer,
    hospitals_count_1000m integer,
    supermarkets_count_500m integer,
    supermarkets_count_1000m integer,
    pu_inference_snapshot jsonb,
    expanded64_measurements jsonb
);


--
-- Name: property_geospatial_features_id_seq; Type: SEQUENCE; Schema: fyp; Owner: -
--

CREATE SEQUENCE fyp.property_geospatial_features_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: property_geospatial_features_id_seq; Type: SEQUENCE OWNED BY; Schema: fyp; Owner: -
--

ALTER SEQUENCE fyp.property_geospatial_features_id_seq OWNED BY fyp.property_geospatial_features.id;


--
-- Name: property_inference_features; Type: VIEW; Schema: fyp; Owner: -
--

CREATE VIEW fyp.property_inference_features AS
 SELECT g.property_id,
    r.subject_id,
    r.canonical_property_id,
    r.competitor_count_500m,
    r.competitor_count_1000m,
    r.cafe_count_500m,
    r.restaurant_count_500m,
    r.fast_food_count_500m,
    r.nearest_competitor_distance_m,
    r.bus_stops_500m_walk,
    r.rail_stations_1km_walk,
    r.nearest_transit_walk_m,
    r.nearest_major_road_m,
    r.road_length_density_500m_km_km2,
    r.building_footprint_density_500m,
    r.building_count_500m,
    r.parking_facilities_500m,
    r.nearest_parking_distance_m,
    r.district_income_median_myr,
    r.analysis_status,
    r.parking_status,
    r.reference_coverage,
    r.self_exclusion_status,
    r.feature_snapshot_at,
    r.inventory_snapshot_at,
    r.source_file,
    r.other_features,
    r.imported_at
   FROM (fyp.property_geospatial_features g
     CROSS JOIN LATERAL jsonb_to_record(g.pu_inference_snapshot) r(subject_id text, canonical_property_id text, competitor_count_500m integer, competitor_count_1000m integer, cafe_count_500m integer, restaurant_count_500m integer, fast_food_count_500m integer, nearest_competitor_distance_m numeric, bus_stops_500m_walk integer, rail_stations_1km_walk integer, nearest_transit_walk_m numeric, nearest_major_road_m numeric, road_length_density_500m_km_km2 numeric, building_footprint_density_500m numeric, building_count_500m integer, parking_facilities_500m integer, nearest_parking_distance_m numeric, district_income_median_myr numeric, analysis_status text, parking_status text, reference_coverage text, self_exclusion_status text, feature_snapshot_at date, inventory_snapshot_at timestamp with time zone, source_file text, other_features jsonb, imported_at timestamp with time zone))
  WHERE (g.pu_inference_snapshot IS NOT NULL);


--
-- Name: property_listing_sources; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_listing_sources (
    id bigint NOT NULL,
    property_id bigint NOT NULL,
    source_platform text NOT NULL,
    source_listing_id text,
    source_url text,
    source_availability text,
    source_observed_at timestamp with time zone,
    source_checked_at timestamp with time zone,
    usage_rights_note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: property_listing_sources_id_seq; Type: SEQUENCE; Schema: fyp; Owner: -
--

ALTER TABLE fyp.property_listing_sources ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME fyp.property_listing_sources_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: property_listing_verification; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_listing_verification (
    property_id bigint NOT NULL,
    reviewer_user_id uuid,
    verification_method text,
    evidence_reference text,
    review_notes text,
    reviewed_at timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: property_photos_id_seq; Type: SEQUENCE; Schema: fyp; Owner: -
--

CREATE SEQUENCE fyp.property_photos_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: property_photos_id_seq; Type: SEQUENCE OWNED BY; Schema: fyp; Owner: -
--

ALTER SEQUENCE fyp.property_photos_id_seq OWNED BY fyp.property_photos.id;


--
-- Name: property_subject_links; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_subject_links (
    property_id bigint NOT NULL,
    subject_id text,
    sitewise_property_id text,
    match_method text,
    match_evidence text,
    match_verified boolean DEFAULT false NOT NULL,
    linked_at timestamp with time zone DEFAULT now() NOT NULL,
    verified_at timestamp with time zone,
    CONSTRAINT verified_link_has_identifier CHECK (((NOT match_verified) OR (subject_id IS NOT NULL) OR (sitewise_property_id IS NOT NULL)))
);


--
-- Name: property_verification; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.property_verification (
    verification_id uuid NOT NULL,
    property_id bigint NOT NULL,
    listing_status character varying(32) NOT NULL,
    ownership_status character varying(32) NOT NULL,
    submitted_by uuid NOT NULL,
    reviewed_by uuid,
    publication_eligible boolean NOT NULL,
    latest_note character varying(2000),
    version integer NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL,
    CONSTRAINT ck_property_verification_listing_status CHECK (((listing_status)::text = ANY ((ARRAY['not_submitted'::character varying, 'pending'::character varying, 'under_review'::character varying, 'verified'::character varying, 'rejected'::character varying, 'information_requested'::character varying])::text[]))),
    CONSTRAINT ck_property_verification_ownership_status CHECK (((ownership_status)::text = ANY ((ARRAY['not_submitted'::character varying, 'pending'::character varying, 'under_review'::character varying, 'verified'::character varying, 'rejected'::character varying, 'information_requested'::character varying])::text[])))
);


--
-- Name: provider_verification; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.provider_verification (
    user_id uuid NOT NULL,
    provider_role text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    business_name text NOT NULL,
    contact_phone text NOT NULL,
    registration_no text,
    submission_note text,
    decision_note text,
    submitted_at timestamp with time zone,
    reviewed_at timestamp with time zone,
    reviewed_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_provider_verification_role CHECK ((provider_role = ANY (ARRAY['owner'::text, 'agent'::text]))),
    CONSTRAINT ck_provider_verification_status CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text])))
);


--
-- Name: recommendation_result; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.recommendation_result (
    result_id uuid NOT NULL,
    user_id uuid NOT NULL,
    property_id text NOT NULL,
    score numeric(8,5) NOT NULL,
    ranking integer,
    created_at timestamp with time zone NOT NULL,
    batch_id uuid,
    pu_association_score numeric(8,6),
    preference_match_score numeric(8,6),
    scoring_version character varying(64),
    model_name character varying(64),
    payload jsonb,
    shap jsonb
);


--
-- Name: rental_properties_id_seq; Type: SEQUENCE; Schema: fyp; Owner: -
--

CREATE SEQUENCE fyp.rental_properties_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: rental_properties_id_seq; Type: SEQUENCE OWNED BY; Schema: fyp; Owner: -
--

ALTER SEQUENCE fyp.rental_properties_id_seq OWNED BY fyp.rental_properties.id;


--
-- Name: research_catalogue_properties; Type: VIEW; Schema: fyp; Owner: -
--

CREATE VIEW fyp.research_catalogue_properties AS
 SELECT catalogue_id AS id,
    name AS title,
    address,
    city,
    state,
    postcode,
    rental_price AS rental_rm,
    size_sqft,
    latitude,
    longitude,
    property_type,
    catalogue_image_url AS image_url,
    catalogue_source_url AS source_url,
    catalogue_suitability_score AS suitability_score,
    catalogue_dataset_validation AS dataset_validation,
    catalogue_source_workbook AS source_workbook,
    catalogue_source_sheet AS source_sheet,
    catalogue_source_row AS source_row,
    catalogue_source_data AS source_data,
    catalogue_imported_at AS imported_at,
    id AS rental_property_id
   FROM fyp.rental_properties
  WHERE (catalogue_id IS NOT NULL);


--
-- Name: v_property_analysis; Type: VIEW; Schema: fyp; Owner: -
--

CREATE VIEW fyp.v_property_analysis AS
 SELECT p.id AS property_id,
    p.catalogue_id AS research_catalogue_id,
    p.name,
    p.address,
    p.city,
    p.state,
    p.property_type,
    p.rental_price,
    p.size_sqft,
    p.latitude,
    p.longitude,
    p.verification_status,
    p.is_published,
    (g.property_id IS NOT NULL) AS has_geospatial_row,
    g.population_500m AS current_population_500m,
    g.population_1km AS current_population_1km,
    g.competitor_count_500m AS current_competitor_count_500m,
    g.competitor_count_1km AS current_competitor_count_1km,
    g.demand_generator_count_500m AS current_demand_generator_count_500m,
    g.demand_generator_count_1km AS current_demand_generator_count_1km,
    g.last_calculated_at AS current_features_calculated_at,
    g.research_source_subject_id,
    g.research_source_imported_at,
    g.research_snapshot_at,
    g.research_snapshot,
    (g.research_snapshot #> '{subject_features,other_features}'::text[]) AS research_other_features,
    (g.research_snapshot #> '{subject_features,nearest_transit_walk_m}'::text[]) AS research_transit_walk_m,
    (g.research_snapshot #> '{subject_features,parking_facilities_500m}'::text[]) AS research_parking_500m,
    (g.research_snapshot #> '{subject_features,competitor_count_500m}'::text[]) AS research_competitors_500m,
    (g.research_snapshot #> '{subject_features,analysis_status}'::text[]) AS research_analysis_status,
    (g.research_snapshot #> '{demand_gen_features}'::text[]) AS research_demand_features,
    (g.research_snapshot #> '{population_features}'::text[]) AS research_population_features
   FROM (fyp.rental_properties p
     LEFT JOIN fyp.property_geospatial_features g ON ((g.property_id = p.id)));


--
-- Name: verification_audit; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.verification_audit (
    audit_id uuid NOT NULL,
    property_id bigint NOT NULL,
    verification_id uuid,
    verification_type character varying(16),
    previous_status character varying(32),
    new_status character varying(32),
    action character varying(60) NOT NULL,
    admin_user_id uuid,
    reason character varying(2000),
    created_at timestamp with time zone NOT NULL,
    actor_user_id uuid
);


--
-- Name: verification_document; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.verification_document (
    document_id uuid NOT NULL,
    verification_id uuid NOT NULL,
    property_id bigint NOT NULL,
    verification_type character varying(16) NOT NULL,
    document_type character varying(60) NOT NULL,
    original_filename character varying(255) NOT NULL,
    storage_key text NOT NULL,
    mime_type character varying(100) NOT NULL,
    file_size integer NOT NULL,
    uploaded_by uuid NOT NULL,
    uploaded_at timestamp without time zone NOT NULL,
    status character varying(20) NOT NULL,
    CONSTRAINT ck_verification_document_type CHECK (((verification_type)::text = ANY ((ARRAY['listing'::character varying, 'ownership'::character varying])::text[])))
);


--
-- Name: virtual_tour; Type: TABLE; Schema: fyp; Owner: -
--

CREATE TABLE fyp.virtual_tour (
    tour_id uuid NOT NULL,
    property_id integer NOT NULL,
    url character varying NOT NULL,
    status character varying(50) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: _b50; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features._b50 (
    source_record_type text,
    source_record_id text,
    g200 public.geometry,
    g500 public.geometry,
    g1000 public.geometry,
    g3000 public.geometry
);


--
-- Name: a_family; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.a_family (
    source_record_id text,
    nearest_bus_stop_walk_m numeric,
    nearest_bus_stop_walk_min numeric,
    nearest_rail_station_walk_m numeric,
    nearest_rail_station_walk_min numeric,
    nearest_transit_walk_m numeric,
    nearest_transit_walk_min numeric,
    bus_stops_500m_walk integer,
    bus_stops_1km_walk integer,
    rail_stations_1km_walk integer,
    transit_stops_500m_walk integer,
    transit_stops_1km_walk integer,
    nearest_transit_mode text,
    nearest_transit_name text
);


--
-- Name: a_family2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.a_family2 (
    source_record_id text,
    state text,
    snap_m double precision,
    comp_nodes integer,
    nearest_bus_stop_walk_m numeric,
    nearest_bus_stop_walk_min numeric,
    nearest_rail_station_walk_m numeric,
    nearest_rail_station_walk_min numeric,
    nearest_transit_walk_m numeric,
    nearest_transit_walk_min numeric,
    bus_stops_500m_walk integer,
    bus_stops_1km_walk integer,
    rail_stations_1km_walk integer,
    transit_stops_500m_walk integer,
    transit_stops_1km_walk integer,
    nearest_transit_mode text,
    nearest_transit_name text
);


--
-- Name: a_family_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.a_family_v2 (
    source_record_id text,
    state text,
    snap_m double precision,
    comp_nodes bigint,
    nearest_bus_stop_walk_m numeric,
    nearest_bus_stop_walk_min numeric,
    nearest_rail_station_walk_m numeric,
    nearest_rail_station_walk_min numeric,
    nearest_transit_walk_m numeric,
    nearest_transit_walk_min numeric,
    bus_stops_500m_walk integer,
    bus_stops_1km_walk integer,
    rail_stations_1km_walk integer,
    transit_stops_500m_walk integer,
    transit_stops_1km_walk integer,
    nearest_transit_mode text,
    nearest_transit_name text
);


--
-- Name: all_points; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.all_points (
    source_record_type text,
    source_record_id text,
    original_identifier text,
    latitude double precision,
    longitude double precision,
    state text,
    geom public.geometry(Point,4326)
);


--
-- Name: b_family; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.b_family (
    source_record_id text,
    weekday_transit_routes_500m_walk integer,
    weekday_transit_routes_1km_walk integer,
    weekday_departures_500m_walk_am integer,
    weekday_departures_500m_walk_pm integer,
    weekend_departures_500m_walk_am integer,
    nearest_stop_weekday_departures_am integer,
    nearest_stop_weekday_departures_pm integer,
    nearest_stop_median_headway_am_min numeric,
    transit_service_span_weekday_h numeric,
    transit_modes_reachable_500m integer
);


--
-- Name: b_family_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.b_family_v2 (
    source_record_id text,
    weekday_transit_routes_500m_walk integer,
    weekday_transit_routes_1km_walk integer,
    weekday_departures_500m_walk_am integer,
    weekday_departures_500m_walk_pm integer,
    weekend_departures_500m_walk_am integer,
    nearest_stop_weekday_departures_am integer,
    nearest_stop_weekday_departures_pm integer,
    nearest_stop_median_headway_am_min numeric,
    transit_service_span_weekday_h numeric,
    transit_modes_reachable_500m integer
);


--
-- Name: bufs; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.bufs (
    source_record_type text,
    source_record_id text,
    g200 public.geometry,
    g500 public.geometry,
    g1000 public.geometry,
    g3000 public.geometry
);


--
-- Name: building_support; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.building_support (
    source_record_type text NOT NULL,
    source_record_id text NOT NULL,
    open_buildings_count_500m bigint,
    open_buildings_count_1km bigint,
    building_footprint_area_500m_m2 double precision,
    building_footprint_area_1km_m2 double precision,
    open_buildings_mean_confidence_500m double precision,
    open_buildings_mean_confidence_1km double precision
);


--
-- Name: buildings_study; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.buildings_study (
    latitude double precision,
    longitude double precision,
    area_in_meters double precision,
    confidence double precision,
    geom public.geometry
);


--
-- Name: c_intersections; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.c_intersections (
    source_record_id text,
    road_intersection_count_500m integer
);


--
-- Name: c_intersections_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.c_intersections_v2 (
    source_record_id text,
    road_intersection_count_500m integer
);


--
-- Name: comp_size; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.comp_size (
    component bigint,
    n_nodes integer
);


--
-- Name: e_ped_junctions; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.e_ped_junctions (
    source_record_id text,
    ped_junctions_500 integer
);


--
-- Name: e_ped_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.e_ped_v2 (
    source_record_id text,
    ped_junctions_500 integer
);


--
-- Name: gtfs_active_services; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_active_services (
    feed text,
    service_id text,
    daytype text,
    ref_date date
);


--
-- Name: gtfs_active_trips; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_active_trips (
    trip_uid text,
    route_uid text,
    feed text,
    daytype text
);


--
-- Name: gtfs_calendar; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_calendar (
    feed text,
    service_id text,
    mon text,
    tue text,
    wed text,
    thu text,
    fri text,
    sat text,
    sun text,
    start text,
    "end" text
);


--
-- Name: gtfs_calendar_dates; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_calendar_dates (
    feed text,
    service_id text,
    date text,
    ex text
);


--
-- Name: gtfs_dep; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_dep (
    stop_uid text,
    trip_uid text,
    daytype text,
    route_uid text,
    dep_s integer
);


--
-- Name: gtfs_routes; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_routes (
    feed text,
    route_uid text NOT NULL,
    route_id text,
    short text,
    long text,
    type text
);


--
-- Name: gtfs_stop_modes; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_stop_modes (
    stop_uid text,
    feed text,
    name text,
    lat double precision,
    lon double precision,
    geom public.geometry(Point,4326),
    mode text,
    n_routes bigint
);


--
-- Name: gtfs_stop_routes; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_stop_routes (
    stop_uid text,
    route_uid text,
    feed text
);


--
-- Name: gtfs_stop_times; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_stop_times (
    feed text,
    trip_uid text,
    stop_uid text,
    dep text,
    seq integer
);


--
-- Name: gtfs_stops; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_stops (
    feed text,
    stop_uid text NOT NULL,
    stop_id text,
    name text,
    lat double precision,
    lon double precision,
    location_type text,
    parent text,
    geom public.geometry(Point,4326)
);


--
-- Name: gtfs_trips; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.gtfs_trips (
    feed text,
    trip_uid text NOT NULL,
    trip_id text,
    route_uid text,
    service_id text
);


--
-- Name: iso_edges; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.iso_edges (
    source_record_id text,
    id bigint,
    cost double precision,
    way public.geometry
);


--
-- Name: iso_poly; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.iso_poly (
    source_record_id text,
    g300 public.geometry,
    g600 public.geometry,
    g900 public.geometry
);


--
-- Name: iso_poly_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.iso_poly_v2 (
    source_record_id text,
    g300 public.geometry,
    g600 public.geometry,
    g900 public.geometry
);


--
-- Name: iso_pop; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.iso_pop (
    source_record_id text,
    wp10 double precision,
    wp15 double precision,
    ls10 double precision
);


--
-- Name: iso_pop_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.iso_pop_v2 (
    source_record_id text,
    wp10 double precision,
    wp15 double precision,
    ls10 double precision
);


--
-- Name: landscan_fix_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.landscan_fix_v2 (
    source_record_id text,
    ls10 double precision
);


--
-- Name: nearest_ext_routes_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.nearest_ext_routes_v2 (
    source_record_id text,
    mode text,
    name text,
    agg_cost double precision
);


--
-- Name: node_cost; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.node_cost (
    source_record_id text,
    node bigint,
    cost double precision
);


--
-- Name: osm_transit_density_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.osm_transit_density_v2 (
    source_record_id text,
    stops_500 integer,
    stops_1000 integer
);


--
-- Name: osm_transit_pts_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.osm_transit_pts_v2 (
    geom public.geometry(Point,4326),
    cat text
);


--
-- Name: ped_deg; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.ped_deg (
    node bigint,
    deg integer
);


--
-- Name: ped_junctions_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.ped_junctions_v2 (
    node bigint,
    geom public.geometry
);


--
-- Name: pilot; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.pilot (
    source_record_id text,
    lat double precision,
    lon double precision,
    state text,
    coord_status text,
    "precision" text,
    geom public.geometry(Point,4326),
    graph_node bigint,
    snap_m double precision
);


--
-- Name: pilot2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.pilot2 (
    source_record_id text,
    state text,
    geom public.geometry(Point,4326),
    wnode bigint,
    snap_m double precision,
    deg bigint
);


--
-- Name: pilot3; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.pilot3 (
    source_record_id text,
    state text,
    geom public.geometry(Point,4326),
    edge_id bigint,
    src_node bigint,
    tgt_node bigint,
    edge_snap_m double precision,
    d_start double precision,
    d_end double precision
);


--
-- Name: pilot3_reach; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.pilot3_reach (
    seq bigint,
    depth bigint,
    start_vid bigint,
    pred bigint,
    node bigint,
    edge bigint,
    cost double precision,
    agg_cost double precision
);


--
-- Name: pilot4; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.pilot4 (
    source_record_id text,
    state text,
    geom public.geometry(Point,4326),
    snap_m double precision,
    start_node bigint,
    deg integer
);


--
-- Name: pilot4_reach; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.pilot4_reach (
    seq bigint,
    depth bigint,
    start_vid bigint,
    pred bigint,
    node bigint,
    edge bigint,
    cost double precision,
    agg_cost double precision
);


--
-- Name: pilot_reach; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.pilot_reach (
    seq bigint,
    depth bigint,
    start_vid bigint,
    pred bigint,
    node bigint,
    edge bigint,
    cost double precision,
    agg_cost double precision
);


--
-- Name: points; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.points (
    source_record_type text,
    source_record_id text,
    original_identifier text,
    latitude double precision,
    longitude double precision,
    state text,
    geom public.geometry(Point,4326)
);


--
-- Name: pos_building; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.pos_building (
    record_id text,
    area_in_meters double precision,
    confidence double precision
);


--
-- Name: positives; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.positives (
    record_id text,
    business_name text,
    sample_class text,
    state text,
    lat double precision,
    lon double precision,
    geom public.geometry(Point,4326)
);


--
-- Name: prop_comp; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_comp (
    source_record_id text,
    component bigint,
    n integer
);


--
-- Name: prop_input; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_input (
    source_record_id text NOT NULL,
    lat double precision,
    lon double precision,
    state text,
    coord_status text,
    "precision" text,
    subtype text,
    geom public.geometry(Point,4326)
);


--
-- Name: prop_input_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_input_v2 (
    source_record_id text NOT NULL,
    excel_row integer,
    lat double precision,
    lon double precision,
    record_id text,
    state text,
    coord_status text,
    "precision" text,
    subtype text,
    geom public.geometry(Point,4326)
);


--
-- Name: prop_reach; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_reach (
    seq bigint,
    depth bigint,
    start_vid bigint,
    pred bigint,
    node bigint,
    edge bigint,
    cost double precision,
    agg_cost double precision
);


--
-- Name: prop_reach2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_reach2 (
    seq bigint,
    depth bigint,
    start_vid bigint,
    pred bigint,
    node bigint,
    edge bigint,
    cost double precision,
    agg_cost double precision
);


--
-- Name: prop_reach_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_reach_v2 (
    source_record_id text,
    node bigint,
    agg_cost double precision,
    geom public.geometry
);


--
-- Name: prop_snap; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_snap (
    source_record_id text,
    state text,
    geom public.geometry(Point,4326),
    start_node bigint,
    node_geom public.geometry,
    snap_m double precision
);


--
-- Name: prop_snap2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_snap2 (
    source_record_id text,
    state text,
    geom public.geometry(Point,4326),
    start_node bigint,
    node_geom public.geometry,
    snap_m double precision,
    component bigint,
    comp_nodes integer
);


--
-- Name: prop_snap_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_snap_v2 (
    source_record_id text,
    state text,
    geom public.geometry(Point,4326),
    start_node bigint,
    node_geom public.geometry,
    snap_m double precision,
    component bigint,
    comp_nodes bigint
);


--
-- Name: prop_stop; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.prop_stop (
    source_record_id text,
    stop_uid text,
    walk_m double precision
);


--
-- Name: property_population_spatial; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.property_population_spatial (
    source_record_type text NOT NULL,
    source_record_id text NOT NULL,
    original_identifier text,
    latitude double precision,
    longitude double precision,
    state text,
    gadm_state_code text,
    gadm_state_name text,
    gadm_admin2_code text,
    gadm_admin2_name text,
    dosm_district_key text,
    geography_match_status text,
    pop_ring_0_500m double precision,
    pop_ring_500_1km double precision,
    pop_ring_1km_3km double precision,
    pop_total_200m double precision,
    pop_total_1km double precision,
    pop_total_3km double precision,
    pop_density_km2 double precision,
    pop_density_500m_km2 double precision,
    pop_density_3km_km2 double precision,
    pop_core_share_500m_1km double precision,
    pop_growth_5yr double precision,
    ambient_population_1km double precision,
    ambient_to_resident_ratio_1km double precision,
    pop_age_0_14_1km double precision,
    pop_age_15_24_1km double precision,
    pop_age_25_34_1km double precision,
    pop_age_35_54_1km double precision,
    pop_age_55_64_1km double precision,
    pop_age_65plus_1km double precision,
    pct_age_20_34_1km double precision,
    pct_age_15_64_1km double precision,
    pct_age_18_35 double precision,
    residential_building_count_500m integer,
    residential_building_count_1km integer,
    residential_building_density_500m double precision,
    residential_floor_area_500m_m2 double precision,
    residential_landuse_share_500m_pct double precision,
    estimated_households_1km double precision,
    office_floor_area_500m_m2 double precision,
    schools_count_1km integer,
    malls_count_1km integer,
    dist_nearest_mall_m double precision,
    universities_count_1km integer,
    hospitals_count_1km integer,
    office_poi_count_500m integer,
    workplace_poi_density_1km double precision,
    population_source text,
    population_source_year integer,
    landscan_source_year integer,
    population_raster_coverage_pct double precision,
    population_quality_flag text,
    local_age_raster_status text,
    building_use_quality_flag text,
    source_snapshot_id text
);


--
-- Name: road_deg; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.road_deg (
    node bigint,
    deg integer
);


--
-- Name: road_junctions_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.road_junctions_v2 (
    node bigint,
    geom public.geometry
);


--
-- Name: road_metrics; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.road_metrics (
    source_record_id text,
    road_m_500 double precision,
    road_m_1000 double precision,
    major_m_1000 double precision,
    walk_m_500 double precision,
    walk_m_1000 double precision,
    nearest_major_m double precision
);


--
-- Name: road_metrics_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.road_metrics_v2 (
    source_record_id text,
    road_m_500 numeric,
    road_m_1000 numeric,
    major_m_1000 numeric,
    walk_m_500 numeric,
    walk_m_1000 numeric,
    nearest_major_m numeric
);


--
-- Name: roads_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.roads_v2 (
    osm_id bigint,
    highway text,
    way public.geometry(LineString,4326)
);


--
-- Name: stop_facility; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.stop_facility (
    source_record_id text,
    f_lat numeric,
    f_lon numeric,
    cat text,
    walk_m double precision,
    walk_min double precision,
    mode text,
    name text
);


--
-- Name: stop_facility2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.stop_facility2 (
    source_record_id text,
    f_lat numeric,
    f_lon numeric,
    cat text,
    walk_m double precision,
    walk_min double precision,
    mode text,
    name text
);


--
-- Name: stop_snap; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.stop_snap (
    stop_uid text,
    mode text,
    name text,
    geom public.geometry(Point,4326),
    n_routes bigint,
    node_id bigint,
    snap_m double precision
);


--
-- Name: study_area; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.study_area (
    geom public.geometry
);


--
-- Name: transit_density; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.transit_density (
    source_record_id text,
    stops_500 bigint,
    stops_1000 bigint,
    rail_500 bigint,
    rail_1000 bigint
);


--
-- Name: transit_density_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.transit_density_v2 (
    source_record_id text,
    stops_500 bigint,
    stops_1000 bigint,
    rail_500 bigint,
    rail_1000 bigint
);


--
-- Name: walk_deg; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.walk_deg (
    node_id bigint,
    deg integer
);


--
-- Name: walk_edges; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.walk_edges (
    osm_id bigint,
    source bigint,
    target bigint,
    highway text,
    layer text,
    bridge text,
    tunnel text,
    length_m double precision,
    speed_mps numeric,
    cost_s double precision,
    way public.geometry(LineString,4326),
    id bigint NOT NULL
);


--
-- Name: walk_edges_id_seq; Type: SEQUENCE; Schema: fyp_features; Owner: -
--

CREATE SEQUENCE fyp_features.walk_edges_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: walk_edges_id_seq; Type: SEQUENCE OWNED BY; Schema: fyp_features; Owner: -
--

ALTER SEQUENCE fyp_features.walk_edges_id_seq OWNED BY fyp_features.walk_edges.id;


--
-- Name: walk_nodes; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.walk_nodes (
    node_id bigint,
    x double precision,
    y double precision,
    layer text,
    bridge text,
    tunnel text,
    geom public.geometry
);


--
-- Name: walk_stop_pairs; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.walk_stop_pairs (
    source_record_id text,
    stop_uid text,
    mode text,
    name text,
    f_lat numeric,
    f_lon numeric,
    walk_m double precision,
    walk_min double precision
);


--
-- Name: walk_stop_pairs2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.walk_stop_pairs2 (
    source_record_id text,
    stop_uid text,
    mode text,
    name text,
    f_lat numeric,
    f_lon numeric,
    walk_m double precision,
    walk_min double precision
);


--
-- Name: walk_stop_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.walk_stop_v2 (
    source_record_id text,
    stop_uid text,
    mode text,
    name text,
    f_lat double precision,
    f_lon double precision,
    walk_m double precision,
    walk_s double precision
);


--
-- Name: walk_vertices; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.walk_vertices (
    node_id bigint,
    x double precision,
    y double precision,
    layer text,
    bridge text,
    tunnel text,
    geom public.geometry
);


--
-- Name: we_components; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.we_components (
    seq bigint,
    component bigint,
    node bigint
);


--
-- Name: we_edges; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.we_edges (
    id bigint NOT NULL,
    osm_id bigint,
    source bigint,
    target bigint,
    highway text,
    layer text,
    bridge text,
    tunnel text,
    oneway text,
    foot text,
    access text,
    length_m double precision,
    speed_mps double precision,
    cost_s double precision,
    way public.geometry(LineString,4326)
);


--
-- Name: we_edges_id_seq; Type: SEQUENCE; Schema: fyp_features; Owner: -
--

CREATE SEQUENCE fyp_features.we_edges_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: we_edges_id_seq; Type: SEQUENCE OWNED BY; Schema: fyp_features; Owner: -
--

ALTER SEQUENCE fyp_features.we_edges_id_seq OWNED BY fyp_features.we_edges.id;


--
-- Name: worldpop_fix_v2; Type: TABLE; Schema: fyp_features; Owner: -
--

CREATE TABLE fyp_features.worldpop_fix_v2 (
    source_record_id text,
    wp10 double precision,
    wp15 double precision
);


--
-- Name: building_density; Type: TABLE; Schema: mrf_2026_11_06; Owner: -
--

CREATE TABLE mrf_2026_11_06.building_density (
    subject_id text NOT NULL,
    sample_class text,
    state_dosm text,
    latitude double precision,
    longitude double precision,
    density_500m numeric,
    density_1000m numeric,
    building_count_500m integer,
    building_count_1000m integer,
    building_footprint_area_500m_m2 numeric,
    building_footprint_area_1000m_m2 numeric,
    buffer_area_500m_m2 numeric,
    buffer_area_1000m_m2 numeric,
    osm_footprints_1000m integer,
    open_buildings_footprints_1000m integer,
    naive_sum_area_1000m_m2 numeric,
    double_count_correction_1000m numeric,
    open_buildings_mean_confidence_1000m numeric,
    building_source text,
    building_coverage_status text,
    probe_footprints_2km integer,
    geometry_repaired boolean,
    computed_at_utc text,
    method text
);


--
-- Name: building_density_prior_comparison; Type: TABLE; Schema: mrf_2026_11_06; Owner: -
--

CREATE TABLE mrf_2026_11_06.building_density_prior_comparison (
    subject_id text NOT NULL,
    prior_count_500m integer,
    prior_count_1km integer,
    prior_area_500m_m2 numeric,
    prior_area_1km_m2 numeric,
    prior_mean_confidence_500m numeric,
    prior_density_500m numeric,
    prior_density_1km numeric,
    new_density_500m numeric,
    new_density_1km numeric,
    prior_area_1km_were_sum_or_union text
);


--
-- Name: gtfs_osm_reconciliation; Type: TABLE; Schema: mrf_2026_11_06; Owner: -
--

CREATE TABLE mrf_2026_11_06.gtfs_osm_reconciliation (
    feed text NOT NULL,
    gtfs_stop_id text NOT NULL,
    gtfs_name text,
    gtfs_geom public.geometry(Point,4326),
    osm_stop_uid text,
    osm_mode text,
    osm_name text,
    match_distance_m double precision,
    match_class text NOT NULL,
    canonical_identity text
);


--
-- Name: gtfs_service_check; Type: TABLE; Schema: mrf_2026_11_06; Owner: -
--

CREATE TABLE mrf_2026_11_06.gtfs_service_check (
    feed text NOT NULL,
    services_active_reference_week integer,
    calendar_rows integer,
    calendar_dates_rows integer,
    cached_sha256 text,
    fresh_sha256 text,
    changed_since_cache boolean,
    cached_bytes bigint,
    fresh_bytes bigint,
    fetched_at_utc text,
    files_present text[]
);


--
-- Name: gtfs_stops_current; Type: TABLE; Schema: mrf_2026_11_06; Owner: -
--

CREATE TABLE mrf_2026_11_06.gtfs_stops_current (
    feed text NOT NULL,
    stop_id text NOT NULL,
    stop_name text,
    stop_lat double precision,
    stop_lon double precision,
    location_type text,
    parent_station text,
    wheelchair_boarding text,
    geom public.geometry(Point,4326),
    fetched_at_utc text,
    source_sha256 text
);


--
-- Name: transportation_recovery; Type: TABLE; Schema: mrf_2026_11_06; Owner: -
--

CREATE TABLE mrf_2026_11_06.transportation_recovery (
    subject_id text NOT NULL,
    sample_class text NOT NULL,
    column_name text NOT NULL,
    csv_original text,
    recovered_value text,
    source_table text,
    status text NOT NULL,
    notes text
);


--
-- Name: walk_reverification; Type: TABLE; Schema: mrf_2026_11_06; Owner: -
--

CREATE TABLE mrf_2026_11_06.walk_reverification (
    subject_id text NOT NULL,
    sample_class text,
    reason text NOT NULL,
    snap_source text,
    start_node bigint,
    snap_m double precision,
    comp_nodes bigint,
    reach_nodes bigint,
    prod_bus500 integer,
    prod_bus1k integer,
    prod_rail1k integer,
    prod_tr500 integer,
    prod_tr1k integer,
    new_bus500 integer,
    new_bus1k integer,
    new_rail1k integer,
    new_tr500 integer,
    new_tr1k integer,
    new_nearest_bus_m double precision,
    new_nearest_rail_m double precision,
    new_nearest_transit_m double precision,
    gtfs_stops_within_1km_straight integer,
    gtfs_bus_stops_within_1km_straight integer,
    verdict text NOT NULL,
    notes text
);


--
-- Name: agg; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.agg (
    id text NOT NULL,
    cls text NOT NULL,
    radius integer NOT NULL,
    n_int integer,
    n_ctd integer,
    n_poly integer,
    n_node integer,
    n_levels integer,
    floor_int double precision,
    floor_ctd double precision,
    floor_wt double precision,
    fp_int double precision
);


--
-- Name: buf; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.buf (
    id text NOT NULL,
    geom public.geometry(Point,4326),
    b300 public.geometry,
    b500 public.geometry,
    b1000 public.geometry,
    b3000 public.geometry
);


--
-- Name: district; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.district (
    id text NOT NULL,
    district_code character varying(11),
    district_name character varying(22),
    state_name character varying(15)
);


--
-- Name: feat; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.feat (
    osm_id bigint,
    src text,
    cls_flags text,
    name text,
    fp_m2 double precision,
    floor_m2 double precision,
    levels numeric,
    levels_known integer,
    in_res boolean,
    in_off boolean,
    in_com boolean,
    in_sch boolean,
    in_uni boolean,
    way public.geometry,
    area_deg double precision,
    ctr public.geometry
);


--
-- Name: pop_disc; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.pop_disc (
    id text NOT NULL,
    r integer NOT NULL,
    pop_exact double precision,
    pop_core double precision,
    pop_touch double precision,
    n_px integer
);


--
-- Name: property_pass_locations; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.property_pass_locations (
    canonical_property_id text NOT NULL,
    latitude double precision,
    longitude double precision,
    state text,
    postcode text,
    geom public.geometry(Point,4326)
);


--
-- Name: final; Type: VIEW; Schema: popfeat; Owner: -
--

CREATE VIEW popfeat.final AS
 SELECT l.canonical_property_id,
    round((COALESCE(d5.pop_exact, (0)::double precision))::numeric, 2) AS a1_pop_ring_0_500m,
    round(((COALESCE(d10.pop_exact, (0)::double precision) - COALESCE(d5.pop_exact, (0)::double precision)))::numeric, 2) AS a2_pop_ring_500_1km,
    round(((COALESCE(d30.pop_exact, (0)::double precision) - COALESCE(d10.pop_exact, (0)::double precision)))::numeric, 2) AS a3_pop_ring_1km_3km,
    NULL::text AS a4_pop_growth_rate_5yr,
    round((COALESCE(res.floor_wt, (0)::double precision))::numeric, 1) AS a5_residential_floor_area_500m,
    round((COALESCE(off.floor_wt, (0)::double precision))::numeric, 1) AS a6_office_floor_area_500m,
    COALESCE(sch.n_int, 0) AS a7_schools_count_1km,
    COALESCE(uni.n_int, 0) AS a8_universities_count_3km,
    round((COALESCE(com.floor_wt, (0)::double precision))::numeric, 1) AS a9_commercial_floor_area_300m,
    d.district_code,
    d.district_name,
    d.state_name,
    l.state,
    l.postcode,
    (l.geom IS NULL) AS geom_missing,
    d5.pop_exact AS p500_exact,
    d5.pop_core AS p500_core,
    d5.pop_touch AS p500_touch,
    d5.n_px AS p500_px,
    d10.pop_exact AS p1000_exact,
    d10.pop_core AS p1000_core,
    d10.pop_touch AS p1000_touch,
    d10.n_px AS p1000_px,
    d30.pop_exact AS p3000_exact,
    d30.pop_core AS p3000_core,
    d30.pop_touch AS p3000_touch,
    d30.n_px AS p3000_px,
    COALESCE(res.n_int, 0) AS res_n_int,
    COALESCE(res.n_ctd, 0) AS res_n_ctd,
    COALESCE(res.n_levels, 0) AS res_lv,
    COALESCE(res.n_node, 0) AS res_node,
    res.floor_int AS res_floor_int,
    res.floor_ctd AS res_floor_ctd,
    res.floor_wt AS res_floor_wt,
    res.fp_int AS res_fp,
    COALESCE(off.n_int, 0) AS off_n_int,
    COALESCE(off.n_ctd, 0) AS off_n_ctd,
    COALESCE(off.n_levels, 0) AS off_lv,
    COALESCE(off.n_node, 0) AS off_node,
    off.floor_int AS off_floor_int,
    off.floor_ctd AS off_floor_ctd,
    COALESCE(com.n_int, 0) AS com_n_int,
    COALESCE(com.n_ctd, 0) AS com_n_ctd,
    COALESCE(com.n_levels, 0) AS com_lv,
    COALESCE(com.n_node, 0) AS com_node,
    com.floor_int AS com_floor_int,
    com.floor_ctd AS com_floor_ctd,
    com.fp_int AS com_fp,
    COALESCE(sch.n_int, 0) AS sch_n_int,
    COALESCE(sch.n_ctd, 0) AS sch_n_ctd,
    COALESCE(sch.n_node, 0) AS sch_node,
    sch.floor_ctd AS sch_floor,
    sch.fp_int AS sch_fp,
    COALESCE(uni.n_int, 0) AS uni_n_int,
    COALESCE(uni.n_ctd, 0) AS uni_n_ctd,
    COALESCE(uni.n_node, 0) AS uni_node,
    uni.floor_ctd AS uni_floor
   FROM (((((((((popfeat.property_pass_locations l
     LEFT JOIN popfeat.district d ON ((d.id = l.canonical_property_id)))
     LEFT JOIN popfeat.pop_disc d5 ON (((d5.id = l.canonical_property_id) AND (d5.r = 500))))
     LEFT JOIN popfeat.pop_disc d10 ON (((d10.id = l.canonical_property_id) AND (d10.r = 1000))))
     LEFT JOIN popfeat.pop_disc d30 ON (((d30.id = l.canonical_property_id) AND (d30.r = 3000))))
     LEFT JOIN popfeat.agg res ON (((res.id = l.canonical_property_id) AND (res.cls = 'RES'::text))))
     LEFT JOIN popfeat.agg off ON (((off.id = l.canonical_property_id) AND (off.cls = 'OFF'::text))))
     LEFT JOIN popfeat.agg com ON (((com.id = l.canonical_property_id) AND (com.cls = 'COM'::text))))
     LEFT JOIN popfeat.agg sch ON (((sch.id = l.canonical_property_id) AND (sch.cls = 'SCH'::text))))
     LEFT JOIN popfeat.agg uni ON (((uni.id = l.canonical_property_id) AND (uni.cls = 'UNI'::text))));


--
-- Name: in_study; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.in_study (
    osm_id bigint
);


--
-- Name: node_cands; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.node_cands (
    osm_id bigint,
    in_res boolean,
    in_off boolean,
    in_com boolean,
    in_sch boolean,
    in_uni boolean,
    way public.geometry
);


--
-- Name: node_dupes; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.node_dupes (
    osm_id bigint
);


--
-- Name: node_src; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.node_src (
    osm_id bigint,
    building text,
    amenity text,
    shop text,
    office text,
    name text,
    fp_m2 double precision,
    way public.geometry(Point,4326)
);


--
-- Name: pairs; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.pairs (
    id text,
    osm_id bigint,
    src text,
    in_res boolean,
    in_off boolean,
    in_com boolean,
    in_sch boolean,
    in_uni boolean,
    fp_m2 double precision,
    floor_m2 double precision,
    levels_known integer,
    floor_ok double precision,
    fp_ok double precision,
    a300 double precision,
    a500 double precision,
    a1000 double precision,
    a3000 double precision,
    c300 boolean,
    c500 boolean,
    c1000 boolean,
    c3000 boolean
);


--
-- Name: poly_cands; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.poly_cands (
    osm_id bigint,
    in_res boolean,
    in_off boolean,
    in_com boolean,
    in_sch boolean,
    in_uni boolean,
    way public.geometry
);


--
-- Name: poly_src; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.poly_src (
    osm_id bigint,
    building text,
    amenity text,
    shop text,
    office text,
    name text,
    fp_m2 double precision,
    way public.geometry(Geometry,4326)
);


--
-- Name: recheck_1000; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE UNLOGGED TABLE popfeat.recheck_1000 (
    id text,
    indep double precision
);


--
-- Name: recheck_3000; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE UNLOGGED TABLE popfeat.recheck_3000 (
    id text,
    indep double precision
);


--
-- Name: recheck_500; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE UNLOGGED TABLE popfeat.recheck_500 (
    id text,
    indep double precision
);


--
-- Name: study_rings; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.study_rings (
    g public.geometry(MultiPolygon,4326)
);


--
-- Name: tiles; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.tiles (
    env public.geometry,
    rast public.raster
);
ALTER TABLE ONLY popfeat.tiles ALTER COLUMN rast SET STORAGE EXTERNAL;


--
-- Name: tiles2; Type: TABLE; Schema: popfeat; Owner: -
--

CREATE TABLE popfeat.tiles2 (
    env public.geometry,
    rast public.raster
);
ALTER TABLE ONLY popfeat.tiles2 ALTER COLUMN rast SET STORAGE EXTERNAL;


--
-- Name: rd_schema_migrations; Type: TABLE; Schema: project1; Owner: -
--

CREATE TABLE project1.rd_schema_migrations (
    version text NOT NULL,
    migration_sha256 character varying(64) NOT NULL,
    receipt text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: routing_design_candidates; Type: TABLE; Schema: project1; Owner: -
--

CREATE TABLE project1.routing_design_candidates (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    call_id text NOT NULL,
    configuration_id text NOT NULL,
    candidate_id text NOT NULL,
    contract_version text NOT NULL,
    prompt_version text NOT NULL,
    prompt_fingerprint text NOT NULL,
    context_digest text NOT NULL,
    request_sha256 text NOT NULL,
    source text DEFAULT 'CLOUD_PROVIDER'::text NOT NULL,
    answer_origin text DEFAULT 'CLOUD_PROVIDER'::text NOT NULL,
    assessment_id uuid,
    assessment_revision integer,
    business_context_id text,
    objective_id text,
    question_id text,
    question_version text,
    decision text NOT NULL,
    payload jsonb NOT NULL,
    conditions jsonb DEFAULT '[]'::jsonb NOT NULL,
    logical_operator text DEFAULT 'ALL'::text NOT NULL,
    routing_effects jsonb DEFAULT '[]'::jsonb NOT NULL,
    presentation jsonb DEFAULT '{}'::jsonb NOT NULL,
    rule_fingerprint character varying(64) NOT NULL,
    validation_findings jsonb DEFAULT '[]'::jsonb NOT NULL,
    semantic_state text DEFAULT 'UNRESOLVED'::text NOT NULL,
    reference_rule_id text,
    reference_outcome text,
    reference_match boolean,
    status text DEFAULT 'CANDIDATE'::text NOT NULL,
    owner_review_required boolean DEFAULT true NOT NULL,
    scientifically_reviewed boolean DEFAULT false NOT NULL,
    reviewed_by text,
    reviewed_at timestamp with time zone,
    review_receipt text,
    adopted_by text,
    adopted_at timestamp with time zone,
    adoption_receipt text,
    publication_state text DEFAULT 'DISABLED'::text NOT NULL,
    fielding_state text DEFAULT 'DISABLED'::text NOT NULL,
    pretest_evidence jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT rd_candidates_abstain_not_adoptable_chk CHECK (((decision <> 'ABSTAIN_NEEDS_REVIEW'::text) OR (status <> 'ADOPTED'::text))),
    CONSTRAINT rd_candidates_adoption_binding_chk CHECK (((status <> 'ADOPTED'::text) OR ((assessment_id IS NOT NULL) AND (assessment_revision IS NOT NULL) AND (business_context_id IS NOT NULL) AND (objective_id IS NOT NULL) AND (question_id IS NOT NULL) AND (question_version IS NOT NULL)))),
    CONSTRAINT rd_candidates_adoption_evidence_chk CHECK ((((status <> 'ADOPTED'::text) AND (adopted_by IS NULL) AND (adopted_at IS NULL) AND (adoption_receipt IS NULL)) OR ((status = ANY (ARRAY['ADOPTED'::text, 'SUPERSEDED'::text, 'WITHDRAWN'::text, 'STALE'::text])) AND (adopted_by IS NOT NULL) AND (adopted_at IS NOT NULL) AND (adoption_receipt IS NOT NULL) AND (length(btrim(adoption_receipt)) >= 8)))),
    CONSTRAINT rd_candidates_decision_chk CHECK ((decision = ANY (ARRAY['PROPOSE'::text, 'ABSTAIN_NEEDS_REVIEW'::text]))),
    CONSTRAINT rd_candidates_fielding_disabled_chk CHECK ((fielding_state = 'DISABLED'::text)),
    CONSTRAINT rd_candidates_fingerprint_chk CHECK (((rule_fingerprint)::text ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT rd_candidates_publication_disabled_chk CHECK ((publication_state = 'DISABLED'::text)),
    CONSTRAINT rd_candidates_review_evidence_chk CHECK (((status <> ALL (ARRAY['UNDER_REVIEW'::text, 'ADOPTED'::text, 'REJECTED'::text])) OR ((reviewed_by IS NOT NULL) AND (reviewed_at IS NOT NULL) AND (review_receipt IS NOT NULL)))),
    CONSTRAINT rd_candidates_semantic_state_chk CHECK ((semantic_state = ANY (ARRAY['VALID'::text, 'UNRESOLVED'::text, 'INVALID'::text]))),
    CONSTRAINT rd_candidates_semantics_resolved_to_adopt_chk CHECK (((status <> 'ADOPTED'::text) OR (semantic_state = 'VALID'::text))),
    CONSTRAINT rd_candidates_status_chk CHECK ((status = ANY (ARRAY['CANDIDATE'::text, 'UNDER_REVIEW'::text, 'ADOPTED'::text, 'REJECTED'::text, 'WITHDRAWN'::text, 'SUPERSEDED'::text, 'STALE'::text])))
);


--
-- Name: TABLE routing_design_candidates; Type: COMMENT; Schema: project1; Owner: -
--

COMMENT ON TABLE project1.routing_design_candidates IS 'Admitted routing-design candidates from a synthetic evaluation. Not published, not fielded.';


--
-- Name: COLUMN routing_design_candidates.rule_fingerprint; Type: COMMENT; Schema: project1; Owner: -
--

COMMENT ON COLUMN project1.routing_design_candidates.rule_fingerprint IS 'sha256 over conditions, operator and effects. A change here means the rule means something different.';


--
-- Name: COLUMN routing_design_candidates.semantic_state; Type: COMMENT; Schema: project1; Owner: -
--

COMMENT ON COLUMN project1.routing_design_candidates.semantic_state IS 'VALID, UNRESOLVED (a finding that is not a disqualification) or INVALID (wrong construct or unclassified fact).';


--
-- Name: COLUMN routing_design_candidates.status; Type: COMMENT; Schema: project1; Owner: -
--

COMMENT ON COLUMN project1.routing_design_candidates.status IS 'Review lifecycle. CANDIDATE is the only status the harness may write; every later status requires a named principal.';


--
-- Name: routing_design_events; Type: TABLE; Schema: project1; Owner: -
--

CREATE TABLE project1.routing_design_events (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    candidate_id uuid NOT NULL,
    from_status text,
    to_status text NOT NULL,
    actor text NOT NULL,
    receipt text NOT NULL,
    detail jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT rd_events_from_status_chk CHECK (((from_status IS NULL) OR (from_status = ANY (ARRAY['CANDIDATE'::text, 'UNDER_REVIEW'::text, 'ADOPTED'::text, 'REJECTED'::text, 'WITHDRAWN'::text, 'SUPERSEDED'::text, 'STALE'::text])))),
    CONSTRAINT rd_events_to_status_chk CHECK ((to_status = ANY (ARRAY['CANDIDATE'::text, 'UNDER_REVIEW'::text, 'ADOPTED'::text, 'REJECTED'::text, 'WITHDRAWN'::text, 'SUPERSEDED'::text, 'STALE'::text])))
);


--
-- Name: TABLE routing_design_events; Type: COMMENT; Schema: project1; Owner: -
--

COMMENT ON TABLE project1.routing_design_events IS 'Append-only lifecycle history. The status column says where a candidate is; this says how it got there.';


--
-- Name: routing_design_rules; Type: TABLE; Schema: project1; Owner: -
--

CREATE TABLE project1.routing_design_rules (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    candidate_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    business_context_id text NOT NULL,
    objective_id text NOT NULL,
    question_id text NOT NULL,
    question_version text NOT NULL,
    stimulus_versions jsonb DEFAULT '{}'::jsonb NOT NULL,
    conditions jsonb NOT NULL,
    logical_operator text NOT NULL,
    effect text NOT NULL,
    measurement_implications text DEFAULT ''::text NOT NULL,
    binding_fingerprint character varying(64) NOT NULL,
    status text DEFAULT 'ACTIVE'::text NOT NULL,
    adopted_by text NOT NULL,
    adopted_at timestamp with time zone DEFAULT now() NOT NULL,
    adoption_receipt text NOT NULL,
    is_test_only boolean DEFAULT false NOT NULL,
    superseded_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT rd_rules_effect_chk CHECK ((effect = ANY (ARRAY['ADMIT'::text, 'WITHHOLD'::text]))),
    CONSTRAINT rd_rules_fingerprint_chk CHECK (((binding_fingerprint)::text ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT rd_rules_receipt_chk CHECK ((length(btrim(adoption_receipt)) >= 8)),
    CONSTRAINT rd_rules_status_chk CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'SUPERSEDED'::text, 'WITHDRAWN'::text, 'STALE'::text]))),
    CONSTRAINT rd_rules_superseded_chk CHECK (((status = 'SUPERSEDED'::text) = (superseded_by IS NOT NULL))),
    CONSTRAINT rd_rules_test_only_marker_chk CHECK ((is_test_only = (adoption_receipt ~~ 'TESTONLY-%'::text)))
);


--
-- Name: TABLE routing_design_rules; Type: COMMENT; Schema: project1; Owner: -
--

COMMENT ON TABLE project1.routing_design_rules IS 'Adopted routing rules, bound to an assessment revision and question version. Stale rules are never applied.';


--
-- Name: attempt_receipts; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.attempt_receipts (
    run_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    attempt_no integer NOT NULL,
    outcome text NOT NULL,
    output_digest text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    model_returned text,
    provider_response_status integer,
    CONSTRAINT attempt_receipts_outcome_check CHECK ((outcome = ANY (ARRAY['returned'::text, 'rejected'::text, 'unknown_outcome'::text]))),
    CONSTRAINT attempt_receipts_output_digest_check CHECK ((output_digest ~ '^[a-f0-9]{64}$'::text))
);

ALTER TABLE ONLY project1_ai.attempt_receipts FORCE ROW LEVEL SECURITY;


--
-- Name: attempts; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.attempts (
    run_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    attempt_no integer NOT NULL,
    stage text NOT NULL,
    prompt_version text NOT NULL,
    prompt_hash text NOT NULL,
    request_hash text NOT NULL,
    reserved_at timestamp with time zone DEFAULT now() NOT NULL,
    attempt_slot integer DEFAULT 1 NOT NULL,
    CONSTRAINT attempts_attempt_no_check CHECK (((attempt_no >= 1) AND (attempt_no <= 6))),
    CONSTRAINT attempts_attempt_slot_check CHECK (((attempt_slot >= 1) AND (attempt_slot <= 3))),
    CONSTRAINT attempts_prompt_hash_check CHECK ((prompt_hash ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT attempts_request_hash_check CHECK ((request_hash ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT attempts_stage_check CHECK ((stage = ANY (ARRAY['BDJ'::text, 'QJ'::text, 'QG'::text, 'EXPLANATION'::text, 'QG_EXPLANATION'::text])))
);

ALTER TABLE ONLY project1_ai.attempts FORCE ROW LEVEL SECURITY;


--
-- Name: bdj_authorization_consumptions; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_authorization_consumptions (
    authorization_id uuid NOT NULL,
    run_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    attempt_no integer NOT NULL,
    consumed_at timestamp with time zone DEFAULT now() NOT NULL,
    receipt text NOT NULL,
    CONSTRAINT bdj_authorization_consumptions_attempt_no_check CHECK ((attempt_no >= 1)),
    CONSTRAINT bdj_authorization_consumptions_receipt_check CHECK ((length(btrim(receipt)) > 0))
);

ALTER TABLE ONLY project1_ai.bdj_authorization_consumptions FORCE ROW LEVEL SECURITY;


--
-- Name: bdj_objective_dispositions; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_objective_dispositions (
    run_id uuid NOT NULL,
    attempt_no integer NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    disposition text NOT NULL,
    proposal_count integer DEFAULT 0 NOT NULL,
    withheld_count integer,
    duplicate_basis text,
    validation_detail text,
    detail jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT bdj_objective_dispositions_attempt_no_check CHECK (((attempt_no >= 1) AND (attempt_no <= 6))),
    CONSTRAINT bdj_objective_dispositions_basis_check CHECK (((duplicate_basis IS NULL) OR ((disposition = 'DUPLICATE_WITHHELD'::text) AND (duplicate_basis = ANY (ARRAY['TEXT'::text, 'CONSTRUCT'::text]))))),
    CONSTRAINT bdj_objective_dispositions_count_check CHECK (((disposition <> 'PERSISTED'::text) OR (proposal_count > 0))),
    CONSTRAINT bdj_objective_dispositions_disposition_check CHECK ((disposition = ANY (ARRAY['PERSISTED'::text, 'ZERO_RECOMMENDATION'::text, 'DUPLICATE_WITHHELD'::text, 'VALIDATION_REFUSED'::text, 'PERSISTENCE_FAILED'::text, 'PRE_DISPATCH_ABORT'::text]))),
    CONSTRAINT bdj_objective_dispositions_proposal_count_check CHECK ((proposal_count >= 0)),
    CONSTRAINT bdj_objective_dispositions_withheld_count_check CHECK (((withheld_count IS NULL) OR (withheld_count > 0)))
);


--
-- Name: bdj_raw_responses; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_raw_responses (
    result_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    encryption_alg text NOT NULL,
    key_id text NOT NULL,
    ciphertext bytea NOT NULL,
    plaintext_digest text NOT NULL,
    plaintext_bytes integer NOT NULL,
    retention_until timestamp with time zone NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT bdj_raw_responses_ciphertext_check CHECK ((octet_length(ciphertext) > 0)),
    CONSTRAINT bdj_raw_responses_encryption_alg_check CHECK ((encryption_alg = 'FERNET-AES128-CBC-HMAC-SHA256'::text)),
    CONSTRAINT bdj_raw_responses_key_id_check CHECK (((length(key_id) >= 1) AND (length(key_id) <= 64))),
    CONSTRAINT bdj_raw_responses_plaintext_bytes_check CHECK ((plaintext_bytes > 0)),
    CONSTRAINT bdj_raw_responses_plaintext_digest_check CHECK ((plaintext_digest ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT bdj_raw_responses_retention_forward CHECK ((retention_until > created_at))
);

ALTER TABLE ONLY project1_ai.bdj_raw_responses FORCE ROW LEVEL SECURITY;


--
-- Name: bdj_real_data_authorizations; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_real_data_authorizations (
    id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    source_fingerprint text NOT NULL,
    ruleset_version text NOT NULL,
    rules_sha256 text NOT NULL,
    prompt_sha256 text NOT NULL,
    authorized_by uuid NOT NULL,
    authorized_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    consumed_at timestamp with time zone,
    consumed_run_id uuid,
    receipt text NOT NULL,
    CONSTRAINT bdj_real_data_authorizations_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT bdj_real_data_authorizations_prompt_sha256_check CHECK ((prompt_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT bdj_real_data_authorizations_receipt_check CHECK ((length(btrim(receipt)) > 0)),
    CONSTRAINT bdj_real_data_authorizations_rules_sha256_check CHECK ((rules_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT bdj_real_data_authorizations_source_fingerprint_check CHECK ((source_fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT ck_bdj_real_auth_window CHECK ((expires_at > authorized_at))
);


--
-- Name: bdj_result_findings; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_result_findings (
    result_id uuid NOT NULL,
    finding_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    authority text NOT NULL,
    CONSTRAINT bdj_result_findings_authority_check CHECK ((authority = 'candidate'::text))
);

ALTER TABLE ONLY project1_ai.bdj_result_findings FORCE ROW LEVEL SECURITY;


--
-- Name: bdj_result_sources; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_result_sources (
    result_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    source_rank integer NOT NULL,
    source_id text NOT NULL,
    source_version text NOT NULL,
    source_fingerprint text,
    locator text,
    CONSTRAINT bdj_result_sources_locator_check CHECK (((locator IS NULL) OR ((length(locator) >= 1) AND (length(locator) <= 512)))),
    CONSTRAINT bdj_result_sources_locator_pointer_check CHECK (((locator IS NULL) OR (locator ~ '^(?:M2-(?:[0-9]{2}|O-0[12])|M2V1-(?:0[1-9]|1[01])|M2V2-(?:0[1-9]|1[0-9]))(@[^[:space:]]{1,128})?$'::text))),
    CONSTRAINT bdj_result_sources_source_fingerprint_check CHECK ((source_fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT bdj_result_sources_source_id_check CHECK (((length(source_id) >= 1) AND (length(source_id) <= 256))),
    CONSTRAINT bdj_result_sources_source_rank_check CHECK ((source_rank >= 1)),
    CONSTRAINT bdj_result_sources_source_version_check CHECK (((length(source_version) >= 1) AND (length(source_version) <= 128)))
);

ALTER TABLE ONLY project1_ai.bdj_result_sources FORCE ROW LEVEL SECURITY;


--
-- Name: bdj_result_validations; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_result_validations (
    result_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    check_no integer NOT NULL,
    check_code text NOT NULL,
    severity text NOT NULL,
    passed boolean NOT NULL,
    detail text,
    CONSTRAINT bdj_result_validations_check_code_check CHECK (((length(check_code) >= 1) AND (length(check_code) <= 64))),
    CONSTRAINT bdj_result_validations_check_no_check CHECK ((check_no >= 1)),
    CONSTRAINT bdj_result_validations_detail_check CHECK (((detail IS NULL) OR ((length(detail) >= 1) AND (length(detail) <= 1024)))),
    CONSTRAINT bdj_result_validations_severity_check CHECK ((severity = ANY (ARRAY['ERROR'::text, 'WARNING'::text, 'INFO'::text])))
);

ALTER TABLE ONLY project1_ai.bdj_result_validations FORCE ROW LEVEL SECURITY;


--
-- Name: bdj_results; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_results (
    result_id uuid DEFAULT gen_random_uuid() NOT NULL,
    run_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    attempt_no integer NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    source_fingerprint text NOT NULL,
    ruleset_version text NOT NULL,
    prompt_version text NOT NULL,
    model_requested text NOT NULL,
    model_returned text,
    execution_outcome text NOT NULL,
    output_digest text,
    result_schema_version text NOT NULL,
    result_payload jsonb,
    review_outcome text,
    validation_status text GENERATED ALWAYS AS (
CASE
    WHEN (review_outcome IS NULL) THEN 'not_validated'::text
    WHEN (review_outcome = 'rejected'::text) THEN 'invalid'::text
    ELSE 'valid'::text
END) STORED,
    finding_authority text NOT NULL,
    finding_count integer NOT NULL,
    review_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    execution_mode text NOT NULL,
    provider_dispatched boolean DEFAULT false NOT NULL,
    provider_response_status integer,
    CONSTRAINT bdj_results_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT bdj_results_attempt_no_check CHECK (((attempt_no >= 1) AND (attempt_no <= 6))),
    CONSTRAINT bdj_results_digest_matches_outcome CHECK (((execution_outcome = 'returned'::text) = (output_digest IS NOT NULL))),
    CONSTRAINT bdj_results_execution_outcome_check CHECK ((execution_outcome = ANY (ARRAY['returned'::text, 'rejected'::text, 'unknown_outcome'::text]))),
    CONSTRAINT bdj_results_finding_authority_check CHECK ((finding_authority = 'candidate_only'::text)),
    CONSTRAINT bdj_results_finding_count_check CHECK ((finding_count >= 0)),
    CONSTRAINT bdj_results_findings_require_review_check CHECK (((finding_count = 0) OR (review_outcome = ANY (ARRAY['reviewed'::text, 'stale'::text])))),
    CONSTRAINT bdj_results_model_requested_check CHECK (((length(model_requested) >= 1) AND (length(model_requested) <= 128))),
    CONSTRAINT bdj_results_model_returned_check CHECK (((model_returned IS NULL) OR ((length(model_returned) >= 1) AND (length(model_returned) <= 128)))),
    CONSTRAINT bdj_results_output_digest_check CHECK ((output_digest ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT bdj_results_payload_requires_valid CHECK (((validation_status = 'valid'::text) = (result_payload IS NOT NULL))),
    CONSTRAINT bdj_results_prompt_version_check CHECK (((length(prompt_version) >= 1) AND (length(prompt_version) <= 64))),
    CONSTRAINT bdj_results_result_schema_version_check CHECK (((length(result_schema_version) >= 1) AND (length(result_schema_version) <= 64))),
    CONSTRAINT bdj_results_returned_requires_review CHECK (((execution_outcome <> 'returned'::text) OR (review_outcome IS NOT NULL))),
    CONSTRAINT bdj_results_review_outcome_check CHECK (((review_outcome IS NULL) OR (review_outcome = ANY (ARRAY['reviewed'::text, 'rejected'::text, 'stale'::text])))),
    CONSTRAINT bdj_results_review_reason_check CHECK (((review_reason IS NULL) OR ((length(review_reason) >= 1) AND (length(review_reason) <= 512)))),
    CONSTRAINT bdj_results_review_requires_validation CHECK (((review_outcome <> 'reviewed'::text) OR (validation_status = 'valid'::text))),
    CONSTRAINT bdj_results_ruleset_version_check CHECK (((length(ruleset_version) >= 1) AND (length(ruleset_version) <= 64))),
    CONSTRAINT bdj_results_source_fingerprint_check CHECK ((source_fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT bdj_results_unreviewed_has_no_payload CHECK (((review_outcome IS NOT NULL) OR (result_payload IS NULL))),
    CONSTRAINT ck_bdj_execution_dispatch CHECK (((execution_mode = 'LIVE_PROVIDER_EXECUTION'::text) = provider_dispatched)),
    CONSTRAINT ck_bdj_execution_mode CHECK ((execution_mode = ANY (ARRAY['DETERMINISTIC_RULE_EVALUATION'::text, 'MOCKED_PROVIDER_TEST'::text, 'LIVE_PROVIDER_EXECUTION'::text]))),
    CONSTRAINT ck_bdj_execution_status CHECK (((provider_response_status IS NULL) OR ((provider_response_status >= 100) AND (provider_response_status <= 599))))
);

ALTER TABLE ONLY project1_ai.bdj_results FORCE ROW LEVEL SECURITY;


--
-- Name: bdj_validation_diagnostics; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.bdj_validation_diagnostics (
    result_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    check_no integer NOT NULL,
    ordinal integer NOT NULL,
    stage text NOT NULL,
    error_type text NOT NULL,
    field_path text,
    detail_code text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT bdj_validation_diagnostics_check_no_check CHECK (((check_no >= 1) AND (check_no <= 99))),
    CONSTRAINT bdj_validation_diagnostics_detail_code_check CHECK (((detail_code IS NULL) OR (detail_code ~ '^[A-Z][A-Z0-9_]{0,63}$'::text))),
    CONSTRAINT bdj_validation_diagnostics_error_type_check CHECK ((error_type ~ '^[A-Za-z][A-Za-z0-9_.:-]{0,63}$'::text)),
    CONSTRAINT bdj_validation_diagnostics_field_path_check CHECK (((field_path IS NULL) OR (field_path ~ '^[A-Za-z0-9_.\[\]-]{0,200}$'::text))),
    CONSTRAINT bdj_validation_diagnostics_ordinal_check CHECK (((ordinal >= 0) AND (ordinal < 200))),
    CONSTRAINT bdj_validation_diagnostics_stage_check CHECK ((stage = ANY (ARRAY['MODEL_OUTPUT'::text, 'GROUNDING'::text])))
);


--
-- Name: explanation_result_validations; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.explanation_result_validations (
    result_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    rule_id text NOT NULL,
    passed boolean NOT NULL,
    code text,
    detail text,
    CONSTRAINT explanation_result_validations_code_check CHECK (((code IS NULL) OR ((length(code) >= 1) AND (length(code) <= 64)))),
    CONSTRAINT explanation_result_validations_detail_check CHECK (((detail IS NULL) OR ((length(detail) >= 1) AND (length(detail) <= 512)))),
    CONSTRAINT explanation_result_validations_rule_id_check CHECK ((rule_id = ANY (ARRAY['V01'::text, 'V02'::text, 'V03'::text, 'V04'::text, 'V05'::text, 'V06'::text, 'V07'::text, 'V08'::text, 'V09'::text, 'V10'::text])))
);

ALTER TABLE ONLY project1_ai.explanation_result_validations FORCE ROW LEVEL SECURITY;


--
-- Name: explanation_results; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.explanation_results (
    result_id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    campaign_id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    question_id text,
    source_fingerprint text NOT NULL,
    context_id text NOT NULL,
    registry_version text NOT NULL,
    registry_sha256 text NOT NULL,
    ruleset_version text NOT NULL,
    task_mode text NOT NULL,
    execution_kind text NOT NULL,
    outcome text NOT NULL,
    run_id uuid,
    attempt_no integer,
    prompt_version text,
    prompt_sha256 text,
    request_sha256 text,
    model_requested text,
    model_returned text,
    validation_status text NOT NULL,
    rejection_code text,
    fallback_reason text,
    retry_authorized boolean DEFAULT false NOT NULL,
    headline text NOT NULL,
    observation_interpretation text NOT NULL,
    research_interpretation text NOT NULL,
    planning_implication text NOT NULL,
    limitations text NOT NULL,
    summary text NOT NULL,
    insufficient_evidence boolean NOT NULL,
    missing_evidence_references text[] DEFAULT '{}'::text[] NOT NULL,
    report_sections text[] DEFAULT '{}'::text[] NOT NULL,
    authority text NOT NULL,
    admitted boolean NOT NULL,
    stale_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT explanation_results_admitted_check CHECK ((admitted = false)),
    CONSTRAINT explanation_results_ai_names_its_run CHECK (((execution_kind <> 'AI_ATTEMPTED'::text) OR ((run_id IS NOT NULL) AND (attempt_no IS NOT NULL) AND (prompt_version IS NOT NULL)))),
    CONSTRAINT explanation_results_attempt_no_check CHECK (((attempt_no IS NULL) OR ((attempt_no >= 1) AND (attempt_no <= 6)))),
    CONSTRAINT explanation_results_authority_check CHECK ((authority = 'CANDIDATE_UNVERIFIED'::text)),
    CONSTRAINT explanation_results_context_id_check CHECK ((context_id ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT explanation_results_deterministic_has_no_run CHECK (((execution_kind <> 'DETERMINISTIC_ONLY'::text) OR ((run_id IS NULL) AND (attempt_no IS NULL) AND (prompt_version IS NULL)))),
    CONSTRAINT explanation_results_execution_kind_check CHECK ((execution_kind = ANY (ARRAY['DETERMINISTIC_ONLY'::text, 'AI_ATTEMPTED'::text]))),
    CONSTRAINT explanation_results_fallback_reason_check CHECK (((fallback_reason IS NULL) OR ((length(fallback_reason) >= 1) AND (length(fallback_reason) <= 256)))),
    CONSTRAINT explanation_results_headline_check CHECK (((length(headline) >= 1) AND (length(headline) <= 300))),
    CONSTRAINT explanation_results_invalid_names_a_reason CHECK (((validation_status <> 'invalid'::text) OR (rejection_code IS NOT NULL))),
    CONSTRAINT explanation_results_limitations_check CHECK (((length(limitations) >= 1) AND (length(limitations) <= 2000))),
    CONSTRAINT explanation_results_model_requested_check CHECK (((model_requested IS NULL) OR ((length(model_requested) >= 1) AND (length(model_requested) <= 128)))),
    CONSTRAINT explanation_results_model_returned_check CHECK (((model_returned IS NULL) OR ((length(model_returned) >= 1) AND (length(model_returned) <= 128)))),
    CONSTRAINT explanation_results_observation_interpretation_check CHECK (((length(observation_interpretation) >= 1) AND (length(observation_interpretation) <= 2000))),
    CONSTRAINT explanation_results_outcome_check CHECK ((outcome = ANY (ARRAY['DETERMINISTIC_ONLY'::text, 'AI_VALIDATED'::text, 'AI_REJECTED_FELL_BACK'::text, 'AI_UNAVAILABLE_FELL_BACK'::text, 'AI_OUTCOME_UNKNOWN'::text, 'HELD_INVALID_EVIDENCE'::text, 'HELD_UNSUPPORTED_RULE'::text, 'WITHHELD_ADMISSION'::text]))),
    CONSTRAINT explanation_results_planning_implication_check CHECK (((length(planning_implication) >= 1) AND (length(planning_implication) <= 2000))),
    CONSTRAINT explanation_results_prompt_sha256_check CHECK (((prompt_sha256 IS NULL) OR (prompt_sha256 ~ '^[a-f0-9]{64}$'::text))),
    CONSTRAINT explanation_results_prompt_version_check CHECK (((prompt_version IS NULL) OR ((length(prompt_version) >= 1) AND (length(prompt_version) <= 64)))),
    CONSTRAINT explanation_results_question_id_check CHECK (((question_id IS NULL) OR ((length(question_id) >= 1) AND (length(question_id) <= 16) AND (lower(question_id) !~~ 'v7:%'::text)) OR (question_id ~ '^v7:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'::text))),
    CONSTRAINT explanation_results_registry_sha256_check CHECK ((registry_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT explanation_results_registry_version_check CHECK (((length(registry_version) >= 1) AND (length(registry_version) <= 64))),
    CONSTRAINT explanation_results_rejection_code_check CHECK (((rejection_code IS NULL) OR ((length(rejection_code) >= 1) AND (length(rejection_code) <= 64)))),
    CONSTRAINT explanation_results_request_sha256_check CHECK (((request_sha256 IS NULL) OR (request_sha256 ~ '^[a-f0-9]{64}$'::text))),
    CONSTRAINT explanation_results_research_interpretation_check CHECK (((length(research_interpretation) >= 1) AND (length(research_interpretation) <= 2000))),
    CONSTRAINT explanation_results_ruleset_version_check CHECK (((length(ruleset_version) >= 1) AND (length(ruleset_version) <= 128))),
    CONSTRAINT explanation_results_source_fingerprint_check CHECK ((source_fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT explanation_results_stale_reason_check CHECK (((stale_reason IS NULL) OR ((length(stale_reason) >= 1) AND (length(stale_reason) <= 128)))),
    CONSTRAINT explanation_results_summary_check CHECK (((length(summary) >= 1) AND (length(summary) <= 2000))),
    CONSTRAINT explanation_results_task_mode_check CHECK ((task_mode = ANY (ARRAY['CLAIM_EXPLANATION'::text, 'REPORT_SYNTHESIS'::text]))),
    CONSTRAINT explanation_results_unknown_outcome_not_retryable CHECK (((outcome <> 'AI_OUTCOME_UNKNOWN'::text) OR (retry_authorized = false))),
    CONSTRAINT explanation_results_validation_status_check CHECK ((validation_status = ANY (ARRAY['not_validated'::text, 'valid'::text, 'invalid'::text])))
);

ALTER TABLE ONLY project1_ai.explanation_results FORCE ROW LEVEL SECURITY;


--
-- Name: finding_provenance; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.finding_provenance (
    finding_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    execution_mode text NOT NULL,
    run_id uuid,
    attempt_no integer,
    output_digest text,
    ruleset_version text NOT NULL,
    prompt_version text,
    model_requested text,
    model_returned text,
    authority text NOT NULL,
    source_fingerprint text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT finding_provenance_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT finding_provenance_attempt_no_check CHECK (((attempt_no >= 1) AND (attempt_no <= 6))),
    CONSTRAINT finding_provenance_authority_check CHECK ((authority = 'candidate'::text)),
    CONSTRAINT finding_provenance_check CHECK (((execution_mode = 'CLOUD'::text) = (run_id IS NOT NULL))),
    CONSTRAINT finding_provenance_execution_mode_check CHECK ((execution_mode = ANY (ARRAY['DETERMINISTIC'::text, 'CLOUD'::text]))),
    CONSTRAINT finding_provenance_output_digest_check CHECK ((output_digest ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT finding_provenance_ruleset_version_check CHECK (((length(ruleset_version) >= 1) AND (length(ruleset_version) <= 32))),
    CONSTRAINT finding_provenance_source_fingerprint_check CHECK ((source_fingerprint ~ '^[a-f0-9]{64}$'::text))
);

ALTER TABLE ONLY project1_ai.finding_provenance FORCE ROW LEVEL SECURITY;


--
-- Name: m2_objective_autogeneration; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.m2_objective_autogeneration (
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    source_fingerprint character varying NOT NULL,
    outcome text NOT NULL,
    withhold_reason text,
    proposal_count integer,
    claimed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_objective_autogeneration_outcome_ck CHECK ((outcome = ANY (ARRAY['CLAIMED'::text, 'DISPATCHED'::text, 'FAILED'::text])))
);


--
-- Name: qg_dispatch_outcomes; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.qg_dispatch_outcomes (
    outcome_id uuid DEFAULT gen_random_uuid() NOT NULL,
    run_id uuid NOT NULL,
    attempt_no integer NOT NULL,
    outcome text NOT NULL,
    refusal_code text,
    refusal_recoverable boolean,
    dispatch_no integer DEFAULT 1 NOT NULL,
    prompt_version text,
    prompt_fingerprint text,
    model_identity text,
    owner_user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT qg_dispatch_outcomes_dispatch_no_check CHECK ((dispatch_no >= 1)),
    CONSTRAINT qg_dispatch_outcomes_outcome_check CHECK ((outcome = ANY (ARRAY['VALIDATED'::text, 'ABSTENTION'::text, 'REFUSED'::text, 'PERSIST_FAILED'::text])))
);

ALTER TABLE ONLY project1_ai.qg_dispatch_outcomes FORCE ROW LEVEL SECURITY;


--
-- Name: qg_explanation_audit; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.qg_explanation_audit (
    audit_id uuid DEFAULT gen_random_uuid() NOT NULL,
    explanation_id text NOT NULL,
    idempotency_key character(64) NOT NULL,
    assessment_id uuid NOT NULL,
    candidate_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    candidate_revision integer,
    source_fingerprint character(64) NOT NULL,
    context_hash character(64),
    candidate_digest character(64),
    renderer_version text NOT NULL,
    prompt_version text,
    prompt_sha256 character(64),
    model_requested text,
    model_returned text,
    origin text NOT NULL,
    execution_kind text NOT NULL,
    validation_status text NOT NULL,
    validation_findings jsonb DEFAULT '[]'::jsonb NOT NULL,
    outcome text NOT NULL,
    refusal_code text,
    authority text DEFAULT 'NONE'::text NOT NULL,
    admitted boolean DEFAULT false NOT NULL,
    served boolean DEFAULT false NOT NULL,
    recorded_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT qg_explanation_audit_ai_needs_prompt CHECK (((origin <> 'AI_MODEL'::text) OR ((prompt_version IS NOT NULL) AND (prompt_sha256 IS NOT NULL)))),
    CONSTRAINT qg_explanation_audit_execution_kind CHECK ((execution_kind = ANY (ARRAY['DETERMINISTIC_ONLY'::text, 'AI_ATTEMPTED'::text]))),
    CONSTRAINT qg_explanation_audit_model_paired CHECK (((origin = 'AI_MODEL'::text) = (model_returned IS NOT NULL))),
    CONSTRAINT qg_explanation_audit_never_authoritative CHECK (((authority = 'NONE'::text) AND (admitted = false))),
    CONSTRAINT qg_explanation_audit_origin CHECK ((origin = ANY (ARRAY['DETERMINISTIC_TEMPLATE'::text, 'AI_MODEL'::text]))),
    CONSTRAINT qg_explanation_audit_outcome CHECK ((outcome = ANY (ARRAY['RENDERED'::text, 'WITHHELD'::text]))),
    CONSTRAINT qg_explanation_audit_refusal_paired CHECK (((outcome = 'WITHHELD'::text) = (refusal_code IS NOT NULL))),
    CONSTRAINT qg_explanation_audit_served_needs_rendered CHECK (((served = false) OR (outcome = 'RENDERED'::text))),
    CONSTRAINT qg_explanation_audit_validation_status CHECK ((validation_status = ANY (ARRAY['valid'::text, 'invalid'::text, 'not_validated'::text])))
);

ALTER TABLE ONLY project1_ai.qg_explanation_audit FORCE ROW LEVEL SECURITY;


--
-- Name: TABLE qg_explanation_audit; Type: COMMENT; Schema: project1_ai; Owner: -
--

COMMENT ON TABLE project1_ai.qg_explanation_audit IS 'Append-only audit of QG explanation generation and serving. Generated/served only: proof of display lives in qg_explanation_audit_events.';


--
-- Name: qg_explanation_audit_events; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.qg_explanation_audit_events (
    event_id uuid DEFAULT gen_random_uuid() NOT NULL,
    audit_id uuid NOT NULL,
    event_kind text NOT NULL,
    actor_user_id uuid NOT NULL,
    detail jsonb DEFAULT '{}'::jsonb NOT NULL,
    occurred_at timestamp with time zone DEFAULT now() NOT NULL,
    owner_user_id uuid NOT NULL,
    CONSTRAINT qg_explanation_event_actor_is_owner CHECK ((actor_user_id = owner_user_id)),
    CONSTRAINT qg_explanation_event_kind CHECK ((event_kind = ANY (ARRAY['DISPLAYED'::text, 'OWNER_REVIEWED'::text])))
);

ALTER TABLE ONLY project1_ai.qg_explanation_audit_events FORCE ROW LEVEL SECURITY;


--
-- Name: TABLE qg_explanation_audit_events; Type: COMMENT; Schema: project1_ai; Owner: -
--

COMMENT ON TABLE project1_ai.qg_explanation_audit_events IS 'Append-only proof that a person saw an explanation. DISPLAYED and OWNER_REVIEWED only; generation and serving are not events.';


--
-- Name: qg_explanation_view_state; Type: VIEW; Schema: project1_ai; Owner: -
--

CREATE VIEW project1_ai.qg_explanation_view_state AS
 SELECT a.audit_id,
    a.assessment_id,
    a.candidate_id,
    a.owner_user_id,
    a.outcome,
    a.recorded_at AS generated_at,
    a.served,
    (d.audit_id IS NOT NULL) AS displayed,
    d.occurred_at AS displayed_at,
    (r.audit_id IS NOT NULL) AS owner_reviewed,
    r.occurred_at AS owner_reviewed_at,
        CASE
            WHEN (d.audit_id IS NOT NULL) THEN 'VIEWED'::text
            WHEN a.served THEN 'SERVED_NOT_VIEWED'::text
            ELSE 'GENERATED_NOT_SERVED'::text
        END AS view_state
   FROM ((project1_ai.qg_explanation_audit a
     LEFT JOIN project1_ai.qg_explanation_audit_events d ON (((d.audit_id = a.audit_id) AND (d.event_kind = 'DISPLAYED'::text))))
     LEFT JOIN project1_ai.qg_explanation_audit_events r ON (((r.audit_id = a.audit_id) AND (r.event_kind = 'OWNER_REVIEWED'::text))));


--
-- Name: runs; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.runs (
    id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    source_fingerprint text NOT NULL,
    policy_fingerprint text NOT NULL,
    work_identity text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT runs_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT runs_policy_fingerprint_check CHECK ((policy_fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT runs_source_fingerprint_check CHECK ((source_fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT runs_work_identity_check CHECK ((work_identity ~ '^[a-f0-9]{64}$'::text))
);

ALTER TABLE ONLY project1_ai.runs FORCE ROW LEVEL SECURITY;


--
-- Name: schema_versions; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.schema_versions (
    version text NOT NULL,
    receipt text NOT NULL,
    applied_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: synthetic_trial_authority; Type: TABLE; Schema: project1_ai; Owner: -
--

CREATE TABLE project1_ai.synthetic_trial_authority (
    run_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    authorization_json jsonb NOT NULL
);


--
-- Name: _fnb_pts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public._fnb_pts (
    id bigint,
    geom public.geometry(Point,4326)
);


--
-- Name: _poi_bus; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public._poi_bus (
    osm_id bigint,
    way public.geometry(Point,4326)
);


--
-- Name: _wp_tiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public._wp_tiles (
    rid integer,
    rast public.raster,
    geom public.geometry
);


--
-- Name: address; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.address (
    address_id uuid NOT NULL,
    street character varying(255),
    city character varying(100),
    state character varying(100),
    zip character varying(20),
    country character varying(100),
    latitude double precision,
    longitude double precision
);


--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: assessment; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment (
    assessment_id uuid NOT NULL,
    user_id uuid NOT NULL,
    property_id character varying(64) NOT NULL,
    status character varying(20) NOT NULL,
    property_selected_at timestamp with time zone,
    requirements_saved_at timestamp with time zone,
    evidence_reviewed_at timestamp with time zone,
    explanation_reviewed_at timestamp with time zone,
    report_generated_at timestamp with time zone,
    requirements character varying,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: assessment_workflow_projection; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_workflow_projection (
    projection_id uuid DEFAULT gen_random_uuid() NOT NULL,
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    projection_sequence bigint NOT NULL,
    schema_version text DEFAULT 'workflow-overview/1'::text NOT NULL,
    source_fingerprint text NOT NULL,
    projection_data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT assessment_workflow_projection_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT assessment_workflow_projection_projection_sequence_check CHECK ((projection_sequence > 0)),
    CONSTRAINT assessment_workflow_projection_source_fingerprint_check CHECK ((length(source_fingerprint) = 64))
);


--
-- Name: combined_roads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.combined_roads (
    data_source text,
    original_id bigint,
    road_class_raw character varying,
    road_category text,
    length_m numeric,
    geom public.geometry
);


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
    CONSTRAINT cq_answer_revisions_state_check CHECK (((state)::text = ANY (ARRAY[('SKIPPED'::character varying)::text, ('REFUSED'::character varying)::text, ('ANSWERED_SUBSTANTIVE'::character varying)::text, ('ANSWERED_NON_SUBSTANTIVE'::character varying)::text])))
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
-- Name: cq_collection_state; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_collection_state (
    campaign_id uuid NOT NULL,
    respondent_target integer,
    lifecycle_state character varying(16) DEFAULT 'OPEN'::character varying NOT NULL,
    ended_at timestamp with time zone,
    end_reason character varying(200),
    ended_by_user_id uuid,
    state_revision integer DEFAULT 1 NOT NULL,
    last_request_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    evidence_cutoff timestamp with time zone,
    completion_policy character varying(32),
    in_progress_disposition character varying(32),
    target_at_closure integer,
    reached_at_closure integer,
    CONSTRAINT cq_collection_state_closure_record CHECK (((((lifecycle_state)::text = 'OPEN'::text) AND (evidence_cutoff IS NULL) AND (completion_policy IS NULL) AND (in_progress_disposition IS NULL) AND (target_at_closure IS NULL) AND (reached_at_closure IS NULL)) OR (((lifecycle_state)::text = 'ENDED'::text) AND (evidence_cutoff IS NOT NULL) AND (completion_policy IS NOT NULL) AND (in_progress_disposition IS NOT NULL) AND (reached_at_closure IS NOT NULL)))),
    CONSTRAINT cq_collection_state_disposition_check CHECK (((in_progress_disposition IS NULL) OR ((in_progress_disposition)::text = 'LEAVE_OPEN'::text))),
    CONSTRAINT cq_collection_state_end_shape CHECK (((((lifecycle_state)::text = 'OPEN'::text) AND (ended_at IS NULL) AND (end_reason IS NULL) AND (ended_by_user_id IS NULL)) OR (((lifecycle_state)::text = 'ENDED'::text) AND (ended_at IS NOT NULL)))),
    CONSTRAINT cq_collection_state_lifecycle_state_check CHECK (((lifecycle_state)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('ENDED'::character varying)::text]))),
    CONSTRAINT cq_collection_state_owner_reason_chk CHECK ((((completion_policy)::text IS DISTINCT FROM 'OWNER_DISCRETION'::text) OR ((end_reason IS NOT NULL) AND (btrim((end_reason)::text) <> ''::text)))),
    CONSTRAINT cq_collection_state_policy_check CHECK (((completion_policy IS NULL) OR ((completion_policy)::text = ANY (ARRAY[('TARGET_REACHED_ONLY'::character varying)::text, ('OWNER_DISCRETION'::character varying)::text])))),
    CONSTRAINT cq_collection_state_respondent_target_check CHECK (((respondent_target IS NULL) OR ((respondent_target >= 1) AND (respondent_target <= 9999)))),
    CONSTRAINT cq_collection_state_state_revision_check CHECK ((state_revision >= 1))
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
    CONSTRAINT cq_effective_answers_check CHECK ((((state)::text = ANY (ARRAY[('NOT_SHOWN'::character varying)::text, ('PENDING'::character varying)::text])) = (answer_event_id IS NULL))),
    CONSTRAINT cq_effective_answers_state_check CHECK (((state)::text = ANY (ARRAY[('PENDING'::character varying)::text, ('NOT_SHOWN'::character varying)::text, ('SKIPPED'::character varying)::text, ('REFUSED'::character varying)::text, ('ANSWERED_SUBSTANTIVE'::character varying)::text, ('ANSWERED_NON_SUBSTANTIVE'::character varying)::text])))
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
    CONSTRAINT cq_lifecycle_events_action_check CHECK (((action)::text = ANY (ARRAY[('PAUSE'::character varying)::text, ('RESUME'::character varying)::text])))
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
    CONSTRAINT cq_manifest_releases_source_class_check CHECK (((source_class)::text = ANY (ARRAY[('ADOPTED'::character varying)::text, ('CANDIDATE'::character varying)::text, ('SYNTHETIC_FIXTURE'::character varying)::text])))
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
-- Name: cq_publication_targets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_publication_targets (
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    respondent_target integer NOT NULL,
    last_request_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_publication_targets_respondent_target_check CHECK (((respondent_target >= 1) AND (respondent_target <= 9999)))
);


--
-- Name: TABLE cq_publication_targets; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.cq_publication_targets IS 'The respondent target configured before a campaign exists. Carried into cq_collection_state at publication, which then becomes authoritative.';


--
-- Name: COLUMN cq_publication_targets.respondent_target; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.cq_publication_targets.respondent_target IS 'Planning figure the entrepreneur chose. Never a count of responses received.';


--
-- Name: cq_question_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_question_assignments (
    release_id uuid NOT NULL,
    slot_id character varying(100) NOT NULL,
    question_id character varying(64) NOT NULL,
    question_version character varying(100) NOT NULL,
    bank_version character varying(100) NOT NULL,
    content_hash character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_question_assignments_question_id_check CHECK ((((question_id)::text ~ '^Q(0[1-9]|1[0-3])$'::text) OR ((question_id)::text ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'::text) OR ((question_id)::text ~ '^v7:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'::text)))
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
-- Name: cq_release_authority_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_release_authority_events (
    event_no bigint NOT NULL,
    event_id uuid NOT NULL,
    campaign_id uuid NOT NULL,
    release_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    manifest_hash text NOT NULL,
    scope text NOT NULL,
    action text NOT NULL,
    policy_json jsonb NOT NULL,
    policy_hash text NOT NULL,
    receipt text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_release_authority_events_action_check CHECK ((action = ANY (ARRAY['AUTHORIZE'::text, 'REVOKE'::text]))),
    CONSTRAINT cq_release_authority_events_manifest_hash_check CHECK ((manifest_hash ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT cq_release_authority_events_policy_hash_check CHECK ((policy_hash ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT cq_release_authority_events_policy_json_check CHECK ((jsonb_typeof(policy_json) = 'object'::text)),
    CONSTRAINT cq_release_authority_events_receipt_check CHECK (((length(TRIM(BOTH FROM receipt)) >= 8) AND (length(TRIM(BOTH FROM receipt)) <= 1000))),
    CONSTRAINT cq_release_authority_events_scope_check CHECK ((scope = ANY (ARRAY['FIELDING'::text, 'MEASUREMENT'::text, 'REPORT_MAPPING'::text])))
);

ALTER TABLE ONLY public.cq_release_authority_events FORCE ROW LEVEL SECURITY;


--
-- Name: cq_release_authority_events_event_no_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.cq_release_authority_events ALTER COLUMN event_no ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.cq_release_authority_events_event_no_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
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
    CONSTRAINT cq_session_controls_eligibility_check CHECK (((eligibility)::text = ANY (ARRAY[('UNRESOLVED'::character varying)::text, ('ELIGIBLE'::character varying)::text, ('INELIGIBLE'::character varying)::text]))),
    CONSTRAINT cq_session_controls_research_mode_check CHECK (((research_mode)::text = ANY (ARRAY[('COGNITIVE_PRETEST'::character varying)::text, ('CUSTOMER_DEMAND_SURVEY'::character varying)::text, ('DEVELOPER_PREVIEW'::character varying)::text]))),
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
    CONSTRAINT cq_sessions_state_check CHECK (((state)::text = ANY (ARRAY[('ACTIVE'::character varying)::text, ('SUBMITTED'::character varying)::text, ('WITHDRAWN'::character varying)::text])))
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
-- Name: cq_synthetic_cases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_synthetic_cases (
    session_id uuid NOT NULL,
    run_id uuid NOT NULL,
    case_key text NOT NULL,
    scenario text NOT NULL,
    source_json jsonb NOT NULL,
    source_sha256 character varying(64) NOT NULL,
    origin text DEFAULT 'SYNTHETIC_TEST'::text NOT NULL,
    real_reportable boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_synthetic_cases_origin_check CHECK ((origin = 'SYNTHETIC_TEST'::text)),
    CONSTRAINT cq_synthetic_cases_real_reportable_check CHECK ((NOT real_reportable)),
    CONSTRAINT cq_synthetic_cases_scenario_check CHECK ((scenario = ANY (ARRAY['NORMAL'::text, 'HYPOTHETICAL_SCREENOUT'::text, 'UNRESOLVED'::text])))
);

ALTER TABLE ONLY public.cq_synthetic_cases FORCE ROW LEVEL SECURITY;


--
-- Name: cq_synthetic_execution_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_synthetic_execution_events (
    id uuid NOT NULL,
    run_id uuid NOT NULL,
    session_id uuid NOT NULL,
    developer_user_id uuid NOT NULL,
    operation text NOT NULL,
    request_hash character varying(64) NOT NULL,
    revision integer NOT NULL,
    lifecycle_status text NOT NULL,
    snapshot_json jsonb NOT NULL,
    snapshot_sha256 character varying(64) NOT NULL,
    origin text DEFAULT 'SYNTHETIC_TEST'::text NOT NULL,
    real_reportable boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_synthetic_execution_events_lifecycle_status_check CHECK ((lifecycle_status = ANY (ARRAY['IN_PROGRESS'::text, 'PAUSED'::text, 'COMPLETED'::text, 'SCREENED_OUT'::text, 'WITHDRAWN'::text, 'UNRESOLVED'::text]))),
    CONSTRAINT cq_synthetic_execution_events_origin_check CHECK ((origin = 'SYNTHETIC_TEST'::text)),
    CONSTRAINT cq_synthetic_execution_events_real_reportable_check CHECK ((NOT real_reportable))
);

ALTER TABLE ONLY public.cq_synthetic_execution_events FORCE ROW LEVEL SECURITY;


--
-- Name: cq_synthetic_execution_grants; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_synthetic_execution_grants (
    run_id uuid NOT NULL,
    developer_user_id uuid NOT NULL,
    operator_receipt text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.cq_synthetic_execution_grants FORCE ROW LEVEL SECURITY;


--
-- Name: cq_synthetic_import_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_synthetic_import_records (
    run_id uuid NOT NULL,
    table_name text NOT NULL,
    source_key jsonb NOT NULL,
    source_key_hash character varying(64) NOT NULL,
    record_key jsonb NOT NULL,
    record_key_hash character varying(64) NOT NULL,
    source_sha256 character varying(64) NOT NULL,
    imported_sha256 character varying(64) NOT NULL,
    record_kind text DEFAULT 'PACKAGE'::text NOT NULL,
    origin text DEFAULT 'SYNTHETIC_TEST'::text NOT NULL,
    real_reportable boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_synthetic_import_records_origin_check CHECK ((origin = 'SYNTHETIC_TEST'::text)),
    CONSTRAINT cq_synthetic_import_records_real_reportable_check CHECK ((NOT real_reportable)),
    CONSTRAINT cq_synthetic_import_records_record_kind_check CHECK ((record_kind = ANY (ARRAY['PACKAGE'::text, 'DEVELOPER_ACTION'::text]))),
    CONSTRAINT cq_synthetic_import_records_table_name_check CHECK ((table_name = ANY (ARRAY['users'::text, 'm2_instrument_versions'::text, 'm2_assessments'::text, 'cq_bank_versions'::text, 'cq_manifest_releases'::text, 'cq_question_assignments'::text, 'cq_campaigns'::text, 'cq_participants'::text, 'cq_sessions'::text, 'cq_consent_events'::text, 'cq_stimulus_deliveries'::text, 'cq_routing_decisions'::text, 'cq_presentations'::text, 'cq_answer_revisions'::text, 'cq_effective_answers'::text, 'cq_submission_receipts'::text, 'cq_lifecycle_events'::text, 'cq_render_events'::text, 'cq_rejected_answer_events'::text, 'cq_session_controls'::text, 'ee01_measurement_snapshots'::text, 'ee01_source_units'::text, 'ee01_category_cells'::text, 'ee01_report_readbacks'::text])))
);

ALTER TABLE ONLY public.cq_synthetic_import_records FORCE ROW LEVEL SECURITY;


--
-- Name: cq_synthetic_import_retirements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_synthetic_import_retirements (
    run_id uuid NOT NULL,
    reason text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_synthetic_import_retirements_reason_check CHECK ((length(reason) > 0))
);

ALTER TABLE ONLY public.cq_synthetic_import_retirements FORCE ROW LEVEL SECURITY;


--
-- Name: cq_synthetic_import_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_synthetic_import_runs (
    run_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    package_sha256 character varying(64) NOT NULL,
    plan_sha256 character varying(64) NOT NULL,
    origin text DEFAULT 'SYNTHETIC_TEST'::text NOT NULL,
    effective_mode text DEFAULT 'DEVELOPER_PREVIEW'::text NOT NULL,
    consent_semantics text DEFAULT 'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT'::text NOT NULL,
    real_reportable boolean DEFAULT false NOT NULL,
    operator_receipt text NOT NULL,
    manifest_json jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_synthetic_import_runs_consent_semantics_check CHECK ((consent_semantics = 'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT'::text)),
    CONSTRAINT cq_synthetic_import_runs_effective_mode_check CHECK ((effective_mode = 'DEVELOPER_PREVIEW'::text)),
    CONSTRAINT cq_synthetic_import_runs_operator_receipt_check CHECK ((length(operator_receipt) > 0)),
    CONSTRAINT cq_synthetic_import_runs_origin_check CHECK ((origin = 'SYNTHETIC_TEST'::text)),
    CONSTRAINT cq_synthetic_import_runs_real_reportable_check CHECK ((NOT real_reportable))
);

ALTER TABLE ONLY public.cq_synthetic_import_runs FORCE ROW LEVEL SECURITY;


--
-- Name: cq_synthetic_preview_grants; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cq_synthetic_preview_grants (
    run_id uuid NOT NULL,
    developer_user_id uuid NOT NULL,
    principal_source text NOT NULL,
    profile_anchor_sha256 character varying(64) NOT NULL,
    may_pause_resume boolean DEFAULT false NOT NULL,
    operator_receipt text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cq_synthetic_preview_grants_principal_source_check CHECK ((principal_source = 'EXISTING_VERIFIED_APP_PROFILE'::text))
);

ALTER TABLE ONLY public.cq_synthetic_preview_grants FORCE ROW LEVEL SECURITY;


--
-- Name: dbg_comp; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dbg_comp (
    seq bigint,
    component bigint,
    node bigint
);


--
-- Name: district_age_population; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.district_age_population (
    state character varying(100) NOT NULL,
    district character varying(150) NOT NULL,
    date date NOT NULL,
    age character varying(30) NOT NULL,
    population_persons bigint NOT NULL,
    CONSTRAINT district_age_population_pop_check CHECK ((population_persons >= 0))
);


--
-- Name: TABLE district_age_population; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.district_age_population IS 'DOSM population by district x age group; unit: persons; source age labels preserved';


--
-- Name: district_population; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.district_population (
    state character varying(100) NOT NULL,
    district character varying(150) NOT NULL,
    date date NOT NULL,
    population_persons bigint NOT NULL,
    male_persons bigint,
    female_persons bigint,
    CONSTRAINT ck_district_population_sex CHECK ((((male_persons IS NULL) OR (male_persons >= 0)) AND ((female_persons IS NULL) OR (female_persons >= 0)))),
    CONSTRAINT district_population_pop_check CHECK ((population_persons >= 0))
);


--
-- Name: TABLE district_population; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.district_population IS 'DOSM population by district, study states, 2020-2026; unit: persons';


--
-- Name: COLUMN district_population.population_persons; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.district_population.population_persons IS 'persons (converted from thousands at source load; import as-is)';


--
-- Name: district_road_metrics; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.district_road_metrics (
    district_code character varying(11),
    district_name character varying(22),
    state_code character varying(10),
    area_km2 numeric,
    total_road_km numeric,
    highway_km numeric,
    primary_road_km numeric,
    secondary_road_km numeric,
    local_road_km numeric,
    road_density_km_per_km2 numeric,
    total_road_segments bigint
);


--
-- Name: diva_roads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.diva_roads (
    gid integer NOT NULL,
    med_descri character varying(254),
    rtt_descri character varying(254),
    f_code_des character varying(10),
    iso character varying(7),
    isocountry character varying(54),
    geom public.geometry(MultiLineString,4326)
);


--
-- Name: diva_roads_gid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.diva_roads_gid_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: diva_roads_gid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.diva_roads_gid_seq OWNED BY public.diva_roads.gid;


--
-- Name: dun_income; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dun_income (
    date date NOT NULL,
    state character varying(100) NOT NULL,
    parlimen character varying(150) NOT NULL,
    dun character varying(150) NOT NULL,
    income_median numeric(12,2),
    income_mean numeric(12,2),
    CONSTRAINT dun_income_mean_check CHECK (((income_mean IS NULL) OR (income_mean >= (0)::numeric))),
    CONSTRAINT dun_income_median_check CHECK (((income_median IS NULL) OR (income_median >= (0)::numeric)))
);


--
-- Name: TABLE dun_income; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.dun_income IS 'DOSM household income by state-assembly seat (DUN), RM/month; NOT a district statistic';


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
-- Name: gadm_country; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gadm_country (
    gid integer NOT NULL,
    gid_0 character varying(10),
    country character varying(10),
    geom public.geometry(MultiPolygon,4326)
);


--
-- Name: gadm_country_gid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gadm_country_gid_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gadm_country_gid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gadm_country_gid_seq OWNED BY public.gadm_country.gid;


--
-- Name: gadm_districts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gadm_districts (
    gid integer NOT NULL,
    gid_2 character varying(11),
    gid_0 character varying(10),
    country character varying(10),
    gid_1 character varying(10),
    name_1 character varying(15),
    nl_name_1 character varying(10),
    name_2 character varying(22),
    varname_2 character varying(16),
    nl_name_2 character varying(10),
    type_2 character varying(19),
    engtype_2 character varying(17),
    cc_2 character varying(10),
    hasc_2 character varying(10),
    geom public.geometry(MultiPolygon,4326)
);


--
-- Name: gadm_districts_gid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gadm_districts_gid_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gadm_districts_gid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gadm_districts_gid_seq OWNED BY public.gadm_districts.gid;


--
-- Name: gadm_states; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gadm_states (
    gid integer NOT NULL,
    gid_1 character varying(10),
    gid_0 character varying(10),
    country character varying(10),
    name_1 character varying(15),
    varname_1 character varying(32),
    nl_name_1 character varying(10),
    type_1 character varying(19),
    engtype_1 character varying(17),
    cc_1 character varying(10),
    hasc_1 character varying(10),
    iso_1 character varying(10),
    geom public.geometry(MultiPolygon,4326)
);


--
-- Name: gadm_states_gid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gadm_states_gid_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gadm_states_gid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gadm_states_gid_seq OWNED BY public.gadm_states.gid;


--
-- Name: hh_income_district; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hh_income_district (
    state character varying(100),
    district character varying(150),
    date date,
    income_mean numeric(12,2),
    income_median numeric(12,2),
    expenditure_mean numeric(12,2),
    gini numeric(6,4),
    poverty numeric(6,3),
    CONSTRAINT hh_income_district_expenditure_check CHECK (((expenditure_mean IS NULL) OR (expenditure_mean >= (0)::numeric))),
    CONSTRAINT hh_income_district_gini_check CHECK (((gini IS NULL) OR ((gini >= (0)::numeric) AND (gini <= (1)::numeric)))),
    CONSTRAINT hh_income_district_income_mean_check CHECK (((income_mean IS NULL) OR (income_mean >= (0)::numeric))),
    CONSTRAINT hh_income_district_income_median_check CHECK (((income_median IS NULL) OR (income_median >= (0)::numeric))),
    CONSTRAINT hh_income_district_poverty_check CHECK (((poverty IS NULL) OR ((poverty >= (0)::numeric) AND (poverty <= (100)::numeric))))
);


--
-- Name: TABLE hh_income_district; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.hh_income_district IS 'DOSM household income by district (RM/month) enriched with HIES expenditure/gini/poverty';


--
-- Name: COLUMN hh_income_district.expenditure_mean; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.hh_income_district.expenditure_mean IS 'mean monthly household expenditure, RM/month (HIES 2022/2024)';


--
-- Name: COLUMN hh_income_district.gini; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.hh_income_district.gini IS 'Gini coefficient, ratio 0-1 (HIES)';


--
-- Name: COLUMN hh_income_district.poverty; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.hh_income_district.poverty IS 'absolute poverty rate, percent 0-100 (HIES)';


--
-- Name: hh_income_parlimen; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hh_income_parlimen (
    date date,
    state character varying(100),
    parlimen character varying(150),
    income_median numeric(12,2),
    income_mean numeric(12,2)
);


--
-- Name: hies_malaysia_percentile; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hies_malaysia_percentile (
    date date,
    percentile character varying(20),
    variable character varying(100),
    income numeric(12,2)
);


--
-- Name: labor_force_statistics_district; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.labor_force_statistics_district (
    state text,
    district text,
    date date,
    lf double precision,
    lf_employed double precision,
    lf_unemployed double precision,
    lf_outside double precision,
    p_rate double precision,
    u_rate double precision,
    ep_ratio double precision,
    CONSTRAINT labor_force_statistics_district_counts_check CHECK ((((lf IS NULL) OR (lf >= (0)::double precision)) AND ((lf_employed IS NULL) OR (lf_employed >= (0)::double precision)) AND ((lf_unemployed IS NULL) OR (lf_unemployed >= (0)::double precision)) AND ((lf_outside IS NULL) OR (lf_outside >= (0)::double precision))))
);


--
-- Name: TABLE labor_force_statistics_district; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.labor_force_statistics_district IS 'DOSM Labour Force Survey by district; lf* in thousands of persons; rates in percent';


--
-- Name: landscan_2024; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.landscan_2024 (
    rid integer NOT NULL,
    rast public.raster,
    filename text,
    CONSTRAINT enforce_height_rast CHECK ((public.st_height(rast) = ANY (ARRAY[256, 96]))),
    CONSTRAINT enforce_nodata_values_rast CHECK ((public._raster_constraint_nodata_values(rast) = '{-2147483647.0000000000}'::numeric[])),
    CONSTRAINT enforce_num_bands_rast CHECK ((public.st_numbands(rast) = 1)),
    CONSTRAINT enforce_out_db_rast CHECK ((public._raster_constraint_out_db(rast) = '{f}'::boolean[])),
    CONSTRAINT enforce_pixel_types_rast CHECK ((public._raster_constraint_pixel_types(rast) = '{32BSI}'::text[])),
    CONSTRAINT enforce_same_alignment_rast CHECK (public.st_samealignment(rast, '010000000077220E111111813F77220E11111181BFACCF9488888842C0931DEFEEEE6E554000000000000000000000000000000000E610000001000100'::public.raster)),
    CONSTRAINT enforce_scalex_rast CHECK ((round((public.st_scalex(rast))::numeric, 10) = round(0.008333333333, 10))),
    CONSTRAINT enforce_scaley_rast CHECK ((round((public.st_scaley(rast))::numeric, 10) = round((- 0.008333333333), 10))),
    CONSTRAINT enforce_srid_rast CHECK ((public.st_srid(rast) = 4326)),
    CONSTRAINT enforce_width_rast CHECK ((public.st_width(rast) = ANY (ARRAY[256, 192])))
);


--
-- Name: landscan_2024_rid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.landscan_2024_rid_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: landscan_2024_rid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.landscan_2024_rid_seq OWNED BY public.landscan_2024.rid;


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
-- Name: m2_assessment_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_assessment_links (
    link_id uuid DEFAULT gen_random_uuid() NOT NULL,
    m2_assessment_id uuid NOT NULL,
    marketplace_assessment_id uuid NOT NULL,
    user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid NOT NULL,
    revoked_at timestamp with time zone,
    revoked_by uuid,
    revoke_reason text,
    CONSTRAINT ck_m2_link_distinct_ids CHECK ((m2_assessment_id <> marketplace_assessment_id)),
    CONSTRAINT ck_m2_link_revocation_state CHECK ((((revoked_at IS NULL) AND (revoked_by IS NULL) AND (revoke_reason IS NULL)) OR ((revoked_at IS NOT NULL) AND (revoked_by IS NOT NULL) AND (revoke_reason IS NOT NULL) AND (length(btrim(revoke_reason)) > 0))))
);

ALTER TABLE ONLY public.m2_assessment_links FORCE ROW LEVEL SECURITY;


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
-- Name: m2_bdj_objective_admissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_bdj_objective_admissions (
    admission_id uuid NOT NULL,
    proposal_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    confirmation_revision integer NOT NULL,
    source_fingerprint character(64) NOT NULL,
    context_packet_hash character(64) NOT NULL,
    actor_user_id uuid NOT NULL,
    decision character varying(24) NOT NULL,
    proposal_hash character(64) NOT NULL,
    request_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    objective_id character varying(8),
    policy_version character varying(64),
    policy_classification character varying(48),
    policy_disposition character varying(48),
    policy_resolution character varying(48),
    CONSTRAINT m2_bdj_objective_admissions_confirmation_revision_check CHECK ((confirmation_revision >= 0)),
    CONSTRAINT m2_bdj_objective_admissions_decision_check CHECK (((decision)::text = 'WORTH_RESEARCHING'::text)),
    CONSTRAINT m2_bdj_objective_admissions_objective_id_check CHECK (((objective_id IS NULL) OR ((objective_id)::text = ANY (ARRAY[('O1'::character varying)::text, ('O2'::character varying)::text, ('O3'::character varying)::text, ('O4'::character varying)::text, ('O5'::character varying)::text, ('O6'::character varying)::text])))),
    CONSTRAINT m2_bdj_objective_admissions_proposal_hash_check CHECK ((proposal_hash ~ '^[a-f0-9]{64}$'::text))
);


--
-- Name: m2_bdj_objective_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_bdj_objective_decisions (
    decision_id uuid NOT NULL,
    proposal_id uuid NOT NULL,
    decision character varying(16) NOT NULL,
    decided_by uuid NOT NULL,
    decided_at timestamp with time zone DEFAULT now() NOT NULL,
    source_fingerprint character(64) NOT NULL,
    confirmation_id uuid NOT NULL,
    context_packet_hash character(64) NOT NULL,
    note character varying(500),
    CONSTRAINT m2_bdj_objective_decisions_decision_check CHECK (((decision)::text = ANY (ARRAY[('APPROVED'::character varying)::text, ('REJECTED'::character varying)::text])))
);


--
-- Name: m2_bdj_objective_proposals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_bdj_objective_proposals (
    proposal_id uuid NOT NULL,
    evaluation_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    confirmation_revision integer NOT NULL,
    source_fingerprint character(64) NOT NULL,
    context_id character varying(64) NOT NULL,
    context_packet_hash character(64) NOT NULL,
    recommendation_status character varying(24) NOT NULL,
    problem_type character varying(48) NOT NULL,
    problem text,
    research_objective character varying(500) NOT NULL,
    reason character varying(1000) NOT NULL,
    evidence_limitation character varying(1000),
    source_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    contract_version character varying(64) NOT NULL,
    prompt_version character varying(64) NOT NULL,
    execution_mode character varying(16) NOT NULL,
    model_provider character varying(64),
    model_requested character varying(128),
    model_returned character varying(128),
    validation_status character varying(24) NOT NULL,
    review_state character varying(24) DEFAULT 'CANDIDATE'::character varying NOT NULL,
    owner_user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    run_id uuid,
    attempt_no integer,
    attempt_stage text GENERATED ALWAYS AS ('BDJ'::text) STORED,
    CONSTRAINT ck_proposal_most_has_source CHECK ((((recommendation_status)::text <> 'MOST_SUGGESTED'::text) OR (jsonb_array_length(source_refs) >= 1))),
    CONSTRAINT ck_proposal_refs_array CHECK ((jsonb_typeof(source_refs) = 'array'::text)),
    CONSTRAINT ck_proposal_review_state CHECK (((review_state)::text = ANY (ARRAY[('CANDIDATE'::character varying)::text, ('APPROVED'::character varying)::text, ('REJECTED'::character varying)::text, ('REVIEWED'::character varying)::text, ('WITHDRAWN'::character varying)::text]))),
    CONSTRAINT ck_proposal_suggested_has_no_problem CHECK ((((recommendation_status)::text <> 'SUGGESTED'::text) OR (problem IS NULL))),
    CONSTRAINT m2_bdj_objective_proposals_attempt_pair_chk CHECK (((run_id IS NULL) = (attempt_no IS NULL))),
    CONSTRAINT m2_bdj_objective_proposals_execution_mode_check CHECK (((execution_mode)::text = ANY (ARRAY[('LIVE'::character varying)::text, ('SIMULATED'::character varying)::text, ('DETERMINISTIC'::character varying)::text]))),
    CONSTRAINT m2_bdj_objective_proposals_problem_type_check CHECK (((problem_type)::text = ANY (ARRAY[('SOURCE_CONFIRMED_INFORMATION_GAP'::character varying)::text, ('EXPLORATORY_RESEARCH_NEED'::character varying)::text]))),
    CONSTRAINT m2_bdj_objective_proposals_recommendation_status_check CHECK (((recommendation_status)::text = ANY (ARRAY[('MOST_SUGGESTED'::character varying)::text, ('SUGGESTED'::character varying)::text]))),
    CONSTRAINT m2_bdj_objective_proposals_validation_status_check CHECK (((validation_status)::text = ANY (ARRAY[('VALID'::character varying)::text, ('REJECTED'::character varying)::text, ('NOT_VALIDATED'::character varying)::text])))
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
    CONSTRAINT m2_business_context_builds_status_check CHECK (((status)::text = ANY (ARRAY[('PENDING'::character varying)::text, ('HELD'::character varying)::text, ('PERSISTED'::character varying)::text, ('FAILED'::character varying)::text])))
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
-- Name: m2_candidate_owner_reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_candidate_owner_reviews (
    candidate_id uuid NOT NULL,
    reviewer_id uuid NOT NULL,
    decision text NOT NULL,
    rationale text NOT NULL,
    recorded_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_candidate_owner_reviews_decision_check CHECK ((decision = ANY (ARRAY['APPROVE_FOR_REVIEW'::text, 'REJECT'::text]))),
    CONSTRAINT m2_candidate_owner_reviews_rationale_check CHECK (((length(TRIM(BOTH FROM rationale)) >= 1) AND (length(TRIM(BOTH FROM rationale)) <= 1000)))
);


--
-- Name: m2_candidate_review_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_candidate_review_assignments (
    candidate_id uuid NOT NULL,
    reviewer_id uuid NOT NULL,
    authority_reference text NOT NULL,
    CONSTRAINT m2_candidate_review_assignments_authority_reference_check CHECK ((length(TRIM(BOTH FROM authority_reference)) > 0))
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
    CONSTRAINT m2_clarification_events_decision_check CHECK (((decision)::text = ANY (ARRAY[('KEEP_ORIGINAL'::character varying)::text, ('REVIEW_LATER'::character varying)::text]))),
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
-- Name: m2_measurement_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_measurement_decisions (
    decision_id uuid NOT NULL,
    measurement_id character varying(64) NOT NULL,
    measurement_version character varying(32) NOT NULL,
    decision character varying(16) NOT NULL,
    authority character varying(24) NOT NULL,
    actor_user_id uuid NOT NULL,
    scope character varying(16) NOT NULL,
    content_digest character(64) NOT NULL,
    rationale character varying(1000) NOT NULL,
    decided_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_measurement_decisions_authority_check CHECK (((authority)::text = ANY (ARRAY[('SCIENTIFIC_REVIEWER'::character varying)::text, ('OWNER_APPROVER'::character varying)::text]))),
    CONSTRAINT m2_measurement_decisions_content_digest_check CHECK ((content_digest ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_measurement_decisions_decision_check CHECK (((decision)::text = ANY (ARRAY[('APPROVE'::character varying)::text, ('REJECT'::character varying)::text, ('RETIRE'::character varying)::text]))),
    CONSTRAINT m2_measurement_decisions_rationale_check CHECK ((length(btrim((rationale)::text)) > 0)),
    CONSTRAINT m2_measurement_decisions_scope_check CHECK (((scope)::text = ANY (ARRAY[('SYNTHETIC_TEST'::character varying)::text, ('PRODUCTION'::character varying)::text])))
);


--
-- Name: m2_measurement_specs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_measurement_specs (
    measurement_id character varying(64) NOT NULL,
    measurement_version character varying(32) NOT NULL,
    objective_id character varying(8) NOT NULL,
    construct character varying(500) NOT NULL,
    population character varying(500) NOT NULL,
    status character varying(24) NOT NULL,
    response_format character varying(32) NOT NULL,
    allowed_parameter_names text[] DEFAULT '{}'::text[] NOT NULL,
    spec_json jsonb NOT NULL,
    content_digest character(64) NOT NULL,
    owner_user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_measurement_specs_construct_check CHECK ((length(btrim((construct)::text)) > 0)),
    CONSTRAINT m2_measurement_specs_content_digest_check CHECK ((content_digest ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_measurement_specs_objective_id_check CHECK (((objective_id)::text = ANY (ARRAY[('O1'::character varying)::text, ('O2'::character varying)::text, ('O3'::character varying)::text, ('O4'::character varying)::text, ('O5'::character varying)::text, ('O6'::character varying)::text]))),
    CONSTRAINT m2_measurement_specs_population_check CHECK ((length(btrim((population)::text)) > 0)),
    CONSTRAINT m2_measurement_specs_response_format_check CHECK (((response_format)::text = ANY (ARRAY[('SINGLE_CHOICE'::character varying)::text, ('BINARY_CHOICE'::character varying)::text, ('MULTIPLE_CHOICE'::character varying)::text, ('ORDERED_SCALE'::character varying)::text, ('NUMERIC_RANGE_OPTIONS'::character varying)::text]))),
    CONSTRAINT m2_measurement_specs_status_check CHECK (((status)::text = ANY (ARRAY[('DRAFT'::character varying)::text, ('CANDIDATE_REVIEW'::character varying)::text, ('APPROVED'::character varying)::text, ('RETIRED'::character varying)::text, ('SUPERSEDED'::character varying)::text])))
);


--
-- Name: m2_qg_active_question; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_active_question (
    selection_id uuid DEFAULT gen_random_uuid() NOT NULL,
    assessment_id uuid NOT NULL,
    objective_id character varying(128) NOT NULL,
    objective_kind character varying(64) NOT NULL,
    objective_decision_id uuid,
    candidate_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    context_id uuid NOT NULL,
    context_packet_hash character(64) NOT NULL,
    source_fingerprint character(64) NOT NULL,
    selected_by uuid NOT NULL,
    rationale character varying(1000) NOT NULL,
    supersedes uuid,
    recorded_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_qg_active_question_additional_identity CHECK (((objective_id)::text ~ '^proposal:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'::text)),
    CONSTRAINT m2_qg_active_question_context_hash_format CHECK ((context_packet_hash ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT m2_qg_active_question_fingerprint_format CHECK ((source_fingerprint ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT m2_qg_active_question_kind_check CHECK (((objective_kind)::text = 'ADDITIONAL_ASSESSMENT_OBJECTIVE'::text)),
    CONSTRAINT m2_qg_active_question_not_self_superseding CHECK (((supersedes IS NULL) OR (supersedes <> selection_id))),
    CONSTRAINT m2_qg_active_question_rationale_len CHECK (((char_length(btrim((rationale)::text)) >= 1) AND (char_length(btrim((rationale)::text)) <= 1000))),
    CONSTRAINT m2_qg_active_question_revision_check CHECK ((assessment_revision >= 0))
);


--
-- Name: m2_qg_active_question_current; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.m2_qg_active_question_current WITH (security_invoker='true') AS
 SELECT selection_id,
    assessment_id,
    objective_id,
    objective_kind,
    objective_decision_id,
    candidate_id,
    owner_user_id,
    confirmation_id,
    assessment_revision,
    context_id,
    context_packet_hash,
    source_fingerprint,
    selected_by,
    rationale,
    supersedes,
    recorded_at
   FROM public.m2_qg_active_question q
  WHERE (NOT (EXISTS ( SELECT 1
           FROM public.m2_qg_active_question s
          WHERE (s.supersedes = q.selection_id))));


--
-- Name: m2_qg_authorizations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_authorizations (
    authorization_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    source_fingerprint character(64) NOT NULL,
    context_id uuid NOT NULL,
    context_packet_hash character(64) NOT NULL,
    objective_id character varying(64) NOT NULL,
    objective_admission_id uuid,
    measurement_id character varying(64),
    measurement_version character varying(32),
    prompt_version text NOT NULL,
    prompt_sha256 character(64) NOT NULL,
    issued_by uuid NOT NULL,
    issued_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    consumed_at timestamp with time zone,
    consumed_candidate_id uuid,
    request_id uuid NOT NULL,
    purpose character varying(64) DEFAULT 'SYNTHETIC_QG_RESEARCH_EVALUATION'::character varying NOT NULL,
    scope character varying(64) DEFAULT 'QG_FIXED_OPTION_CANDIDATE'::character varying NOT NULL,
    consent_version character varying(64),
    consent_digest character(64),
    objective_decision_id uuid,
    objective_kind character varying(40),
    measurement_basis character varying(32),
    v7_consent_id uuid,
    restored_decision_id uuid,
    CONSTRAINT ck_qg_auth_expiry CHECK ((expires_at > issued_at)),
    CONSTRAINT m2_qg_authorizations_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT m2_qg_authorizations_authority_declared CHECK (((objective_decision_id IS NULL) OR ((objective_kind IS NOT NULL) AND (measurement_basis IS NOT NULL)))),
    CONSTRAINT m2_qg_authorizations_authority_present CHECK (((((restored_decision_id IS NULL) AND (((v7_consent_id IS NULL) AND ((objective_admission_id IS NOT NULL) OR (objective_decision_id IS NOT NULL))) OR ((v7_consent_id IS NOT NULL) AND (objective_admission_id IS NULL) AND (objective_decision_id IS NULL) AND (objective_kind IS NOT NULL) AND ((objective_kind)::text = 'MANDATORY_REGISTRY_OBJECTIVE'::text) AND (measurement_basis IS NOT NULL) AND ((measurement_basis)::text = ANY (ARRAY[('PROPOSED_NOT_CONFIRMED'::character varying)::text, ('APPROVED_SPECIFICATION'::character varying)::text])) AND ((objective_id)::text = ANY (ARRAY[('O01'::character varying)::text, ('O02'::character varying)::text, ('O03'::character varying)::text, ('O04'::character varying)::text, ('O05'::character varying)::text, ('O06'::character varying)::text])) AND (consent_version IS NOT NULL) AND (consent_digest IS NOT NULL)))) OR ((restored_decision_id IS NOT NULL) AND (v7_consent_id IS NOT NULL) AND (objective_admission_id IS NULL) AND (objective_decision_id IS NULL) AND ((objective_kind)::text = 'ADDITIONAL_ASSESSMENT_OBJECTIVE'::text) AND ((objective_id)::text ~ '^AO0[1-7]$'::text) AND ((measurement_basis)::text = ANY ((ARRAY['PROPOSED_NOT_CONFIRMED'::character varying, 'APPROVED_SPECIFICATION'::character varying])::text[])) AND ((consent_version)::text = ANY ((ARRAY['qg-v7-execution-consent/1'::character varying, 'qg-v7-execution-consent/2'::character varying])::text[])) AND (consent_digest IS NOT NULL))) IS TRUE)),
    CONSTRAINT m2_qg_authorizations_consent_digest_check CHECK (((consent_digest IS NULL) OR (consent_digest ~ '^[0-9a-f]{64}$'::text))),
    CONSTRAINT m2_qg_authorizations_consent_pair_check CHECK (((consent_version IS NULL) = (consent_digest IS NULL))),
    CONSTRAINT m2_qg_authorizations_context_packet_hash_check CHECK ((context_packet_hash ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_authorizations_measurement_basis_check CHECK (((measurement_basis IS NULL) OR ((measurement_id IS NOT NULL) = ((measurement_basis)::text = 'APPROVED_SPECIFICATION'::text)))),
    CONSTRAINT m2_qg_authorizations_objective_id_check CHECK ((length(btrim((objective_id)::text)) > 0)),
    CONSTRAINT m2_qg_authorizations_objective_kind_check CHECK (((objective_kind IS NULL) OR ((objective_kind)::text = ANY (ARRAY[('MANDATORY_REGISTRY_OBJECTIVE'::character varying)::text, ('ADDITIONAL_ASSESSMENT_OBJECTIVE'::character varying)::text])))),
    CONSTRAINT m2_qg_authorizations_prompt_sha256_check CHECK ((prompt_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_authorizations_purpose_check CHECK (((purpose)::text = 'SYNTHETIC_QG_RESEARCH_EVALUATION'::text)),
    CONSTRAINT m2_qg_authorizations_scope_check CHECK (((scope)::text = 'QG_FIXED_OPTION_CANDIDATE'::text)),
    CONSTRAINT m2_qg_authorizations_source_fingerprint_check CHECK ((source_fingerprint ~ '^[a-f0-9]{64}$'::text))
);


--
-- Name: m2_qg_candidate_reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_candidate_reviews (
    candidate_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    reviewer_id uuid NOT NULL,
    decision text,
    rationale text DEFAULT ''::text NOT NULL,
    expected_option_code text,
    context_hash character varying(64),
    recorded_at timestamp with time zone DEFAULT now() NOT NULL,
    expected_option_codes text[],
    CONSTRAINT m2_qg_candidate_reviews_context_hash_format CHECK (((context_hash IS NULL) OR ((context_hash)::text ~ '^[0-9a-f]{64}$'::text))),
    CONSTRAINT m2_qg_candidate_reviews_decision_check CHECK (((decision IS NULL) OR (decision = ANY (ARRAY['APPROVE_FOR_REVIEW'::text, 'REJECT'::text, 'REQUEST_REVISION'::text])))),
    CONSTRAINT m2_qg_candidate_reviews_expected_code_len CHECK (((expected_option_code IS NULL) OR ((char_length(expected_option_code) >= 1) AND (char_length(expected_option_code) <= 100)))),
    CONSTRAINT m2_qg_candidate_reviews_expected_codes_distinct CHECK (((expected_option_codes IS NULL) OR (cardinality(expected_option_codes) = public.m2_qg_distinct_count(expected_option_codes)))),
    CONSTRAINT m2_qg_candidate_reviews_expected_codes_no_blank CHECK (((expected_option_codes IS NULL) OR (NOT (''::text = ANY (expected_option_codes))))),
    CONSTRAINT m2_qg_candidate_reviews_expected_codes_shape CHECK (((expected_option_codes IS NULL) OR (cardinality(expected_option_codes) >= 1))),
    CONSTRAINT m2_qg_candidate_reviews_expected_codes_single CHECK (((expected_option_code IS NULL) OR (expected_option_codes IS NULL) OR (expected_option_code = expected_option_codes[1]))),
    CONSTRAINT m2_qg_candidate_reviews_rationale_len CHECK ((char_length(rationale) <= 1000))
);


--
-- Name: m2_qg_candidates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_candidates (
    candidate_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    source_fingerprint character(64) NOT NULL,
    context_id uuid NOT NULL,
    context_packet_hash character(64) NOT NULL,
    objective_id character varying(64) NOT NULL,
    objective_admission_id uuid,
    measurement_id character varying(64),
    measurement_version character varying(32),
    qg_authorization_id uuid NOT NULL,
    run_id uuid,
    attempt_no integer,
    prompt_version text NOT NULL,
    prompt_sha256 character(64) NOT NULL,
    request_sha256 character(64) NOT NULL,
    output_sha256 character(64) NOT NULL,
    execution_mode character varying(16) NOT NULL,
    model_provider character varying(64),
    model_requested character varying(64),
    model_returned character varying(64),
    response_format character varying(32) NOT NULL,
    candidate_state character varying(24) NOT NULL,
    structural_status character varying(24) NOT NULL,
    semantic_status character varying(24) NOT NULL,
    provenance_status character varying(24) NOT NULL,
    contract_version character varying(64) NOT NULL,
    adapter_version character varying(64) NOT NULL,
    candidate_json jsonb NOT NULL,
    owner_user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    objective_decision_id uuid,
    objective_kind character varying(40),
    measurement_basis character varying(32),
    CONSTRAINT m2_qg_candidates_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT m2_qg_candidates_authority_declared CHECK (((objective_decision_id IS NULL) OR ((objective_kind IS NOT NULL) AND (measurement_basis IS NOT NULL)))),
    CONSTRAINT m2_qg_candidates_authority_present CHECK (((objective_admission_id IS NOT NULL) OR (objective_decision_id IS NOT NULL))),
    CONSTRAINT m2_qg_candidates_candidate_state_check CHECK (((candidate_state)::text = ANY (ARRAY[('GENERATED'::character varying)::text, ('STRUCTURALLY_VALID'::character varying)::text, ('VALIDATED'::character varying)::text, ('INVALID'::character varying)::text, ('ABSTAINED'::character varying)::text, ('UNDER_REVIEW'::character varying)::text, ('APPROVED'::character varying)::text, ('REJECTED'::character varying)::text, ('SUPERSEDED'::character varying)::text]))),
    CONSTRAINT m2_qg_candidates_context_packet_hash_check CHECK ((context_packet_hash ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_candidates_execution_mode_check CHECK (((execution_mode)::text = ANY (ARRAY[('LIVE'::character varying)::text, ('SIMULATED'::character varying)::text, ('DETERMINISTIC'::character varying)::text]))),
    CONSTRAINT m2_qg_candidates_measurement_basis_check CHECK (((measurement_basis IS NULL) OR ((measurement_id IS NOT NULL) = ((measurement_basis)::text = 'APPROVED_SPECIFICATION'::text)))),
    CONSTRAINT m2_qg_candidates_objective_kind_check CHECK (((objective_kind IS NULL) OR ((objective_kind)::text = ANY (ARRAY[('MANDATORY_REGISTRY_OBJECTIVE'::character varying)::text, ('ADDITIONAL_ASSESSMENT_OBJECTIVE'::character varying)::text])))),
    CONSTRAINT m2_qg_candidates_output_sha256_check CHECK ((output_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_candidates_prompt_sha256_check CHECK ((prompt_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_candidates_request_sha256_check CHECK ((request_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_candidates_response_format_check CHECK (((response_format)::text = ANY (ARRAY[('SINGLE_CHOICE'::character varying)::text, ('BINARY_CHOICE'::character varying)::text, ('MULTIPLE_CHOICE'::character varying)::text, ('ORDERED_SCALE'::character varying)::text, ('NUMERIC_RANGE_OPTIONS'::character varying)::text]))),
    CONSTRAINT m2_qg_candidates_source_fingerprint_check CHECK ((source_fingerprint ~ '^[a-f0-9]{64}$'::text))
);


--
-- Name: m2_qg_consent_consumptions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_consent_consumptions (
    consent_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    authorization_id uuid NOT NULL,
    candidate_id uuid,
    consumed_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: m2_qg_consent_grants; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_consent_grants (
    consent_id uuid DEFAULT gen_random_uuid() NOT NULL,
    assessment_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    confirmation_id uuid NOT NULL,
    bcb_digest character varying(120) NOT NULL,
    objective_decision_id uuid NOT NULL,
    objective_kind character varying(40) NOT NULL,
    objective_id character varying(64) NOT NULL,
    owner_user_id uuid NOT NULL,
    purpose character varying(64) NOT NULL,
    scope character varying(64) NOT NULL,
    disclosure_purpose text NOT NULL,
    disclosure_scope jsonb NOT NULL,
    entire_context_packet boolean DEFAULT false NOT NULL,
    contract_version character varying(64) NOT NULL,
    provider character varying(32) NOT NULL,
    model character varying(120) NOT NULL,
    endpoint character varying(120) NOT NULL,
    prompt_version text NOT NULL,
    prompt_sha256 character(64) NOT NULL,
    max_attempts smallint DEFAULT 1 NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    granted_at timestamp with time zone DEFAULT now() NOT NULL,
    request_id character varying(120) NOT NULL,
    consent_digest character(64) NOT NULL,
    consent_block jsonb NOT NULL,
    revoked_at timestamp with time zone,
    revoked_reason character varying(200),
    CONSTRAINT m2_qg_consent_grants_attempts_check CHECK ((max_attempts = 1)),
    CONSTRAINT m2_qg_consent_grants_digest_check CHECK ((consent_digest ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT m2_qg_consent_grants_expiry_check CHECK ((expires_at > granted_at)),
    CONSTRAINT m2_qg_consent_grants_objective_kind_check CHECK (((objective_kind)::text = ANY (ARRAY[('MANDATORY_REGISTRY_OBJECTIVE'::character varying)::text, ('ADDITIONAL_ASSESSMENT_OBJECTIVE'::character varying)::text]))),
    CONSTRAINT m2_qg_consent_grants_prompt_sha_check CHECK ((prompt_sha256 ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT m2_qg_consent_grants_purpose_check CHECK (((purpose)::text = 'SYNTHETIC_QG_RESEARCH_EVALUATION'::text)),
    CONSTRAINT m2_qg_consent_grants_revocation_pair_check CHECK (((revoked_at IS NULL) = (revoked_reason IS NULL))),
    CONSTRAINT m2_qg_consent_grants_scope_check CHECK (((scope)::text = 'QG_FIXED_OPTION_CANDIDATE'::text)),
    CONSTRAINT m2_qg_consent_grants_scope_shape_check CHECK ((jsonb_typeof(disclosure_scope) = 'array'::text))
);


--
-- Name: m2_qg_live_question_revisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_live_question_revisions (
    revision_id uuid NOT NULL,
    parent_question_id uuid,
    child_question_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    parent_sha256 text NOT NULL,
    child_sha256 text NOT NULL,
    correction_kind text NOT NULL,
    rationale text NOT NULL,
    validation_json jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_qg_live_question_revisions_check CHECK ((parent_question_id <> child_question_id)),
    CONSTRAINT m2_qg_live_question_revisions_child_sha256_check CHECK ((child_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_live_question_revisions_correction_kind_check CHECK ((correction_kind = ANY (ARRAY['MEASUREMENT_INTERPRETATION'::text, 'DERIVED_DENOMINATOR'::text, 'CAPTURED_REVALIDATION'::text, 'DERIVED_ORDERING'::text]))),
    CONSTRAINT m2_qg_live_question_revisions_parent_sha256_check CHECK ((parent_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_live_question_revisions_rationale_check CHECK (((length(TRIM(BOTH FROM rationale)) >= 8) AND (length(TRIM(BOTH FROM rationale)) <= 1000)))
);

ALTER TABLE ONLY public.m2_qg_live_question_revisions FORCE ROW LEVEL SECURITY;


--
-- Name: m2_qg_recovery_exceptions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_recovery_exceptions (
    exception_id uuid DEFAULT gen_random_uuid() NOT NULL,
    assessment_id uuid NOT NULL,
    objective_id character varying(64) NOT NULL,
    objective_decision_id uuid NOT NULL,
    prior_authorization_id uuid NOT NULL,
    authorized_by uuid NOT NULL,
    authorized_at timestamp with time zone DEFAULT now() NOT NULL,
    reason text NOT NULL,
    max_additional_attempts integer DEFAULT 1 NOT NULL,
    revoked_at timestamp with time zone,
    revoked_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_qg_recovery_exception_revocation CHECK (((revoked_at IS NULL) = (revoked_reason IS NULL))),
    CONSTRAINT m2_qg_recovery_exceptions_max_additional_attempts_check CHECK ((max_additional_attempts = 1)),
    CONSTRAINT m2_qg_recovery_exceptions_objective_id_check CHECK ((length(btrim((objective_id)::text)) > 0)),
    CONSTRAINT m2_qg_recovery_exceptions_reason_check CHECK ((length(btrim(reason)) > 0))
);


--
-- Name: m2_qg_v7_execution_consents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_v7_execution_consents (
    consent_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    context_id uuid NOT NULL,
    context_packet_hash text NOT NULL,
    objective_id text NOT NULL,
    registry_authority_id text,
    input_sha256 text NOT NULL,
    prompt_version text NOT NULL,
    prompt_sha256 text NOT NULL,
    model text NOT NULL,
    endpoint text NOT NULL,
    quantity integer NOT NULL,
    manifest_sha256 text NOT NULL,
    consent_digest text NOT NULL,
    consent_block jsonb NOT NULL,
    request_id uuid NOT NULL,
    granted_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    consumed_at timestamp with time zone,
    revoked_at timestamp with time zone,
    restored_decision_id uuid,
    CONSTRAINT cp13b_consent_authority CHECK (((((objective_id ~ '^O0[1-6]$'::text) AND (registry_authority_id IS NOT NULL) AND (restored_decision_id IS NULL)) OR ((objective_id ~ '^AO0[1-7]$'::text) AND (registry_authority_id IS NULL) AND (restored_decision_id IS NOT NULL) AND (((consent_block -> 'call'::text) ->> 'measurement_intent_id'::text) ~
CASE
    WHEN (objective_id = ANY (ARRAY['AO01'::text, 'AO03'::text])) THEN (('^'::text || objective_id) || '-I0[1-4]$'::text)
    ELSE (('^'::text || objective_id) || '-I01$'::text)
END))) IS TRUE)),
    CONSTRAINT cp13b_consent_slot_binding CHECK (((((consent_block ->> 'contract_version'::text) = 'qg-v7-execution-consent/1'::text) OR (((consent_block ->> 'contract_version'::text) = 'qg-v7-execution-consent/2'::text) AND (jsonb_typeof(((consent_block -> 'call'::text) -> 'round'::text)) = 'number'::text) AND (((consent_block -> 'call'::text) ->> 'round'::text) ~ '^[0-2]$'::text) AND (jsonb_typeof(((consent_block -> 'call'::text) -> 'ordinal'::text)) = 'number'::text) AND (((consent_block -> 'call'::text) ->> 'ordinal'::text) ~ '^(0|[1-9][0-9]*)$'::text) AND (((consent_block -> 'call'::text) ->> 'purpose'::text) = ANY (ARRAY['VALIDATION'::text, 'EXPLORATION'::text])) AND ((consent_block -> 'round'::text) = ((consent_block -> 'call'::text) -> 'round'::text)) AND ((consent_block -> 'recovery_round'::text) = to_jsonb((((consent_block -> 'call'::text) -> 'round'::text) <> '0'::jsonb))) AND ((consent_block -> 'maximum_recovery_rounds'::text) = '2'::jsonb))) IS TRUE)),
    CONSTRAINT m2_qg_v7_execution_consents_assessment_revision_check CHECK ((assessment_revision >= 1)),
    CONSTRAINT m2_qg_v7_execution_consents_check CHECK ((expires_at > granted_at)),
    CONSTRAINT m2_qg_v7_execution_consents_check1 CHECK ((((consent_block ->> 'granted_by'::text) = (owner_user_id)::text) IS TRUE)),
    CONSTRAINT m2_qg_v7_execution_consents_check2 CHECK ((((consent_block ->> 'consent_digest'::text) = consent_digest) IS TRUE)),
    CONSTRAINT m2_qg_v7_execution_consents_check3 CHECK ((((consent_block ->> 'manifest_sha256'::text) = manifest_sha256) IS TRUE)),
    CONSTRAINT m2_qg_v7_execution_consents_check4 CHECK ((((consent_block -> 'call'::text) = ((jsonb_build_object('assessment_id', (assessment_id)::text, 'confirmation_id', (confirmation_id)::text, 'revision', assessment_revision, 'context_id', (context_id)::text, 'bcb_fingerprint', context_packet_hash, 'objective_id', objective_id, 'registry_authority_id', registry_authority_id, 'input_sha256', input_sha256, 'prompt_version', prompt_version, 'prompt_sha256', prompt_sha256, 'model', model, 'endpoint', endpoint, 'quantity', quantity) ||
CASE
    WHEN (restored_decision_id IS NULL) THEN '{}'::jsonb
    ELSE jsonb_build_object('restored_decision_id', (restored_decision_id)::text, 'measurement_intent_id', ((consent_block -> 'call'::text) ->> 'measurement_intent_id'::text))
END) ||
CASE
    WHEN ((consent_block ->> 'contract_version'::text) = 'qg-v7-execution-consent/2'::text) THEN jsonb_build_object('round', ((consent_block -> 'call'::text) -> 'round'::text), 'purpose', ((consent_block -> 'call'::text) -> 'purpose'::text), 'ordinal', ((consent_block -> 'call'::text) -> 'ordinal'::text))
    ELSE '{}'::jsonb
END)) IS TRUE)),
    CONSTRAINT m2_qg_v7_execution_consents_consent_block_check CHECK ((jsonb_typeof(consent_block) = 'object'::text)),
    CONSTRAINT m2_qg_v7_execution_consents_consent_block_check1 CHECK ((((consent_block @> '{"granted": true, "max_attempts": 1, "automatic_retries": false}'::jsonb) AND ((consent_block ->> 'contract_version'::text) = ANY (ARRAY['qg-v7-execution-consent/1'::text, 'qg-v7-execution-consent/2'::text]))) IS TRUE)),
    CONSTRAINT m2_qg_v7_execution_consents_consent_digest_check CHECK ((consent_digest ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_execution_consents_context_packet_hash_check CHECK ((context_packet_hash ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_execution_consents_input_sha256_check CHECK ((input_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_execution_consents_manifest_sha256_check CHECK ((manifest_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_execution_consents_objective_id_check CHECK ((objective_id ~ '^(O0[1-6]|AO0[1-7])$'::text)),
    CONSTRAINT m2_qg_v7_execution_consents_prompt_sha256_check CHECK ((prompt_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_execution_consents_quantity_check CHECK (((quantity >= 1) AND (quantity <= 20))),
    CONSTRAINT m2_qg_v7_execution_consents_registry_authority_id_check CHECK ((registry_authority_id ~ '^[a-f0-9]{64}$'::text))
);

ALTER TABLE ONLY public.m2_qg_v7_execution_consents FORCE ROW LEVEL SECURITY;


--
-- Name: m2_qg_v7_pool_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_v7_pool_decisions (
    event_no bigint NOT NULL,
    event_id uuid NOT NULL,
    question_row_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    context_packet_hash text NOT NULL,
    question_sha256 text NOT NULL,
    action text NOT NULL,
    expected_option_codes jsonb NOT NULL,
    rationale text NOT NULL,
    recorded_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_qg_v7_pool_decisions_action_check CHECK ((action = ANY (ARRAY['SELECT'::text, 'CONFIRM'::text, 'DESELECT'::text]))),
    CONSTRAINT m2_qg_v7_pool_decisions_expected_option_codes_check CHECK ((jsonb_typeof(expected_option_codes) = 'array'::text)),
    CONSTRAINT m2_qg_v7_pool_decisions_rationale_check CHECK ((length(TRIM(BOTH FROM rationale)) > 0))
);

ALTER TABLE ONLY public.m2_qg_v7_pool_decisions FORCE ROW LEVEL SECURITY;


--
-- Name: m2_qg_v7_pool_decisions_event_no_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_v7_pool_decisions ALTER COLUMN event_no ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.m2_qg_v7_pool_decisions_event_no_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: m2_qg_v7_questions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_v7_questions (
    question_row_id uuid NOT NULL,
    run_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    objective_id text NOT NULL,
    temp_key text NOT NULL,
    question_sha256 character(64) NOT NULL,
    question_json jsonb NOT NULL,
    state text DEFAULT 'UNDER_REVIEW'::text NOT NULL,
    decided_by uuid,
    decided_at timestamp with time zone,
    decision_note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_qg_v7_questions_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT m2_qg_v7_questions_decision_complete CHECK ((((state = 'UNDER_REVIEW'::text) AND (decided_by IS NULL) AND (decided_at IS NULL)) OR ((state <> 'UNDER_REVIEW'::text) AND (decided_by IS NOT NULL) AND (decided_at IS NOT NULL)))),
    CONSTRAINT m2_qg_v7_questions_objective_id_check CHECK ((objective_id ~ '^(O0[1-6]|AO0[1-7])$'::text)),
    CONSTRAINT m2_qg_v7_questions_question_sha256_check CHECK ((question_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_questions_state_check CHECK ((state = ANY (ARRAY['UNDER_REVIEW'::text, 'APPROVED'::text, 'REJECTED'::text]))),
    CONSTRAINT m2_qg_v7_questions_temp_key_check CHECK ((temp_key ~ '^TMP_[A-Z0-9_]{1,48}$'::text))
);

ALTER TABLE ONLY public.m2_qg_v7_questions FORCE ROW LEVEL SECURITY;


--
-- Name: m2_qg_v7_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_qg_v7_runs (
    run_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    owner_user_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer NOT NULL,
    context_id uuid NOT NULL,
    context_packet_hash character(64) NOT NULL,
    bcb_fingerprint character(64) NOT NULL,
    instrument_id uuid NOT NULL,
    instrument_version text NOT NULL,
    bank_fingerprint character(64) NOT NULL,
    input_sha256 character(64) NOT NULL,
    output_sha256 character(64) NOT NULL,
    prompt_version text NOT NULL,
    prompt_sha256 character(64) NOT NULL,
    qg_authorization_id uuid NOT NULL,
    execution_mode text NOT NULL,
    model_provider text NOT NULL,
    model_requested text NOT NULL,
    model_returned text,
    contract_version text NOT NULL,
    input_adapter_version text NOT NULL,
    receipt_json jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_qg_v7_runs_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT m2_qg_v7_runs_bank_fingerprint_check CHECK ((bank_fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_runs_bcb_fingerprint_check CHECK ((bcb_fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_runs_context_packet_hash_check CHECK ((context_packet_hash ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_runs_execution_mode_check CHECK ((execution_mode = ANY (ARRAY['LIVE'::text, 'SIMULATED'::text, 'DETERMINISTIC'::text]))),
    CONSTRAINT m2_qg_v7_runs_input_sha256_check CHECK ((input_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_runs_output_sha256_check CHECK ((output_sha256 ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT m2_qg_v7_runs_prompt_sha256_check CHECK ((prompt_sha256 ~ '^[a-f0-9]{64}$'::text))
);

ALTER TABLE ONLY public.m2_qg_v7_runs FORCE ROW LEVEL SECURITY;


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
-- Name: m2_restored_v3_justification_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.m2_restored_v3_justification_decisions (
    decision_id uuid NOT NULL,
    assessment_id uuid NOT NULL,
    confirmation_id uuid NOT NULL,
    assessment_revision integer CONSTRAINT m2_restored_v3_justification_decis_assessment_revision_not_null NOT NULL,
    finding_key character varying(16) NOT NULL,
    objective_id character varying(4) NOT NULL,
    objective_catalogue_version character varying(100) CONSTRAINT m2_restored_v3_justificatio_objective_catalogue_versio_not_null NOT NULL,
    context_id uuid NOT NULL,
    rules_source_sha256 character(64) CONSTRAINT m2_restored_v3_justification_decis_rules_source_sha256_not_null NOT NULL,
    justification_sha256 character(64) CONSTRAINT m2_restored_v3_justification_deci_justification_sha256_not_null NOT NULL,
    context_packet_hash character(64) CONSTRAINT m2_restored_v3_justification_decis_context_packet_hash_not_null NOT NULL,
    decision character varying(8) NOT NULL,
    decided_by uuid NOT NULL,
    decided_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT m2_restored_v3_justification_decision_assessment_revision_check CHECK ((assessment_revision >= 0)),
    CONSTRAINT m2_restored_v3_justification_decisions_check CHECK (((((finding_key)::text = 'BP03'::text) AND ((objective_id)::text = 'AO01'::text)) OR (((finding_key)::text = 'BP05'::text) AND ((objective_id)::text = 'AO03'::text)) OR (((finding_key)::text = 'BP07'::text) AND ((objective_id)::text = 'AO02'::text)) OR (((objective_id)::text ~ '^AO0[4-7]$'::text) AND (length((finding_key)::text) > 0)))),
    CONSTRAINT m2_restored_v3_justification_decisions_check1 CHECK (((rules_source_sha256 ~ '^[0-9a-f]{64}$'::text) AND (justification_sha256 ~ '^[0-9a-f]{64}$'::text) AND (context_packet_hash ~ '^[0-9a-f]{64}$'::text))),
    CONSTRAINT m2_restored_v3_justification_decisions_decision_check CHECK (((decision)::text = ANY (ARRAY[('APPROVED'::character varying)::text, ('REJECTED'::character varying)::text])))
);

ALTER TABLE ONLY public.m2_restored_v3_justification_decisions FORCE ROW LEVEL SECURITY;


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
-- Name: m2_workflow_campaigns; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.m2_workflow_campaigns WITH (security_invoker='true') AS
 SELECT c.assessment_id,
    c.owner_user_id,
    jsonb_agg(jsonb_build_object('campaign_id', c.id, 'release_id', c.release_id, 'manifest_hash', r.manifest_hash, 'source_class', r.source_class, 'sessions', ( SELECT count(*) AS count
           FROM public.cq_sessions s
          WHERE (s.campaign_id = c.id)), 'receipts', ( SELECT count(*) AS count
           FROM (public.cq_submission_receipts t
             JOIN public.cq_sessions s ON ((s.id = t.session_id)))
          WHERE (s.campaign_id = c.id))) ORDER BY c.id) AS campaigns
   FROM (public.cq_campaigns c
     JOIN public.cq_manifest_releases r ON ((r.id = c.release_id)))
  GROUP BY c.assessment_id, c.owner_user_id;


--
-- Name: m2_workflow_summary; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.m2_workflow_summary WITH (security_invoker='true') AS
 SELECT a.id AS assessment_id,
    a.owner_user_id,
    a.revision,
    jsonb_build_object('assessment', jsonb_build_object('id', a.id, 'revision', a.revision, 'confirmed_revision', a.confirmed_revision, 'instrument_version', i.version_tag), 'review_events', COALESCE(( SELECT jsonb_agg(jsonb_build_object('id', v.id, 'revision', v.assessment_revision) ORDER BY v.created_at, v.id) AS jsonb_agg
           FROM public.m2_review_events v
          WHERE (v.assessment_id = a.id)), '[]'::jsonb), 'clarifications', COALESCE(( SELECT jsonb_agg(jsonb_build_object('id', v.id, 'revision', v.assessment_revision, 'finding', v.finding_id, 'decision', v.decision, 'sequence', v.event_sequence) ORDER BY v.assessment_revision, v.event_sequence) AS jsonb_agg
           FROM public.m2_clarification_events v
          WHERE (v.assessment_id = a.id)), '[]'::jsonb), 'confirmations', COALESCE(( SELECT jsonb_agg(jsonb_build_object('id', c.id, 'revision', c.assessment_revision, 'digest', c.snapshot_digest) ORDER BY c.id) AS jsonb_agg
           FROM public.m2_confirmation_snapshots c
          WHERE (c.assessment_id = a.id)), '[]'::jsonb), 'contexts', COALESCE(( SELECT jsonb_agg(jsonb_build_object('id', b.context_id, 'revision', b.assessment_revision, 'hash', b.packet_hash, 'status', b.lifecycle_status, 'attributes', (b.packet_json #> '{business_description,source_question_ids}'::text[])) ORDER BY b.context_id) AS jsonb_agg
           FROM public.m2_business_contexts b
          WHERE (b.assessment_id = a.id)), '[]'::jsonb), 'builds', COALESCE(( SELECT jsonb_agg(jsonb_build_object('confirmation', b.confirmation_id, 'revision', b.assessment_revision, 'status', b.status, 'reason', b.last_code, 'attempts', b.attempt_count) ORDER BY b.confirmation_id) AS jsonb_agg
           FROM public.m2_business_context_builds b
          WHERE (b.assessment_id = a.id)), '[]'::jsonb), 'bdj_evaluations', COALESCE(( SELECT jsonb_agg(jsonb_build_object('id', e.id, 'revision', e.assessment_revision, 'rule_version', e.evaluator_version) ORDER BY e.id) AS jsonb_agg
           FROM public.m2_bdj_evaluations e
          WHERE (e.assessment_id = a.id)), '[]'::jsonb), 'findings', COALESCE(( SELECT jsonb_agg(jsonb_build_object('id', f.id, 'revision', f.assessment_revision, 'type', f.issue_type, 'decision', f.review_state, 'sources', f.source_answer_ids) ORDER BY f.id) AS jsonb_agg
           FROM public.m2_bdj_findings f
          WHERE (f.assessment_id = a.id)), '[]'::jsonb), 'objectives', COALESCE(( SELECT jsonb_agg(jsonb_build_object('id', u.id, 'revision', c.assessment_revision, 'confirmation', c.id, 'origin', (s.provenance ->> 'origin'::text), 'parent', (s.provenance ->> 'parent_objective_id'::text), 'exploration_used', (s.provenance -> 'exploration_used'::text), 'limitation_recorded', (l.objective_id IS NOT NULL), 'child', r.child_id) ORDER BY u.id) AS jsonb_agg
           FROM ((((public.m2_confirmation_snapshots c
             JOIN public.m2_confirmed_uncertainties u ON ((u.confirmation_id = c.id)))
             JOIN public.m2_research_objective_sources s ON ((s.objective_id = u.id)))
             LEFT JOIN public.m2_research_clarifications l ON ((l.objective_id = u.id)))
             LEFT JOIN public.m2_research_revisions r ON ((r.parent_id = u.id)))
          WHERE (c.assessment_id = a.id)), '[]'::jsonb), 'candidates', COALESCE(( SELECT jsonb_agg(jsonb_build_object('id', q.id, 'objective', u.id, 'revision', c.assessment_revision, 'supersedes', q.supersedes, 'desired_option', d.option_code, 'qj_route', (receipt.data #>> '{evaluation,qj,route}'::text[]), 'bank_outcome', (receipt.data #>> '{evaluation,bank}'::text[]), 'candidate_decision', (receipt.data #>> '{evaluation,qg,decision}'::text[]), 'source_version', (receipt.data #>> '{candidate,source_version}'::text[]), 'owner_decision', v.decision, 'decision_time', to_char((v.recorded_at AT TIME ZONE 'UTC'::text), 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'::text)) ORDER BY q.id) AS jsonb_agg
           FROM (((((public.m2_confirmation_snapshots c
             JOIN public.m2_confirmed_uncertainties u ON ((u.confirmation_id = c.id)))
             JOIN public.m2_review_question_versions q ON ((q.objective_id = u.id)))
             CROSS JOIN LATERAL ( SELECT
                        CASE
                            WHEN (q.source_receipt IS JSON OBJECT) THEN (q.source_receipt)::jsonb
                            ELSE NULL::jsonb
                        END AS data) receipt)
             LEFT JOIN public.m2_desired_options d ON ((d.question_version = q.id)))
             LEFT JOIN public.m2_candidate_owner_reviews v ON ((v.candidate_id = q.id)))
          WHERE (c.assessment_id = a.id)), '[]'::jsonb), 'campaigns', ( SELECT cq.campaigns
           FROM public.m2_workflow_campaigns cq
          WHERE ((cq.assessment_id = a.id) AND (cq.owner_user_id = a.owner_user_id))), 'llm_execution', 'NOT_VERIFIED', 'scientific_review', 'NOT_VERIFIED', 'fielding', 'NOT_VERIFIED', 'report_admission', 'NOT_VERIFIED') AS summary
   FROM (public.m2_assessments a
     JOIN public.m2_instrument_versions i ON ((i.id = a.instrument_id)));


--
-- Name: malaysia_admin_hierarchy; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.malaysia_admin_hierarchy (
    district_code character varying(11),
    district_name character varying(22),
    state_code character varying(10),
    state_name character varying(15),
    area_km2 numeric,
    geom public.geometry(MultiPolygon,4326)
);


--
-- Name: ml_explanation_cache; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ml_explanation_cache (
    cache_key character varying(64) NOT NULL,
    property_id character varying(40) NOT NULL,
    model_name character varying(120) NOT NULL,
    model_version character varying(160),
    artifact_sha256 character varying(64),
    background_sha256 character varying(64),
    method character varying(40) DEFAULT 'permutation'::character varying NOT NULL,
    status character varying(16) DEFAULT 'pending'::character varying NOT NULL,
    payload text,
    reason text,
    attempt_count integer DEFAULT 0 NOT NULL,
    claimed_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: open_buildings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.open_buildings (
    latitude double precision,
    longitude double precision,
    area_in_meters double precision,
    confidence double precision,
    geometry text,
    full_plus_code text,
    geom public.geometry
);


--
-- Name: osm2pgsql_properties; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.osm2pgsql_properties (
    property text NOT NULL,
    value text NOT NULL
);


--
-- Name: pf_gtfs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pf_gtfs (
    rid integer,
    subject_id text,
    state text,
    weekday_transit_routes_500m_walk integer,
    weekday_transit_routes_1km_walk integer,
    weekday_departures_500m_walk_am numeric,
    weekday_departures_500m_walk_pm numeric,
    weekend_departures_500m_walk_am numeric,
    nearest_stop_weekday_departures_am bigint,
    nearest_stop_weekday_departures_pm bigint,
    nearest_stop_median_headway_am_min double precision,
    transit_service_span_weekday_h double precision,
    transit_modes_reachable_500m integer,
    transit_modes_reachable_500m_detail text,
    nearest_stop_walk_m double precision,
    nearest_stop_dk text,
    facilities_500m bigint,
    facilities_500m_with_timetable bigint
);


--
-- Name: pf_pop; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pf_pop (
    rid integer,
    subject_id text,
    state text,
    walk_isochrone_area_5min_km2 double precision,
    walk_isochrone_area_10min_km2 double precision,
    walk_isochrone_area_15min_km2 double precision,
    drive_isochrone_area_10min_km2 double precision,
    drive_isochrone_area_15min_km2 double precision,
    worldpop_walk_reachable_10min double precision,
    worldpop_walk_reachable_15min double precision,
    worldpop_drive_reachable_10min double precision,
    worldpop_drive_reachable_15min double precision,
    landscan_walk_reachable_10min double precision,
    landscan_drive_reachable_10min double precision,
    walk10_to_drive10_worldpop_ratio double precision,
    walk_isochrone_10min_geom public.geometry,
    drive_isochrone_10min_geom public.geometry
);


--
-- Name: pf_road; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pf_road (
    rid integer,
    subject_id text,
    state text,
    nearest_major_road_m double precision,
    road_intersection_count_500m integer,
    road_intersection_density_500m_km2 integer,
    road_length_density_500m_km_km2 numeric,
    road_length_density_1km_km_km2 numeric,
    ors_city_baseline_drive_min double precision,
    ors_city_baseline_drive_km double precision,
    ors_city_detour_ratio double precision,
    road_access_quality_flag boolean,
    road_status text,
    buf5_km2 double precision,
    buf10_km2 double precision
);


--
-- Name: pf_transit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pf_transit (
    rid integer,
    subject_id text,
    state text,
    nearest_bus_stop_walk_m numeric,
    nearest_bus_stop_walk_min numeric,
    nearest_rail_station_walk_m numeric,
    nearest_rail_station_walk_min numeric,
    nearest_transit_walk_m numeric,
    nearest_transit_walk_min numeric,
    bus_stops_500m_walk integer,
    bus_stops_1km_walk integer,
    rail_stations_1km_walk integer,
    transit_stops_500m_walk integer,
    transit_stops_1km_walk integer,
    nearest_transit_mode text,
    nearest_transit_name text,
    nearest_transit_feeds text,
    nearest_transit_mode_detail text,
    nearest_bus_from_extended_search boolean,
    nearest_rail_from_extended_search boolean,
    nearest_transit_from_extended_search boolean,
    search_complete boolean
);


--
-- Name: planet_osm_line; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.planet_osm_line (
    osm_id bigint,
    access text,
    "addr:housename" text,
    "addr:housenumber" text,
    "addr:interpolation" text,
    admin_level text,
    aerialway text,
    aeroway text,
    amenity text,
    area text,
    barrier text,
    bicycle text,
    brand text,
    bridge text,
    boundary text,
    building text,
    construction text,
    covered text,
    culvert text,
    cutting text,
    denomination text,
    disused text,
    embankment text,
    foot text,
    "generator:source" text,
    harbour text,
    highway text,
    historic text,
    horse text,
    intermittent text,
    junction text,
    landuse text,
    layer text,
    leisure text,
    lock text,
    man_made text,
    military text,
    motorcar text,
    name text,
    "natural" text,
    office text,
    oneway text,
    operator text,
    place text,
    population text,
    power text,
    power_source text,
    public_transport text,
    railway text,
    ref text,
    religion text,
    route text,
    service text,
    shop text,
    sport text,
    surface text,
    toll text,
    tourism text,
    "tower:type" text,
    tracktype text,
    tunnel text,
    water text,
    waterway text,
    wetland text,
    width text,
    wood text,
    z_order integer,
    way_area real,
    tags public.hstore,
    way public.geometry(LineString,4326)
);


--
-- Name: planet_osm_nodes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.planet_osm_nodes (
    id bigint NOT NULL,
    lat integer NOT NULL,
    lon integer NOT NULL,
    tags jsonb
);


--
-- Name: planet_osm_point; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.planet_osm_point (
    osm_id bigint,
    access text,
    "addr:housename" text,
    "addr:housenumber" text,
    "addr:interpolation" text,
    admin_level text,
    aerialway text,
    aeroway text,
    amenity text,
    area text,
    barrier text,
    bicycle text,
    brand text,
    bridge text,
    boundary text,
    building text,
    capital text,
    construction text,
    covered text,
    culvert text,
    cutting text,
    denomination text,
    disused text,
    ele text,
    embankment text,
    foot text,
    "generator:source" text,
    harbour text,
    highway text,
    historic text,
    horse text,
    intermittent text,
    junction text,
    landuse text,
    layer text,
    leisure text,
    lock text,
    man_made text,
    military text,
    motorcar text,
    name text,
    "natural" text,
    office text,
    oneway text,
    operator text,
    place text,
    population text,
    power text,
    power_source text,
    public_transport text,
    railway text,
    ref text,
    religion text,
    route text,
    service text,
    shop text,
    sport text,
    surface text,
    toll text,
    tourism text,
    "tower:type" text,
    tunnel text,
    water text,
    waterway text,
    wetland text,
    width text,
    wood text,
    z_order integer,
    tags public.hstore,
    way public.geometry(Point,4326)
);


--
-- Name: planet_osm_polygon; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.planet_osm_polygon (
    osm_id bigint,
    access text,
    "addr:housename" text,
    "addr:housenumber" text,
    "addr:interpolation" text,
    admin_level text,
    aerialway text,
    aeroway text,
    amenity text,
    area text,
    barrier text,
    bicycle text,
    brand text,
    bridge text,
    boundary text,
    building text,
    construction text,
    covered text,
    culvert text,
    cutting text,
    denomination text,
    disused text,
    embankment text,
    foot text,
    "generator:source" text,
    harbour text,
    highway text,
    historic text,
    horse text,
    intermittent text,
    junction text,
    landuse text,
    layer text,
    leisure text,
    lock text,
    man_made text,
    military text,
    motorcar text,
    name text,
    "natural" text,
    office text,
    oneway text,
    operator text,
    place text,
    population text,
    power text,
    power_source text,
    public_transport text,
    railway text,
    ref text,
    religion text,
    route text,
    service text,
    shop text,
    sport text,
    surface text,
    toll text,
    tourism text,
    "tower:type" text,
    tracktype text,
    tunnel text,
    water text,
    waterway text,
    wetland text,
    width text,
    wood text,
    z_order integer,
    way_area real,
    tags public.hstore,
    way public.geometry(Geometry,4326)
);


--
-- Name: planet_osm_rels; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.planet_osm_rels (
    id bigint NOT NULL,
    members jsonb NOT NULL,
    tags jsonb
);


--
-- Name: planet_osm_roads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.planet_osm_roads (
    osm_id bigint,
    access text,
    "addr:housename" text,
    "addr:housenumber" text,
    "addr:interpolation" text,
    admin_level text,
    aerialway text,
    aeroway text,
    amenity text,
    area text,
    barrier text,
    bicycle text,
    brand text,
    bridge text,
    boundary text,
    building text,
    construction text,
    covered text,
    culvert text,
    cutting text,
    denomination text,
    disused text,
    embankment text,
    foot text,
    "generator:source" text,
    harbour text,
    highway text,
    historic text,
    horse text,
    intermittent text,
    junction text,
    landuse text,
    layer text,
    leisure text,
    lock text,
    man_made text,
    military text,
    motorcar text,
    name text,
    "natural" text,
    office text,
    oneway text,
    operator text,
    place text,
    population text,
    power text,
    power_source text,
    public_transport text,
    railway text,
    ref text,
    religion text,
    route text,
    service text,
    shop text,
    sport text,
    surface text,
    toll text,
    tourism text,
    "tower:type" text,
    tracktype text,
    tunnel text,
    water text,
    waterway text,
    wetland text,
    width text,
    wood text,
    z_order integer,
    way_area real,
    tags public.hstore,
    way public.geometry(LineString,4326)
);


--
-- Name: planet_osm_ways; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.planet_osm_ways (
    id bigint NOT NULL,
    nodes bigint[] NOT NULL,
    tags jsonb
);


--
-- Name: population_malaysia; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.population_malaysia (
    date date,
    sex text,
    age text,
    ethnicity text,
    population double precision
);


--
-- Name: pp_ls_drive10; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pp_ls_drive10 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: pp_ls_walk10; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pp_ls_walk10 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: pp_wp_drive10; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pp_wp_drive10 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: pp_wp_drive15; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pp_wp_drive15 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: pp_wp_walk10; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pp_wp_walk10 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: pp_wp_walk15; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pp_wp_walk15 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: pr_car_iso; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_car_iso (
    rid integer NOT NULL,
    origin public.geometry(Point,4326),
    g600 public.geometry(Geometry,4326),
    g900 public.geometry(Geometry,4326),
    n600 integer,
    n900 integer,
    n_nodes integer,
    max_sec double precision,
    far_m double precision,
    deg_window double precision,
    status text,
    computed_at text
);


--
-- Name: pr_done; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_done (
    rid integer NOT NULL,
    secs double precision,
    status text
);


--
-- Name: pr_hit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_hit (
    rid integer,
    dk text,
    walk_m double precision,
    walk_net_m double precision,
    access_stub_m double precision,
    walk_s double precision,
    walk_min double precision,
    beyond_1km_tree boolean,
    modes text,
    has_bus boolean,
    has_rail boolean,
    feeds text,
    name text,
    details text
);


--
-- Name: pr_props; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_props (
    rid integer NOT NULL,
    subject_id text NOT NULL,
    record_id text,
    property_name text,
    business_name text,
    sample_class text,
    state_raw text,
    state_dosm text,
    state text,
    latitude double precision,
    longitude double precision,
    coordinate_source text,
    coordinate_quality text,
    address text,
    analysis_status text,
    self_exclusion_status text,
    label_verification_status text,
    label_signals_confirmed integer,
    label_second_source_url text,
    label_evidence_urls text,
    label_verification_notes text,
    coord_valid boolean NOT NULL,
    validation_note text,
    dup_coord_group_size integer,
    geom public.geometry(Point,4326),
    subject_name text
);


--
-- Name: pr_props_rid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.pr_props_rid_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: pr_props_rid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.pr_props_rid_seq OWNED BY public.pr_props.rid;


--
-- Name: pr_snap; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_snap (
    rid integer,
    subject_id text,
    state text,
    origin public.geometry(Point,4326),
    w_vid integer,
    w_snap_m double precision,
    w_comp bigint,
    c_vid integer,
    c_snap_m double precision,
    c_comp bigint
);


--
-- Name: pr_walk_iso; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_walk_iso (
    rid integer NOT NULL,
    w_vid integer,
    w_comp bigint,
    w_snap_m double precision,
    n_nodes integer,
    max_sec double precision,
    far_m double precision,
    deg_window double precision,
    hit_stops integer,
    status text,
    computed_at text
);


--
-- Name: pr_walk_poly; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_walk_poly (
    rid integer,
    g300 public.geometry,
    g600 public.geometry,
    g900 public.geometry
);


--
-- Name: pr_wd_hit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_wd_hit (
    rid integer NOT NULL,
    canon_uid text NOT NULL,
    dist_m double precision,
    stub_m double precision
);


--
-- Name: pr_wd_hit_x; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_wd_hit_x (
    rid integer NOT NULL,
    canon_uid text NOT NULL,
    dist_m double precision,
    stub_m double precision,
    sec double precision
);


--
-- Name: pr_wt_reach; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_wt_reach (
    rid integer NOT NULL,
    vid integer NOT NULL,
    sec double precision
);


--
-- Name: pr_xdone; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pr_xdone (
    rid integer NOT NULL,
    secs double precision,
    stops integer
);


--
-- Name: psense_assign; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_assign (
    id integer,
    target integer,
    sec integer,
    wsec integer,
    fwd integer,
    back integer
);


--
-- Name: psense_comp_strong; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_comp_strong (
    seq bigint,
    component bigint,
    node bigint
);


--
-- Name: psense_comp_und; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_comp_und (
    seq bigint,
    component bigint,
    node bigint
);


--
-- Name: psense_comp_walk; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_comp_walk (
    seq bigint,
    component bigint,
    node bigint
);


--
-- Name: psense_edges; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_edges (
    id integer,
    osm_id bigint,
    cls text,
    name text,
    ref text,
    toll text,
    len_m double precision,
    kmh integer,
    seconds integer,
    dir_flag integer,
    sx double precision,
    sy double precision,
    ex double precision,
    ey double precision,
    geom public.geometry(LineString,4326),
    source integer,
    target integer,
    cost double precision,
    reverse_cost double precision,
    walk_seconds integer,
    walk_cost double precision,
    walk_reverse_cost double precision,
    scomp_strong bigint,
    scomp_walk bigint
);


--
-- Name: psense_edges_undir; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_edges_undir (
    id integer,
    source integer,
    target integer,
    cost integer,
    reverse_cost integer,
    walk_cost integer,
    walk_reverse_cost integer,
    sx double precision,
    sy double precision,
    ex double precision,
    ey double precision,
    cls text,
    len_m double precision,
    geom public.geometry(LineString,4326),
    scomp_und bigint
);


--
-- Name: psense_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_links (
    subject_id text,
    facility_id text,
    rid integer,
    distance_m double precision,
    distance_method text,
    distance_band text,
    facility_type text,
    access_class text,
    capacity_bays_known integer,
    park_and_ride boolean,
    source_kind text,
    eligible_for_count boolean,
    exclusion_reason text,
    provenance text
);


--
-- Name: psense_links_pair; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_links_pair (
    subject_id text,
    facility_id text,
    rid integer,
    distance_m double precision,
    distance_method text,
    distance_band text,
    facility_type text,
    access_class text,
    capacity_bays_known integer,
    park_and_ride boolean,
    source_kind text,
    eligible_for_count boolean,
    exclusion_reason text
);


--
-- Name: psense_nearest_station; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_nearest_station (
    subject_id text,
    sid integer,
    station_name text,
    station_type text,
    straight_m double precision,
    transit_selection text
);


--
-- Name: psense_oneway_rev; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_oneway_rev (
    osm_id bigint
);


--
-- Name: psense_outlets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_outlets (
    row_no integer NOT NULL,
    subject_id text NOT NULL,
    subject_name text,
    state_dosm text,
    state_norm text,
    lat double precision,
    lon double precision,
    coordinate_source text,
    coordinate_quality text,
    anchor_lat double precision,
    anchor_lon double precision,
    anchor_name text,
    geom public.geometry(Point,4326) NOT NULL
);


--
-- Name: psense_parking; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_parking (
    rid integer,
    facility_id text,
    osm_type text,
    osm_id bigint,
    name text,
    amenity text,
    ftype text,
    access_class text,
    bays integer,
    moto_bays integer,
    disabled_bays integer,
    park_and_ride boolean,
    operator text,
    fee_status text,
    maxstay text,
    tag_source text,
    area_m2 integer,
    lat double precision,
    lon double precision,
    geom_wkt text,
    npts integer,
    capacity_raw text,
    parking_kind text,
    geom public.geometry,
    supersedes integer,
    kept boolean DEFAULT true,
    dedup_notes text,
    source_kind text
);


--
-- Name: psense_parking_features; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_parking_features (
    subject_id text,
    row_no integer,
    f_200 integer,
    f_500 integer,
    f_1km integer,
    f_2km integer,
    f_3km integer,
    pub_500 integer,
    pub_1km integer,
    cust_500 integer,
    nearest_m double precision,
    nearest_pub_m double precision,
    bays_200 bigint,
    bays_500 bigint,
    bays_1km bigint,
    cap_known_500 integer,
    pnr_1km integer,
    n_type text,
    n_access text
);


--
-- Name: psense_routes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_routes (
    subject_id text NOT NULL,
    kind text NOT NULL,
    status text,
    distance_m double precision,
    duration_s double precision,
    nedges integer,
    origin_snap_m double precision,
    dest_snap_m double precision,
    straight_m double precision,
    computed_at text,
    profile text,
    attempts integer
);


--
-- Name: psense_snap; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_snap (
    grp text NOT NULL,
    vid integer NOT NULL,
    snap_m double precision,
    profile text NOT NULL,
    role text,
    comp bigint
);


--
-- Name: psense_stations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_stations (
    sid integer,
    osm_id bigint,
    name text,
    stype text,
    railway text,
    public_transport text,
    amenity text,
    lat double precision,
    lon double precision,
    geom public.geometry(Point,4326)
);


--
-- Name: psense_street_parking; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_street_parking (
    rid integer,
    asset_id text,
    osm_id bigint,
    name text,
    lane_kind text,
    region_kind text,
    highway text,
    length_m integer,
    lat double precision,
    lon double precision,
    geom public.geometry(LineString,4326)
);


--
-- Name: psense_verts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_verts (
    vid integer,
    geom public.geometry(Point,4326)
);


--
-- Name: psense_vin; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_vin (
    vid integer,
    geom public.geometry(Point,4326)
);


--
-- Name: psense_vkey; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_vkey (
    x numeric,
    y numeric,
    vid integer
);


--
-- Name: psense_vnet_car_dst; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_vnet_car_dst (
    vid integer,
    geom public.geometry(Point,4326)
);


--
-- Name: psense_vnet_car_out; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_vnet_car_out (
    vid integer,
    geom public.geometry(Point,4326)
);


--
-- Name: psense_vnet_undir; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_vnet_undir (
    vid integer,
    geom public.geometry(Point,4326)
);


--
-- Name: psense_vnet_walk; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_vnet_walk (
    vid integer,
    geom public.geometry(Point,4326)
);


--
-- Name: psense_vout; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.psense_vout (
    vid integer,
    geom public.geometry(Point,4326)
);


--
-- Name: pz_coords; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pz_coords (
    k text NOT NULL,
    geom public.geometry,
    n_subjects bigint
);


--
-- Name: pz_geo; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pz_geo (
    subject_id text NOT NULL,
    state_dosm text,
    latitude double precision,
    longitude double precision,
    gadm_state_name text,
    gadm_admin2_names text,
    gadm_admin2_hasc text,
    n_containing_gadm_admin2 integer,
    n_gadm_admin2_within_1km integer,
    osm_state_name text,
    osm_admin6_names text,
    osm_admin8_municipality text,
    osm_admin8_place text,
    n_containing_osm_admin6 integer,
    dosm_district_key_gadm text,
    dosm_district_key_osm text,
    dosm_district_canonical text,
    dosm_state_canonical text,
    crosswalk_status_gadm text,
    crosswalk_method_gadm text,
    crosswalk_status_osm text,
    crosswalk_method_osm text,
    state_label_agrees text,
    boundary_agreement text,
    geo_match_status text,
    geo_match_method text,
    missing_reason text,
    boundary_source text,
    km_to_nearest_gadm_admin2 double precision
);


--
-- Name: pz_landscan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pz_landscan (
    k text NOT NULL,
    px500 bigint,
    v500 bigint,
    s500 double precision,
    g500 double precision,
    px1000 bigint,
    v1000 bigint,
    s1000 double precision,
    g1000 double precision,
    px2000 bigint,
    v2000 bigint,
    s2000 double precision,
    g2000 double precision,
    px3000 bigint,
    v3000 bigint,
    s3000 double precision,
    g3000 double precision,
    dup_pixels integer
);


--
-- Name: pz_pop; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pz_pop (
    subject_id text,
    subject_name text,
    state_dosm text,
    latitude double precision,
    longitude double precision,
    coord_key text,
    dup_count integer,
    coord_shared_by bigint,
    px500 bigint,
    v500 bigint,
    s500 double precision,
    g500 double precision,
    px1000 bigint,
    v1000 bigint,
    s1000 double precision,
    g1000 double precision,
    px2000 bigint,
    v2000 bigint,
    s2000 double precision,
    g2000 double precision,
    px3000 bigint,
    v3000 bigint,
    s3000 double precision,
    g3000 double precision,
    wp_dup_pixels integer,
    l_px500 bigint,
    l_v500 bigint,
    l_s500 double precision,
    l_px1000 bigint,
    l_v1000 bigint,
    l_s1000 double precision,
    l_px2000 bigint,
    l_v2000 bigint,
    l_s2000 double precision,
    l_px3000 bigint,
    l_v3000 bigint,
    l_s3000 double precision,
    ls_dup_pixels integer
);


--
-- Name: pz_props; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pz_props (
    subject_id text NOT NULL,
    subject_name text,
    state_dosm text,
    latitude double precision,
    longitude double precision,
    geom public.geometry(Point,4326),
    coord_key text,
    dup_count integer,
    dup_group integer,
    coordinate_source text,
    coordinate_quality text,
    sample_class text
);


--
-- Name: pz_worldpop; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pz_worldpop (
    k text NOT NULL,
    px500 bigint,
    v500 bigint,
    s500 double precision,
    g500 double precision,
    px1000 bigint,
    v1000 bigint,
    s1000 double precision,
    g1000 double precision,
    px2000 bigint,
    v2000 bigint,
    s2000 double precision,
    g2000 double precision,
    px3000 bigint,
    v3000 bigint,
    s3000 double precision,
    g3000 double precision,
    dup_pixels integer
);


--
-- Name: pzu_landscan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pzu_landscan (
    k text NOT NULL,
    px500 bigint,
    v500 bigint,
    s500 double precision,
    g500 double precision,
    px1000 bigint,
    v1000 bigint,
    s1000 double precision,
    g1000 double precision,
    px2000 bigint,
    v2000 bigint,
    s2000 double precision,
    g2000 double precision,
    px3000 bigint,
    v3000 bigint,
    s3000 double precision,
    g3000 double precision,
    dup_pixels integer
);


--
-- Name: pzu_points; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pzu_points (
    k text NOT NULL,
    geom public.geometry(Point,4326),
    d500 double precision,
    d1000 double precision,
    d2000 double precision,
    d3000 double precision,
    state text
);


--
-- Name: pzu_worldpop; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pzu_worldpop (
    k text NOT NULL,
    px500 bigint,
    v500 bigint,
    s500 double precision,
    g500 double precision,
    px1000 bigint,
    v1000 bigint,
    s1000 double precision,
    g1000 double precision,
    px2000 bigint,
    v2000 bigint,
    s2000 double precision,
    g2000 double precision,
    px3000 bigint,
    v3000 bigint,
    s3000 double precision,
    g3000 double precision,
    dup_pixels integer
);


--
-- Name: state_hies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.state_hies (
    date date NOT NULL,
    state character varying(100) NOT NULL,
    income_mean numeric(12,2),
    income_median numeric(12,2),
    expenditure_mean numeric(12,2),
    gini numeric(6,4),
    poverty numeric(6,3),
    CONSTRAINT state_hies_expenditure_check CHECK (((expenditure_mean IS NULL) OR (expenditure_mean >= (0)::numeric))),
    CONSTRAINT state_hies_gini_check CHECK (((gini IS NULL) OR ((gini >= (0)::numeric) AND (gini <= (1)::numeric)))),
    CONSTRAINT state_hies_income_mean_check CHECK (((income_mean IS NULL) OR (income_mean >= (0)::numeric))),
    CONSTRAINT state_hies_income_median_check CHECK (((income_median IS NULL) OR (income_median >= (0)::numeric))),
    CONSTRAINT state_hies_poverty_check CHECK (((poverty IS NULL) OR ((poverty >= (0)::numeric) AND (poverty <= (100)::numeric))))
);


--
-- Name: TABLE state_hies; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.state_hies IS 'DOSM HIES by state: RM/month incomes, gini ratio 0-1, poverty percent';


--
-- Name: state_population; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.state_population (
    state character varying(100) NOT NULL,
    date date NOT NULL,
    population_persons bigint NOT NULL,
    CONSTRAINT state_population_pop_check CHECK ((population_persons >= 0))
);


--
-- Name: TABLE state_population; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.state_population IS 'DOSM population by state, study states, 1970-2026; unit: persons';


--
-- Name: sw_positive_fnb_population_features; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sw_positive_fnb_population_features (
    subject_id text NOT NULL,
    sample_class text,
    subject_name text,
    state_dosm text,
    district text,
    latitude text,
    longitude text,
    coordinate_source text,
    coordinate_quality text,
    pop_500m double precision,
    pop_1000m double precision,
    pop_2000m double precision,
    pop_3000m double precision,
    pop_density_1km_km2 double precision,
    worldpop_coverage_500m_pct double precision,
    worldpop_coverage_1000m_pct double precision,
    worldpop_coverage_2000m_pct double precision,
    worldpop_coverage_3000m_pct double precision,
    landscan_ambient_pop_500m double precision,
    landscan_ambient_pop_1000m double precision,
    landscan_ambient_pop_2000m double precision,
    landscan_ambient_pop_3000m double precision,
    landscan_coverage_500m_pct double precision,
    landscan_coverage_1000m_pct double precision,
    landscan_coverage_2000m_pct double precision,
    landscan_coverage_3000m_pct double precision,
    worldpop_processing_status text,
    landscan_processing_status text,
    landscan_quality_flag text,
    landscan_ml_training_eligible text,
    population_coordinate_evidence_status text,
    population_district_key text,
    population_analysis_status text,
    worldpop_source text,
    landscan_source text,
    worldpop_raster_version text,
    landscan_raster_table text,
    landscan_licence_status text,
    worldpop_calculated_at timestamp with time zone,
    landscan_calculated_at timestamp with time zone,
    calculation_method text,
    worldpop_valid_pixels_3000m integer,
    worldpop_window_pixels_3000m integer,
    worldpop_nodata_pixels_3000m integer,
    worldpop_calculation_method text,
    worldpop_pixel_inclusion_rule text,
    landscan_all_nodata_radii text,
    landscan_valid_pixels_3000m integer,
    landscan_window_pixels_3000m integer,
    landscan_buffer_metric text,
    landscan_pixel_inclusion_rule text,
    landscan_calculation_method text,
    landscan_zero_500m_reason text,
    district_match_method text,
    district_source text,
    district_quality_status text
);


--
-- Name: u955_landscan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.u955_landscan (
    k text NOT NULL,
    px500 bigint,
    v500 bigint,
    s500 double precision,
    g500 double precision,
    px1000 bigint,
    v1000 bigint,
    s1000 double precision,
    g1000 double precision,
    px2000 bigint,
    v2000 bigint,
    s2000 double precision,
    g2000 double precision,
    px3000 bigint,
    v3000 bigint,
    s3000 double precision,
    g3000 double precision,
    dup_pixels integer
);


--
-- Name: uf_gtfs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uf_gtfs (
    rid integer,
    subject_id text,
    state text,
    weekday_transit_routes_500m_walk integer,
    weekday_transit_routes_1km_walk integer,
    weekday_departures_500m_walk_am numeric,
    weekday_departures_500m_walk_pm numeric,
    weekend_departures_500m_walk_am numeric,
    nearest_stop_weekday_departures_am bigint,
    nearest_stop_weekday_departures_pm bigint,
    nearest_stop_median_headway_am_min double precision,
    transit_service_span_weekday_h double precision,
    transit_modes_reachable_500m integer,
    transit_modes_reachable_500m_detail text,
    nearest_stop_walk_m double precision,
    nearest_stop_dk text,
    facilities_500m bigint,
    facilities_500m_with_timetable bigint
);


--
-- Name: uf_pop; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uf_pop (
    rid integer,
    subject_id text,
    state text,
    walk_isochrone_area_5min_km2 double precision,
    walk_isochrone_area_10min_km2 double precision,
    walk_isochrone_area_15min_km2 double precision,
    drive_isochrone_area_10min_km2 double precision,
    drive_isochrone_area_15min_km2 double precision,
    worldpop_walk_reachable_10min double precision,
    worldpop_walk_reachable_15min double precision,
    worldpop_drive_reachable_10min double precision,
    worldpop_drive_reachable_15min double precision,
    landscan_walk_reachable_10min double precision,
    landscan_drive_reachable_10min double precision,
    walk10_to_drive10_worldpop_ratio double precision,
    walk_isochrone_10min_geom public.geometry,
    drive_isochrone_10min_geom public.geometry
);


--
-- Name: uf_road; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uf_road (
    rid integer,
    subject_id text,
    state text,
    nearest_major_road_m double precision,
    road_intersection_count_500m integer,
    road_intersection_density_500m_km2 integer,
    road_length_density_500m_km_km2 numeric,
    road_length_density_1km_km_km2 numeric,
    ors_city_baseline_drive_min double precision,
    ors_city_baseline_drive_km double precision,
    ors_city_detour_ratio double precision,
    road_access_quality_flag boolean,
    road_status text,
    buf5_km2 double precision,
    buf10_km2 double precision
);


--
-- Name: uf_transit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uf_transit (
    rid integer,
    subject_id text,
    state text,
    nearest_bus_stop_walk_m numeric,
    nearest_bus_stop_walk_min numeric,
    nearest_rail_station_walk_m numeric,
    nearest_rail_station_walk_min numeric,
    nearest_transit_walk_m numeric,
    nearest_transit_walk_min numeric,
    bus_stops_500m_walk integer,
    bus_stops_1km_walk integer,
    rail_stations_1km_walk integer,
    transit_stops_500m_walk integer,
    transit_stops_1km_walk integer,
    nearest_transit_mode text,
    nearest_transit_name text,
    nearest_transit_feeds text,
    nearest_transit_mode_detail text,
    nearest_bus_from_extended_search boolean,
    nearest_rail_from_extended_search boolean,
    nearest_transit_from_extended_search boolean,
    search_complete boolean
);


--
-- Name: ug_calendar; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_calendar (
    feed text,
    service_id text,
    start_date text,
    end_date text,
    mon integer,
    tue integer,
    wed integer,
    thu integer,
    fri integer,
    sat integer,
    sun integer
);


--
-- Name: ug_calendar_date; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_calendar_date (
    feed text,
    service_id text,
    ymd text,
    exc integer
);


--
-- Name: ug_feed; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_feed (
    feed text NOT NULL,
    agency text,
    zip_path text,
    sha256 text,
    bytes bigint,
    files integer,
    stops integer,
    routes integer,
    trips integer,
    stop_times integer,
    calendar_rows integer,
    calendar_dates integer,
    frequencies_present boolean,
    service_start text,
    service_end text,
    route_types text,
    retrieved_at text,
    validation text
);


--
-- Name: ug_route; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_route (
    feed text NOT NULL,
    route_id text NOT NULL,
    route_type integer,
    mode text,
    mode_detail text,
    short_name text,
    long_name text,
    agency text
);


--
-- Name: ug_service_date; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_service_date (
    feed text,
    service_id text,
    ymd text
);


--
-- Name: ug_stop; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_stop (
    stop_uid text NOT NULL,
    feed text,
    stop_id text,
    name text,
    lat double precision,
    lon double precision,
    location_type integer,
    parent_station text,
    geom public.geometry(Point,4326)
);


--
-- Name: ug_stop_ref; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_stop_ref (
    stop_uid text,
    feed text,
    stop_id text,
    canon_uid text,
    canon_name text,
    canon_geom public.geometry(Point,4326),
    location_type integer
);


--
-- Name: ug_stop_snap; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_stop_snap (
    canon_uid text,
    canon_name text,
    vid integer,
    snap_m double precision
);


--
-- Name: ug_stop_time; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_stop_time (
    feed text,
    trip_id text,
    stop_uid text,
    arrival_s integer,
    departure_s integer,
    seq text,
    pickup text,
    dropoff text
);


--
-- Name: ug_trip; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ug_trip (
    feed text,
    trip_id text,
    route_id text,
    service_id text
);


--
-- Name: up_ls_drive10; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.up_ls_drive10 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: up_ls_walk10; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.up_ls_walk10 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: up_wp_drive10; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.up_wp_drive10 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: up_wp_drive15; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.up_wp_drive15 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: up_wp_walk10; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.up_wp_walk10 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: up_wp_walk15; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.up_wp_walk15 (
    rid integer,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text
);


--
-- Name: ur_car_iso; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_car_iso (
    rid integer NOT NULL,
    origin public.geometry(Point,4326),
    g600 public.geometry(Geometry,4326),
    g900 public.geometry(Geometry,4326),
    n600 integer,
    n900 integer,
    n_nodes integer,
    max_sec double precision,
    far_m double precision,
    deg_window double precision,
    status text,
    computed_at text
);


--
-- Name: ur_carnode; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_carnode (
    vid integer,
    comp bigint,
    geom public.geometry(Point,4326)
);


--
-- Name: ur_comp; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_comp (
    grp text,
    component bigint,
    n bigint
);


--
-- Name: ur_done; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_done (
    rid integer NOT NULL,
    secs double precision,
    status text
);


--
-- Name: ur_fac_route; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_fac_route (
    dk text,
    ymd text,
    route_uid text,
    mode text
);


--
-- Name: ur_fac_service; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_fac_service (
    dk text,
    modes text,
    details text,
    routes_wd bigint,
    routes_we bigint,
    dep_am bigint,
    dep_pm bigint,
    dep_am_we bigint,
    dep_all bigint,
    med_headway_am double precision,
    span_wd_h double precision,
    first_dep_hm text,
    last_dep_hm text
);


--
-- Name: ur_facility; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_facility (
    dk text,
    geom public.geometry,
    feeds text,
    name text,
    n_stops bigint,
    details text,
    modes text,
    n_modes bigint,
    has_bus boolean,
    has_rail boolean,
    has_ferry boolean,
    has_tram boolean,
    has_brt boolean
);


--
-- Name: ur_hit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_hit (
    rid integer,
    dk text,
    walk_m double precision,
    walk_net_m double precision,
    access_stub_m double precision,
    walk_s double precision,
    walk_min double precision,
    beyond_1km_tree boolean,
    modes text,
    has_bus boolean,
    has_rail boolean,
    feeds text,
    name text,
    details text
);


--
-- Name: ur_road; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_road (
    osm_id bigint,
    road_category text,
    length_m numeric,
    is_major boolean,
    geom public.geometry
);


--
-- Name: ur_routes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_routes (
    dk text,
    ymd text,
    routes bigint
);


--
-- Name: ur_snap; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_snap (
    rid integer,
    subject_id text,
    state text,
    origin public.geometry(Point,4326),
    w_vid integer,
    w_snap_m double precision,
    w_comp bigint,
    c_vid integer,
    c_snap_m double precision,
    c_comp bigint
);


--
-- Name: ur_stop_dk; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_stop_dk (
    stop_uid text,
    canon_uid text,
    feed text,
    name text,
    dk text,
    geom public.geometry(Point,4326)
);


--
-- Name: ur_vdeg; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_vdeg (
    vid integer,
    deg integer,
    n_ways integer,
    deg_car integer,
    geom public.geometry(Point,4326)
);


--
-- Name: ur_walk_iso; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_walk_iso (
    rid integer NOT NULL,
    w_vid integer,
    w_comp bigint,
    w_snap_m double precision,
    n_nodes integer,
    max_sec double precision,
    far_m double precision,
    deg_window double precision,
    hit_stops integer,
    status text,
    computed_at text
);


--
-- Name: ur_walk_poly; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_walk_poly (
    rid integer,
    g300 public.geometry,
    g600 public.geometry,
    g900 public.geometry
);


--
-- Name: ur_walknode; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_walknode (
    vid integer,
    comp bigint,
    geom public.geometry(Point,4326)
);


--
-- Name: ur_wd_hit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_wd_hit (
    rid integer NOT NULL,
    canon_uid text NOT NULL,
    dist_m double precision,
    stub_m double precision
);


--
-- Name: ur_wd_hit_x; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_wd_hit_x (
    rid integer NOT NULL,
    canon_uid text NOT NULL,
    dist_m double precision,
    stub_m double precision,
    sec double precision
);


--
-- Name: ur_wt_reach; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_wt_reach (
    rid integer NOT NULL,
    vid integer NOT NULL,
    sec double precision
);


--
-- Name: ur_xdone; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ur_xdone (
    rid integer NOT NULL,
    secs double precision,
    stops integer
);


--
-- Name: usense_props; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.usense_props (
    rid integer NOT NULL,
    subject_id text NOT NULL,
    property_name text,
    sample_class text,
    state_raw text,
    state text,
    latitude double precision,
    longitude double precision,
    coordinate_source text,
    coordinate_quality text,
    address text,
    coord_valid boolean NOT NULL,
    validation_note text,
    dup_coord_group_size integer,
    geom public.geometry(Point,4326)
);


--
-- Name: usense_props_rid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.usense_props_rid_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: usense_props_rid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.usense_props_rid_seq OWNED BY public.usense_props.rid;


--
-- Name: user_tokens; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.user_tokens (
    token_id character varying(12) NOT NULL,
    user_id uuid NOT NULL,
    token_type character varying(30) NOT NULL,
    token_hash character varying(255) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    used_at timestamp with time zone,
    last_activity timestamp with time zone,
    ip_address character varying(45),
    user_agent character varying,
    is_revoked boolean NOT NULL,
    revoked_at timestamp with time zone,
    created_at timestamp with time zone NOT NULL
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
-- Name: vw_latest_district_statistics; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_latest_district_statistics AS
 WITH pop AS (
         SELECT DISTINCT ON (district_population.state, district_population.district) district_population.state,
            district_population.district,
            district_population.date AS population_as_of,
            district_population.population_persons
           FROM public.district_population
          ORDER BY district_population.state, district_population.district, district_population.date DESC
        ), age_agg AS (
         SELECT district_age_population.state,
            district_age_population.district,
            district_age_population.date AS age_as_of,
            sum(district_age_population.population_persons) AS denom,
            count(*) FILTER (WHERE ((district_age_population.age)::text = ANY ((ARRAY['20-24'::character varying, '25-29'::character varying, '30-34'::character varying])::text[]))) AS bands,
            sum(district_age_population.population_persons) FILTER (WHERE ((district_age_population.age)::text = ANY ((ARRAY['20-24'::character varying, '25-29'::character varying, '30-34'::character varying])::text[]))) AS num
           FROM public.district_age_population
          GROUP BY district_age_population.state, district_age_population.district, district_age_population.date
        ), age_latest AS (
         SELECT DISTINCT ON (age_agg.state, age_agg.district) age_agg.state,
            age_agg.district,
            age_agg.age_as_of,
            ((age_agg.num / NULLIF(age_agg.denom, (0)::numeric)) * (100)::numeric) AS pct_age_20_34
           FROM age_agg
          WHERE ((age_agg.denom > (0)::numeric) AND (age_agg.bands = 3))
          ORDER BY age_agg.state, age_agg.district, age_agg.age_as_of DESC
        ), inc AS (
         SELECT DISTINCT ON (hh_income_district.state, hh_income_district.district) hh_income_district.state,
            hh_income_district.district,
            hh_income_district.date AS income_as_of,
            hh_income_district.income_mean,
            hh_income_district.income_median
           FROM public.hh_income_district
          WHERE ((hh_income_district.income_mean IS NOT NULL) OR (hh_income_district.income_median IS NOT NULL))
          ORDER BY hh_income_district.state, hh_income_district.district, hh_income_district.date DESC
        ), hies AS (
         SELECT DISTINCT ON (hh_income_district.state, hh_income_district.district) hh_income_district.state,
            hh_income_district.district,
            hh_income_district.date AS hies_as_of,
            hh_income_district.expenditure_mean,
            hh_income_district.gini,
            hh_income_district.poverty
           FROM public.hh_income_district
          WHERE ((hh_income_district.expenditure_mean IS NOT NULL) OR (hh_income_district.gini IS NOT NULL) OR (hh_income_district.poverty IS NOT NULL))
          ORDER BY hh_income_district.state, hh_income_district.district, hh_income_district.date DESC
        ), lfs AS (
         SELECT DISTINCT ON (labor_force_statistics_district.state, labor_force_statistics_district.district) labor_force_statistics_district.state,
            labor_force_statistics_district.district,
            labor_force_statistics_district.date AS lfs_as_of,
            labor_force_statistics_district.p_rate,
            labor_force_statistics_district.u_rate,
            labor_force_statistics_district.ep_ratio
           FROM public.labor_force_statistics_district
          WHERE ((labor_force_statistics_district.p_rate IS NOT NULL) OR (labor_force_statistics_district.u_rate IS NOT NULL) OR (labor_force_statistics_district.ep_ratio IS NOT NULL))
          ORDER BY labor_force_statistics_district.state, labor_force_statistics_district.district, labor_force_statistics_district.date DESC
        )
 SELECT p.state,
    p.district,
    p.population_as_of,
    p.population_persons,
    a.age_as_of,
    a.pct_age_20_34,
    i.income_mean,
    i.income_median,
    i.income_as_of,
    h.expenditure_mean,
    h.gini,
    h.poverty,
    h.hies_as_of,
    l.p_rate,
    l.u_rate,
    l.ep_ratio,
    l.lfs_as_of
   FROM ((((pop p
     LEFT JOIN age_latest a USING (state, district))
     LEFT JOIN inc i USING (state, district))
     LEFT JOIN hies h USING (state, district))
     LEFT JOIN lfs l USING (state, district));


--
-- Name: worldpop_2025_constrained; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.worldpop_2025_constrained (
    rid integer NOT NULL,
    rast public.raster,
    filename text,
    CONSTRAINT enforce_height_rast CHECK ((public.st_height(rast) = 128)),
    CONSTRAINT enforce_nodata_values_rast CHECK ((public._raster_constraint_nodata_values(rast) = '{-99999.0000000000}'::numeric[])),
    CONSTRAINT enforce_num_bands_rast CHECK ((public.st_numbands(rast) = 1)),
    CONSTRAINT enforce_out_db_rast CHECK ((public._raster_constraint_out_db(rast) = '{f}'::boolean[])),
    CONSTRAINT enforce_pixel_types_rast CHECK ((public._raster_constraint_pixel_types(rast) = '{32BF}'::text[])),
    CONSTRAINT enforce_same_alignment_rast CHECK (public.st_samealignment(rast, '010000000051FB12B3814E4B3F51FB12B3814E4BBF06ABF3E9EE3A5D40C234E3CC1E851D4000000000000000000000000000000000E610000001000100'::public.raster)),
    CONSTRAINT enforce_scalex_rast CHECK ((round((public.st_scalex(rast))::numeric, 10) = round(0.00083333333, 10))),
    CONSTRAINT enforce_scaley_rast CHECK ((round((public.st_scaley(rast))::numeric, 10) = round((- 0.00083333333), 10))),
    CONSTRAINT enforce_srid_rast CHECK ((public.st_srid(rast) = 4326)),
    CONSTRAINT enforce_width_rast CHECK ((public.st_width(rast) = 128))
);


--
-- Name: worldpop_2025_constrained_rid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.worldpop_2025_constrained_rid_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: worldpop_2025_constrained_rid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.worldpop_2025_constrained_rid_seq OWNED BY public.worldpop_2025_constrained.rid;


--
-- Name: recovery_values; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.recovery_values (
    subject_id text NOT NULL,
    sample_class text,
    column_name text NOT NULL,
    matrix_value text,
    production_value text,
    recovered_value text,
    final_value text,
    method text,
    status text,
    notes text
);


--
-- Name: rx_availability_1849; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_availability_1849 (
    subject_id text NOT NULL,
    track text,
    property_id text,
    source_platform text,
    source_listing_id text,
    source_url text,
    availability_status text,
    status_source text,
    checked_at text,
    decided_at timestamp with time zone,
    notes text
);


--
-- Name: rx_car_iso; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_car_iso (
    track text NOT NULL,
    rid integer NOT NULL,
    origin public.geometry(Point,4326),
    g600 public.geometry(Geometry,4326),
    g900 public.geometry(Geometry,4326),
    n600 integer,
    n900 integer,
    n_nodes integer,
    max_sec double precision,
    far_m double precision,
    deg_window double precision,
    status text,
    computed_at text
);


--
-- Name: rx_characteristics_955; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_characteristics_955 (
    subject_id text NOT NULL,
    property_id text,
    source_listing_id text,
    floor_level text,
    floor_evidence text,
    unit_position text,
    position_evidence text,
    frontage_ft numeric,
    frontage_evidence text,
    depth_ft numeric,
    depth_evidence text,
    land_area_sqft numeric,
    land_evidence text,
    tenure text,
    tenure_evidence text,
    facing_direction text,
    facing_evidence text
);


--
-- Name: rx_competitor_category_map; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_competitor_category_map (
    source_column text NOT NULL,
    raw_value text NOT NULL,
    normalized_class text NOT NULL,
    rule text NOT NULL,
    n_records bigint
);


--
-- Name: rx_competitor_dedupe; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_competitor_dedupe (
    candidate_id bigint NOT NULL,
    source_name_raw text,
    brand text,
    outlet_category text,
    decision text,
    canonical_candidate_id bigint,
    canonical_name text,
    tier text,
    nearest_twin_m double precision,
    match_basis text,
    category_conflict boolean,
    notes text,
    decided_at timestamp with time zone DEFAULT now()
);


--
-- Name: rx_competitor_features_1849; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_competitor_features_1849 (
    subject_id text NOT NULL,
    track text,
    fnb_competitors_500m numeric,
    fnb_competitors_1000m numeric,
    fnb_competitors_2000m numeric,
    fnb_competitors_3000m numeric,
    competitor_density_500m numeric,
    competitor_density_1000m numeric,
    restaurant_count_500m numeric,
    restaurant_count_1000m numeric,
    restaurant_count_2000m numeric,
    restaurant_count_3000m numeric,
    cafe_count_500m numeric,
    cafe_count_1000m numeric,
    cafe_count_2000m numeric,
    cafe_count_3000m numeric,
    fast_food_count_500m numeric,
    fast_food_count_1000m numeric,
    fast_food_count_2000m numeric,
    fast_food_count_3000m numeric,
    bakery_pastry_count_500m numeric,
    bakery_pastry_count_1000m numeric,
    bakery_pastry_count_2000m numeric,
    bakery_pastry_count_3000m numeric,
    beverage_tea_coffee_count_500m numeric,
    beverage_tea_coffee_count_1000m numeric,
    beverage_tea_coffee_count_2000m numeric,
    beverage_tea_coffee_count_3000m numeric,
    ice_cream_dessert_count_500m numeric,
    ice_cream_dessert_count_1000m numeric,
    ice_cream_dessert_count_2000m numeric,
    ice_cream_dessert_count_3000m numeric,
    bar_pub_count_500m numeric,
    bar_pub_count_1000m numeric,
    bar_pub_count_2000m numeric,
    bar_pub_count_3000m numeric,
    food_court_count_500m numeric,
    food_court_count_1000m numeric,
    food_court_count_2000m numeric,
    food_court_count_3000m numeric,
    kiosk_count_500m numeric,
    kiosk_count_1000m numeric,
    kiosk_count_2000m numeric,
    kiosk_count_3000m numeric,
    canteen_count_500m numeric,
    canteen_count_1000m numeric,
    canteen_count_2000m numeric,
    canteen_count_3000m numeric,
    non_fnb_count_500m numeric,
    non_fnb_count_1000m numeric,
    non_fnb_count_2000m numeric,
    non_fnb_count_3000m numeric,
    unclassified_fnb_count_500m numeric,
    unclassified_fnb_count_1000m numeric,
    unclassified_fnb_count_2000m numeric,
    unclassified_fnb_count_3000m numeric,
    bakery_dessert_beverage_count_500m numeric,
    bakery_dessert_beverage_count_1000m numeric,
    bakery_dessert_beverage_count_2000m numeric,
    bakery_dessert_beverage_count_3000m numeric,
    nearest_competitor_id text,
    nearest_competitor_name text,
    nearest_competitor_category text,
    nearest_competitor_distance_m numeric,
    nearest_cafe_m numeric,
    nearest_bakery_dessert_beverage_m numeric,
    nearest_beverage_tea_coffee_m numeric,
    nearest_restaurant_m numeric,
    fnb_category_verified text,
    fnb_operating_verified text
);


--
-- Name: rx_competitor_outlets; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_competitor_outlets (
    candidate_id bigint NOT NULL,
    source_name_raw text,
    brand text,
    outlet_category text,
    source_primary_tag text,
    fnb_class text,
    rule text,
    evidence text,
    is_beverage boolean,
    is_kiosk boolean,
    fnb_classification_label text,
    operating_status text,
    pu_label text,
    duplicate_resolution_status text,
    dedupe_decision text,
    permitted_for_ml_dataset boolean
);


--
-- Name: rx_density_955; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_density_955 (
    subject_id text NOT NULL,
    property_id text,
    nearby_properties_500m integer,
    nearby_properties_1km integer,
    nearby_properties_2km integer,
    nearby_properties_3km integer,
    sample_listing_density_per_km2_500m numeric,
    sample_listing_density_per_km2_1km numeric,
    sample_listing_density_per_km2_2km numeric,
    sample_listing_density_per_km2_3km numeric,
    density_basis text,
    market_wide_density_per_km2 text,
    market_denominator_available boolean
);


--
-- Name: rx_feature; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_feature (
    track text NOT NULL,
    rid integer NOT NULL,
    subject_id text,
    column_name text NOT NULL,
    value text
);


--
-- Name: rx_hit; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_hit (
    track text,
    rid integer,
    dk text,
    walk_m double precision,
    walk_net_m double precision,
    access_stub_m double precision,
    walk_s double precision,
    walk_min double precision,
    beyond_1km_tree boolean,
    modes text,
    has_bus boolean,
    has_rail boolean,
    feeds text,
    name text,
    details text
);


--
-- Name: rx_matrix_1849_recovered; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_matrix_1849_recovered (
    subject_id text NOT NULL,
    payload jsonb
);


--
-- Name: rx_parking_audit; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_parking_audit (
    topic text NOT NULL,
    value text NOT NULL,
    n_records bigint,
    meaning text,
    licence_note text
);


--
-- Name: rx_parking_recovery_1849; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_parking_recovery_1849 (
    subject_id text NOT NULL,
    track text,
    f_3km integer,
    nearest_m numeric,
    recovery_status text,
    nearest_facility_id text,
    nearest_facility_name text,
    nearest_parking_kind text,
    nearest_access_class text,
    notes text
);


--
-- Name: rx_q1_q5_scores_955; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_q1_q5_scores_955 (
    subject_id text NOT NULL,
    track text,
    size_class text,
    built_up_sqft double precision,
    availability_status text,
    availability_gate_state text,
    coordinate_quality text,
    q1_cafe_pressure_score double precision,
    q1_cafe_size_fit text,
    q1_beverage_pressure_score double precision,
    q2_dine_in_score double precision,
    q2_takeaway_score double precision,
    q2_delivery_state text,
    q3_nearby_residents_score double precision,
    q3_office_workers_score double precision,
    q3_students_score double precision,
    q3_shoppers_score double precision,
    q3_hospital_visitors_score double precision,
    q4_affordable_rental_score double precision,
    q4_low_competition_score double precision,
    q4_high_population_score double precision,
    q4_transit_accessibility_score double precision,
    q5_state text,
    default_profile_match_score double precision,
    pu_proxy_score_research_only double precision,
    computed_at timestamp with time zone
);


--
-- Name: rx_walk_iso; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_walk_iso (
    track text NOT NULL,
    rid integer NOT NULL,
    w_vid integer,
    w_comp bigint,
    w_snap_m double precision,
    n_nodes integer,
    max_sec double precision,
    far_m double precision,
    deg_window double precision,
    hit_stops integer,
    status text,
    computed_at text
);


--
-- Name: rx_walk_poly; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_walk_poly (
    track text NOT NULL,
    rid integer NOT NULL,
    g300 public.geometry,
    g600 public.geometry,
    g900 public.geometry
);


--
-- Name: rx_wd_hit; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_wd_hit (
    track text NOT NULL,
    rid integer NOT NULL,
    canon_uid text NOT NULL,
    dist_m double precision,
    stub_m double precision
);


--
-- Name: rx_wd_hit_x; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_wd_hit_x (
    track text NOT NULL,
    rid integer NOT NULL,
    canon_uid text NOT NULL,
    dist_m double precision,
    stub_m double precision,
    sec double precision
);


--
-- Name: rx_worldpop_status; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_worldpop_status (
    track text NOT NULL,
    subject_id text NOT NULL,
    colname text NOT NULL,
    recovered_value text,
    status text,
    iso_source text,
    method text
);


--
-- Name: rx_wp_overlay; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_wp_overlay (
    track text NOT NULL,
    rid integer NOT NULL,
    subject_id text,
    colname text NOT NULL,
    pop double precision,
    cells_window integer,
    cells_valued integer,
    area_cover_frac double precision,
    method text,
    iso_source text,
    computed_at timestamp with time zone DEFAULT now()
);


--
-- Name: rx_wt_reach; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.rx_wt_reach (
    track text NOT NULL,
    rid integer NOT NULL,
    vid integer NOT NULL,
    sec double precision
);


--
-- Name: status_1849; Type: TABLE; Schema: rcv_2026_11_09; Owner: -
--

CREATE TABLE rcv_2026_11_09.status_1849 (
    subject_id text NOT NULL,
    sample_class text,
    column_name text NOT NULL,
    matrix_value text,
    final_value text,
    status text,
    method text,
    notes text
);


--
-- Name: subject_features; Type: TABLE; Schema: sitewise_analytics; Owner: -
--

CREATE TABLE sitewise_analytics.subject_features (
    subject_id text NOT NULL,
    sample_class character(1) NOT NULL,
    canonical_property_id text,
    competitor_count_500m integer,
    competitor_count_1000m integer,
    cafe_count_500m integer,
    restaurant_count_500m integer,
    fast_food_count_500m integer,
    nearest_competitor_distance_m numeric,
    bus_stops_500m_walk integer,
    rail_stations_1km_walk integer,
    nearest_transit_walk_m numeric,
    nearest_major_road_m numeric,
    road_length_density_500m_km_km2 numeric,
    building_footprint_density_500m numeric,
    building_count_500m integer,
    parking_facilities_500m integer,
    nearest_parking_distance_m numeric,
    district_income_median_myr numeric,
    analysis_status text,
    parking_status text,
    reference_coverage text,
    self_exclusion_status text,
    feature_snapshot_at date,
    inventory_snapshot_at timestamp with time zone,
    source_file text NOT NULL,
    other_features jsonb DEFAULT '{}'::jsonb NOT NULL,
    imported_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT subject_features_sample_class_check CHECK ((sample_class = ANY (ARRAY['P'::bpchar, 'U'::bpchar])))
);


--
-- Name: transit_stop_reconciliation; Type: TABLE; Schema: sitewise_analytics; Owner: -
--

CREATE TABLE sitewise_analytics.transit_stop_reconciliation (
    canonical_identity text NOT NULL,
    feed text,
    gtfs_stop_id text,
    gtfs_name text,
    gtfs_lon double precision,
    gtfs_lat double precision,
    osm_stop_uid text,
    osm_mode text,
    osm_name text,
    match_distance_m numeric,
    match_class text,
    geom public.geometry(Point,4326) GENERATED ALWAYS AS (
CASE
    WHEN (((gtfs_lon >= ('-180'::integer)::double precision) AND (gtfs_lon <= (180)::double precision)) AND ((gtfs_lat >= ('-90'::integer)::double precision) AND (gtfs_lat <= (90)::double precision))) THEN public.st_setsrid(public.st_makepoint(gtfs_lon, gtfs_lat), 4326)
    ELSE NULL::public.geometry
END) STORED,
    source_file text NOT NULL,
    imported_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: candidates candidate_id; Type: DEFAULT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.candidates ALTER COLUMN candidate_id SET DEFAULT nextval('fnb_a.candidates_candidate_id_seq'::regclass);


--
-- Name: duplicate_review review_id; Type: DEFAULT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.duplicate_review ALTER COLUMN review_id SET DEFAULT nextval('fnb_a.duplicate_review_review_id_seq'::regclass);


--
-- Name: evidence evidence_id; Type: DEFAULT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.evidence ALTER COLUMN evidence_id SET DEFAULT nextval('fnb_a.evidence_evidence_id_seq'::regclass);


--
-- Name: extraction_batches batch_id; Type: DEFAULT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.extraction_batches ALTER COLUMN batch_id SET DEFAULT nextval('fnb_a.extraction_batches_batch_id_seq'::regclass);


--
-- Name: label_decision_log log_id; Type: DEFAULT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.label_decision_log ALTER COLUMN log_id SET DEFAULT nextval('fnb_a.label_decision_log_log_id_seq'::regclass);


--
-- Name: prohibited_source_quarantine quarantine_id; Type: DEFAULT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.prohibited_source_quarantine ALTER COLUMN quarantine_id SET DEFAULT nextval('fnb_a.prohibited_source_quarantine_quarantine_id_seq'::regclass);


--
-- Name: source_snapshot snapshot_id; Type: DEFAULT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.source_snapshot ALTER COLUMN snapshot_id SET DEFAULT nextval('fnb_a.source_snapshot_snapshot_id_seq'::regclass);


--
-- Name: property_enquiry enquiry_id; Type: DEFAULT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_enquiry ALTER COLUMN enquiry_id SET DEFAULT nextval('fyp.property_enquiry_enquiry_id_seq'::regclass);


--
-- Name: property_features id; Type: DEFAULT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_features ALTER COLUMN id SET DEFAULT nextval('fyp.property_features_id_seq'::regclass);


--
-- Name: property_geospatial_features id; Type: DEFAULT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_geospatial_features ALTER COLUMN id SET DEFAULT nextval('fyp.property_geospatial_features_id_seq'::regclass);


--
-- Name: property_photos id; Type: DEFAULT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_photos ALTER COLUMN id SET DEFAULT nextval('fyp.property_photos_id_seq'::regclass);


--
-- Name: rental_properties id; Type: DEFAULT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.rental_properties ALTER COLUMN id SET DEFAULT nextval('fyp.rental_properties_id_seq'::regclass);


--
-- Name: walk_edges id; Type: DEFAULT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.walk_edges ALTER COLUMN id SET DEFAULT nextval('fyp_features.walk_edges_id_seq'::regclass);


--
-- Name: we_edges id; Type: DEFAULT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.we_edges ALTER COLUMN id SET DEFAULT nextval('fyp_features.we_edges_id_seq'::regclass);


--
-- Name: diva_roads gid; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.diva_roads ALTER COLUMN gid SET DEFAULT nextval('public.diva_roads_gid_seq'::regclass);


--
-- Name: gadm_country gid; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gadm_country ALTER COLUMN gid SET DEFAULT nextval('public.gadm_country_gid_seq'::regclass);


--
-- Name: gadm_districts gid; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gadm_districts ALTER COLUMN gid SET DEFAULT nextval('public.gadm_districts_gid_seq'::regclass);


--
-- Name: gadm_states gid; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gadm_states ALTER COLUMN gid SET DEFAULT nextval('public.gadm_states_gid_seq'::regclass);


--
-- Name: landscan_2024 rid; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.landscan_2024 ALTER COLUMN rid SET DEFAULT nextval('public.landscan_2024_rid_seq'::regclass);


--
-- Name: pr_props rid; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_props ALTER COLUMN rid SET DEFAULT nextval('public.pr_props_rid_seq'::regclass);


--
-- Name: usense_props rid; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usense_props ALTER COLUMN rid SET DEFAULT nextval('public.usense_props_rid_seq'::regclass);


--
-- Name: worldpop_2025_constrained rid; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.worldpop_2025_constrained ALTER COLUMN rid SET DEFAULT nextval('public.worldpop_2025_constrained_rid_seq'::regclass);


--
-- Name: guarded_relations guarded_relations_pkey; Type: CONSTRAINT; Schema: cp12; Owner: -
--

ALTER TABLE ONLY cp12.guarded_relations
    ADD CONSTRAINT guarded_relations_pkey PRIMARY KEY (relation_oid);


--
-- Name: handoff_key handoff_key_pkey; Type: CONSTRAINT; Schema: cp12; Owner: -
--

ALTER TABLE ONLY cp12.handoff_key
    ADD CONSTRAINT handoff_key_pkey PRIMARY KEY (singleton);


--
-- Name: operations operations_assessment_id_key; Type: CONSTRAINT; Schema: cp12; Owner: -
--

ALTER TABLE ONLY cp12.operations
    ADD CONSTRAINT operations_assessment_id_key UNIQUE (assessment_id);


--
-- Name: operations operations_m2_id_key; Type: CONSTRAINT; Schema: cp12; Owner: -
--

ALTER TABLE ONLY cp12.operations
    ADD CONSTRAINT operations_m2_id_key UNIQUE (m2_id);


--
-- Name: operations operations_pkey; Type: CONSTRAINT; Schema: cp12; Owner: -
--

ALTER TABLE ONLY cp12.operations
    ADD CONSTRAINT operations_pkey PRIMARY KEY (operation_id);


--
-- Name: policy policy_pkey; Type: CONSTRAINT; Schema: cp12; Owner: -
--

ALTER TABLE ONLY cp12.policy
    ADD CONSTRAINT policy_pkey PRIMARY KEY (singleton);


--
-- Name: target_reviews target_reviews_pkey; Type: CONSTRAINT; Schema: cp12; Owner: -
--

ALTER TABLE ONLY cp12.target_reviews
    ADD CONSTRAINT target_reviews_pkey PRIMARY KEY (assessment_id);


--
-- Name: features features_pkey; Type: CONSTRAINT; Schema: demand_gen; Owner: -
--

ALTER TABLE ONLY demand_gen.features
    ADD CONSTRAINT features_pkey PRIMARY KEY (subject_id);


--
-- Name: pois_raw pois_raw_pkey; Type: CONSTRAINT; Schema: demand_gen; Owner: -
--

ALTER TABLE ONLY demand_gen.pois_raw
    ADD CONSTRAINT pois_raw_pkey PRIMARY KEY (poi_pk);


--
-- Name: subjects subjects_pkey; Type: CONSTRAINT; Schema: demand_gen; Owner: -
--

ALTER TABLE ONLY demand_gen.subjects
    ADD CONSTRAINT subjects_pkey PRIMARY KEY (subject_id);


--
-- Name: candidate_group candidate_group_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.candidate_group
    ADD CONSTRAINT candidate_group_pkey PRIMARY KEY (candidate_id);


--
-- Name: district_stats district_stats_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.district_stats
    ADD CONSTRAINT district_stats_pkey PRIMARY KEY (district_code);


--
-- Name: duplicate_review duplicate_review_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.duplicate_review
    ADD CONSTRAINT duplicate_review_pkey PRIMARY KEY (review_id);


--
-- Name: evidence evidence_outlet_key_provider_evidence_reference_key; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.evidence
    ADD CONSTRAINT evidence_outlet_key_provider_evidence_reference_key UNIQUE (outlet_key, provider, evidence_reference);


--
-- Name: evidence evidence_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.evidence
    ADD CONSTRAINT evidence_pkey PRIMARY KEY (evidence_id);


--
-- Name: extraction_batches extraction_batches_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.extraction_batches
    ADD CONSTRAINT extraction_batches_pkey PRIMARY KEY (batch_id);


--
-- Name: f_population f_population_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.f_population
    ADD CONSTRAINT f_population_pkey PRIMARY KEY (outlet_key);


--
-- Name: fnb_outlet fnb_outlet_key_uq; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.fnb_outlet
    ADD CONSTRAINT fnb_outlet_key_uq UNIQUE (outlet_key);


--
-- Name: fnb_outlet fnb_outlet_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.fnb_outlet
    ADD CONSTRAINT fnb_outlet_pkey PRIMARY KEY (outlet_id);


--
-- Name: fnb_outlet_stage fnb_outlet_stage_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.fnb_outlet_stage
    ADD CONSTRAINT fnb_outlet_stage_pkey PRIMARY KEY (source_name, source_record_id);


--
-- Name: label_decision_log label_decision_log_outlet_key_label_rule_version_key; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.label_decision_log
    ADD CONSTRAINT label_decision_log_outlet_key_label_rule_version_key UNIQUE (outlet_key, label_rule_version);


--
-- Name: label_decision_log label_decision_log_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.label_decision_log
    ADD CONSTRAINT label_decision_log_pkey PRIMARY KEY (log_id);


--
-- Name: osm_edit_times osm_edit_times_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.osm_edit_times
    ADD CONSTRAINT osm_edit_times_pkey PRIMARY KEY (source_record_id);


--
-- Name: outlet_positive_label outlet_positive_label_key_uq; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.outlet_positive_label
    ADD CONSTRAINT outlet_positive_label_key_uq UNIQUE (outlet_key);


--
-- Name: outlet_positive_label outlet_positive_label_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.outlet_positive_label
    ADD CONSTRAINT outlet_positive_label_pkey PRIMARY KEY (outlet_id);


--
-- Name: outlet_source_ids outlet_source_ids_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.outlet_source_ids
    ADD CONSTRAINT outlet_source_ids_pkey PRIMARY KEY (source_provider, source_object_type, source_record_id);


--
-- Name: outlet_verification outlet_verification_key_uq; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.outlet_verification
    ADD CONSTRAINT outlet_verification_key_uq UNIQUE (outlet_key);


--
-- Name: outlet_verification outlet_verification_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.outlet_verification
    ADD CONSTRAINT outlet_verification_pkey PRIMARY KEY (outlet_id);


--
-- Name: overture_match overture_match_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.overture_match
    ADD CONSTRAINT overture_match_pkey PRIMARY KEY (outlet_key, overture_id);


--
-- Name: overture_places overture_places_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.overture_places
    ADD CONSTRAINT overture_places_pkey PRIMARY KEY (overture_id);


--
-- Name: prohibited_source_quarantine prohibited_source_quarantine_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.prohibited_source_quarantine
    ADD CONSTRAINT prohibited_source_quarantine_pkey PRIMARY KEY (quarantine_id);


--
-- Name: property_geospatial_feature property_geospatial_feature_key_uq; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.property_geospatial_feature
    ADD CONSTRAINT property_geospatial_feature_key_uq UNIQUE (property_key);


--
-- Name: property_geospatial_feature property_geospatial_feature_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.property_geospatial_feature
    ADD CONSTRAINT property_geospatial_feature_pkey PRIMARY KEY (property_id);


--
-- Name: property_geospatial_feature property_geospatial_feature_sample_uq; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.property_geospatial_feature
    ADD CONSTRAINT property_geospatial_feature_sample_uq UNIQUE (sample_key);


--
-- Name: refresh_run refresh_run_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.refresh_run
    ADD CONSTRAINT refresh_run_pkey PRIMARY KEY (run_id);


--
-- Name: source_absence source_absence_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.source_absence
    ADD CONSTRAINT source_absence_pkey PRIMARY KEY (source_name, source_record_id, source_release);


--
-- Name: source_snapshot source_snapshot_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.source_snapshot
    ADD CONSTRAINT source_snapshot_pkey PRIMARY KEY (snapshot_id);


--
-- Name: source_snapshot source_snapshot_source_name_source_release_key; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.source_snapshot
    ADD CONSTRAINT source_snapshot_source_name_source_release_key UNIQUE (source_name, source_release);


--
-- Name: stage_runs stage_runs_pkey; Type: CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.stage_runs
    ADD CONSTRAINT stage_runs_pkey PRIMARY KEY (stage);


--
-- Name: addresses addresses_address_uuid_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.addresses
    ADD CONSTRAINT addresses_address_uuid_key UNIQUE (address_uuid);


--
-- Name: addresses addresses_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.addresses
    ADD CONSTRAINT addresses_pkey PRIMARY KEY (id);


--
-- Name: agent_listing_assignment agent_listing_assignment_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.agent_listing_assignment
    ADD CONSTRAINT agent_listing_assignment_pkey PRIMARY KEY (listing_id);


--
-- Name: ai_explanation ai_explanation_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.ai_explanation
    ADD CONSTRAINT ai_explanation_pkey PRIMARY KEY (explanation_id);


--
-- Name: assessment assessment_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.assessment
    ADD CONSTRAINT assessment_pkey PRIMARY KEY (assessment_id);


--
-- Name: capture_frame_images capture_frame_images_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_frame_images
    ADD CONSTRAINT capture_frame_images_pkey PRIMARY KEY (frame_id);


--
-- Name: capture_frame_matches capture_frame_matches_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_frame_matches
    ADD CONSTRAINT capture_frame_matches_pkey PRIMARY KEY (session_id, target_a, target_b);


--
-- Name: capture_frames capture_frames_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_frames
    ADD CONSTRAINT capture_frames_pkey PRIMARY KEY (id);


--
-- Name: capture_frames capture_frames_session_id_target_index_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_frames
    ADD CONSTRAINT capture_frames_session_id_target_index_key UNIQUE (session_id, target_index);


--
-- Name: capture_retention_runs capture_retention_runs_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_retention_runs
    ADD CONSTRAINT capture_retention_runs_pkey PRIMARY KEY (id);


--
-- Name: capture_sessions capture_sessions_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_sessions
    ADD CONSTRAINT capture_sessions_pkey PRIMARY KEY (id);


--
-- Name: district_demographic district_demographic_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.district_demographic
    ADD CONSTRAINT district_demographic_pkey PRIMARY KEY (district_id);


--
-- Name: dosm_flood_impact dosm_flood_impact_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.dosm_flood_impact
    ADD CONSTRAINT dosm_flood_impact_pkey PRIMARY KEY (report_year, geo_level, state_name, district_name, metric);


--
-- Name: entrepreneur_preferences entrepreneur_preferences_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.entrepreneur_preferences
    ADD CONSTRAINT entrepreneur_preferences_pkey PRIMARY KEY (preference_id);


--
-- Name: favorite_property favorite_property_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.favorite_property
    ADD CONSTRAINT favorite_property_pkey PRIMARY KEY (favorite_id);


--
-- Name: listing_change_audit listing_change_audit_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.listing_change_audit
    ADD CONSTRAINT listing_change_audit_pkey PRIMARY KEY (audit_id);


--
-- Name: listing_change_request listing_change_request_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.listing_change_request
    ADD CONSTRAINT listing_change_request_pkey PRIMARY KEY (change_request_id);


--
-- Name: ml_explanation_cache ml_explanation_cache_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.ml_explanation_cache
    ADD CONSTRAINT ml_explanation_cache_pkey PRIMARY KEY (cache_key);


--
-- Name: nearby_competitor nearby_competitor_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.nearby_competitor
    ADD CONSTRAINT nearby_competitor_pkey PRIMARY KEY (competitor_id);


--
-- Name: notifications notifications_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.notifications
    ADD CONSTRAINT notifications_pkey PRIMARY KEY (id);


--
-- Name: panorama_jobs panorama_jobs_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.panorama_jobs
    ADD CONSTRAINT panorama_jobs_pkey PRIMARY KEY (id);


--
-- Name: panoramas panoramas_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.panoramas
    ADD CONSTRAINT panoramas_pkey PRIMARY KEY (panorama_id);


--
-- Name: panoramas panoramas_session_id_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.panoramas
    ADD CONSTRAINT panoramas_session_id_key UNIQUE (session_id);


--
-- Name: property_enquiry property_enquiry_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_enquiry
    ADD CONSTRAINT property_enquiry_pkey PRIMARY KEY (enquiry_id);


--
-- Name: property_enrichment_category property_enrichment_category_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_enrichment_category
    ADD CONSTRAINT property_enrichment_category_pkey PRIMARY KEY (property_id, category);


--
-- Name: property_feature_freshness property_feature_freshness_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_feature_freshness
    ADD CONSTRAINT property_feature_freshness_pkey PRIMARY KEY (property_id);


--
-- Name: property_features property_features_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_features
    ADD CONSTRAINT property_features_pkey PRIMARY KEY (id);


--
-- Name: property_features property_features_property_id_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_features
    ADD CONSTRAINT property_features_property_id_key UNIQUE (property_id);


--
-- Name: property_foot_traffic property_foot_traffic_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_foot_traffic
    ADD CONSTRAINT property_foot_traffic_pkey PRIMARY KEY (traffic_id);


--
-- Name: property_geospatial_features property_geospatial_features_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_geospatial_features
    ADD CONSTRAINT property_geospatial_features_pkey PRIMARY KEY (id);


--
-- Name: property_geospatial_features property_geospatial_features_property_id_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_geospatial_features
    ADD CONSTRAINT property_geospatial_features_property_id_key UNIQUE (property_id);


--
-- Name: property_listing_sources property_listing_sources_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_listing_sources
    ADD CONSTRAINT property_listing_sources_pkey PRIMARY KEY (id);


--
-- Name: property_listing_verification property_listing_verification_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_listing_verification
    ADD CONSTRAINT property_listing_verification_pkey PRIMARY KEY (property_id);


--
-- Name: property_photos property_photos_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_photos
    ADD CONSTRAINT property_photos_pkey PRIMARY KEY (id);


--
-- Name: property_subject_links property_subject_links_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_subject_links
    ADD CONSTRAINT property_subject_links_pkey PRIMARY KEY (property_id);


--
-- Name: property_subject_links property_subject_links_sitewise_property_id_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_subject_links
    ADD CONSTRAINT property_subject_links_sitewise_property_id_key UNIQUE (sitewise_property_id);


--
-- Name: property_subject_links property_subject_links_subject_id_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_subject_links
    ADD CONSTRAINT property_subject_links_subject_id_key UNIQUE (subject_id);


--
-- Name: property_verification property_verification_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_verification
    ADD CONSTRAINT property_verification_pkey PRIMARY KEY (verification_id);


--
-- Name: provider_verification provider_verification_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.provider_verification
    ADD CONSTRAINT provider_verification_pkey PRIMARY KEY (user_id);


--
-- Name: recommendation_result recommendation_result_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.recommendation_result
    ADD CONSTRAINT recommendation_result_pkey PRIMARY KEY (result_id);


--
-- Name: rental_properties rental_properties_listing_id_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.rental_properties
    ADD CONSTRAINT rental_properties_listing_id_key UNIQUE (listing_id);


--
-- Name: rental_properties rental_properties_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.rental_properties
    ADD CONSTRAINT rental_properties_pkey PRIMARY KEY (id);


--
-- Name: assessment uq_assessment_user_property; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.assessment
    ADD CONSTRAINT uq_assessment_user_property UNIQUE (user_id, property_id);


--
-- Name: favorite_property uq_favorite_property_user_property; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.favorite_property
    ADD CONSTRAINT uq_favorite_property_user_property UNIQUE (user_id, property_id);


--
-- Name: notifications uq_notifications_event_recipient; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.notifications
    ADD CONSTRAINT uq_notifications_event_recipient UNIQUE (event_reference, recipient_user_id);


--
-- Name: property_verification uq_property_verification_property; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_verification
    ADD CONSTRAINT uq_property_verification_property UNIQUE (property_id);


--
-- Name: verification_document uq_verification_document_storage_key; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_document
    ADD CONSTRAINT uq_verification_document_storage_key UNIQUE (storage_key);


--
-- Name: verification_audit verification_audit_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_audit
    ADD CONSTRAINT verification_audit_pkey PRIMARY KEY (audit_id);


--
-- Name: verification_document verification_document_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_document
    ADD CONSTRAINT verification_document_pkey PRIMARY KEY (document_id);


--
-- Name: virtual_tour virtual_tour_pkey; Type: CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.virtual_tour
    ADD CONSTRAINT virtual_tour_pkey PRIMARY KEY (tour_id);


--
-- Name: building_support building_support_pkey; Type: CONSTRAINT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.building_support
    ADD CONSTRAINT building_support_pkey PRIMARY KEY (source_record_type, source_record_id);


--
-- Name: gtfs_routes gtfs_routes_pkey; Type: CONSTRAINT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.gtfs_routes
    ADD CONSTRAINT gtfs_routes_pkey PRIMARY KEY (route_uid);


--
-- Name: gtfs_stops gtfs_stops_pkey; Type: CONSTRAINT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.gtfs_stops
    ADD CONSTRAINT gtfs_stops_pkey PRIMARY KEY (stop_uid);


--
-- Name: gtfs_trips gtfs_trips_pkey; Type: CONSTRAINT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.gtfs_trips
    ADD CONSTRAINT gtfs_trips_pkey PRIMARY KEY (trip_uid);


--
-- Name: prop_input prop_input_pkey; Type: CONSTRAINT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.prop_input
    ADD CONSTRAINT prop_input_pkey PRIMARY KEY (source_record_id);


--
-- Name: prop_input_v2 prop_input_v2_pkey; Type: CONSTRAINT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.prop_input_v2
    ADD CONSTRAINT prop_input_v2_pkey PRIMARY KEY (source_record_id);


--
-- Name: property_population_spatial property_population_spatial_pkey; Type: CONSTRAINT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.property_population_spatial
    ADD CONSTRAINT property_population_spatial_pkey PRIMARY KEY (source_record_type, source_record_id);


--
-- Name: we_edges we_edges_pkey; Type: CONSTRAINT; Schema: fyp_features; Owner: -
--

ALTER TABLE ONLY fyp_features.we_edges
    ADD CONSTRAINT we_edges_pkey PRIMARY KEY (id);


--
-- Name: building_density building_density_pkey; Type: CONSTRAINT; Schema: mrf_2026_11_06; Owner: -
--

ALTER TABLE ONLY mrf_2026_11_06.building_density
    ADD CONSTRAINT building_density_pkey PRIMARY KEY (subject_id);


--
-- Name: building_density_prior_comparison building_density_prior_comparison_pkey; Type: CONSTRAINT; Schema: mrf_2026_11_06; Owner: -
--

ALTER TABLE ONLY mrf_2026_11_06.building_density_prior_comparison
    ADD CONSTRAINT building_density_prior_comparison_pkey PRIMARY KEY (subject_id);


--
-- Name: gtfs_osm_reconciliation gtfs_osm_reconciliation_pkey; Type: CONSTRAINT; Schema: mrf_2026_11_06; Owner: -
--

ALTER TABLE ONLY mrf_2026_11_06.gtfs_osm_reconciliation
    ADD CONSTRAINT gtfs_osm_reconciliation_pkey PRIMARY KEY (feed, gtfs_stop_id);


--
-- Name: gtfs_service_check gtfs_service_check_pkey; Type: CONSTRAINT; Schema: mrf_2026_11_06; Owner: -
--

ALTER TABLE ONLY mrf_2026_11_06.gtfs_service_check
    ADD CONSTRAINT gtfs_service_check_pkey PRIMARY KEY (feed);


--
-- Name: gtfs_stops_current gtfs_stops_current_pkey; Type: CONSTRAINT; Schema: mrf_2026_11_06; Owner: -
--

ALTER TABLE ONLY mrf_2026_11_06.gtfs_stops_current
    ADD CONSTRAINT gtfs_stops_current_pkey PRIMARY KEY (feed, stop_id);


--
-- Name: transportation_recovery transportation_recovery_pkey; Type: CONSTRAINT; Schema: mrf_2026_11_06; Owner: -
--

ALTER TABLE ONLY mrf_2026_11_06.transportation_recovery
    ADD CONSTRAINT transportation_recovery_pkey PRIMARY KEY (subject_id, column_name);


--
-- Name: walk_reverification walk_reverification_pkey; Type: CONSTRAINT; Schema: mrf_2026_11_06; Owner: -
--

ALTER TABLE ONLY mrf_2026_11_06.walk_reverification
    ADD CONSTRAINT walk_reverification_pkey PRIMARY KEY (subject_id);


--
-- Name: agg agg_pkey; Type: CONSTRAINT; Schema: popfeat; Owner: -
--

ALTER TABLE ONLY popfeat.agg
    ADD CONSTRAINT agg_pkey PRIMARY KEY (id, cls, radius);


--
-- Name: buf buf_pkey; Type: CONSTRAINT; Schema: popfeat; Owner: -
--

ALTER TABLE ONLY popfeat.buf
    ADD CONSTRAINT buf_pkey PRIMARY KEY (id);


--
-- Name: district district_pkey; Type: CONSTRAINT; Schema: popfeat; Owner: -
--

ALTER TABLE ONLY popfeat.district
    ADD CONSTRAINT district_pkey PRIMARY KEY (id);


--
-- Name: pop_disc pop_disc_pkey; Type: CONSTRAINT; Schema: popfeat; Owner: -
--

ALTER TABLE ONLY popfeat.pop_disc
    ADD CONSTRAINT pop_disc_pkey PRIMARY KEY (id, r);


--
-- Name: property_pass_locations property_pass_locations_pkey; Type: CONSTRAINT; Schema: popfeat; Owner: -
--

ALTER TABLE ONLY popfeat.property_pass_locations
    ADD CONSTRAINT property_pass_locations_pkey PRIMARY KEY (canonical_property_id);


--
-- Name: routing_design_candidates rd_candidates_call_candidate_uniq; Type: CONSTRAINT; Schema: project1; Owner: -
--

ALTER TABLE ONLY project1.routing_design_candidates
    ADD CONSTRAINT rd_candidates_call_candidate_uniq UNIQUE (call_id, candidate_id);


--
-- Name: rd_schema_migrations rd_schema_migrations_pkey; Type: CONSTRAINT; Schema: project1; Owner: -
--

ALTER TABLE ONLY project1.rd_schema_migrations
    ADD CONSTRAINT rd_schema_migrations_pkey PRIMARY KEY (version);


--
-- Name: routing_design_candidates routing_design_candidates_pkey; Type: CONSTRAINT; Schema: project1; Owner: -
--

ALTER TABLE ONLY project1.routing_design_candidates
    ADD CONSTRAINT routing_design_candidates_pkey PRIMARY KEY (id);


--
-- Name: routing_design_events routing_design_events_pkey; Type: CONSTRAINT; Schema: project1; Owner: -
--

ALTER TABLE ONLY project1.routing_design_events
    ADD CONSTRAINT routing_design_events_pkey PRIMARY KEY (id);


--
-- Name: routing_design_rules routing_design_rules_pkey; Type: CONSTRAINT; Schema: project1; Owner: -
--

ALTER TABLE ONLY project1.routing_design_rules
    ADD CONSTRAINT routing_design_rules_pkey PRIMARY KEY (id);


--
-- Name: attempt_receipts attempt_receipts_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.attempt_receipts
    ADD CONSTRAINT attempt_receipts_pkey PRIMARY KEY (run_id, attempt_no);


--
-- Name: attempts attempts_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.attempts
    ADD CONSTRAINT attempts_pkey PRIMARY KEY (run_id, attempt_no);


--
-- Name: attempts attempts_run_id_owner_user_id_attempt_no_key; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.attempts
    ADD CONSTRAINT attempts_run_id_owner_user_id_attempt_no_key UNIQUE (run_id, owner_user_id, attempt_no);


--
-- Name: attempts attempts_run_stage_slot_key; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.attempts
    ADD CONSTRAINT attempts_run_stage_slot_key UNIQUE (run_id, stage, attempt_slot);


--
-- Name: bdj_authorization_consumptions bdj_authorization_consumptions_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_authorization_consumptions
    ADD CONSTRAINT bdj_authorization_consumptions_pkey PRIMARY KEY (authorization_id);


--
-- Name: bdj_objective_dispositions bdj_objective_dispositions_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_objective_dispositions
    ADD CONSTRAINT bdj_objective_dispositions_pkey PRIMARY KEY (run_id, attempt_no);


--
-- Name: bdj_raw_responses bdj_raw_responses_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_raw_responses
    ADD CONSTRAINT bdj_raw_responses_pkey PRIMARY KEY (result_id);


--
-- Name: bdj_real_data_authorizations bdj_real_data_authorizations_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_real_data_authorizations
    ADD CONSTRAINT bdj_real_data_authorizations_pkey PRIMARY KEY (id);


--
-- Name: bdj_result_findings bdj_result_findings_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_result_findings
    ADD CONSTRAINT bdj_result_findings_pkey PRIMARY KEY (result_id, finding_id);


--
-- Name: bdj_result_sources bdj_result_sources_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_result_sources
    ADD CONSTRAINT bdj_result_sources_pkey PRIMARY KEY (result_id, source_rank);


--
-- Name: bdj_result_validations bdj_result_validations_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_result_validations
    ADD CONSTRAINT bdj_result_validations_pkey PRIMARY KEY (result_id, check_no);


--
-- Name: bdj_results bdj_results_one_per_attempt; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_results
    ADD CONSTRAINT bdj_results_one_per_attempt UNIQUE (run_id, attempt_no);


--
-- Name: bdj_results bdj_results_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_results
    ADD CONSTRAINT bdj_results_pkey PRIMARY KEY (result_id);


--
-- Name: bdj_validation_diagnostics bdj_validation_diagnostics_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_validation_diagnostics
    ADD CONSTRAINT bdj_validation_diagnostics_pkey PRIMARY KEY (result_id, ordinal);


--
-- Name: explanation_result_validations explanation_result_validations_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.explanation_result_validations
    ADD CONSTRAINT explanation_result_validations_pkey PRIMARY KEY (result_id, rule_id);


--
-- Name: explanation_results explanation_results_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.explanation_results
    ADD CONSTRAINT explanation_results_pkey PRIMARY KEY (result_id);


--
-- Name: finding_provenance finding_provenance_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.finding_provenance
    ADD CONSTRAINT finding_provenance_pkey PRIMARY KEY (finding_id);


--
-- Name: m2_objective_autogeneration m2_objective_autogeneration_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.m2_objective_autogeneration
    ADD CONSTRAINT m2_objective_autogeneration_pkey PRIMARY KEY (assessment_id);


--
-- Name: qg_dispatch_outcomes qg_dispatch_outcomes_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_dispatch_outcomes
    ADD CONSTRAINT qg_dispatch_outcomes_pkey PRIMARY KEY (outcome_id);


--
-- Name: qg_dispatch_outcomes qg_dispatch_outcomes_run_id_attempt_no_key; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_dispatch_outcomes
    ADD CONSTRAINT qg_dispatch_outcomes_run_id_attempt_no_key UNIQUE (run_id, attempt_no);


--
-- Name: qg_explanation_audit qg_explanation_audit_audit_owner_key; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_explanation_audit
    ADD CONSTRAINT qg_explanation_audit_audit_owner_key UNIQUE (audit_id, owner_user_id);


--
-- Name: qg_explanation_audit_events qg_explanation_audit_events_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_explanation_audit_events
    ADD CONSTRAINT qg_explanation_audit_events_pkey PRIMARY KEY (event_id);


--
-- Name: qg_explanation_audit qg_explanation_audit_idempotent; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_explanation_audit
    ADD CONSTRAINT qg_explanation_audit_idempotent UNIQUE (idempotency_key);


--
-- Name: qg_explanation_audit qg_explanation_audit_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_explanation_audit
    ADD CONSTRAINT qg_explanation_audit_pkey PRIMARY KEY (audit_id);


--
-- Name: qg_explanation_audit_events qg_explanation_event_idempotent; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_explanation_audit_events
    ADD CONSTRAINT qg_explanation_event_idempotent UNIQUE (audit_id, event_kind, actor_user_id);


--
-- Name: runs runs_id_assessment_id_key; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.runs
    ADD CONSTRAINT runs_id_assessment_id_key UNIQUE (id, assessment_id);


--
-- Name: runs runs_id_assessment_revision_key; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.runs
    ADD CONSTRAINT runs_id_assessment_revision_key UNIQUE (id, assessment_revision);


--
-- Name: runs runs_id_owner_user_id_key; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.runs
    ADD CONSTRAINT runs_id_owner_user_id_key UNIQUE (id, owner_user_id);


--
-- Name: runs runs_owner_user_id_work_identity_key; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.runs
    ADD CONSTRAINT runs_owner_user_id_work_identity_key UNIQUE (owner_user_id, work_identity);


--
-- Name: runs runs_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.runs
    ADD CONSTRAINT runs_pkey PRIMARY KEY (id);


--
-- Name: schema_versions schema_versions_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.schema_versions
    ADD CONSTRAINT schema_versions_pkey PRIMARY KEY (version);


--
-- Name: synthetic_trial_authority synthetic_trial_authority_pkey; Type: CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.synthetic_trial_authority
    ADD CONSTRAINT synthetic_trial_authority_pkey PRIMARY KEY (run_id);


--
-- Name: address address_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.address
    ADD CONSTRAINT address_pkey PRIMARY KEY (address_id);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: assessment assessment_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment
    ADD CONSTRAINT assessment_pkey PRIMARY KEY (assessment_id);


--
-- Name: assessment_workflow_projection assessment_workflow_projectio_assessment_id_projection_sequ_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_workflow_projection
    ADD CONSTRAINT assessment_workflow_projectio_assessment_id_projection_sequ_key UNIQUE (assessment_id, projection_sequence);


--
-- Name: assessment_workflow_projection assessment_workflow_projection_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_workflow_projection
    ADD CONSTRAINT assessment_workflow_projection_pkey PRIMARY KEY (projection_id);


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
-- Name: cq_campaigns cq_campaigns_release_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_campaigns
    ADD CONSTRAINT cq_campaigns_release_id_key UNIQUE (release_id);


--
-- Name: cq_collection_state cq_collection_state_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_collection_state
    ADD CONSTRAINT cq_collection_state_pkey PRIMARY KEY (campaign_id);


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
-- Name: cq_publication_targets cq_publication_targets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_publication_targets
    ADD CONSTRAINT cq_publication_targets_pkey PRIMARY KEY (assessment_id);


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
-- Name: cq_release_authority_events cq_release_authority_events_event_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_release_authority_events
    ADD CONSTRAINT cq_release_authority_events_event_id_key UNIQUE (event_id);


--
-- Name: cq_release_authority_events cq_release_authority_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_release_authority_events
    ADD CONSTRAINT cq_release_authority_events_pkey PRIMARY KEY (event_no);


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
-- Name: cq_synthetic_cases cq_synthetic_cases_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_cases
    ADD CONSTRAINT cq_synthetic_cases_pkey PRIMARY KEY (session_id);


--
-- Name: cq_synthetic_cases cq_synthetic_cases_run_id_case_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_cases
    ADD CONSTRAINT cq_synthetic_cases_run_id_case_key_key UNIQUE (run_id, case_key);


--
-- Name: cq_synthetic_execution_events cq_synthetic_execution_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_execution_events
    ADD CONSTRAINT cq_synthetic_execution_events_pkey PRIMARY KEY (id);


--
-- Name: cq_synthetic_execution_grants cq_synthetic_execution_grants_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_execution_grants
    ADD CONSTRAINT cq_synthetic_execution_grants_pkey PRIMARY KEY (run_id, developer_user_id);


--
-- Name: cq_synthetic_import_records cq_synthetic_import_records_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_import_records
    ADD CONSTRAINT cq_synthetic_import_records_pkey PRIMARY KEY (table_name, record_key_hash);


--
-- Name: cq_synthetic_import_records cq_synthetic_import_records_run_id_table_name_source_key_ha_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_import_records
    ADD CONSTRAINT cq_synthetic_import_records_run_id_table_name_source_key_ha_key UNIQUE (run_id, table_name, source_key_hash);


--
-- Name: cq_synthetic_import_retirements cq_synthetic_import_retirements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_import_retirements
    ADD CONSTRAINT cq_synthetic_import_retirements_pkey PRIMARY KEY (run_id);


--
-- Name: cq_synthetic_import_runs cq_synthetic_import_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_import_runs
    ADD CONSTRAINT cq_synthetic_import_runs_pkey PRIMARY KEY (run_id);


--
-- Name: cq_synthetic_preview_grants cq_synthetic_preview_grants_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_preview_grants
    ADD CONSTRAINT cq_synthetic_preview_grants_pkey PRIMARY KEY (run_id, developer_user_id);


--
-- Name: district_age_population district_age_population_nk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.district_age_population
    ADD CONSTRAINT district_age_population_nk UNIQUE (state, district, date, age);


--
-- Name: district_population district_population_nk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.district_population
    ADD CONSTRAINT district_population_nk UNIQUE (state, district, date);


--
-- Name: diva_roads diva_roads_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.diva_roads
    ADD CONSTRAINT diva_roads_pkey PRIMARY KEY (gid);


--
-- Name: dun_income dun_income_nk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dun_income
    ADD CONSTRAINT dun_income_nk UNIQUE (state, parlimen, dun, date);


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
-- Name: landscan_2024 enforce_max_extent_rast; Type: CHECK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE public.landscan_2024
    ADD CONSTRAINT enforce_max_extent_rast CHECK ((public.st_envelope(rast) OPERATOR(public.@) '0103000020E6100000010000000500000000000000008066C02545F8FFFF7F56C000000000008066C0931DEFEEEE6E5540DF44F8FFFF7F6640931DEFEEEE6E5540DF44F8FFFF7F66402545F8FFFF7F56C000000000008066C02545F8FFFF7F56C0'::public.geometry)) NOT VALID;


--
-- Name: worldpop_2025_constrained enforce_max_extent_rast; Type: CHECK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE public.worldpop_2025_constrained
    ADD CONSTRAINT enforce_max_extent_rast CHECK ((public.st_envelope(rast) OPERATOR(public.@) '0103000020E61000000100000005000000442A1F6503E95840C6E9A87159F2EB3F442A1F6503E95840C234E3CC1E851D406D934CB31ED15D40C234E3CC1E851D406D934CB31ED15D40C6E9A87159F2EB3F442A1F6503E95840C6E9A87159F2EB3F'::public.geometry)) NOT VALID;


--
-- Name: gadm_country gadm_country_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gadm_country
    ADD CONSTRAINT gadm_country_pkey PRIMARY KEY (gid);


--
-- Name: gadm_districts gadm_districts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gadm_districts
    ADD CONSTRAINT gadm_districts_pkey PRIMARY KEY (gid);


--
-- Name: gadm_states gadm_states_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gadm_states
    ADD CONSTRAINT gadm_states_pkey PRIMARY KEY (gid);


--
-- Name: hh_income_district hh_income_district_nk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hh_income_district
    ADD CONSTRAINT hh_income_district_nk UNIQUE (state, district, date);


--
-- Name: labor_force_statistics_district labor_force_statistics_district_nk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.labor_force_statistics_district
    ADD CONSTRAINT labor_force_statistics_district_nk UNIQUE (state, district, date);


--
-- Name: landscan_2024 landscan_2024_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.landscan_2024
    ADD CONSTRAINT landscan_2024_pkey PRIMARY KEY (rid);


--
-- Name: m2_answer_revisions m2_answer_revisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_answer_revisions
    ADD CONSTRAINT m2_answer_revisions_pkey PRIMARY KEY (id);


--
-- Name: m2_assessment_links m2_assessment_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessment_links
    ADD CONSTRAINT m2_assessment_links_pkey PRIMARY KEY (link_id);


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
-- Name: m2_bdj_objective_admissions m2_bdj_objective_admissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_admissions
    ADD CONSTRAINT m2_bdj_objective_admissions_pkey PRIMARY KEY (admission_id);


--
-- Name: m2_bdj_objective_decisions m2_bdj_objective_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_decisions
    ADD CONSTRAINT m2_bdj_objective_decisions_pkey PRIMARY KEY (decision_id);


--
-- Name: m2_bdj_objective_proposals m2_bdj_objective_proposals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_proposals
    ADD CONSTRAINT m2_bdj_objective_proposals_pkey PRIMARY KEY (proposal_id);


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
-- Name: m2_candidate_owner_reviews m2_candidate_owner_reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_candidate_owner_reviews
    ADD CONSTRAINT m2_candidate_owner_reviews_pkey PRIMARY KEY (candidate_id);


--
-- Name: m2_candidate_review_assignments m2_candidate_review_assignments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_candidate_review_assignments
    ADD CONSTRAINT m2_candidate_review_assignments_pkey PRIMARY KEY (candidate_id, reviewer_id);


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
-- Name: m2_measurement_decisions m2_measurement_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_measurement_decisions
    ADD CONSTRAINT m2_measurement_decisions_pkey PRIMARY KEY (decision_id);


--
-- Name: m2_qg_active_question m2_qg_active_question_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_active_question
    ADD CONSTRAINT m2_qg_active_question_pkey PRIMARY KEY (selection_id);


--
-- Name: m2_qg_authorizations m2_qg_authorizations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_authorizations
    ADD CONSTRAINT m2_qg_authorizations_pkey PRIMARY KEY (authorization_id);


--
-- Name: m2_qg_candidate_reviews m2_qg_candidate_reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_candidate_reviews
    ADD CONSTRAINT m2_qg_candidate_reviews_pkey PRIMARY KEY (candidate_id, reviewer_id);


--
-- Name: m2_qg_candidates m2_qg_candidates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_candidates
    ADD CONSTRAINT m2_qg_candidates_pkey PRIMARY KEY (candidate_id);


--
-- Name: m2_qg_consent_consumptions m2_qg_consent_consumptions_authorization_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_consumptions
    ADD CONSTRAINT m2_qg_consent_consumptions_authorization_key UNIQUE (authorization_id);


--
-- Name: m2_qg_consent_consumptions m2_qg_consent_consumptions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_consumptions
    ADD CONSTRAINT m2_qg_consent_consumptions_pkey PRIMARY KEY (consent_id);


--
-- Name: m2_qg_consent_grants m2_qg_consent_grants_owner_pair_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_grants
    ADD CONSTRAINT m2_qg_consent_grants_owner_pair_key UNIQUE (consent_id, owner_user_id);


--
-- Name: m2_qg_consent_grants m2_qg_consent_grants_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_grants
    ADD CONSTRAINT m2_qg_consent_grants_pkey PRIMARY KEY (consent_id);


--
-- Name: m2_qg_consent_grants m2_qg_consent_grants_request_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_grants
    ADD CONSTRAINT m2_qg_consent_grants_request_key UNIQUE (assessment_id, request_id);


--
-- Name: m2_qg_live_question_revisions m2_qg_live_question_revisions_child_question_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_live_question_revisions
    ADD CONSTRAINT m2_qg_live_question_revisions_child_question_id_key UNIQUE (child_question_id);


--
-- Name: m2_qg_live_question_revisions m2_qg_live_question_revisions_parent_question_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_live_question_revisions
    ADD CONSTRAINT m2_qg_live_question_revisions_parent_question_id_key UNIQUE (parent_question_id);


--
-- Name: m2_qg_live_question_revisions m2_qg_live_question_revisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_live_question_revisions
    ADD CONSTRAINT m2_qg_live_question_revisions_pkey PRIMARY KEY (revision_id);


--
-- Name: m2_qg_recovery_exceptions m2_qg_recovery_exceptions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_recovery_exceptions
    ADD CONSTRAINT m2_qg_recovery_exceptions_pkey PRIMARY KEY (exception_id);


--
-- Name: m2_qg_v7_execution_consents m2_qg_v7_execution_consents_assessment_id_request_id_object_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_execution_consents
    ADD CONSTRAINT m2_qg_v7_execution_consents_assessment_id_request_id_object_key UNIQUE (assessment_id, request_id, objective_id);


--
-- Name: m2_qg_v7_execution_consents m2_qg_v7_execution_consents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_execution_consents
    ADD CONSTRAINT m2_qg_v7_execution_consents_pkey PRIMARY KEY (consent_id);


--
-- Name: m2_qg_v7_pool_decisions m2_qg_v7_pool_decisions_event_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_pool_decisions
    ADD CONSTRAINT m2_qg_v7_pool_decisions_event_id_key UNIQUE (event_id);


--
-- Name: m2_qg_v7_pool_decisions m2_qg_v7_pool_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_pool_decisions
    ADD CONSTRAINT m2_qg_v7_pool_decisions_pkey PRIMARY KEY (event_no);


--
-- Name: m2_qg_v7_questions m2_qg_v7_questions_body_once; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_questions
    ADD CONSTRAINT m2_qg_v7_questions_body_once UNIQUE (assessment_id, confirmation_id, assessment_revision, question_sha256);


--
-- Name: m2_qg_v7_questions m2_qg_v7_questions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_questions
    ADD CONSTRAINT m2_qg_v7_questions_pkey PRIMARY KEY (question_row_id);


--
-- Name: m2_qg_v7_questions m2_qg_v7_questions_run_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_questions
    ADD CONSTRAINT m2_qg_v7_questions_run_key UNIQUE (run_id, temp_key);


--
-- Name: m2_qg_v7_runs m2_qg_v7_runs_authorization_once; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_runs
    ADD CONSTRAINT m2_qg_v7_runs_authorization_once UNIQUE (qg_authorization_id);


--
-- Name: m2_qg_v7_runs m2_qg_v7_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_runs
    ADD CONSTRAINT m2_qg_v7_runs_pkey PRIMARY KEY (run_id);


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
-- Name: m2_restored_v3_justification_decisions m2_restored_v3_justification__assessment_id_confirmation_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_restored_v3_justification_decisions
    ADD CONSTRAINT m2_restored_v3_justification__assessment_id_confirmation_id_key UNIQUE (assessment_id, confirmation_id, finding_key);


--
-- Name: m2_restored_v3_justification_decisions m2_restored_v3_justification_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_restored_v3_justification_decisions
    ADD CONSTRAINT m2_restored_v3_justification_decisions_pkey PRIMARY KEY (decision_id);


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
-- Name: ml_explanation_cache ml_explanation_cache_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ml_explanation_cache
    ADD CONSTRAINT ml_explanation_cache_pkey PRIMARY KEY (cache_key);


--
-- Name: osm2pgsql_properties osm2pgsql_properties_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.osm2pgsql_properties
    ADD CONSTRAINT osm2pgsql_properties_pkey PRIMARY KEY (property);


--
-- Name: m2_measurement_specs pk_measurement_spec; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_measurement_specs
    ADD CONSTRAINT pk_measurement_spec PRIMARY KEY (measurement_id, measurement_version);


--
-- Name: planet_osm_nodes planet_osm_nodes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.planet_osm_nodes
    ADD CONSTRAINT planet_osm_nodes_pkey PRIMARY KEY (id);


--
-- Name: planet_osm_rels planet_osm_rels_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.planet_osm_rels
    ADD CONSTRAINT planet_osm_rels_pkey PRIMARY KEY (id);


--
-- Name: planet_osm_ways planet_osm_ways_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.planet_osm_ways
    ADD CONSTRAINT planet_osm_ways_pkey PRIMARY KEY (id);


--
-- Name: pr_car_iso pr_car_iso_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_car_iso
    ADD CONSTRAINT pr_car_iso_pkey PRIMARY KEY (rid);


--
-- Name: pr_done pr_done_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_done
    ADD CONSTRAINT pr_done_pkey PRIMARY KEY (rid);


--
-- Name: pr_props pr_props_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_props
    ADD CONSTRAINT pr_props_pkey PRIMARY KEY (rid);


--
-- Name: pr_props pr_props_subject_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_props
    ADD CONSTRAINT pr_props_subject_id_key UNIQUE (subject_id);


--
-- Name: pr_walk_iso pr_walk_iso_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_walk_iso
    ADD CONSTRAINT pr_walk_iso_pkey PRIMARY KEY (rid);


--
-- Name: pr_wd_hit pr_wd_hit_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_wd_hit
    ADD CONSTRAINT pr_wd_hit_pkey PRIMARY KEY (rid, canon_uid);


--
-- Name: pr_wd_hit_x pr_wd_hit_x_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_wd_hit_x
    ADD CONSTRAINT pr_wd_hit_x_pkey PRIMARY KEY (rid, canon_uid);


--
-- Name: pr_wt_reach pr_wt_reach_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_wt_reach
    ADD CONSTRAINT pr_wt_reach_pkey PRIMARY KEY (rid, vid);


--
-- Name: pr_xdone pr_xdone_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pr_xdone
    ADD CONSTRAINT pr_xdone_pkey PRIMARY KEY (rid);


--
-- Name: psense_outlets psense_outlets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.psense_outlets
    ADD CONSTRAINT psense_outlets_pkey PRIMARY KEY (row_no);


--
-- Name: psense_outlets psense_outlets_subject_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.psense_outlets
    ADD CONSTRAINT psense_outlets_subject_id_key UNIQUE (subject_id);


--
-- Name: psense_routes psense_routes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.psense_routes
    ADD CONSTRAINT psense_routes_pkey PRIMARY KEY (subject_id, kind);


--
-- Name: psense_snap psense_snap_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.psense_snap
    ADD CONSTRAINT psense_snap_pkey PRIMARY KEY (grp, vid, profile);


--
-- Name: pz_coords pz_coords_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pz_coords
    ADD CONSTRAINT pz_coords_pkey PRIMARY KEY (k);


--
-- Name: pz_geo pz_geo_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pz_geo
    ADD CONSTRAINT pz_geo_pkey PRIMARY KEY (subject_id);


--
-- Name: pz_landscan pz_landscan_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pz_landscan
    ADD CONSTRAINT pz_landscan_pkey PRIMARY KEY (k);


--
-- Name: pz_props pz_props_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pz_props
    ADD CONSTRAINT pz_props_pkey PRIMARY KEY (subject_id);


--
-- Name: pz_worldpop pz_worldpop_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pz_worldpop
    ADD CONSTRAINT pz_worldpop_pkey PRIMARY KEY (k);


--
-- Name: pzu_landscan pzu_landscan_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pzu_landscan
    ADD CONSTRAINT pzu_landscan_pkey PRIMARY KEY (k);


--
-- Name: pzu_points pzu_points_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pzu_points
    ADD CONSTRAINT pzu_points_pkey PRIMARY KEY (k);


--
-- Name: pzu_worldpop pzu_worldpop_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pzu_worldpop
    ADD CONSTRAINT pzu_worldpop_pkey PRIMARY KEY (k);


--
-- Name: state_hies state_hies_nk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.state_hies
    ADD CONSTRAINT state_hies_nk UNIQUE (state, date);


--
-- Name: state_population state_population_nk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.state_population
    ADD CONSTRAINT state_population_nk UNIQUE (state, date);


--
-- Name: sw_positive_fnb_population_features sw_positive_fnb_population_features_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sw_positive_fnb_population_features
    ADD CONSTRAINT sw_positive_fnb_population_features_pkey PRIMARY KEY (subject_id);


--
-- Name: u955_landscan u955_landscan_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.u955_landscan
    ADD CONSTRAINT u955_landscan_pkey PRIMARY KEY (k);


--
-- Name: ug_feed ug_feed_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ug_feed
    ADD CONSTRAINT ug_feed_pkey PRIMARY KEY (feed);


--
-- Name: ug_route ug_route_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ug_route
    ADD CONSTRAINT ug_route_pkey PRIMARY KEY (feed, route_id);


--
-- Name: ug_stop ug_stop_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ug_stop
    ADD CONSTRAINT ug_stop_pkey PRIMARY KEY (stop_uid);


--
-- Name: m2_bdj_objective_admissions uq_admission_once; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_admissions
    ADD CONSTRAINT uq_admission_once UNIQUE (proposal_id);


--
-- Name: m2_bdj_objective_admissions uq_admission_request; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_admissions
    ADD CONSTRAINT uq_admission_request UNIQUE (assessment_id, request_id);


--
-- Name: assessment uq_assessment_user_property; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment
    ADD CONSTRAINT uq_assessment_user_property UNIQUE (user_id, property_id);


--
-- Name: m2_business_contexts uq_bcb_full_source; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_business_contexts
    ADD CONSTRAINT uq_bcb_full_source UNIQUE (context_id, confirmation_id, assessment_id, assessment_revision, owner_user_id);


--
-- Name: m2_bdj_objective_decisions uq_bdj_decision_confirmation; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_decisions
    ADD CONSTRAINT uq_bdj_decision_confirmation UNIQUE (decision_id, confirmation_id);


--
-- Name: m2_bdj_objective_proposals uq_bdj_proposal_admission_identity; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_proposals
    ADD CONSTRAINT uq_bdj_proposal_admission_identity UNIQUE (proposal_id, assessment_id, confirmation_id, source_fingerprint);


--
-- Name: m2_bdj_objective_decisions uq_bdj_proposal_decision; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_decisions
    ADD CONSTRAINT uq_bdj_proposal_decision UNIQUE (proposal_id);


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
-- Name: m2_qg_authorizations uq_qg_auth_request; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_authorizations
    ADD CONSTRAINT uq_qg_auth_request UNIQUE (assessment_id, request_id);


--
-- Name: ur_car_iso ur_car_iso_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ur_car_iso
    ADD CONSTRAINT ur_car_iso_pkey PRIMARY KEY (rid);


--
-- Name: ur_done ur_done_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ur_done
    ADD CONSTRAINT ur_done_pkey PRIMARY KEY (rid);


--
-- Name: ur_walk_iso ur_walk_iso_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ur_walk_iso
    ADD CONSTRAINT ur_walk_iso_pkey PRIMARY KEY (rid);


--
-- Name: ur_wd_hit ur_wd_hit_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ur_wd_hit
    ADD CONSTRAINT ur_wd_hit_pkey PRIMARY KEY (rid, canon_uid);


--
-- Name: ur_wd_hit_x ur_wd_hit_x_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ur_wd_hit_x
    ADD CONSTRAINT ur_wd_hit_x_pkey PRIMARY KEY (rid, canon_uid);


--
-- Name: ur_wt_reach ur_wt_reach_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ur_wt_reach
    ADD CONSTRAINT ur_wt_reach_pkey PRIMARY KEY (rid, vid);


--
-- Name: ur_xdone ur_xdone_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ur_xdone
    ADD CONSTRAINT ur_xdone_pkey PRIMARY KEY (rid);


--
-- Name: usense_props usense_props_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usense_props
    ADD CONSTRAINT usense_props_pkey PRIMARY KEY (rid);


--
-- Name: usense_props usense_props_subject_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usense_props
    ADD CONSTRAINT usense_props_subject_id_key UNIQUE (subject_id);


--
-- Name: user_tokens user_tokens_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_tokens
    ADD CONSTRAINT user_tokens_pkey PRIMARY KEY (token_id);


--
-- Name: user_tokens user_tokens_token_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_tokens
    ADD CONSTRAINT user_tokens_token_hash_key UNIQUE (token_hash);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (user_id);


--
-- Name: worldpop_2025_constrained worldpop_2025_constrained_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.worldpop_2025_constrained
    ADD CONSTRAINT worldpop_2025_constrained_pkey PRIMARY KEY (rid);


--
-- Name: recovery_values recovery_values_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.recovery_values
    ADD CONSTRAINT recovery_values_pkey PRIMARY KEY (subject_id, column_name);


--
-- Name: rx_availability_1849 rx_availability_1849_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_availability_1849
    ADD CONSTRAINT rx_availability_1849_pkey PRIMARY KEY (subject_id);


--
-- Name: rx_car_iso rx_car_iso_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_car_iso
    ADD CONSTRAINT rx_car_iso_pkey PRIMARY KEY (track, rid);


--
-- Name: rx_characteristics_955 rx_characteristics_955_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_characteristics_955
    ADD CONSTRAINT rx_characteristics_955_pkey PRIMARY KEY (subject_id);


--
-- Name: rx_competitor_category_map rx_competitor_category_map_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_competitor_category_map
    ADD CONSTRAINT rx_competitor_category_map_pkey PRIMARY KEY (source_column, raw_value, normalized_class, rule);


--
-- Name: rx_competitor_dedupe rx_competitor_dedupe_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_competitor_dedupe
    ADD CONSTRAINT rx_competitor_dedupe_pkey PRIMARY KEY (candidate_id);


--
-- Name: rx_competitor_features_1849 rx_competitor_features_1849_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_competitor_features_1849
    ADD CONSTRAINT rx_competitor_features_1849_pkey PRIMARY KEY (subject_id);


--
-- Name: rx_competitor_outlets rx_competitor_outlets_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_competitor_outlets
    ADD CONSTRAINT rx_competitor_outlets_pkey PRIMARY KEY (candidate_id);


--
-- Name: rx_density_955 rx_density_955_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_density_955
    ADD CONSTRAINT rx_density_955_pkey PRIMARY KEY (subject_id);


--
-- Name: rx_feature rx_feature_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_feature
    ADD CONSTRAINT rx_feature_pkey PRIMARY KEY (track, rid, column_name);


--
-- Name: rx_matrix_1849_recovered rx_matrix_1849_recovered_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_matrix_1849_recovered
    ADD CONSTRAINT rx_matrix_1849_recovered_pkey PRIMARY KEY (subject_id);


--
-- Name: rx_parking_audit rx_parking_audit_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_parking_audit
    ADD CONSTRAINT rx_parking_audit_pkey PRIMARY KEY (topic, value);


--
-- Name: rx_parking_recovery_1849 rx_parking_recovery_1849_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_parking_recovery_1849
    ADD CONSTRAINT rx_parking_recovery_1849_pkey PRIMARY KEY (subject_id);


--
-- Name: rx_q1_q5_scores_955 rx_q1_q5_scores_955_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_q1_q5_scores_955
    ADD CONSTRAINT rx_q1_q5_scores_955_pkey PRIMARY KEY (subject_id);


--
-- Name: rx_walk_iso rx_walk_iso_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_walk_iso
    ADD CONSTRAINT rx_walk_iso_pkey PRIMARY KEY (track, rid);


--
-- Name: rx_walk_poly rx_walk_poly_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_walk_poly
    ADD CONSTRAINT rx_walk_poly_pkey PRIMARY KEY (track, rid);


--
-- Name: rx_wd_hit rx_wd_hit_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_wd_hit
    ADD CONSTRAINT rx_wd_hit_pkey PRIMARY KEY (track, rid, canon_uid);


--
-- Name: rx_wd_hit_x rx_wd_hit_x_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_wd_hit_x
    ADD CONSTRAINT rx_wd_hit_x_pkey PRIMARY KEY (track, rid, canon_uid);


--
-- Name: rx_worldpop_status rx_worldpop_status_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_worldpop_status
    ADD CONSTRAINT rx_worldpop_status_pkey PRIMARY KEY (track, subject_id, colname);


--
-- Name: rx_wp_overlay rx_wp_overlay_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_wp_overlay
    ADD CONSTRAINT rx_wp_overlay_pkey PRIMARY KEY (track, rid, colname);


--
-- Name: rx_wt_reach rx_wt_reach_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.rx_wt_reach
    ADD CONSTRAINT rx_wt_reach_pkey PRIMARY KEY (track, rid, vid);


--
-- Name: status_1849 status_1849_pkey; Type: CONSTRAINT; Schema: rcv_2026_11_09; Owner: -
--

ALTER TABLE ONLY rcv_2026_11_09.status_1849
    ADD CONSTRAINT status_1849_pkey PRIMARY KEY (subject_id, column_name);


--
-- Name: subject_features subject_features_pkey; Type: CONSTRAINT; Schema: sitewise_analytics; Owner: -
--

ALTER TABLE ONLY sitewise_analytics.subject_features
    ADD CONSTRAINT subject_features_pkey PRIMARY KEY (subject_id);


--
-- Name: transit_stop_reconciliation transit_stop_reconciliation_pkey; Type: CONSTRAINT; Schema: sitewise_analytics; Owner: -
--

ALTER TABLE ONLY sitewise_analytics.transit_stop_reconciliation
    ADD CONSTRAINT transit_stop_reconciliation_pkey PRIMARY KEY (canonical_identity);


--
-- Name: pois_master_poi_category_idx; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX pois_master_poi_category_idx ON demand_gen.pois_master USING btree (poi_category);


--
-- Name: pois_master_rep_geom_idx; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX pois_master_rep_geom_idx ON demand_gen.pois_master USING gist (rep_geom);


--
-- Name: pois_master_rep_geom_idx1; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX pois_master_rep_geom_idx1 ON demand_gen.pois_master USING gist (((rep_geom)::public.geography));


--
-- Name: pois_raw_cat_idx; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX pois_raw_cat_idx ON demand_gen.pois_raw USING btree (poi_category);


--
-- Name: pois_raw_geog_idx; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX pois_raw_geog_idx ON demand_gen.pois_raw USING gist (((rep_geom)::public.geography));


--
-- Name: states_way_idx; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX states_way_idx ON demand_gen.states USING gist (way);


--
-- Name: subject_poi_pairs_poi_category_idx; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX subject_poi_pairs_poi_category_idx ON demand_gen.subject_poi_pairs USING btree (poi_category);


--
-- Name: subject_poi_pairs_subject_id_idx; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX subject_poi_pairs_subject_id_idx ON demand_gen.subject_poi_pairs USING btree (subject_id);


--
-- Name: subjects_geom_idx; Type: INDEX; Schema: demand_gen; Owner: -
--

CREATE INDEX subjects_geom_idx ON demand_gen.subjects USING gist (geom);


--
-- Name: candidates_cat_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX candidates_cat_idx ON fnb_a.candidates USING btree (outlet_category);


--
-- Name: candidates_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX candidates_geom_idx ON fnb_a.candidates USING gist (geom);


--
-- Name: coord_check_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX coord_check_key_idx ON fnb_a.coord_check USING btree (outlet_key);


--
-- Name: demand_pois_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX demand_pois_geom_idx ON fnb_a.demand_pois USING gist (geom);


--
-- Name: district_income_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX district_income_key_idx ON fnb_a.district_income USING btree (state_key, district_key);


--
-- Name: dup_pairs_a_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX dup_pairs_a_idx ON fnb_a.dup_pairs USING btree (a_id);


--
-- Name: evidence_outlet_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX evidence_outlet_idx ON fnb_a.evidence USING btree (outlet_key);


--
-- Name: f_demand_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX f_demand_key_idx ON fnb_a.f_demand USING btree (outlet_key);


--
-- Name: f_roads_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX f_roads_key_idx ON fnb_a.f_roads USING btree (outlet_key);


--
-- Name: f_socioeconomic_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX f_socioeconomic_key_idx ON fnb_a.f_socioeconomic USING btree (outlet_key);


--
-- Name: f_transit_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX f_transit_key_idx ON fnb_a.f_transit USING btree (outlet_key);


--
-- Name: fnb_outlet_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX fnb_outlet_geom_idx ON fnb_a.fnb_outlet USING gist (geom);


--
-- Name: fnb_outlet_region_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX fnb_outlet_region_idx ON fnb_a.fnb_outlet USING btree (study_region);


--
-- Name: graph_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX graph_geom_idx ON fnb_a.graph USING gist (geom);


--
-- Name: graph_id_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX graph_id_idx ON fnb_a.graph USING btree (id);


--
-- Name: graph_nodes_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX graph_nodes_geom_idx ON fnb_a.graph_nodes USING gist (geom);


--
-- Name: graph_nodes_id_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX graph_nodes_id_idx ON fnb_a.graph_nodes USING btree (node_id);


--
-- Name: graph_source_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX graph_source_idx ON fnb_a.graph USING btree (source);


--
-- Name: graph_target_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX graph_target_idx ON fnb_a.graph USING btree (target);


--
-- Name: idx_duplicate_review_incoming; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX idx_duplicate_review_incoming ON fnb_a.duplicate_review USING btree (incoming_source_name, incoming_record_id);


--
-- Name: idx_fnb_outlet_natural_key; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX idx_fnb_outlet_natural_key ON fnb_a.fnb_outlet USING btree (source_provider, source_record_id);


--
-- Name: idx_fnb_outlet_stage_coords; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX idx_fnb_outlet_stage_coords ON fnb_a.fnb_outlet_stage USING btree (latitude, longitude);


--
-- Name: idx_refresh_run_started; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX idx_refresh_run_started ON fnb_a.refresh_run USING btree (started_at DESC);


--
-- Name: ix_sw_outlet_source_outlet_id; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX ix_sw_outlet_source_outlet_id ON fnb_a.outlet_source_ids USING btree (outlet_id);


--
-- Name: major_roads_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX major_roads_geom_idx ON fnb_a.major_roads USING gist (geom);


--
-- Name: net_edges_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX net_edges_geom_idx ON fnb_a.net_edges USING gist (geom);


--
-- Name: net_nodes_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX net_nodes_geom_idx ON fnb_a.net_nodes USING gist (geom);


--
-- Name: outlet_canonical_gid_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_canonical_gid_idx ON fnb_a.outlet_canonical USING btree (group_root);


--
-- Name: outlet_geo_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_geo_geom_idx ON fnb_a.outlet_geo USING gist (geom);


--
-- Name: outlet_geo_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_geo_key_idx ON fnb_a.outlet_geo USING btree (outlet_key);


--
-- Name: outlet_labels_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_labels_key_idx ON fnb_a.outlet_labels USING btree (outlet_key);


--
-- Name: outlet_labels_v2_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_labels_v2_key_idx ON fnb_a.outlet_labels_v2 USING btree (outlet_key);


--
-- Name: outlet_names_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_names_geom_idx ON fnb_a.outlet_names USING gist (geom);


--
-- Name: outlet_names_id_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_names_id_idx ON fnb_a.outlet_names USING btree (candidate_id);


--
-- Name: outlet_node_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_node_key_idx ON fnb_a.outlet_node USING btree (outlet_key);


--
-- Name: outlet_positive_label_outcome_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_positive_label_outcome_idx ON fnb_a.outlet_positive_label USING btree (label_outcome);


--
-- Name: outlet_scope_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_scope_key_idx ON fnb_a.outlet_scope USING btree (outlet_key);


--
-- Name: outlet_scope_region_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_scope_region_idx ON fnb_a.outlet_scope USING btree (study_region, main_category, verification_status);


--
-- Name: outlet_verification_status_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlet_verification_status_idx ON fnb_a.outlet_verification USING btree (verification_status);


--
-- Name: outlets_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlets_geom_idx ON fnb_a.outlets USING gist (geom);


--
-- Name: outlets_group_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX outlets_group_idx ON fnb_a.outlets USING btree (group_root);


--
-- Name: ov_places_lonlat_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX ov_places_lonlat_idx ON fnb_a.overture_places USING btree (longitude, latitude);


--
-- Name: ov_places_name_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX ov_places_name_idx ON fnb_a.overture_places USING btree (lower(name_primary));


--
-- Name: property_geospatial_feature_region_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX property_geospatial_feature_region_idx ON fnb_a.property_geospatial_feature USING btree (study_region);


--
-- Name: pu_competitors_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX pu_competitors_geom_idx ON fnb_a.pu_competitors USING gist (geom);


--
-- Name: pu_features_key_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX pu_features_key_idx ON fnb_a.pu_features USING btree (sample_key);


--
-- Name: pu_points_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX pu_points_geom_idx ON fnb_a.pu_points USING gist (geom);


--
-- Name: pu_points_kind_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX pu_points_kind_idx ON fnb_a.pu_points USING btree (kind);


--
-- Name: road_junctions_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX road_junctions_geom_idx ON fnb_a.road_junctions USING gist (geom);


--
-- Name: study_area_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX study_area_geom_idx ON fnb_a.study_area USING gist (geom);


--
-- Name: transit_poi_node_id_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX transit_poi_node_id_idx ON fnb_a.transit_poi_node USING btree (poi_id);


--
-- Name: transit_pois_geom_idx; Type: INDEX; Schema: fnb_a; Owner: -
--

CREATE INDEX transit_pois_geom_idx ON fnb_a.transit_pois USING gist (way);


--
-- Name: capture_frame_matches_session_state_idx; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX capture_frame_matches_session_state_idx ON fyp.capture_frame_matches USING btree (session_id, state);


--
-- Name: fyp_rental_properties_catalogue_id_uq; Type: INDEX; Schema: fyp; Owner: -
--

CREATE UNIQUE INDEX fyp_rental_properties_catalogue_id_uq ON fyp.rental_properties USING btree (catalogue_id);


--
-- Name: idx_360_frames_session; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_360_frames_session ON fyp.capture_frames USING btree (session_id);


--
-- Name: idx_360_jobs_session; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_360_jobs_session ON fyp.panorama_jobs USING btree (session_id);


--
-- Name: idx_360_sessions_property; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_360_sessions_property ON fyp.capture_sessions USING btree (property_id);


--
-- Name: idx_capture_frames_cloud_pending; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_capture_frames_cloud_pending ON fyp.capture_frames USING btree (cloud_sync_status) WHERE ((cloud_sync_status)::text = 'pending'::text);


--
-- Name: idx_panoramas_property; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_panoramas_property ON fyp.panoramas USING btree (property_id);


--
-- Name: idx_pec_category_status; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_pec_category_status ON fyp.property_enrichment_category USING btree (category, status);


--
-- Name: idx_pec_property; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_pec_property ON fyp.property_enrichment_category USING btree (property_id);


--
-- Name: idx_pec_status; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_pec_status ON fyp.property_enrichment_category USING btree (status);


--
-- Name: idx_photos_property; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_photos_property ON fyp.property_photos USING btree (property_id);


--
-- Name: idx_property_enquiry_created; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_property_enquiry_created ON fyp.property_enquiry USING btree (created_at DESC);


--
-- Name: idx_property_enquiry_property; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_property_enquiry_property ON fyp.property_enquiry USING btree (property_id);


--
-- Name: idx_property_enquiry_status; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_property_enquiry_status ON fyp.property_enquiry USING btree (status);


--
-- Name: idx_provider_verification_status; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_provider_verification_status ON fyp.provider_verification USING btree (status);


--
-- Name: idx_rp_city; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_rp_city ON fyp.rental_properties USING btree (city);


--
-- Name: idx_rp_geom; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_rp_geom ON fyp.rental_properties USING gist (geom);


--
-- Name: idx_rp_owner; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_rp_owner ON fyp.rental_properties USING btree (owner_id);


--
-- Name: idx_rp_price; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_rp_price ON fyp.rental_properties USING btree (rental_price);


--
-- Name: idx_rp_state; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_rp_state ON fyp.rental_properties USING btree (state);


--
-- Name: idx_rp_status; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX idx_rp_status ON fyp.rental_properties USING btree (verification_status, is_published);


--
-- Name: ix_agent_listing_assignment_agent; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_agent_listing_assignment_agent ON fyp.agent_listing_assignment USING btree (agent_id);


--
-- Name: ix_assessment_property_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_assessment_property_id ON fyp.assessment USING btree (property_id);


--
-- Name: ix_assessment_updated_at; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_assessment_updated_at ON fyp.assessment USING btree (updated_at);


--
-- Name: ix_assessment_user_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_assessment_user_id ON fyp.assessment USING btree (user_id);


--
-- Name: ix_listing_change_audit_actor_user_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_listing_change_audit_actor_user_id ON fyp.listing_change_audit USING btree (actor_user_id);


--
-- Name: ix_listing_change_audit_change_request_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_listing_change_audit_change_request_id ON fyp.listing_change_audit USING btree (change_request_id);


--
-- Name: ix_listing_change_audit_created_at; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_listing_change_audit_created_at ON fyp.listing_change_audit USING btree (created_at);


--
-- Name: ix_listing_change_audit_listing_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_listing_change_audit_listing_id ON fyp.listing_change_audit USING btree (listing_id);


--
-- Name: ix_listing_change_request_listing_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_listing_change_request_listing_id ON fyp.listing_change_request USING btree (listing_id);


--
-- Name: ix_listing_change_request_proposed_by; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_listing_change_request_proposed_by ON fyp.listing_change_request USING btree (proposed_by);


--
-- Name: ix_listing_change_request_status; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_listing_change_request_status ON fyp.listing_change_request USING btree (status);


--
-- Name: ix_ml_explanation_cache_claimed_at; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_ml_explanation_cache_claimed_at ON fyp.ml_explanation_cache USING btree (claimed_at);


--
-- Name: ix_ml_explanation_cache_property_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_ml_explanation_cache_property_id ON fyp.ml_explanation_cache USING btree (property_id);


--
-- Name: ix_ml_explanation_cache_status; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_ml_explanation_cache_status ON fyp.ml_explanation_cache USING btree (status);


--
-- Name: ix_notifications_recipient_created; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_notifications_recipient_created ON fyp.notifications USING btree (recipient_user_id, created_at);


--
-- Name: ix_notifications_recipient_unread; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_notifications_recipient_unread ON fyp.notifications USING btree (recipient_user_id, is_read);


--
-- Name: ix_property_verification_submitted_by; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_property_verification_submitted_by ON fyp.property_verification USING btree (submitted_by);


--
-- Name: ix_recommendation_result_batch; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_recommendation_result_batch ON fyp.recommendation_result USING btree (batch_id);


--
-- Name: ix_recommendation_result_user_batch; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_recommendation_result_user_batch ON fyp.recommendation_result USING btree (user_id, batch_id);


--
-- Name: ix_rental_properties_postcode; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_rental_properties_postcode ON fyp.rental_properties USING btree (postcode);


--
-- Name: ix_sw_listing_sources_property_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_sw_listing_sources_property_id ON fyp.property_listing_sources USING btree (property_id);


--
-- Name: ix_verification_audit_created_at; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_verification_audit_created_at ON fyp.verification_audit USING btree (created_at);


--
-- Name: ix_verification_audit_property_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_verification_audit_property_id ON fyp.verification_audit USING btree (property_id);


--
-- Name: ix_verification_audit_verification_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_verification_audit_verification_id ON fyp.verification_audit USING btree (verification_id);


--
-- Name: ix_verification_document_property_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_verification_document_property_id ON fyp.verification_document USING btree (property_id);


--
-- Name: ix_verification_document_verification_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX ix_verification_document_verification_id ON fyp.verification_document USING btree (verification_id);


--
-- Name: rental_properties_owner_user_idx; Type: INDEX; Schema: fyp; Owner: -
--

CREATE INDEX rental_properties_owner_user_idx ON fyp.rental_properties USING btree (owner_user_id);


--
-- Name: uq_panorama_jobs_session_live; Type: INDEX; Schema: fyp; Owner: -
--

CREATE UNIQUE INDEX uq_panorama_jobs_session_live ON fyp.panorama_jobs USING btree (session_id) WHERE (status = ANY (ARRAY['queued'::text, 'processing'::text]));


--
-- Name: uq_rental_properties_draft_request_key; Type: INDEX; Schema: fyp; Owner: -
--

CREATE UNIQUE INDEX uq_rental_properties_draft_request_key ON fyp.rental_properties USING btree (draft_request_key) WHERE (draft_request_key IS NOT NULL);


--
-- Name: uq_sw_listing_source_external_id; Type: INDEX; Schema: fyp; Owner: -
--

CREATE UNIQUE INDEX uq_sw_listing_source_external_id ON fyp.property_listing_sources USING btree (source_platform, source_listing_id) WHERE (source_listing_id IS NOT NULL);


--
-- Name: all_points_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX all_points_geom_idx ON fyp_features.all_points USING gist (geom);


--
-- Name: bufs_g3000_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX bufs_g3000_idx ON fyp_features.bufs USING gist (g3000);


--
-- Name: buildings_study_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX buildings_study_geom_idx ON fyp_features.buildings_study USING gist (geom);


--
-- Name: gat_trip_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX gat_trip_idx ON fyp_features.gtfs_active_trips USING btree (trip_uid, daytype);


--
-- Name: gdep_stop_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX gdep_stop_idx ON fyp_features.gtfs_dep USING btree (stop_uid, daytype);


--
-- Name: gsm_gix; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX gsm_gix ON fyp_features.gtfs_stop_modes USING gist (geom);


--
-- Name: gst_stop_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX gst_stop_idx ON fyp_features.gtfs_stop_times USING btree (stop_uid);


--
-- Name: gst_trip_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX gst_trip_idx ON fyp_features.gtfs_stop_times USING btree (trip_uid);


--
-- Name: gtfs_stops_gix; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX gtfs_stops_gix ON fyp_features.gtfs_stops USING gist (geom);


--
-- Name: iso_edges_source_record_id_cost_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX iso_edges_source_record_id_cost_idx ON fyp_features.iso_edges USING btree (source_record_id, cost);


--
-- Name: node_cost_source_record_id_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX node_cost_source_record_id_node_idx ON fyp_features.node_cost USING btree (source_record_id, node);


--
-- Name: osm_transit_pts_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX osm_transit_pts_geom_idx ON fyp_features.osm_transit_pts_v2 USING gist (geom);


--
-- Name: ped_deg_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX ped_deg_node_idx ON fyp_features.ped_deg USING btree (node);


--
-- Name: ped_junctions_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX ped_junctions_geom_idx ON fyp_features.ped_junctions_v2 USING gist (geom);


--
-- Name: pilot_reach_start_vid_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX pilot_reach_start_vid_node_idx ON fyp_features.pilot_reach USING btree (start_vid, node);


--
-- Name: prop_comp_source_record_id_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX prop_comp_source_record_id_idx ON fyp_features.prop_comp USING btree (source_record_id);


--
-- Name: prop_input_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX prop_input_geom_idx ON fyp_features.prop_input USING gist (geom);


--
-- Name: prop_reach2_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX prop_reach2_node_idx ON fyp_features.prop_reach2 USING btree (node);


--
-- Name: prop_reach2_start_vid_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX prop_reach2_start_vid_node_idx ON fyp_features.prop_reach2 USING btree (start_vid, node);


--
-- Name: prop_reach_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX prop_reach_idx ON fyp_features.prop_reach USING btree (start_vid, node);


--
-- Name: prop_reach_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX prop_reach_node_idx ON fyp_features.prop_reach USING btree (node);


--
-- Name: prop_snap2_start_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX prop_snap2_start_node_idx ON fyp_features.prop_snap2 USING btree (start_node);


--
-- Name: prop_stop_source_record_id_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX prop_stop_source_record_id_idx ON fyp_features.prop_stop USING btree (source_record_id);


--
-- Name: road_deg_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX road_deg_node_idx ON fyp_features.road_deg USING btree (node);


--
-- Name: road_junctions_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX road_junctions_geom_idx ON fyp_features.road_junctions_v2 USING gist (geom);


--
-- Name: roads_v2_way_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX roads_v2_way_idx ON fyp_features.roads_v2 USING gist (way);


--
-- Name: stop_snap_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX stop_snap_node_idx ON fyp_features.stop_snap USING btree (node_id);


--
-- Name: study_area_gix; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX study_area_gix ON fyp_features.study_area USING gist (geom);


--
-- Name: walk_deg_node_id_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_deg_node_id_idx ON fyp_features.walk_deg USING btree (node_id);


--
-- Name: walk_edges_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_edges_geom_idx ON fyp_features.walk_edges USING gist (way);


--
-- Name: walk_edges_source_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_edges_source_idx ON fyp_features.walk_edges USING btree (source);


--
-- Name: walk_edges_target_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_edges_target_idx ON fyp_features.walk_edges USING btree (target);


--
-- Name: walk_nodes_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_nodes_geom_idx ON fyp_features.walk_nodes USING gist (geom);


--
-- Name: walk_nodes_xy_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_nodes_xy_idx ON fyp_features.walk_nodes USING btree (x, y);


--
-- Name: walk_vertices_geom_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_vertices_geom_idx ON fyp_features.walk_vertices USING gist (geom);


--
-- Name: walk_vertices_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_vertices_node_idx ON fyp_features.walk_vertices USING btree (node_id);


--
-- Name: walk_vertices_xy_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX walk_vertices_xy_idx ON fyp_features.walk_vertices USING btree (x, y);


--
-- Name: we_components_node_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX we_components_node_idx ON fyp_features.we_components USING btree (node);


--
-- Name: we_edges_source_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX we_edges_source_idx ON fyp_features.we_edges USING btree (source);


--
-- Name: we_edges_target_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX we_edges_target_idx ON fyp_features.we_edges USING btree (target);


--
-- Name: we_edges_way_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX we_edges_way_idx ON fyp_features.we_edges USING gist (way);


--
-- Name: wsp_prop_idx; Type: INDEX; Schema: fyp_features; Owner: -
--

CREATE INDEX wsp_prop_idx ON fyp_features.walk_stop_pairs USING btree (source_record_id);


--
-- Name: gtfs_osm_reconciliation_gtfs_geom_idx; Type: INDEX; Schema: mrf_2026_11_06; Owner: -
--

CREATE INDEX gtfs_osm_reconciliation_gtfs_geom_idx ON mrf_2026_11_06.gtfs_osm_reconciliation USING gist (gtfs_geom);


--
-- Name: buf_b1000_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX buf_b1000_idx ON popfeat.buf USING gist (b1000);


--
-- Name: buf_b3000_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX buf_b3000_idx ON popfeat.buf USING gist (b3000);


--
-- Name: buf_b300_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX buf_b300_idx ON popfeat.buf USING gist (b300);


--
-- Name: buf_b500_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX buf_b500_idx ON popfeat.buf USING gist (b500);


--
-- Name: feat_way_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX feat_way_idx ON popfeat.feat USING gist (way);


--
-- Name: in_study_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX in_study_idx ON popfeat.in_study USING btree (osm_id);


--
-- Name: node_cands_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX node_cands_idx ON popfeat.node_cands USING gist (way);


--
-- Name: node_src_way_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX node_src_way_idx ON popfeat.node_src USING gist (way);


--
-- Name: pairs_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX pairs_idx ON popfeat.pairs USING btree (id);


--
-- Name: poly_cands_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX poly_cands_idx ON popfeat.poly_cands USING gist (way);


--
-- Name: poly_src_osm_id_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX poly_src_osm_id_idx ON popfeat.poly_src USING btree (osm_id);


--
-- Name: property_pass_locations_geom_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX property_pass_locations_geom_idx ON popfeat.property_pass_locations USING gist (geom);


--
-- Name: study_rings_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX study_rings_idx ON popfeat.study_rings USING gist (g);


--
-- Name: tiles2_env_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX tiles2_env_idx ON popfeat.tiles2 USING gist (env);


--
-- Name: tiles_env_idx; Type: INDEX; Schema: popfeat; Owner: -
--

CREATE INDEX tiles_env_idx ON popfeat.tiles USING gist (env);


--
-- Name: rd_candidates_assessment_idx; Type: INDEX; Schema: project1; Owner: -
--

CREATE INDEX rd_candidates_assessment_idx ON project1.routing_design_candidates USING btree (assessment_id, question_id) WHERE (assessment_id IS NOT NULL);


--
-- Name: rd_candidates_call_idx; Type: INDEX; Schema: project1; Owner: -
--

CREATE INDEX rd_candidates_call_idx ON project1.routing_design_candidates USING btree (call_id);


--
-- Name: rd_candidates_status_idx; Type: INDEX; Schema: project1; Owner: -
--

CREATE INDEX rd_candidates_status_idx ON project1.routing_design_candidates USING btree (status, owner_review_required);


--
-- Name: rd_events_candidate_idx; Type: INDEX; Schema: project1; Owner: -
--

CREATE INDEX rd_events_candidate_idx ON project1.routing_design_events USING btree (candidate_id, created_at);


--
-- Name: rd_rules_one_active_per_question; Type: INDEX; Schema: project1; Owner: -
--

CREATE UNIQUE INDEX rd_rules_one_active_per_question ON project1.routing_design_rules USING btree (assessment_id, question_id) WHERE (status = 'ACTIVE'::text);


--
-- Name: attempts_run_attempt_stage_key; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE UNIQUE INDEX attempts_run_attempt_stage_key ON project1_ai.attempts USING btree (run_id, attempt_no, stage);


--
-- Name: bdj_results_assessment_idx; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX bdj_results_assessment_idx ON project1_ai.bdj_results USING btree (assessment_id, assessment_revision, created_at DESC);


--
-- Name: bdj_results_owner_recent_idx; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX bdj_results_owner_recent_idx ON project1_ai.bdj_results USING btree (owner_user_id, created_at DESC);


--
-- Name: explanation_results_current_idx; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX explanation_results_current_idx ON project1_ai.explanation_results USING btree (assessment_id, snapshot_id, question_id, created_at DESC) WHERE (stale_reason IS NULL);


--
-- Name: explanation_results_owner_idx; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX explanation_results_owner_idx ON project1_ai.explanation_results USING btree (owner_user_id, created_at DESC);


--
-- Name: ix_bdj_auth_consumption_run; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX ix_bdj_auth_consumption_run ON project1_ai.bdj_authorization_consumptions USING btree (run_id);


--
-- Name: ix_bdj_real_auth_lookup; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX ix_bdj_real_auth_lookup ON project1_ai.bdj_real_data_authorizations USING btree (assessment_id, assessment_revision, expires_at);


--
-- Name: ix_bdj_validation_diagnostics_result; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX ix_bdj_validation_diagnostics_result ON project1_ai.bdj_validation_diagnostics USING btree (result_id, stage, ordinal);


--
-- Name: qg_explanation_audit_candidate_idx; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX qg_explanation_audit_candidate_idx ON project1_ai.qg_explanation_audit USING btree (assessment_id, candidate_id, recorded_at DESC);


--
-- Name: qg_explanation_audit_owner_idx; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX qg_explanation_audit_owner_idx ON project1_ai.qg_explanation_audit USING btree (owner_user_id, recorded_at DESC);


--
-- Name: qg_explanation_event_audit_idx; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX qg_explanation_event_audit_idx ON project1_ai.qg_explanation_audit_events USING btree (audit_id, occurred_at DESC);


--
-- Name: qg_explanation_event_owner_idx; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE INDEX qg_explanation_event_owner_idx ON project1_ai.qg_explanation_audit_events USING btree (owner_user_id, occurred_at DESC);


--
-- Name: uq_bdj_real_auth_live; Type: INDEX; Schema: project1_ai; Owner: -
--

CREATE UNIQUE INDEX uq_bdj_real_auth_live ON project1_ai.bdj_real_data_authorizations USING btree (assessment_id, assessment_revision, source_fingerprint, ruleset_version, rules_sha256, prompt_sha256) WHERE (consumed_at IS NULL);


--
-- Name: _fnb_pts_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX _fnb_pts_geom_idx ON public._fnb_pts USING gist (geom);


--
-- Name: _poi_bus_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX _poi_bus_geom_idx ON public._poi_bus USING gist (way);


--
-- Name: _wp_tiles_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX _wp_tiles_geom_idx ON public._wp_tiles USING gist (geom);


--
-- Name: cq_release_authority_events_campaign_id_scope_event_no_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX cq_release_authority_events_campaign_id_scope_event_no_idx ON public.cq_release_authority_events USING btree (campaign_id, scope, event_no DESC);


--
-- Name: diva_roads_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX diva_roads_geom_idx ON public.diva_roads USING gist (geom);


--
-- Name: gadm_country_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX gadm_country_geom_idx ON public.gadm_country USING gist (geom);


--
-- Name: gadm_districts_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX gadm_districts_geom_idx ON public.gadm_districts USING gist (geom);


--
-- Name: gadm_states_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX gadm_states_geom_idx ON public.gadm_states USING gist (geom);


--
-- Name: idx_combined_roads_category; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_combined_roads_category ON public.combined_roads USING btree (road_category);


--
-- Name: idx_combined_roads_geom; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_combined_roads_geom ON public.combined_roads USING gist (geom);


--
-- Name: idx_hier_district; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_hier_district ON public.malaysia_admin_hierarchy USING btree (district_code);


--
-- Name: idx_hier_geom; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_hier_geom ON public.malaysia_admin_hierarchy USING gist (geom);


--
-- Name: idx_hier_state; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_hier_state ON public.malaysia_admin_hierarchy USING btree (state_code);


--
-- Name: ix_assessment_property_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assessment_property_id ON public.assessment USING btree (property_id);


--
-- Name: ix_assessment_updated_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assessment_updated_at ON public.assessment USING btree (updated_at);


--
-- Name: ix_assessment_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assessment_user_id ON public.assessment USING btree (user_id);


--
-- Name: ix_bcb_owner_assessment; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bcb_owner_assessment ON public.m2_business_contexts USING btree (owner_user_id, assessment_id, created_at);


--
-- Name: ix_bdj_admissions_actor; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bdj_admissions_actor ON public.m2_bdj_objective_admissions USING btree (actor_user_id, assessment_id);


--
-- Name: ix_bdj_admissions_confirmation; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bdj_admissions_confirmation ON public.m2_bdj_objective_admissions USING btree (confirmation_id, created_at);


--
-- Name: ix_bdj_decisions_actor; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bdj_decisions_actor ON public.m2_bdj_objective_decisions USING btree (decided_by, decided_at);


--
-- Name: ix_bdj_decisions_proposal; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bdj_decisions_proposal ON public.m2_bdj_objective_decisions USING btree (proposal_id);


--
-- Name: ix_bdj_proposals_evaluation; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bdj_proposals_evaluation ON public.m2_bdj_objective_proposals USING btree (evaluation_id);


--
-- Name: ix_bdj_proposals_owner_assessment; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bdj_proposals_owner_assessment ON public.m2_bdj_objective_proposals USING btree (owner_user_id, assessment_id, confirmation_revision);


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
-- Name: ix_cq_synthetic_execution_session; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cq_synthetic_execution_session ON public.cq_synthetic_execution_events USING btree (session_id, revision, created_at);


--
-- Name: ix_cq_synthetic_run_records; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cq_synthetic_run_records ON public.cq_synthetic_import_records USING btree (run_id, table_name);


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
-- Name: ix_m2_link_user; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_link_user ON public.m2_assessment_links USING btree (user_id);


--
-- Name: ix_m2_review_events_assessment_revision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_review_events_assessment_revision ON public.m2_review_events USING btree (assessment_id, assessment_revision);


--
-- Name: ix_m2_uncertainties_confirmation_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_m2_uncertainties_confirmation_id ON public.m2_confirmed_uncertainties USING btree (confirmation_id);


--
-- Name: ix_measurement_decisions_measure; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_measurement_decisions_measure ON public.m2_measurement_decisions USING btree (measurement_id, measurement_version, decided_at);


--
-- Name: ix_measurement_specs_objective; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_measurement_specs_objective ON public.m2_measurement_specs USING btree (objective_id, status);


--
-- Name: ix_ml_explanation_cache_claimed_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ml_explanation_cache_claimed_at ON public.ml_explanation_cache USING btree (claimed_at);


--
-- Name: ix_ml_explanation_cache_property_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ml_explanation_cache_property_id ON public.ml_explanation_cache USING btree (property_id);


--
-- Name: ix_ml_explanation_cache_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ml_explanation_cache_status ON public.ml_explanation_cache USING btree (status);


--
-- Name: ix_qg_auth_binding; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_qg_auth_binding ON public.m2_qg_authorizations USING btree (assessment_id, objective_id, measurement_id, measurement_version, source_fingerprint, prompt_version);


--
-- Name: ix_qg_candidates_assessment; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_qg_candidates_assessment ON public.m2_qg_candidates USING btree (assessment_id, objective_id, created_at);


--
-- Name: ix_qg_candidates_authorization; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_qg_candidates_authorization ON public.m2_qg_candidates USING btree (qg_authorization_id);


--
-- Name: ix_qg_recovery_exception_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_qg_recovery_exception_scope ON public.m2_qg_recovery_exceptions USING btree (assessment_id, objective_id, objective_decision_id);


--
-- Name: ix_users_email; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_users_email ON public.users USING btree (email);


--
-- Name: landscan_2024_st_convexhull_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX landscan_2024_st_convexhull_idx ON public.landscan_2024 USING gist (public.st_convexhull(rast));


--
-- Name: m2_bdj_objective_proposals_attempt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX m2_bdj_objective_proposals_attempt_idx ON public.m2_bdj_objective_proposals USING btree (assessment_id, run_id, attempt_no) WHERE (run_id IS NOT NULL);


--
-- Name: m2_qg_active_question_candidate_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX m2_qg_active_question_candidate_idx ON public.m2_qg_active_question USING btree (candidate_id);


--
-- Name: m2_qg_active_question_live_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX m2_qg_active_question_live_idx ON public.m2_qg_active_question USING btree (assessment_id, objective_id);


--
-- Name: m2_qg_active_question_supersedes_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX m2_qg_active_question_supersedes_key ON public.m2_qg_active_question USING btree (supersedes);


--
-- Name: m2_qg_candidate_reviews_reviewer_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX m2_qg_candidate_reviews_reviewer_idx ON public.m2_qg_candidate_reviews USING btree (reviewer_id);


--
-- Name: m2_qg_candidates_one_unresolved_additional; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX m2_qg_candidates_one_unresolved_additional ON public.m2_qg_candidates USING btree (assessment_id, objective_id, confirmation_id, assessment_revision) WHERE (((objective_id)::text ~~ 'proposal:%'::text) AND ((candidate_state)::text = ANY (ARRAY[('GENERATED'::character varying)::text, ('STRUCTURALLY_VALID'::character varying)::text, ('VALIDATED'::character varying)::text, ('UNDER_REVIEW'::character varying)::text])));


--
-- Name: m2_qg_v7_pool_decisions_assessment_id_question_row_id_event_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX m2_qg_v7_pool_decisions_assessment_id_question_row_id_event_idx ON public.m2_qg_v7_pool_decisions USING btree (assessment_id, question_row_id, event_no DESC);


--
-- Name: m2_qg_v7_questions_objective_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX m2_qg_v7_questions_objective_idx ON public.m2_qg_v7_questions USING btree (assessment_id, objective_id, created_at);


--
-- Name: pf_pop_driveg_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pf_pop_driveg_idx ON public.pf_pop USING gist (drive_isochrone_10min_geom);


--
-- Name: pf_pop_walkg_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pf_pop_walkg_idx ON public.pf_pop USING gist (walk_isochrone_10min_geom);


--
-- Name: planet_osm_line_osm_id_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_line_osm_id_idx ON public.planet_osm_line USING btree (osm_id);


--
-- Name: planet_osm_line_way_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_line_way_idx ON public.planet_osm_line USING gist (way);


--
-- Name: planet_osm_point_osm_id_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_point_osm_id_idx ON public.planet_osm_point USING btree (osm_id);


--
-- Name: planet_osm_point_way_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_point_way_idx ON public.planet_osm_point USING gist (way);


--
-- Name: planet_osm_polygon_osm_id_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_polygon_osm_id_idx ON public.planet_osm_polygon USING btree (osm_id);


--
-- Name: planet_osm_polygon_way_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_polygon_way_idx ON public.planet_osm_polygon USING gist (way);


--
-- Name: planet_osm_rels_node_members_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_rels_node_members_idx ON public.planet_osm_rels USING gin (public.planet_osm_member_ids(members, 'N'::character(1))) WITH (fastupdate=off);


--
-- Name: planet_osm_rels_way_members_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_rels_way_members_idx ON public.planet_osm_rels USING gin (public.planet_osm_member_ids(members, 'W'::character(1))) WITH (fastupdate=off);


--
-- Name: planet_osm_roads_osm_id_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_roads_osm_id_idx ON public.planet_osm_roads USING btree (osm_id);


--
-- Name: planet_osm_roads_way_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_roads_way_idx ON public.planet_osm_roads USING gist (way);


--
-- Name: planet_osm_ways_nodes_bucket_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX planet_osm_ways_nodes_bucket_idx ON public.planet_osm_ways USING gin (public.planet_osm_index_bucket(nodes)) WITH (fastupdate=off);


--
-- Name: pp_ls_drive10_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pp_ls_drive10_rid_idx ON public.pp_ls_drive10 USING btree (rid);


--
-- Name: pp_ls_walk10_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pp_ls_walk10_rid_idx ON public.pp_ls_walk10 USING btree (rid);


--
-- Name: pp_wp_drive10_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pp_wp_drive10_rid_idx ON public.pp_wp_drive10 USING btree (rid);


--
-- Name: pp_wp_drive15_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pp_wp_drive15_rid_idx ON public.pp_wp_drive15 USING btree (rid);


--
-- Name: pp_wp_walk10_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pp_wp_walk10_rid_idx ON public.pp_wp_walk10 USING btree (rid);


--
-- Name: pp_wp_walk15_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pp_wp_walk15_rid_idx ON public.pp_wp_walk15 USING btree (rid);


--
-- Name: pr_hit_dk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pr_hit_dk_idx ON public.pr_hit USING btree (dk);


--
-- Name: pr_hit_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pr_hit_rid_idx ON public.pr_hit USING btree (rid);


--
-- Name: pr_props_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pr_props_geom_idx ON public.pr_props USING gist (geom);


--
-- Name: pr_props_state_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pr_props_state_idx ON public.pr_props USING btree (state);


--
-- Name: pr_snap_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX pr_snap_rid_idx ON public.pr_snap USING btree (rid);


--
-- Name: pr_walk_poly_g600_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pr_walk_poly_g600_idx ON public.pr_walk_poly USING gist (g600);


--
-- Name: pr_walk_poly_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pr_walk_poly_idx ON public.pr_walk_poly USING gist (g900);


--
-- Name: pr_wt_reach_vid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pr_wt_reach_vid_idx ON public.pr_wt_reach USING btree (vid);


--
-- Name: psense_assign_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX psense_assign_idx ON public.psense_assign USING btree (id);


--
-- Name: psense_comp_strong_node_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_comp_strong_node_idx ON public.psense_comp_strong USING btree (node);


--
-- Name: psense_comp_walk_node_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_comp_walk_node_idx ON public.psense_comp_walk USING btree (node);


--
-- Name: psense_edges_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_geom_idx ON public.psense_edges USING gist (geom);


--
-- Name: psense_edges_scomp_strong_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_scomp_strong_idx ON public.psense_edges USING btree (scomp_strong);


--
-- Name: psense_edges_scomp_walk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_scomp_walk_idx ON public.psense_edges USING btree (scomp_walk);


--
-- Name: psense_edges_source_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_source_idx ON public.psense_edges USING btree (source);


--
-- Name: psense_edges_target_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_target_idx ON public.psense_edges USING btree (target);


--
-- Name: psense_edges_undir_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_undir_geom_idx ON public.psense_edges_undir USING gist (geom);


--
-- Name: psense_edges_undir_scomp_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_undir_scomp_idx ON public.psense_edges_undir USING btree (scomp_und);


--
-- Name: psense_edges_undir_source_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_undir_source_idx ON public.psense_edges_undir USING btree (source);


--
-- Name: psense_edges_undir_target_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_edges_undir_target_idx ON public.psense_edges_undir USING btree (target);


--
-- Name: psense_links_pair_subj_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_links_pair_subj_idx ON public.psense_links_pair USING btree (subject_id);


--
-- Name: psense_links_subj_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_links_subj_idx ON public.psense_links USING btree (subject_id);


--
-- Name: psense_oneway_rev_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX psense_oneway_rev_idx ON public.psense_oneway_rev USING btree (osm_id);


--
-- Name: psense_outlets_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_outlets_geom_idx ON public.psense_outlets USING gist (geom);


--
-- Name: psense_parking_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_parking_geom_idx ON public.psense_parking USING gist (geom);


--
-- Name: psense_stations_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_stations_geom_idx ON public.psense_stations USING gist (geom);


--
-- Name: psense_street_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_street_geom_idx ON public.psense_street_parking USING gist (geom);


--
-- Name: psense_verts_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_verts_geom_idx ON public.psense_verts USING gist (geom);


--
-- Name: psense_verts_match_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_verts_match_idx ON public.psense_verts USING btree (round((public.st_x(geom))::numeric, 7), round((public.st_y(geom))::numeric, 7));


--
-- Name: psense_vin_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_vin_geom_idx ON public.psense_vin USING gist (geom);


--
-- Name: psense_vkey_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_vkey_idx ON public.psense_vkey USING btree (x, y, vid);


--
-- Name: psense_vnet_car_dst_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_vnet_car_dst_geom_idx ON public.psense_vnet_car_dst USING gist (geom);


--
-- Name: psense_vnet_car_out_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_vnet_car_out_geom_idx ON public.psense_vnet_car_out USING gist (geom);


--
-- Name: psense_vnet_undir_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_vnet_undir_geom_idx ON public.psense_vnet_undir USING gist (geom);


--
-- Name: psense_vnet_walk_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_vnet_walk_geom_idx ON public.psense_vnet_walk USING gist (geom);


--
-- Name: psense_vout_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX psense_vout_geom_idx ON public.psense_vout USING gist (geom);


--
-- Name: pz_coords_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pz_coords_geom_idx ON public.pz_coords USING gist (geom);


--
-- Name: pz_props_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pz_props_geom_idx ON public.pz_props USING gist (geom);


--
-- Name: pzu_points_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pzu_points_geom_idx ON public.pzu_points USING gist (geom);


--
-- Name: uf_pop_driveg_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX uf_pop_driveg_idx ON public.uf_pop USING gist (drive_isochrone_10min_geom);


--
-- Name: uf_pop_walkg_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX uf_pop_walkg_idx ON public.uf_pop USING gist (walk_isochrone_10min_geom);


--
-- Name: ug_st_stop_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_st_stop_idx ON public.ug_stop_time USING btree (stop_uid);


--
-- Name: ug_st_trip_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_st_trip_idx ON public.ug_stop_time USING btree (feed, trip_id);


--
-- Name: ug_stop_feed_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_stop_feed_idx ON public.ug_stop USING btree (feed);


--
-- Name: ug_stop_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_stop_geom_idx ON public.ug_stop USING gist (geom);


--
-- Name: ug_stop_parent_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_stop_parent_idx ON public.ug_stop USING btree (feed, parent_station);


--
-- Name: ug_stop_ref_canon_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_stop_ref_canon_geom_idx ON public.ug_stop_ref USING gist (canon_geom);


--
-- Name: ug_stop_ref_canon_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_stop_ref_canon_idx ON public.ug_stop_ref USING btree (canon_uid);


--
-- Name: ug_stop_ref_uid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_stop_ref_uid_idx ON public.ug_stop_ref USING btree (stop_uid);


--
-- Name: ug_stop_snap_uid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_stop_snap_uid_idx ON public.ug_stop_snap USING btree (canon_uid);


--
-- Name: ug_stop_snap_vid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_stop_snap_vid_idx ON public.ug_stop_snap USING btree (vid);


--
-- Name: ug_svc_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_svc_idx ON public.ug_service_date USING btree (feed, ymd, service_id);


--
-- Name: ug_trip_id_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_trip_id_idx ON public.ug_trip USING btree (feed, trip_id);


--
-- Name: ug_trip_svc_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ug_trip_svc_idx ON public.ug_trip USING btree (feed, service_id);


--
-- Name: up_ls_drive10_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX up_ls_drive10_rid_idx ON public.up_ls_drive10 USING btree (rid);


--
-- Name: up_ls_walk10_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX up_ls_walk10_rid_idx ON public.up_ls_walk10 USING btree (rid);


--
-- Name: up_wp_drive10_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX up_wp_drive10_rid_idx ON public.up_wp_drive10 USING btree (rid);


--
-- Name: up_wp_drive15_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX up_wp_drive15_rid_idx ON public.up_wp_drive15 USING btree (rid);


--
-- Name: up_wp_walk10_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX up_wp_walk10_rid_idx ON public.up_wp_walk10 USING btree (rid);


--
-- Name: up_wp_walk15_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX up_wp_walk15_rid_idx ON public.up_wp_walk15 USING btree (rid);


--
-- Name: uq_m2_link_m2_active; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_m2_link_m2_active ON public.m2_assessment_links USING btree (m2_assessment_id) WHERE (revoked_at IS NULL);


--
-- Name: uq_m2_link_marketplace_active; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_m2_link_marketplace_active ON public.m2_assessment_links USING btree (marketplace_assessment_id) WHERE (revoked_at IS NULL);


--
-- Name: uq_qg_authorization_v7_consent; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_qg_authorization_v7_consent ON public.m2_qg_authorizations USING btree (v7_consent_id) WHERE (v7_consent_id IS NOT NULL);


--
-- Name: uq_qg_recovery_exception_active; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_qg_recovery_exception_active ON public.m2_qg_recovery_exceptions USING btree (prior_authorization_id) WHERE (revoked_at IS NULL);


--
-- Name: ur_carnode_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_carnode_geom_idx ON public.ur_carnode USING gist (geom);


--
-- Name: ur_comp_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_comp_idx ON public.ur_comp USING btree (grp, component, n);


--
-- Name: ur_fac_route_dk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_fac_route_dk_idx ON public.ur_fac_route USING btree (dk, ymd);


--
-- Name: ur_fac_service_dk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ur_fac_service_dk_idx ON public.ur_fac_service USING btree (dk);


--
-- Name: ur_facility_dk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ur_facility_dk_idx ON public.ur_facility USING btree (dk);


--
-- Name: ur_facility_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_facility_geom_idx ON public.ur_facility USING gist (geom);


--
-- Name: ur_hit_dk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_hit_dk_idx ON public.ur_hit USING btree (dk);


--
-- Name: ur_hit_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_hit_rid_idx ON public.ur_hit USING btree (rid);


--
-- Name: ur_road_cat_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_road_cat_idx ON public.ur_road USING btree (road_category);


--
-- Name: ur_road_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_road_geom_idx ON public.ur_road USING gist (geom);


--
-- Name: ur_road_major_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_road_major_geom_idx ON public.ur_road USING gist (geom) WHERE is_major;


--
-- Name: ur_road_major_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_road_major_idx ON public.ur_road USING btree (is_major);


--
-- Name: ur_snap_rid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ur_snap_rid_idx ON public.ur_snap USING btree (rid);


--
-- Name: ur_stop_dk_uid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_stop_dk_uid_idx ON public.ur_stop_dk USING btree (stop_uid);


--
-- Name: ur_vdeg_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_vdeg_geom_idx ON public.ur_vdeg USING gist (geom);


--
-- Name: ur_vdeg_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_vdeg_idx ON public.ur_vdeg USING btree (vid);


--
-- Name: ur_walk_poly_g600_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_walk_poly_g600_idx ON public.ur_walk_poly USING gist (g600);


--
-- Name: ur_walk_poly_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_walk_poly_idx ON public.ur_walk_poly USING gist (g900);


--
-- Name: ur_walknode_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_walknode_geom_idx ON public.ur_walknode USING gist (geom);


--
-- Name: ur_wt_reach_vid_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ur_wt_reach_vid_idx ON public.ur_wt_reach USING btree (vid);


--
-- Name: usense_props_geom_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usense_props_geom_idx ON public.usense_props USING gist (geom);


--
-- Name: usense_props_state_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usense_props_state_idx ON public.usense_props USING btree (state);


--
-- Name: worldpop_2025_constrained_st_convexhull_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX worldpop_2025_constrained_st_convexhull_idx ON public.worldpop_2025_constrained USING gist (public.st_convexhull(rast));


--
-- Name: rx_wt_reach_vid_idx; Type: INDEX; Schema: rcv_2026_11_09; Owner: -
--

CREATE INDEX rx_wt_reach_vid_idx ON rcv_2026_11_09.rx_wt_reach USING btree (track, vid);


--
-- Name: ix_sw_subject_features_competition; Type: INDEX; Schema: sitewise_analytics; Owner: -
--

CREATE INDEX ix_sw_subject_features_competition ON sitewise_analytics.subject_features USING btree (competitor_count_500m);


--
-- Name: ix_sw_subject_features_kind; Type: INDEX; Schema: sitewise_analytics; Owner: -
--

CREATE INDEX ix_sw_subject_features_kind ON sitewise_analytics.subject_features USING btree (sample_class, canonical_property_id);


--
-- Name: ix_sw_transit_stops_geom; Type: INDEX; Schema: sitewise_analytics; Owner: -
--

CREATE INDEX ix_sw_transit_stops_geom ON sitewise_analytics.transit_stop_reconciliation USING gist (geom);


--
-- Name: routing_design_events rd_events_append_only; Type: TRIGGER; Schema: project1; Owner: -
--

CREATE TRIGGER rd_events_append_only BEFORE DELETE OR UPDATE ON project1.routing_design_events FOR EACH ROW EXECUTE FUNCTION project1.rd_immutable_record();


--
-- Name: bdj_authorization_consumptions bdj_auth_consumption_append_only; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER bdj_auth_consumption_append_only BEFORE DELETE OR UPDATE ON project1_ai.bdj_authorization_consumptions FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: bdj_authorization_consumptions bdj_consumption_owner_guard; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER bdj_consumption_owner_guard BEFORE INSERT ON project1_ai.bdj_authorization_consumptions FOR EACH ROW EXECUTE FUNCTION project1_ai.bdj_consumption_owner_guard();


--
-- Name: bdj_real_data_authorizations bdj_real_auth_binding_immutable; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER bdj_real_auth_binding_immutable BEFORE UPDATE ON project1_ai.bdj_real_data_authorizations FOR EACH ROW EXECUTE FUNCTION project1_ai.bdj_real_auth_guard();


--
-- Name: attempt_receipts cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.attempt_receipts FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: attempts cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.attempts FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: bdj_raw_responses cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.bdj_raw_responses FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: bdj_result_findings cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.bdj_result_findings FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: bdj_result_sources cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.bdj_result_sources FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: bdj_result_validations cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.bdj_result_validations FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: bdj_results cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.bdj_results FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: finding_provenance cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.finding_provenance FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: runs cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.runs FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: schema_versions cp12_barrier; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON project1_ai.schema_versions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: attempt_receipts immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.attempt_receipts FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: attempts immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.attempts FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: bdj_objective_dispositions immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.bdj_objective_dispositions FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: bdj_raw_responses immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.bdj_raw_responses FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: bdj_result_findings immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.bdj_result_findings FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: bdj_result_sources immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.bdj_result_sources FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: bdj_result_validations immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.bdj_result_validations FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: bdj_results immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.bdj_results FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: explanation_result_validations immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.explanation_result_validations FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: explanation_results immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.explanation_results FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: finding_provenance immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.finding_provenance FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: qg_dispatch_outcomes immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.qg_dispatch_outcomes FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: runs immutable_history; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON project1_ai.runs FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();


--
-- Name: qg_explanation_audit qg_explanation_audit_append_only; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER qg_explanation_audit_append_only BEFORE DELETE OR UPDATE ON project1_ai.qg_explanation_audit FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();


--
-- Name: qg_explanation_audit qg_explanation_audit_no_truncate; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER qg_explanation_audit_no_truncate BEFORE TRUNCATE ON project1_ai.qg_explanation_audit FOR EACH STATEMENT EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();


--
-- Name: qg_explanation_audit_events qg_explanation_event_append_only; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER qg_explanation_event_append_only BEFORE DELETE OR UPDATE ON project1_ai.qg_explanation_audit_events FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();


--
-- Name: qg_explanation_audit_events qg_explanation_event_no_truncate; Type: TRIGGER; Schema: project1_ai; Owner: -
--

CREATE TRIGGER qg_explanation_event_no_truncate BEFORE TRUNCATE ON project1_ai.qg_explanation_audit_events FOR EACH STATEMENT EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();


--
-- Name: assessment_workflow_projection cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.assessment_workflow_projection FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_answer_revisions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_answer_revisions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_bank_versions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_bank_versions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_campaigns cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_campaigns FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_consent_events cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_consent_events FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_effective_answers cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_effective_answers FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_lifecycle_events cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_lifecycle_events FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_manifest_releases cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_manifest_releases FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_participants cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_participants FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_presentations cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_presentations FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_question_assignments cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_question_assignments FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_rejected_answer_events cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_rejected_answer_events FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_render_events cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_render_events FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_routing_decisions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_routing_decisions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_schema_migrations cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_schema_migrations FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_session_controls cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_session_controls FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_sessions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_sessions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_stimulus_deliveries cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_stimulus_deliveries FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_submission_receipts cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_submission_receipts FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_synthetic_cases cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_synthetic_cases FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_synthetic_execution_events cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_synthetic_execution_events FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_synthetic_execution_grants cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_synthetic_execution_grants FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_synthetic_import_records cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_synthetic_import_records FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_synthetic_import_retirements cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_synthetic_import_retirements FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_synthetic_import_runs cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_synthetic_import_runs FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: cq_synthetic_preview_grants cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.cq_synthetic_preview_grants FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: ee01_category_cells cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.ee01_category_cells FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: ee01_measurement_snapshots cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.ee01_measurement_snapshots FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: ee01_report_readbacks cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.ee01_report_readbacks FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: ee01_source_units cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.ee01_source_units FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_answer_revisions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_answer_revisions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_assessment_links cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_assessment_links FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_assessments cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_assessments FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_bdj_evaluations cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_bdj_evaluations FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_bdj_findings cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_bdj_findings FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_business_context_builds cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_business_context_builds FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_business_contexts cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_business_contexts FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_candidate_owner_reviews cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_candidate_owner_reviews FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_candidate_review_assignments cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_candidate_review_assignments FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_clarification_events cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_clarification_events FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_confirmation_snapshots cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_confirmation_snapshots FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_confirmed_uncertainties cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_confirmed_uncertainties FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_desired_options cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_desired_options FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_instrument_versions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_instrument_versions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_item_versions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_item_versions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_research_clarifications cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_research_clarifications FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_research_objective_sources cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_research_objective_sources FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_research_revisions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_research_revisions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_review_events cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_review_events FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_review_question_versions cp12_barrier; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp12_barrier BEFORE INSERT OR DELETE OR UPDATE ON public.m2_review_question_versions FOR EACH ROW EXECUTE FUNCTION cp12.write_barrier();


--
-- Name: m2_restored_v3_justification_decisions cp13b_additional_finding_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp13b_additional_finding_guard BEFORE INSERT ON public.m2_restored_v3_justification_decisions FOR EACH ROW EXECUTE FUNCTION public.cp13b_additional_finding_guard();


--
-- Name: m2_qg_authorizations cp13b_restored_authority_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp13b_restored_authority_guard BEFORE INSERT OR UPDATE ON public.m2_qg_authorizations FOR EACH ROW EXECUTE FUNCTION public.cp13b_restored_authority_guard();


--
-- Name: m2_qg_v7_execution_consents cp13b_restored_authority_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cp13b_restored_authority_guard BEFORE INSERT OR UPDATE ON public.m2_qg_v7_execution_consents FOR EACH ROW EXECUTE FUNCTION public.cp13b_restored_authority_guard();


--
-- Name: cq_answer_revisions cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_answer_revisions FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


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
-- Name: cq_synthetic_cases cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_synthetic_cases FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_synthetic_execution_events cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_synthetic_execution_events FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_synthetic_execution_grants cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_synthetic_execution_grants FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_synthetic_import_records cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_synthetic_import_records FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_synthetic_import_retirements cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_synthetic_import_retirements FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_synthetic_import_runs cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_synthetic_import_runs FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


--
-- Name: cq_synthetic_preview_grants cq_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_append_only BEFORE DELETE OR UPDATE ON public.cq_synthetic_preview_grants FOR EACH ROW EXECUTE FUNCTION public.cq_immutable_record();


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
-- Name: cq_release_authority_events cq_authority_binding; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_authority_binding BEFORE INSERT ON public.cq_release_authority_events FOR EACH ROW EXECUTE FUNCTION public.cq_release_authority_guard();


--
-- Name: cq_sessions cq_session_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_session_guard BEFORE UPDATE ON public.cq_sessions FOR EACH ROW EXECUTE FUNCTION public.cq_session_update_guard();


--
-- Name: cq_bank_versions cq_source_bank_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_source_bank_append_only BEFORE DELETE OR UPDATE ON public.cq_bank_versions FOR EACH ROW EXECUTE FUNCTION public.cq_source_bank_immutable_record();


--
-- Name: users cq_synthetic_login_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER cq_synthetic_login_guard BEFORE UPDATE ON public.users FOR EACH ROW EXECUTE FUNCTION public.cq_synthetic_profile_guard();


--
-- Name: ee01_source_units ee01_source_binding; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER ee01_source_binding BEFORE INSERT ON public.ee01_source_units FOR EACH ROW EXECUTE FUNCTION public.ee01_source_binding_guard();


--
-- Name: cq_release_authority_events immutable_cq_authority; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_cq_authority BEFORE DELETE OR UPDATE ON public.cq_release_authority_events FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();


--
-- Name: m2_restored_v3_justification_decisions immutable_decisions; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_decisions BEFORE DELETE OR UPDATE ON public.m2_restored_v3_justification_decisions FOR EACH ROW EXECUTE FUNCTION public.m2_restored_v3_decisions_immutable();


--
-- Name: m2_qg_live_question_revisions immutable_live_revision; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_live_revision BEFORE DELETE OR UPDATE ON public.m2_qg_live_question_revisions FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();


--
-- Name: m2_qg_v7_pool_decisions immutable_pool_decisions; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_pool_decisions BEFORE DELETE OR UPDATE ON public.m2_qg_v7_pool_decisions FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();


--
-- Name: assessment_workflow_projection immutable_projection; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_projection BEFORE DELETE OR UPDATE ON public.assessment_workflow_projection FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_qg_live_question_revisions live_revision_binding; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER live_revision_binding BEFORE INSERT ON public.m2_qg_live_question_revisions FOR EACH ROW EXECUTE FUNCTION public.m2_qg_live_revision_guard();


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
-- Name: m2_bdj_objective_admissions m2_bdj_admission_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bdj_admission_append_only BEFORE DELETE OR UPDATE ON public.m2_bdj_objective_admissions FOR EACH ROW EXECUTE FUNCTION public.m2_bdj_admission_reject_mutation();


--
-- Name: m2_bdj_objective_proposals m2_bdj_proposal_source_binding_trg; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_bdj_proposal_source_binding_trg BEFORE INSERT OR UPDATE OF run_id, source_fingerprint ON public.m2_bdj_objective_proposals FOR EACH ROW EXECUTE FUNCTION public.m2_bdj_proposal_source_binding();


--
-- Name: m2_research_clarifications m2_clarification_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_clarification_append_only BEFORE DELETE OR UPDATE ON public.m2_research_clarifications FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_measurement_decisions m2_measurement_decisions_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_measurement_decisions_append_only BEFORE DELETE OR UPDATE ON public.m2_measurement_decisions FOR EACH ROW EXECUTE FUNCTION public.m2_phase3b_reject_mutation();


--
-- Name: m2_measurement_specs m2_measurement_specs_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_measurement_specs_append_only BEFORE DELETE OR UPDATE ON public.m2_measurement_specs FOR EACH ROW EXECUTE FUNCTION public.m2_phase3b_reject_mutation();


--
-- Name: m2_research_objective_sources m2_objective_source_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_objective_source_append_only BEFORE DELETE OR UPDATE ON public.m2_research_objective_sources FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_candidate_owner_reviews m2_owner_review_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_owner_review_append_only BEFORE DELETE OR UPDATE ON public.m2_candidate_owner_reviews FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_qg_active_question m2_qg_active_question_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_active_question_append_only BEFORE DELETE OR UPDATE ON public.m2_qg_active_question FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_qg_active_question m2_qg_active_question_one_live; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_active_question_one_live BEFORE INSERT ON public.m2_qg_active_question FOR EACH ROW EXECUTE FUNCTION public.m2_qg_active_question_one_live();


--
-- Name: m2_qg_authorizations m2_qg_authorization_guard_trg; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_authorization_guard_trg BEFORE DELETE OR UPDATE ON public.m2_qg_authorizations FOR EACH ROW EXECUTE FUNCTION public.m2_qg_authorization_guard();


--
-- Name: m2_qg_authorizations m2_qg_authorizations_authority_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_authorizations_authority_guard BEFORE INSERT ON public.m2_qg_authorizations FOR EACH ROW EXECUTE FUNCTION public.m2_qg_objective_authority_guard();


--
-- Name: m2_qg_candidates m2_qg_candidates_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_candidates_append_only BEFORE DELETE OR UPDATE ON public.m2_qg_candidates FOR EACH ROW EXECUTE FUNCTION public.m2_phase3b_reject_mutation();


--
-- Name: m2_qg_candidates m2_qg_candidates_authority_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_candidates_authority_guard BEFORE INSERT ON public.m2_qg_candidates FOR EACH ROW EXECUTE FUNCTION public.m2_qg_objective_authority_guard();


--
-- Name: m2_qg_consent_consumptions m2_qg_consent_consumption_guard_trg; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_consent_consumption_guard_trg BEFORE INSERT OR DELETE OR UPDATE ON public.m2_qg_consent_consumptions FOR EACH ROW EXECUTE FUNCTION public.m2_qg_consent_consumption_guard();


--
-- Name: m2_qg_consent_grants m2_qg_consent_guard_trg; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_consent_guard_trg BEFORE INSERT OR DELETE OR UPDATE ON public.m2_qg_consent_grants FOR EACH ROW EXECUTE FUNCTION public.m2_qg_consent_guard();


--
-- Name: m2_qg_candidate_reviews m2_qg_review_requires_intention_trg; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_review_requires_intention_trg BEFORE INSERT OR UPDATE ON public.m2_qg_candidate_reviews FOR EACH ROW EXECUTE FUNCTION public.m2_qg_review_requires_intention();


--
-- Name: m2_qg_v7_questions m2_qg_v7_questions_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_v7_questions_guard BEFORE DELETE OR UPDATE ON public.m2_qg_v7_questions FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_questions_guard();


--
-- Name: m2_qg_v7_runs m2_qg_v7_runs_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_qg_v7_runs_append_only BEFORE DELETE OR UPDATE ON public.m2_qg_v7_runs FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();


--
-- Name: m2_review_question_versions m2_question_version_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_question_version_append_only BEFORE DELETE OR UPDATE ON public.m2_review_question_versions FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: m2_research_revisions m2_revision_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER m2_revision_append_only BEFORE DELETE OR UPDATE ON public.m2_research_revisions FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();


--
-- Name: cq_campaigns refresh_cq_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_cq_workflow AFTER INSERT ON public.cq_campaigns DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_cq_change();


--
-- Name: cq_sessions refresh_cq_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_cq_workflow AFTER INSERT ON public.cq_sessions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_cq_change();


--
-- Name: cq_submission_receipts refresh_cq_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_cq_workflow AFTER INSERT ON public.cq_submission_receipts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_cq_change();


--
-- Name: m2_assessments refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_assessments DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_bdj_evaluations refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_bdj_evaluations DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_bdj_findings refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_bdj_findings DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_business_context_builds refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_business_context_builds DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_business_contexts refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_business_contexts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_candidate_owner_reviews refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_candidate_owner_reviews DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_clarification_events refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_clarification_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_confirmation_snapshots refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_confirmation_snapshots DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_desired_options refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_desired_options DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_research_clarifications refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_research_clarifications DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_research_objective_sources refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_research_objective_sources DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_research_revisions refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_research_revisions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_review_events refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_review_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_review_question_versions refresh_workflow; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER refresh_workflow AFTER INSERT OR DELETE OR UPDATE ON public.m2_review_question_versions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.m2_workflow_change();


--
-- Name: m2_qg_authorizations v7_authority_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER v7_authority_guard BEFORE INSERT OR UPDATE ON public.m2_qg_authorizations FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_authority_guard();


--
-- Name: m2_qg_v7_execution_consents v7_execution_consent_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER v7_execution_consent_guard BEFORE DELETE OR UPDATE ON public.m2_qg_v7_execution_consents FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_execution_consent_guard();


--
-- Name: outlet_positive_label outlet_positive_label_outlet_fk; Type: FK CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.outlet_positive_label
    ADD CONSTRAINT outlet_positive_label_outlet_fk FOREIGN KEY (outlet_id) REFERENCES fnb_a.fnb_outlet(outlet_id) ON DELETE CASCADE;


--
-- Name: outlet_source_ids outlet_source_ids_outlet_id_fkey; Type: FK CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.outlet_source_ids
    ADD CONSTRAINT outlet_source_ids_outlet_id_fkey FOREIGN KEY (outlet_id) REFERENCES fnb_a.fnb_outlet(outlet_id) ON DELETE CASCADE;


--
-- Name: outlet_verification outlet_verification_outlet_fk; Type: FK CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.outlet_verification
    ADD CONSTRAINT outlet_verification_outlet_fk FOREIGN KEY (outlet_id) REFERENCES fnb_a.fnb_outlet(outlet_id) ON DELETE CASCADE;


--
-- Name: property_geospatial_feature property_geospatial_feature_property_fk; Type: FK CONSTRAINT; Schema: fnb_a; Owner: -
--

ALTER TABLE ONLY fnb_a.property_geospatial_feature
    ADD CONSTRAINT property_geospatial_feature_property_fk FOREIGN KEY (property_key) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: agent_listing_assignment agent_listing_assignment_listing_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.agent_listing_assignment
    ADD CONSTRAINT agent_listing_assignment_listing_id_fkey FOREIGN KEY (listing_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: ai_explanation ai_explanation_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.ai_explanation
    ADD CONSTRAINT ai_explanation_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(user_id);


--
-- Name: assessment assessment_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.assessment
    ADD CONSTRAINT assessment_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(user_id);


--
-- Name: capture_frame_matches capture_frame_matches_session_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_frame_matches
    ADD CONSTRAINT capture_frame_matches_session_id_fkey FOREIGN KEY (session_id) REFERENCES fyp.capture_sessions(id) ON DELETE CASCADE;


--
-- Name: capture_frames capture_frames_session_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_frames
    ADD CONSTRAINT capture_frames_session_id_fkey FOREIGN KEY (session_id) REFERENCES fyp.capture_sessions(id) ON DELETE CASCADE;


--
-- Name: entrepreneur_preferences entrepreneur_preferences_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.entrepreneur_preferences
    ADD CONSTRAINT entrepreneur_preferences_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(user_id);


--
-- Name: favorite_property favorite_property_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.favorite_property
    ADD CONSTRAINT favorite_property_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(user_id);


--
-- Name: capture_frame_images fk_capture_frame_images_frame; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.capture_frame_images
    ADD CONSTRAINT fk_capture_frame_images_frame FOREIGN KEY (frame_id) REFERENCES fyp.capture_frames(id) ON DELETE CASCADE;


--
-- Name: property_subject_links fyp_psl_catalogue_id_fk; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_subject_links
    ADD CONSTRAINT fyp_psl_catalogue_id_fk FOREIGN KEY (sitewise_property_id) REFERENCES fyp.rental_properties(catalogue_id) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: listing_change_audit listing_change_audit_actor_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.listing_change_audit
    ADD CONSTRAINT listing_change_audit_actor_user_id_fkey FOREIGN KEY (actor_user_id) REFERENCES public.users(user_id);


--
-- Name: listing_change_audit listing_change_audit_change_request_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.listing_change_audit
    ADD CONSTRAINT listing_change_audit_change_request_id_fkey FOREIGN KEY (change_request_id) REFERENCES fyp.listing_change_request(change_request_id);


--
-- Name: listing_change_audit listing_change_audit_listing_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.listing_change_audit
    ADD CONSTRAINT listing_change_audit_listing_id_fkey FOREIGN KEY (listing_id) REFERENCES fyp.rental_properties(id);


--
-- Name: listing_change_request listing_change_request_listing_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.listing_change_request
    ADD CONSTRAINT listing_change_request_listing_id_fkey FOREIGN KEY (listing_id) REFERENCES fyp.rental_properties(id);


--
-- Name: listing_change_request listing_change_request_proposed_by_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.listing_change_request
    ADD CONSTRAINT listing_change_request_proposed_by_fkey FOREIGN KEY (proposed_by) REFERENCES public.users(user_id);


--
-- Name: listing_change_request listing_change_request_reviewed_by_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.listing_change_request
    ADD CONSTRAINT listing_change_request_reviewed_by_fkey FOREIGN KEY (reviewed_by) REFERENCES public.users(user_id);


--
-- Name: notifications notifications_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.notifications
    ADD CONSTRAINT notifications_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id);


--
-- Name: notifications notifications_recipient_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.notifications
    ADD CONSTRAINT notifications_recipient_user_id_fkey FOREIGN KEY (recipient_user_id) REFERENCES public.users(user_id);


--
-- Name: panorama_jobs panorama_jobs_session_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.panorama_jobs
    ADD CONSTRAINT panorama_jobs_session_id_fkey FOREIGN KEY (session_id) REFERENCES fyp.capture_sessions(id) ON DELETE CASCADE;


--
-- Name: panoramas panoramas_session_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.panoramas
    ADD CONSTRAINT panoramas_session_id_fkey FOREIGN KEY (session_id) REFERENCES fyp.capture_sessions(id) ON DELETE CASCADE;


--
-- Name: property_enquiry property_enquiry_enquirer_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_enquiry
    ADD CONSTRAINT property_enquiry_enquirer_user_id_fkey FOREIGN KEY (enquirer_user_id) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: property_enquiry property_enquiry_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_enquiry
    ADD CONSTRAINT property_enquiry_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_enrichment_category property_enrichment_category_property_fk; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_enrichment_category
    ADD CONSTRAINT property_enrichment_category_property_fk FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_feature_freshness property_feature_freshness_property_fk; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_feature_freshness
    ADD CONSTRAINT property_feature_freshness_property_fk FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_features property_features_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_features
    ADD CONSTRAINT property_features_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_geospatial_features property_geospatial_features_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_geospatial_features
    ADD CONSTRAINT property_geospatial_features_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_listing_sources property_listing_sources_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_listing_sources
    ADD CONSTRAINT property_listing_sources_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_listing_verification property_listing_verification_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_listing_verification
    ADD CONSTRAINT property_listing_verification_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_listing_verification property_listing_verification_reviewer_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_listing_verification
    ADD CONSTRAINT property_listing_verification_reviewer_user_id_fkey FOREIGN KEY (reviewer_user_id) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: property_photos property_photos_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_photos
    ADD CONSTRAINT property_photos_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_subject_links property_subject_links_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_subject_links
    ADD CONSTRAINT property_subject_links_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id) ON DELETE CASCADE;


--
-- Name: property_subject_links property_subject_links_subject_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_subject_links
    ADD CONSTRAINT property_subject_links_subject_id_fkey FOREIGN KEY (subject_id) REFERENCES demand_gen.subjects(subject_id) ON DELETE SET NULL;


--
-- Name: property_verification property_verification_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_verification
    ADD CONSTRAINT property_verification_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id);


--
-- Name: property_verification property_verification_reviewed_by_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_verification
    ADD CONSTRAINT property_verification_reviewed_by_fkey FOREIGN KEY (reviewed_by) REFERENCES public.users(user_id);


--
-- Name: property_verification property_verification_submitted_by_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.property_verification
    ADD CONSTRAINT property_verification_submitted_by_fkey FOREIGN KEY (submitted_by) REFERENCES public.users(user_id);


--
-- Name: provider_verification provider_verification_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.provider_verification
    ADD CONSTRAINT provider_verification_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(user_id) ON DELETE CASCADE;


--
-- Name: recommendation_result recommendation_result_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.recommendation_result
    ADD CONSTRAINT recommendation_result_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(user_id) ON DELETE CASCADE;


--
-- Name: rental_properties rental_properties_owner_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.rental_properties
    ADD CONSTRAINT rental_properties_owner_user_id_fkey FOREIGN KEY (owner_user_id) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: verification_audit verification_audit_admin_user_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_audit
    ADD CONSTRAINT verification_audit_admin_user_id_fkey FOREIGN KEY (admin_user_id) REFERENCES public.users(user_id);


--
-- Name: verification_audit verification_audit_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_audit
    ADD CONSTRAINT verification_audit_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id);


--
-- Name: verification_audit verification_audit_verification_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_audit
    ADD CONSTRAINT verification_audit_verification_id_fkey FOREIGN KEY (verification_id) REFERENCES fyp.property_verification(verification_id);


--
-- Name: verification_document verification_document_property_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_document
    ADD CONSTRAINT verification_document_property_id_fkey FOREIGN KEY (property_id) REFERENCES fyp.rental_properties(id);


--
-- Name: verification_document verification_document_uploaded_by_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_document
    ADD CONSTRAINT verification_document_uploaded_by_fkey FOREIGN KEY (uploaded_by) REFERENCES public.users(user_id);


--
-- Name: verification_document verification_document_verification_id_fkey; Type: FK CONSTRAINT; Schema: fyp; Owner: -
--

ALTER TABLE ONLY fyp.verification_document
    ADD CONSTRAINT verification_document_verification_id_fkey FOREIGN KEY (verification_id) REFERENCES fyp.property_verification(verification_id);


--
-- Name: routing_design_events routing_design_events_candidate_id_fkey; Type: FK CONSTRAINT; Schema: project1; Owner: -
--

ALTER TABLE ONLY project1.routing_design_events
    ADD CONSTRAINT routing_design_events_candidate_id_fkey FOREIGN KEY (candidate_id) REFERENCES project1.routing_design_candidates(id);


--
-- Name: routing_design_rules routing_design_rules_candidate_id_fkey; Type: FK CONSTRAINT; Schema: project1; Owner: -
--

ALTER TABLE ONLY project1.routing_design_rules
    ADD CONSTRAINT routing_design_rules_candidate_id_fkey FOREIGN KEY (candidate_id) REFERENCES project1.routing_design_candidates(id);


--
-- Name: routing_design_rules routing_design_rules_superseded_by_fkey; Type: FK CONSTRAINT; Schema: project1; Owner: -
--

ALTER TABLE ONLY project1.routing_design_rules
    ADD CONSTRAINT routing_design_rules_superseded_by_fkey FOREIGN KEY (superseded_by) REFERENCES project1.routing_design_rules(id);


--
-- Name: attempt_receipts attempt_receipts_run_id_owner_user_id_attempt_no_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.attempt_receipts
    ADD CONSTRAINT attempt_receipts_run_id_owner_user_id_attempt_no_fkey FOREIGN KEY (run_id, owner_user_id, attempt_no) REFERENCES project1_ai.attempts(run_id, owner_user_id, attempt_no);


--
-- Name: attempts attempts_run_id_owner_user_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.attempts
    ADD CONSTRAINT attempts_run_id_owner_user_id_fkey FOREIGN KEY (run_id, owner_user_id) REFERENCES project1_ai.runs(id, owner_user_id);


--
-- Name: bdj_authorization_consumptions bdj_authorization_consumptions_authorization_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_authorization_consumptions
    ADD CONSTRAINT bdj_authorization_consumptions_authorization_id_fkey FOREIGN KEY (authorization_id) REFERENCES project1_ai.bdj_real_data_authorizations(id);


--
-- Name: bdj_objective_dispositions bdj_objective_dispositions_attempt_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_objective_dispositions
    ADD CONSTRAINT bdj_objective_dispositions_attempt_fkey FOREIGN KEY (run_id, owner_user_id, attempt_no) REFERENCES project1_ai.attempts(run_id, owner_user_id, attempt_no);


--
-- Name: bdj_raw_responses bdj_raw_responses_result_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_raw_responses
    ADD CONSTRAINT bdj_raw_responses_result_id_fkey FOREIGN KEY (result_id) REFERENCES project1_ai.bdj_results(result_id) ON DELETE RESTRICT;


--
-- Name: bdj_result_findings bdj_result_findings_finding_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_result_findings
    ADD CONSTRAINT bdj_result_findings_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES public.m2_bdj_findings(id);


--
-- Name: bdj_result_findings bdj_result_findings_result_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_result_findings
    ADD CONSTRAINT bdj_result_findings_result_id_fkey FOREIGN KEY (result_id) REFERENCES project1_ai.bdj_results(result_id) ON DELETE RESTRICT;


--
-- Name: bdj_result_sources bdj_result_sources_result_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_result_sources
    ADD CONSTRAINT bdj_result_sources_result_id_fkey FOREIGN KEY (result_id) REFERENCES project1_ai.bdj_results(result_id) ON DELETE RESTRICT;


--
-- Name: bdj_result_validations bdj_result_validations_result_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_result_validations
    ADD CONSTRAINT bdj_result_validations_result_id_fkey FOREIGN KEY (result_id) REFERENCES project1_ai.bdj_results(result_id) ON DELETE RESTRICT;


--
-- Name: bdj_results bdj_results_assessment_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_results
    ADD CONSTRAINT bdj_results_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: bdj_results bdj_results_attempt_fk; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_results
    ADD CONSTRAINT bdj_results_attempt_fk FOREIGN KEY (run_id, owner_user_id, attempt_no) REFERENCES project1_ai.attempts(run_id, owner_user_id, attempt_no);


--
-- Name: bdj_validation_diagnostics bdj_validation_diagnostics_result_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.bdj_validation_diagnostics
    ADD CONSTRAINT bdj_validation_diagnostics_result_id_fkey FOREIGN KEY (result_id) REFERENCES project1_ai.bdj_results(result_id);


--
-- Name: explanation_result_validations explanation_result_validations_result_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.explanation_result_validations
    ADD CONSTRAINT explanation_result_validations_result_id_fkey FOREIGN KEY (result_id) REFERENCES project1_ai.explanation_results(result_id) ON DELETE RESTRICT;


--
-- Name: explanation_results explanation_results_attempt_fk; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.explanation_results
    ADD CONSTRAINT explanation_results_attempt_fk FOREIGN KEY (run_id, owner_user_id, attempt_no) REFERENCES project1_ai.attempts(run_id, owner_user_id, attempt_no);


--
-- Name: finding_provenance finding_provenance_assessment_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.finding_provenance
    ADD CONSTRAINT finding_provenance_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: finding_provenance finding_provenance_finding_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.finding_provenance
    ADD CONSTRAINT finding_provenance_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES public.m2_bdj_findings(id);


--
-- Name: finding_provenance finding_provenance_run_id_owner_user_id_attempt_no_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.finding_provenance
    ADD CONSTRAINT finding_provenance_run_id_owner_user_id_attempt_no_fkey FOREIGN KEY (run_id, owner_user_id, attempt_no) REFERENCES project1_ai.attempts(run_id, owner_user_id, attempt_no);


--
-- Name: qg_dispatch_outcomes qg_dispatch_outcomes_run_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_dispatch_outcomes
    ADD CONSTRAINT qg_dispatch_outcomes_run_id_fkey FOREIGN KEY (run_id) REFERENCES project1_ai.runs(id);


--
-- Name: qg_explanation_audit_events qg_explanation_audit_events_audit_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_explanation_audit_events
    ADD CONSTRAINT qg_explanation_audit_events_audit_id_fkey FOREIGN KEY (audit_id) REFERENCES project1_ai.qg_explanation_audit(audit_id);


--
-- Name: qg_explanation_audit_events qg_explanation_event_parent; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.qg_explanation_audit_events
    ADD CONSTRAINT qg_explanation_event_parent FOREIGN KEY (audit_id, owner_user_id) REFERENCES project1_ai.qg_explanation_audit(audit_id, owner_user_id);


--
-- Name: runs runs_assessment_id_fkey; Type: FK CONSTRAINT; Schema: project1_ai; Owner: -
--

ALTER TABLE ONLY project1_ai.runs
    ADD CONSTRAINT runs_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: assessment assessment_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment
    ADD CONSTRAINT assessment_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(user_id);


--
-- Name: assessment_workflow_projection assessment_workflow_projection_assessment_id_owner_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_workflow_projection
    ADD CONSTRAINT assessment_workflow_projection_assessment_id_owner_user_id_fkey FOREIGN KEY (assessment_id, owner_user_id) REFERENCES public.m2_assessments(id, owner_user_id);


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
-- Name: cq_collection_state cq_collection_state_campaign_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_collection_state
    ADD CONSTRAINT cq_collection_state_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.cq_campaigns(id) ON DELETE RESTRICT;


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
-- Name: cq_publication_targets cq_publication_targets_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_publication_targets
    ADD CONSTRAINT cq_publication_targets_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id) ON DELETE RESTRICT;


--
-- Name: cq_publication_targets cq_publication_targets_owner_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_publication_targets
    ADD CONSTRAINT cq_publication_targets_owner_user_id_fkey FOREIGN KEY (owner_user_id) REFERENCES public.users(user_id);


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
-- Name: cq_release_authority_events cq_release_authority_events_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_release_authority_events
    ADD CONSTRAINT cq_release_authority_events_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: cq_release_authority_events cq_release_authority_events_campaign_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_release_authority_events
    ADD CONSTRAINT cq_release_authority_events_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.cq_campaigns(id);


--
-- Name: cq_release_authority_events cq_release_authority_events_release_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_release_authority_events
    ADD CONSTRAINT cq_release_authority_events_release_id_fkey FOREIGN KEY (release_id) REFERENCES public.cq_manifest_releases(id);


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
-- Name: cq_synthetic_cases cq_synthetic_cases_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_cases
    ADD CONSTRAINT cq_synthetic_cases_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.cq_synthetic_import_runs(run_id);


--
-- Name: cq_synthetic_cases cq_synthetic_cases_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_cases
    ADD CONSTRAINT cq_synthetic_cases_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_sessions(id);


--
-- Name: cq_synthetic_execution_events cq_synthetic_execution_events_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_execution_events
    ADD CONSTRAINT cq_synthetic_execution_events_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.cq_synthetic_import_runs(run_id);


--
-- Name: cq_synthetic_execution_events cq_synthetic_execution_events_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_execution_events
    ADD CONSTRAINT cq_synthetic_execution_events_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.cq_synthetic_cases(session_id);


--
-- Name: cq_synthetic_execution_grants cq_synthetic_execution_grants_run_id_developer_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_execution_grants
    ADD CONSTRAINT cq_synthetic_execution_grants_run_id_developer_user_id_fkey FOREIGN KEY (run_id, developer_user_id) REFERENCES public.cq_synthetic_preview_grants(run_id, developer_user_id);


--
-- Name: cq_synthetic_import_records cq_synthetic_import_records_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_import_records
    ADD CONSTRAINT cq_synthetic_import_records_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.cq_synthetic_import_runs(run_id);


--
-- Name: cq_synthetic_import_retirements cq_synthetic_import_retirements_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_import_retirements
    ADD CONSTRAINT cq_synthetic_import_retirements_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.cq_synthetic_import_runs(run_id);


--
-- Name: cq_synthetic_import_runs cq_synthetic_import_runs_owner_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_import_runs
    ADD CONSTRAINT cq_synthetic_import_runs_owner_user_id_fkey FOREIGN KEY (owner_user_id) REFERENCES public.users(user_id);


--
-- Name: cq_synthetic_preview_grants cq_synthetic_preview_grants_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cq_synthetic_preview_grants
    ADD CONSTRAINT cq_synthetic_preview_grants_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.cq_synthetic_import_runs(run_id);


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
-- Name: m2_bdj_objective_admissions fk_admission_proposal_identity; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_admissions
    ADD CONSTRAINT fk_admission_proposal_identity FOREIGN KEY (proposal_id, assessment_id, confirmation_id, source_fingerprint) REFERENCES public.m2_bdj_objective_proposals(proposal_id, assessment_id, confirmation_id, source_fingerprint);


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
-- Name: m2_assessment_links fk_m2_link_assessment_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessment_links
    ADD CONSTRAINT fk_m2_link_assessment_user FOREIGN KEY (m2_assessment_id, user_id) REFERENCES public.m2_assessments(id, owner_user_id) ON DELETE RESTRICT;


--
-- Name: m2_assessment_links fk_m2_link_created_by; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessment_links
    ADD CONSTRAINT fk_m2_link_created_by FOREIGN KEY (created_by) REFERENCES public.users(user_id) ON DELETE RESTRICT;


--
-- Name: m2_assessment_links fk_m2_link_revoked_by; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessment_links
    ADD CONSTRAINT fk_m2_link_revoked_by FOREIGN KEY (revoked_by) REFERENCES public.users(user_id) ON DELETE RESTRICT;


--
-- Name: m2_assessment_links fk_m2_link_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_assessment_links
    ADD CONSTRAINT fk_m2_link_user FOREIGN KEY (user_id) REFERENCES public.users(user_id) ON DELETE RESTRICT;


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
-- Name: m2_measurement_decisions fk_measurement_decision_spec; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_measurement_decisions
    ADD CONSTRAINT fk_measurement_decision_spec FOREIGN KEY (measurement_id, measurement_version) REFERENCES public.m2_measurement_specs(measurement_id, measurement_version);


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
-- Name: m2_bdj_objective_decisions m2_bdj_objective_decisions_proposal_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_decisions
    ADD CONSTRAINT m2_bdj_objective_decisions_proposal_id_fkey FOREIGN KEY (proposal_id) REFERENCES public.m2_bdj_objective_proposals(proposal_id);


--
-- Name: m2_bdj_objective_proposals m2_bdj_objective_proposals_assessment_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_proposals
    ADD CONSTRAINT m2_bdj_objective_proposals_assessment_fkey FOREIGN KEY (run_id, assessment_id) REFERENCES project1_ai.runs(id, assessment_id) ON DELETE RESTRICT;


--
-- Name: m2_bdj_objective_proposals m2_bdj_objective_proposals_attempt_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_proposals
    ADD CONSTRAINT m2_bdj_objective_proposals_attempt_fkey FOREIGN KEY (run_id, attempt_no, attempt_stage) REFERENCES project1_ai.attempts(run_id, attempt_no, stage) ON DELETE RESTRICT;


--
-- Name: m2_bdj_objective_proposals m2_bdj_objective_proposals_owner_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_proposals
    ADD CONSTRAINT m2_bdj_objective_proposals_owner_fkey FOREIGN KEY (run_id, owner_user_id) REFERENCES project1_ai.runs(id, owner_user_id) ON DELETE RESTRICT;


--
-- Name: m2_bdj_objective_proposals m2_bdj_objective_proposals_revision_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_bdj_objective_proposals
    ADD CONSTRAINT m2_bdj_objective_proposals_revision_fkey FOREIGN KEY (run_id, confirmation_revision) REFERENCES project1_ai.runs(id, assessment_revision) ON DELETE RESTRICT;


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
-- Name: m2_candidate_owner_reviews m2_candidate_owner_reviews_candidate_id_reviewer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_candidate_owner_reviews
    ADD CONSTRAINT m2_candidate_owner_reviews_candidate_id_reviewer_id_fkey FOREIGN KEY (candidate_id, reviewer_id) REFERENCES public.m2_candidate_review_assignments(candidate_id, reviewer_id);


--
-- Name: m2_candidate_review_assignments m2_candidate_review_assignments_candidate_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_candidate_review_assignments
    ADD CONSTRAINT m2_candidate_review_assignments_candidate_id_fkey FOREIGN KEY (candidate_id) REFERENCES public.m2_review_question_versions(id);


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
-- Name: m2_qg_active_question m2_qg_active_question_candidate_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_active_question
    ADD CONSTRAINT m2_qg_active_question_candidate_id_fkey FOREIGN KEY (candidate_id) REFERENCES public.m2_qg_candidates(candidate_id) ON DELETE RESTRICT;


--
-- Name: m2_qg_active_question m2_qg_active_question_supersedes_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_active_question
    ADD CONSTRAINT m2_qg_active_question_supersedes_fkey FOREIGN KEY (supersedes) REFERENCES public.m2_qg_active_question(selection_id) ON DELETE RESTRICT;


--
-- Name: m2_qg_authorizations m2_qg_authorizations_objective_admission_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_authorizations
    ADD CONSTRAINT m2_qg_authorizations_objective_admission_id_fkey FOREIGN KEY (objective_admission_id) REFERENCES public.m2_bdj_objective_admissions(admission_id);


--
-- Name: m2_qg_authorizations m2_qg_authorizations_objective_decision_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_authorizations
    ADD CONSTRAINT m2_qg_authorizations_objective_decision_fkey FOREIGN KEY (objective_decision_id, confirmation_id) REFERENCES public.m2_bdj_objective_decisions(decision_id, confirmation_id);


--
-- Name: m2_qg_authorizations m2_qg_authorizations_restored_decision_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_authorizations
    ADD CONSTRAINT m2_qg_authorizations_restored_decision_id_fkey FOREIGN KEY (restored_decision_id) REFERENCES public.m2_restored_v3_justification_decisions(decision_id);


--
-- Name: m2_qg_authorizations m2_qg_authorizations_v7_consent_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_authorizations
    ADD CONSTRAINT m2_qg_authorizations_v7_consent_id_fkey FOREIGN KEY (v7_consent_id) REFERENCES public.m2_qg_v7_execution_consents(consent_id);


--
-- Name: m2_qg_candidate_reviews m2_qg_candidate_reviews_candidate_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_candidate_reviews
    ADD CONSTRAINT m2_qg_candidate_reviews_candidate_id_fkey FOREIGN KEY (candidate_id) REFERENCES public.m2_qg_candidates(candidate_id) ON DELETE RESTRICT;


--
-- Name: m2_qg_candidates m2_qg_candidates_objective_admission_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_candidates
    ADD CONSTRAINT m2_qg_candidates_objective_admission_id_fkey FOREIGN KEY (objective_admission_id) REFERENCES public.m2_bdj_objective_admissions(admission_id);


--
-- Name: m2_qg_candidates m2_qg_candidates_objective_decision_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_candidates
    ADD CONSTRAINT m2_qg_candidates_objective_decision_fkey FOREIGN KEY (objective_decision_id, confirmation_id) REFERENCES public.m2_bdj_objective_decisions(decision_id, confirmation_id);


--
-- Name: m2_qg_candidates m2_qg_candidates_qg_authorization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_candidates
    ADD CONSTRAINT m2_qg_candidates_qg_authorization_id_fkey FOREIGN KEY (qg_authorization_id) REFERENCES public.m2_qg_authorizations(authorization_id);


--
-- Name: m2_qg_consent_consumptions m2_qg_consent_consumptions_authorization_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_consumptions
    ADD CONSTRAINT m2_qg_consent_consumptions_authorization_fkey FOREIGN KEY (authorization_id) REFERENCES public.m2_qg_authorizations(authorization_id) ON DELETE RESTRICT;


--
-- Name: m2_qg_consent_consumptions m2_qg_consent_consumptions_grant_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_consumptions
    ADD CONSTRAINT m2_qg_consent_consumptions_grant_fkey FOREIGN KEY (consent_id, owner_user_id) REFERENCES public.m2_qg_consent_grants(consent_id, owner_user_id) ON DELETE RESTRICT;


--
-- Name: m2_qg_consent_grants m2_qg_consent_grants_assessment_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_grants
    ADD CONSTRAINT m2_qg_consent_grants_assessment_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id) ON DELETE RESTRICT;


--
-- Name: m2_qg_consent_grants m2_qg_consent_grants_confirmation_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_grants
    ADD CONSTRAINT m2_qg_consent_grants_confirmation_fkey FOREIGN KEY (confirmation_id) REFERENCES public.m2_confirmation_snapshots(id) ON DELETE RESTRICT;


--
-- Name: m2_qg_consent_grants m2_qg_consent_grants_decision_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_consent_grants
    ADD CONSTRAINT m2_qg_consent_grants_decision_fkey FOREIGN KEY (objective_decision_id, confirmation_id) REFERENCES public.m2_bdj_objective_decisions(decision_id, confirmation_id) ON DELETE RESTRICT;


--
-- Name: m2_qg_live_question_revisions m2_qg_live_question_revisions_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_live_question_revisions
    ADD CONSTRAINT m2_qg_live_question_revisions_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_qg_live_question_revisions m2_qg_live_question_revisions_child_question_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_live_question_revisions
    ADD CONSTRAINT m2_qg_live_question_revisions_child_question_id_fkey FOREIGN KEY (child_question_id) REFERENCES public.m2_qg_v7_questions(question_row_id);


--
-- Name: m2_qg_live_question_revisions m2_qg_live_question_revisions_parent_question_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_live_question_revisions
    ADD CONSTRAINT m2_qg_live_question_revisions_parent_question_id_fkey FOREIGN KEY (parent_question_id) REFERENCES public.m2_qg_v7_questions(question_row_id);


--
-- Name: m2_qg_recovery_exceptions m2_qg_recovery_exceptions_prior_authorization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_recovery_exceptions
    ADD CONSTRAINT m2_qg_recovery_exceptions_prior_authorization_id_fkey FOREIGN KEY (prior_authorization_id) REFERENCES public.m2_qg_authorizations(authorization_id);


--
-- Name: m2_qg_v7_execution_consents m2_qg_v7_execution_consents_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_execution_consents
    ADD CONSTRAINT m2_qg_v7_execution_consents_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_qg_v7_execution_consents m2_qg_v7_execution_consents_confirmation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_execution_consents
    ADD CONSTRAINT m2_qg_v7_execution_consents_confirmation_id_fkey FOREIGN KEY (confirmation_id) REFERENCES public.m2_confirmation_snapshots(id);


--
-- Name: m2_qg_v7_execution_consents m2_qg_v7_execution_consents_context_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_execution_consents
    ADD CONSTRAINT m2_qg_v7_execution_consents_context_id_fkey FOREIGN KEY (context_id) REFERENCES public.m2_business_contexts(context_id);


--
-- Name: m2_qg_v7_execution_consents m2_qg_v7_execution_consents_restored_decision_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_execution_consents
    ADD CONSTRAINT m2_qg_v7_execution_consents_restored_decision_id_fkey FOREIGN KEY (restored_decision_id) REFERENCES public.m2_restored_v3_justification_decisions(decision_id);


--
-- Name: m2_qg_v7_pool_decisions m2_qg_v7_pool_decisions_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_pool_decisions
    ADD CONSTRAINT m2_qg_v7_pool_decisions_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_qg_v7_pool_decisions m2_qg_v7_pool_decisions_confirmation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_pool_decisions
    ADD CONSTRAINT m2_qg_v7_pool_decisions_confirmation_id_fkey FOREIGN KEY (confirmation_id) REFERENCES public.m2_confirmation_snapshots(id);


--
-- Name: m2_qg_v7_pool_decisions m2_qg_v7_pool_decisions_question_row_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_pool_decisions
    ADD CONSTRAINT m2_qg_v7_pool_decisions_question_row_id_fkey FOREIGN KEY (question_row_id) REFERENCES public.m2_qg_v7_questions(question_row_id);


--
-- Name: m2_qg_v7_questions m2_qg_v7_questions_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_questions
    ADD CONSTRAINT m2_qg_v7_questions_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_qg_v7_questions m2_qg_v7_questions_confirmation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_questions
    ADD CONSTRAINT m2_qg_v7_questions_confirmation_id_fkey FOREIGN KEY (confirmation_id) REFERENCES public.m2_confirmation_snapshots(id);


--
-- Name: m2_qg_v7_questions m2_qg_v7_questions_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_questions
    ADD CONSTRAINT m2_qg_v7_questions_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.m2_qg_v7_runs(run_id);


--
-- Name: m2_qg_v7_runs m2_qg_v7_runs_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_runs
    ADD CONSTRAINT m2_qg_v7_runs_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_qg_v7_runs m2_qg_v7_runs_confirmation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_runs
    ADD CONSTRAINT m2_qg_v7_runs_confirmation_id_fkey FOREIGN KEY (confirmation_id) REFERENCES public.m2_confirmation_snapshots(id);


--
-- Name: m2_qg_v7_runs m2_qg_v7_runs_instrument_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_runs
    ADD CONSTRAINT m2_qg_v7_runs_instrument_id_fkey FOREIGN KEY (instrument_id) REFERENCES public.m2_instrument_versions(id);


--
-- Name: m2_qg_v7_runs m2_qg_v7_runs_qg_authorization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_qg_v7_runs
    ADD CONSTRAINT m2_qg_v7_runs_qg_authorization_id_fkey FOREIGN KEY (qg_authorization_id) REFERENCES public.m2_qg_authorizations(authorization_id);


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
-- Name: m2_restored_v3_justification_decisions m2_restored_v3_justification__confirmation_id_assessment_i_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_restored_v3_justification_decisions
    ADD CONSTRAINT m2_restored_v3_justification__confirmation_id_assessment_i_fkey FOREIGN KEY (confirmation_id, assessment_id, assessment_revision, decided_by) REFERENCES public.m2_confirmation_snapshots(id, assessment_id, assessment_revision, actor_user_id);


--
-- Name: m2_restored_v3_justification_decisions m2_restored_v3_justification__context_id_confirmation_id_a_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_restored_v3_justification_decisions
    ADD CONSTRAINT m2_restored_v3_justification__context_id_confirmation_id_a_fkey FOREIGN KEY (context_id, confirmation_id, assessment_id, assessment_revision, decided_by) REFERENCES public.m2_business_contexts(context_id, confirmation_id, assessment_id, assessment_revision, owner_user_id);


--
-- Name: m2_restored_v3_justification_decisions m2_restored_v3_justification_decisions_assessment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_restored_v3_justification_decisions
    ADD CONSTRAINT m2_restored_v3_justification_decisions_assessment_id_fkey FOREIGN KEY (assessment_id) REFERENCES public.m2_assessments(id);


--
-- Name: m2_restored_v3_justification_decisions m2_restored_v3_justification_decisions_confirmation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.m2_restored_v3_justification_decisions
    ADD CONSTRAINT m2_restored_v3_justification_decisions_confirmation_id_fkey FOREIGN KEY (confirmation_id) REFERENCES public.m2_confirmation_snapshots(id);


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
-- Name: user_tokens user_tokens_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_tokens
    ADD CONSTRAINT user_tokens_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(user_id);


--
-- Name: subject_features subject_features_subject_id_fkey; Type: FK CONSTRAINT; Schema: sitewise_analytics; Owner: -
--

ALTER TABLE ONLY sitewise_analytics.subject_features
    ADD CONSTRAINT subject_features_subject_id_fkey FOREIGN KEY (subject_id) REFERENCES demand_gen.subjects(subject_id) ON DELETE CASCADE;


--
-- Name: operations; Type: ROW SECURITY; Schema: cp12; Owner: -
--

ALTER TABLE cp12.operations ENABLE ROW LEVEL SECURITY;

--
-- Name: operations owner_scope; Type: POLICY; Schema: cp12; Owner: -
--

CREATE POLICY owner_scope ON cp12.operations FOR SELECT TO p1_m2_runtime USING ((owner_id = cp12.actor()));


--
-- Name: routing_design_candidates rd_candidates_app; Type: POLICY; Schema: project1; Owner: -
--

CREATE POLICY rd_candidates_app ON project1.routing_design_candidates TO sitewise_e2e USING (true) WITH CHECK (true);


--
-- Name: routing_design_events rd_events_app; Type: POLICY; Schema: project1; Owner: -
--

CREATE POLICY rd_events_app ON project1.routing_design_events TO sitewise_e2e USING (true) WITH CHECK (true);


--
-- Name: routing_design_rules rd_rules_app; Type: POLICY; Schema: project1; Owner: -
--

CREATE POLICY rd_rules_app ON project1.routing_design_rules TO sitewise_e2e USING (true) WITH CHECK (true);


--
-- Name: routing_design_candidates; Type: ROW SECURITY; Schema: project1; Owner: -
--

ALTER TABLE project1.routing_design_candidates ENABLE ROW LEVEL SECURITY;

--
-- Name: routing_design_events; Type: ROW SECURITY; Schema: project1; Owner: -
--

ALTER TABLE project1.routing_design_events ENABLE ROW LEVEL SECURITY;

--
-- Name: routing_design_rules; Type: ROW SECURITY; Schema: project1; Owner: -
--

ALTER TABLE project1.routing_design_rules ENABLE ROW LEVEL SECURITY;

--
-- Name: attempt_receipts; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.attempt_receipts ENABLE ROW LEVEL SECURITY;

--
-- Name: attempts; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.attempts ENABLE ROW LEVEL SECURITY;

--
-- Name: qg_explanation_audit audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY audit_read ON project1_ai.qg_explanation_audit FOR SELECT TO p1ai_audit USING (true);


--
-- Name: qg_explanation_audit_events audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY audit_read ON project1_ai.qg_explanation_audit_events FOR SELECT TO p1ai_audit USING (true);


--
-- Name: bdj_authorization_consumptions; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_authorization_consumptions ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_objective_dispositions; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_objective_dispositions ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_raw_responses; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_raw_responses ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_real_data_authorizations; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_real_data_authorizations ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_result_findings; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_result_findings ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_result_sources; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_result_sources ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_result_validations; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_result_validations ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_results; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_results ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_validation_diagnostics; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.bdj_validation_diagnostics ENABLE ROW LEVEL SECURITY;

--
-- Name: bdj_real_data_authorizations engine_all; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY engine_all ON project1_ai.bdj_real_data_authorizations TO p1ai_engine USING (true) WITH CHECK (true);


--
-- Name: explanation_result_validations; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.explanation_result_validations ENABLE ROW LEVEL SECURITY;

--
-- Name: explanation_results; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.explanation_results ENABLE ROW LEVEL SECURITY;

--
-- Name: finding_provenance; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.finding_provenance ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_objective_autogeneration; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.m2_objective_autogeneration ENABLE ROW LEVEL SECURITY;

--
-- Name: qg_explanation_audit owner_admin_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_admin_read ON project1_ai.qg_explanation_audit FOR SELECT TO p1ai_owner USING (true);


--
-- Name: qg_explanation_audit_events owner_admin_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_admin_read ON project1_ai.qg_explanation_audit_events FOR SELECT TO p1ai_owner USING (true);


--
-- Name: attempt_receipts owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.attempt_receipts USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: attempts owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.attempts USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: bdj_authorization_consumptions owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_authorization_consumptions USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: bdj_objective_dispositions owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_objective_dispositions USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: bdj_raw_responses owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_raw_responses USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: bdj_real_data_authorizations owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_real_data_authorizations FOR SELECT TO p1_m2_runtime USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = bdj_real_data_authorizations.assessment_id) AND (a.owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)))));


--
-- Name: bdj_result_findings owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_result_findings USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: bdj_result_sources owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_result_sources USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: bdj_result_validations owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_result_validations USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: bdj_results owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_results USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: bdj_validation_diagnostics owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.bdj_validation_diagnostics USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: explanation_result_validations owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.explanation_result_validations USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: explanation_results owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.explanation_results USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: finding_provenance owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.finding_provenance USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_objective_autogeneration owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.m2_objective_autogeneration USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: qg_dispatch_outcomes owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.qg_dispatch_outcomes USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: qg_explanation_audit owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.qg_explanation_audit USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: qg_explanation_audit_events owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.qg_explanation_audit_events USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: runs owner_scope; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY owner_scope ON project1_ai.runs USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: qg_dispatch_outcomes; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.qg_dispatch_outcomes ENABLE ROW LEVEL SECURITY;

--
-- Name: qg_explanation_audit; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.qg_explanation_audit ENABLE ROW LEVEL SECURITY;

--
-- Name: qg_explanation_audit_events; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.qg_explanation_audit_events ENABLE ROW LEVEL SECURITY;

--
-- Name: runs; Type: ROW SECURITY; Schema: project1_ai; Owner: -
--

ALTER TABLE project1_ai.runs ENABLE ROW LEVEL SECURITY;

--
-- Name: attempt_receipts technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.attempt_receipts FOR SELECT TO p1ai_audit USING (true);


--
-- Name: attempts technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.attempts FOR SELECT TO p1ai_audit USING (true);


--
-- Name: bdj_objective_dispositions technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.bdj_objective_dispositions FOR SELECT USING (true);


--
-- Name: bdj_raw_responses technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.bdj_raw_responses FOR SELECT TO p1ai_audit USING (true);


--
-- Name: bdj_real_data_authorizations technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.bdj_real_data_authorizations FOR SELECT TO p1ai_audit USING (true);


--
-- Name: bdj_result_findings technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.bdj_result_findings FOR SELECT TO p1ai_audit USING (true);


--
-- Name: bdj_result_sources technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.bdj_result_sources FOR SELECT TO p1ai_audit USING (true);


--
-- Name: bdj_result_validations technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.bdj_result_validations FOR SELECT TO p1ai_audit USING (true);


--
-- Name: bdj_results technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.bdj_results FOR SELECT TO p1ai_audit USING (true);


--
-- Name: bdj_validation_diagnostics technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.bdj_validation_diagnostics FOR SELECT USING (true);


--
-- Name: explanation_result_validations technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.explanation_result_validations FOR SELECT TO p1ai_audit USING (true);


--
-- Name: explanation_results technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.explanation_results FOR SELECT TO p1ai_audit USING (true);


--
-- Name: finding_provenance technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.finding_provenance FOR SELECT TO p1ai_audit USING (true);


--
-- Name: m2_objective_autogeneration technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.m2_objective_autogeneration FOR SELECT USING (true);


--
-- Name: runs technical_audit_read; Type: POLICY; Schema: project1_ai; Owner: -
--

CREATE POLICY technical_audit_read ON project1_ai.runs FOR SELECT TO p1ai_audit USING (true);


--
-- Name: assessment_workflow_projection; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.assessment_workflow_projection ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_answer_revisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_answer_revisions ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_release_authority_events cq_authority_owner; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_authority_owner ON public.cq_release_authority_events USING (((owner_user_id = public.project1_actor()) OR ((scope = 'FIELDING'::text) AND (EXISTS ( SELECT 1
   FROM public.cq_participants p
  WHERE ((p.campaign_id = cq_release_authority_events.campaign_id) AND (p.respondent_user_id = public.project1_actor()))))))) WITH CHECK (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.cq_campaigns c
  WHERE ((c.id = cq_release_authority_events.campaign_id) AND (c.owner_user_id = public.project1_actor()) AND (c.release_id = cq_release_authority_events.release_id) AND (c.assessment_id = cq_release_authority_events.assessment_id))))));


--
-- Name: cq_bank_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_bank_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_campaigns; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_campaigns ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_collection_state; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_collection_state ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_collection_state cq_collection_state_owner_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_collection_state_owner_insert ON public.cq_collection_state FOR INSERT TO p1_ee01_runtime WITH CHECK ((EXISTS ( SELECT 1
   FROM public.cq_campaigns c
  WHERE ((c.id = cq_collection_state.campaign_id) AND ((c.owner_user_id)::text = current_setting('project1.actor_id'::text, true))))));


--
-- Name: cq_collection_state cq_collection_state_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_collection_state_owner_read ON public.cq_collection_state FOR SELECT TO p1_ee01_runtime USING ((EXISTS ( SELECT 1
   FROM public.cq_campaigns c
  WHERE ((c.id = cq_collection_state.campaign_id) AND ((c.owner_user_id)::text = current_setting('project1.actor_id'::text, true))))));


--
-- Name: cq_collection_state cq_collection_state_owner_update; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_collection_state_owner_update ON public.cq_collection_state FOR UPDATE TO p1_ee01_runtime USING ((EXISTS ( SELECT 1
   FROM public.cq_campaigns c
  WHERE ((c.id = cq_collection_state.campaign_id) AND ((c.owner_user_id)::text = current_setting('project1.actor_id'::text, true)))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM public.cq_campaigns c
  WHERE ((c.id = cq_collection_state.campaign_id) AND ((c.owner_user_id)::text = current_setting('project1.actor_id'::text, true))))));


--
-- Name: cq_collection_state cq_collection_state_publisher_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_collection_state_publisher_read ON public.cq_collection_state FOR SELECT TO p1_cq_publisher USING ((EXISTS ( SELECT 1
   FROM public.cq_campaigns c
  WHERE ((c.id = cq_collection_state.campaign_id) AND ((c.owner_user_id)::text = current_setting('project1.actor_id'::text, true))))));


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
-- Name: cq_campaigns cq_owner_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_owner_insert ON public.cq_campaigns FOR INSERT TO p1_ee01_runtime WITH CHECK ((((owner_user_id)::text = current_setting('project1.actor_id'::text, true)) AND public.cq_assessment_owned_by_actor(assessment_id)));


--
-- Name: cq_participants cq_owner_invite_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_owner_invite_insert ON public.cq_participants FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_campaign_owned_by_actor(campaign_id));


--
-- Name: cq_campaigns cq_participant_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_participant_read ON public.cq_campaigns FOR SELECT TO p1_ee01_runtime USING (public.cq_actor_is_participant(id));


--
-- Name: cq_participants; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_participants ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_presentations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_presentations ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_publication_targets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_publication_targets ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_publication_targets cq_publication_targets_owner_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publication_targets_owner_insert ON public.cq_publication_targets FOR INSERT TO p1_ee01_runtime WITH CHECK (((owner_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_publication_targets cq_publication_targets_owner_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publication_targets_owner_read ON public.cq_publication_targets FOR SELECT TO p1_ee01_runtime USING (((owner_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_publication_targets cq_publication_targets_owner_update; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publication_targets_owner_update ON public.cq_publication_targets FOR UPDATE TO p1_ee01_runtime USING (((owner_user_id)::text = current_setting('project1.actor_id'::text, true))) WITH CHECK (((owner_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_publication_targets cq_publication_targets_publisher_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publication_targets_publisher_read ON public.cq_publication_targets FOR SELECT TO p1_cq_publisher USING (((owner_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_question_assignments cq_publisher_assignment_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publisher_assignment_insert ON public.cq_question_assignments FOR INSERT TO p1_cq_publisher WITH CHECK (public.cq_publication_release_owned(release_id));


--
-- Name: cq_question_assignments cq_publisher_assignment_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publisher_assignment_read ON public.cq_question_assignments FOR SELECT TO p1_cq_publisher USING (public.cq_publication_release_owned(release_id));


--
-- Name: cq_bank_versions cq_publisher_bank_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publisher_bank_insert ON public.cq_bank_versions FOR INSERT TO p1_cq_publisher WITH CHECK ((NULLIF(current_setting('project1.actor_id'::text, true), ''::text) IS NOT NULL));


--
-- Name: cq_bank_versions cq_publisher_bank_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publisher_bank_read ON public.cq_bank_versions FOR SELECT TO p1_cq_publisher USING (((version)::text IN ( SELECT (cq_manifest_releases.manifest_json ->> 'bank_version'::text)
   FROM public.cq_manifest_releases)));


--
-- Name: cq_campaigns cq_publisher_campaign_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publisher_campaign_insert ON public.cq_campaigns FOR INSERT TO p1_cq_publisher WITH CHECK ((((owner_user_id)::text = current_setting('project1.actor_id'::text, true)) AND public.cq_assessment_owned_by_actor(assessment_id) AND public.cq_publication_release_owned(release_id)));


--
-- Name: cq_campaigns cq_publisher_campaign_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publisher_campaign_read ON public.cq_campaigns FOR SELECT TO p1_cq_publisher USING (((owner_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_manifest_releases cq_publisher_release_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publisher_release_insert ON public.cq_manifest_releases FOR INSERT TO p1_cq_publisher WITH CHECK (public.cq_publication_manifest_owned(manifest_json));


--
-- Name: cq_manifest_releases cq_publisher_release_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_publisher_release_read ON public.cq_manifest_releases FOR SELECT TO p1_cq_publisher USING (public.cq_publication_manifest_owned(manifest_json));


--
-- Name: cq_question_assignments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_question_assignments ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_rejected_answer_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_rejected_answer_events ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_release_authority_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_release_authority_events ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_render_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_render_events ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_answer_revisions cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_answer_revisions FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_consent_events cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_consent_events FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_effective_answers cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_effective_answers FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_lifecycle_events cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_lifecycle_events FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_presentations cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_presentations FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_rejected_answer_events cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_rejected_answer_events FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_render_events cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_render_events FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_routing_decisions cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_routing_decisions FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_session_controls cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_session_controls FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_sessions cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_sessions FOR INSERT TO p1_ee01_runtime WITH CHECK ((((respondent_user_id)::text = current_setting('project1.actor_id'::text, true)) AND (release_id = public.cq_participant_campaign_release(campaign_id))));


--
-- Name: cq_stimulus_deliveries cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_stimulus_deliveries FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_submission_receipts cq_respondent_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_insert ON public.cq_submission_receipts FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_effective_answers cq_respondent_update; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_update ON public.cq_effective_answers FOR UPDATE TO p1_ee01_runtime USING (public.cq_session_respondent(session_id)) WITH CHECK (public.cq_session_respondent(session_id));


--
-- Name: cq_sessions cq_respondent_update; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY cq_respondent_update ON public.cq_sessions FOR UPDATE TO p1_ee01_runtime USING (public.cq_session_respondent(id)) WITH CHECK (public.cq_session_respondent(id));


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
-- Name: cq_synthetic_cases; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_synthetic_cases ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_synthetic_execution_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_synthetic_execution_events ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_synthetic_execution_grants; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_synthetic_execution_grants ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_synthetic_import_records; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_synthetic_import_records ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_synthetic_import_retirements; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_synthetic_import_retirements ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_synthetic_import_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_synthetic_import_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: cq_synthetic_preview_grants; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cq_synthetic_preview_grants ENABLE ROW LEVEL SECURITY;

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

CREATE POLICY ee01_owner_read ON public.cq_sessions FOR SELECT TO p1_ee01_runtime USING ((public.cq_campaign_owned_by_actor(campaign_id) OR public.cq_session_respondent(id) OR public.cq_synthetic_can_read('cq_campaigns'::text, campaign_id)));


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
-- Name: m2_research_clarifications insert_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY insert_scope ON public.m2_research_clarifications FOR INSERT WITH CHECK ((objective_id IN ( SELECT m2_confirmed_uncertainties.id
   FROM public.m2_confirmed_uncertainties)));


--
-- Name: m2_research_objective_sources insert_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY insert_scope ON public.m2_research_objective_sources FOR INSERT WITH CHECK ((objective_id IN ( SELECT m2_confirmed_uncertainties.id
   FROM public.m2_confirmed_uncertainties)));


--
-- Name: m2_research_revisions insert_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY insert_scope ON public.m2_research_revisions FOR INSERT WITH CHECK ((parent_id IN ( SELECT m2_confirmed_uncertainties.id
   FROM public.m2_confirmed_uncertainties)));


--
-- Name: m2_answer_revisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_answer_revisions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_assessment_links; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_assessment_links ENABLE ROW LEVEL SECURITY;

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
-- Name: m2_bdj_objective_admissions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_bdj_objective_admissions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_bdj_objective_decisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_bdj_objective_decisions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_bdj_objective_proposals; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_bdj_objective_proposals ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_business_context_builds; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_business_context_builds ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_business_contexts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_business_contexts ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_candidate_owner_reviews; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_candidate_owner_reviews ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_candidate_review_assignments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_candidate_review_assignments ENABLE ROW LEVEL SECURITY;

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
-- Name: m2_measurement_decisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_measurement_decisions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_measurement_specs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_measurement_specs ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_active_question; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_active_question ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_authorizations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_authorizations ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_candidate_reviews; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_candidate_reviews ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_candidates; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_candidates ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_consent_consumptions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_consent_consumptions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_consent_grants; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_consent_grants ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_live_question_revisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_live_question_revisions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_recovery_exceptions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_recovery_exceptions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_v7_execution_consents; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_v7_execution_consents ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_v7_pool_decisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_v7_pool_decisions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_v7_questions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_v7_questions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_qg_v7_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_qg_v7_runs ENABLE ROW LEVEL SECURITY;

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
-- Name: m2_restored_v3_justification_decisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_restored_v3_justification_decisions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_review_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_review_events ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_review_question_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.m2_review_question_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: m2_restored_v3_justification_decisions owned_decisions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owned_decisions ON public.m2_restored_v3_justification_decisions USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_restored_v3_justification_decisions.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK (((decided_by = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM (public.m2_assessments a
     JOIN public.m2_confirmation_snapshots c ON ((c.assessment_id = a.id)))
  WHERE ((a.id = m2_restored_v3_justification_decisions.assessment_id) AND (c.id = m2_restored_v3_justification_decisions.confirmation_id) AND (c.assessment_revision = m2_restored_v3_justification_decisions.assessment_revision) AND (a.revision = m2_restored_v3_justification_decisions.assessment_revision) AND (a.confirmed_revision = m2_restored_v3_justification_decisions.assessment_revision) AND (a.owner_user_id = m2_restored_v3_justification_decisions.decided_by))))));


--
-- Name: m2_qg_v7_questions owned_questions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owned_questions ON public.m2_qg_v7_questions USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_qg_v7_questions.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_qg_v7_questions.assessment_id) AND (a.owner_user_id = public.project1_actor()))))));


--
-- Name: m2_qg_v7_runs owned_runs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owned_runs ON public.m2_qg_v7_runs USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_qg_v7_runs.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_qg_v7_runs.assessment_id) AND (a.owner_user_id = public.project1_actor()))))));


--
-- Name: assessment_workflow_projection owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.assessment_workflow_projection USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_answer_revisions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_answer_revisions USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_answer_revisions.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_answer_revisions.assessment_id) AND (a.owner_user_id = public.project1_actor())))));


--
-- Name: m2_assessment_links owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_assessment_links USING ((user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_assessments owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_assessments USING ((owner_user_id = public.project1_actor())) WITH CHECK ((owner_user_id = public.project1_actor()));


--
-- Name: m2_bdj_evaluations owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_bdj_evaluations USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_bdj_evaluations.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_bdj_evaluations.assessment_id) AND (a.owner_user_id = public.project1_actor())))));


--
-- Name: m2_bdj_findings owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_bdj_findings USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_bdj_findings.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_bdj_findings.assessment_id) AND (a.owner_user_id = public.project1_actor())))));


--
-- Name: m2_bdj_objective_admissions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_bdj_objective_admissions USING ((actor_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((actor_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_bdj_objective_decisions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_bdj_objective_decisions USING ((decided_by = public.project1_actor())) WITH CHECK ((decided_by = public.project1_actor()));


--
-- Name: m2_bdj_objective_proposals owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_bdj_objective_proposals USING (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_bdj_objective_proposals.assessment_id) AND (a.owner_user_id = public.project1_actor())))))) WITH CHECK (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_bdj_objective_proposals.assessment_id) AND (a.owner_user_id = public.project1_actor()))))));


--
-- Name: m2_business_context_builds owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_business_context_builds USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_business_context_builds.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_business_context_builds.assessment_id) AND (a.owner_user_id = public.project1_actor())))));


--
-- Name: m2_business_contexts owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_business_contexts USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_business_contexts.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_business_contexts.assessment_id) AND (a.owner_user_id = public.project1_actor())))));


--
-- Name: m2_candidate_owner_reviews owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_candidate_owner_reviews FOR SELECT USING ((candidate_id IN ( SELECT m2_review_question_versions.id
   FROM public.m2_review_question_versions)));


--
-- Name: m2_clarification_events owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_clarification_events USING ((assessment_id IN ( SELECT m2_assessments.id
   FROM public.m2_assessments))) WITH CHECK ((assessment_id IN ( SELECT m2_assessments.id
   FROM public.m2_assessments)));


--
-- Name: m2_confirmation_snapshots owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_confirmation_snapshots USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_confirmation_snapshots.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_confirmation_snapshots.assessment_id) AND (a.owner_user_id = public.project1_actor())))));


--
-- Name: m2_confirmed_uncertainties owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_confirmed_uncertainties USING ((EXISTS ( SELECT 1
   FROM (public.m2_confirmation_snapshots s
     JOIN public.m2_assessments a ON ((a.id = s.assessment_id)))
  WHERE ((s.id = m2_confirmed_uncertainties.confirmation_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM (public.m2_confirmation_snapshots s
     JOIN public.m2_assessments a ON ((a.id = s.assessment_id)))
  WHERE ((s.id = m2_confirmed_uncertainties.confirmation_id) AND (a.owner_user_id = public.project1_actor())))));


--
-- Name: m2_desired_options owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_desired_options FOR SELECT USING ((question_version IN ( SELECT m2_review_question_versions.id
   FROM public.m2_review_question_versions)));


--
-- Name: m2_measurement_decisions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_measurement_decisions USING ((actor_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((actor_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_measurement_specs owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_measurement_specs USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_qg_active_question owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_active_question USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_qg_authorizations owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_authorizations USING ((issued_by = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((issued_by = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_qg_candidate_reviews owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_candidate_reviews USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_qg_candidates owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_candidates USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_qg_consent_consumptions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_consent_consumptions USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_qg_consent_grants owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_consent_grants USING ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((owner_user_id = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_qg_live_question_revisions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_live_question_revisions USING (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_qg_live_question_revisions.assessment_id) AND (a.owner_user_id = public.project1_actor())))))) WITH CHECK (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_qg_live_question_revisions.assessment_id) AND (a.owner_user_id = public.project1_actor()))))));


--
-- Name: m2_qg_recovery_exceptions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_recovery_exceptions USING ((authorized_by = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid)) WITH CHECK ((authorized_by = (NULLIF(current_setting('project1.actor_id'::text, true), ''::text))::uuid));


--
-- Name: m2_qg_v7_execution_consents owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_v7_execution_consents USING (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_qg_v7_execution_consents.assessment_id) AND (a.owner_user_id = public.project1_actor())))))) WITH CHECK (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM ((((public.m2_assessments a
     JOIN public.m2_confirmation_snapshots s ON ((s.assessment_id = a.id)))
     JOIN public.m2_business_contexts c ON (((c.assessment_id = a.id) AND (c.confirmation_id = s.id))))
     JOIN public.m2_business_context_builds b ON (((b.assessment_id = a.id) AND (b.confirmation_id = s.id) AND (b.context_id = c.context_id))))
     JOIN public.m2_instrument_versions i ON (((i.id = a.instrument_id) AND ((i.approval_state)::text = 'AUTHORIZED'::text))))
  WHERE ((a.id = m2_qg_v7_execution_consents.assessment_id) AND (a.owner_user_id = public.project1_actor()) AND (a.revision = m2_qg_v7_execution_consents.assessment_revision) AND (a.confirmed_revision = a.revision) AND (s.id = m2_qg_v7_execution_consents.confirmation_id) AND (s.assessment_revision = a.revision) AND (c.context_id = m2_qg_v7_execution_consents.context_id) AND ((c.packet_hash)::text = m2_qg_v7_execution_consents.context_packet_hash) AND ((c.snapshot_digest)::text = (s.snapshot_digest)::text) AND ((c.lifecycle_status)::text = 'PERSISTED'::text) AND (c.assessment_revision = a.revision) AND (b.assessment_revision = a.revision) AND ((b.status)::text = 'PERSISTED'::text))))));


--
-- Name: m2_qg_v7_pool_decisions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_qg_v7_pool_decisions USING (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_qg_v7_pool_decisions.assessment_id) AND (a.owner_user_id = public.project1_actor())))))) WITH CHECK (((owner_user_id = public.project1_actor()) AND (EXISTS ( SELECT 1
   FROM public.m2_qg_v7_questions q
  WHERE ((q.question_row_id = m2_qg_v7_pool_decisions.question_row_id) AND (q.assessment_id = m2_qg_v7_pool_decisions.assessment_id) AND (q.owner_user_id = public.project1_actor()))))));


--
-- Name: m2_research_clarifications owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_research_clarifications FOR SELECT USING ((objective_id IN ( SELECT m2_confirmed_uncertainties.id
   FROM public.m2_confirmed_uncertainties)));


--
-- Name: m2_research_objective_sources owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_research_objective_sources FOR SELECT USING ((objective_id IN ( SELECT m2_confirmed_uncertainties.id
   FROM public.m2_confirmed_uncertainties)));


--
-- Name: m2_research_revisions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_research_revisions FOR SELECT USING ((parent_id IN ( SELECT m2_confirmed_uncertainties.id
   FROM public.m2_confirmed_uncertainties)));


--
-- Name: m2_review_events owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_review_events USING ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_review_events.assessment_id) AND (a.owner_user_id = public.project1_actor()))))) WITH CHECK ((EXISTS ( SELECT 1
   FROM public.m2_assessments a
  WHERE ((a.id = m2_review_events.assessment_id) AND (a.owner_user_id = public.project1_actor())))));


--
-- Name: m2_review_question_versions owner_scope; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY owner_scope ON public.m2_review_question_versions FOR SELECT USING ((objective_id IN ( SELECT m2_confirmed_uncertainties.id
   FROM public.m2_confirmed_uncertainties)));


--
-- Name: m2_instrument_versions reference_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY reference_read ON public.m2_instrument_versions FOR SELECT USING (true);


--
-- Name: m2_item_versions reference_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY reference_read ON public.m2_item_versions FOR SELECT USING (true);


--
-- Name: cq_campaigns synthetic_campaign_grant; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_campaign_grant ON public.cq_campaigns FOR SELECT TO p1_ee01_runtime USING (public.cq_synthetic_can_read('cq_campaigns'::text, id));


--
-- Name: cq_synthetic_preview_grants synthetic_developer_self; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_developer_self ON public.cq_synthetic_preview_grants FOR SELECT TO p1_ee01_runtime USING (((developer_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_synthetic_execution_events synthetic_execution_append; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_append ON public.cq_synthetic_execution_events FOR INSERT TO p1_ee01_runtime WITH CHECK ((public.cq_synthetic_can_execute(session_id) AND ((developer_user_id)::text = current_setting('project1.actor_id'::text, true))));


--
-- Name: cq_answer_revisions synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_answer_revisions FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_consent_events synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_consent_events FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_effective_answers synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_effective_answers FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_lifecycle_events synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_lifecycle_events FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_presentations synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_presentations FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_rejected_answer_events synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_rejected_answer_events FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_render_events synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_render_events FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_routing_decisions synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_routing_decisions FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_stimulus_deliveries synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_stimulus_deliveries FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_submission_receipts synthetic_execution_insert; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_insert ON public.cq_submission_receipts FOR INSERT TO p1_ee01_runtime WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_participants synthetic_execution_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_read ON public.cq_participants FOR SELECT TO p1_ee01_runtime USING ((public.cq_campaign_owned_by_actor(campaign_id) OR ((respondent_user_id)::text = current_setting('project1.actor_id'::text, true)) OR public.cq_synthetic_can_read('cq_campaigns'::text, campaign_id)));


--
-- Name: cq_routing_decisions synthetic_execution_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_read ON public.cq_routing_decisions FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_synthetic_cases synthetic_execution_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_read ON public.cq_synthetic_cases FOR SELECT TO p1_ee01_runtime USING ((run_id IN ( SELECT cq_synthetic_execution_grants.run_id
   FROM public.cq_synthetic_execution_grants)));


--
-- Name: cq_synthetic_execution_events synthetic_execution_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_read ON public.cq_synthetic_execution_events FOR SELECT TO p1_ee01_runtime USING ((run_id IN ( SELECT cq_synthetic_execution_grants.run_id
   FROM public.cq_synthetic_execution_grants)));


--
-- Name: cq_synthetic_execution_grants synthetic_execution_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_read ON public.cq_synthetic_execution_grants FOR SELECT TO p1_ee01_runtime USING (((developer_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_effective_answers synthetic_execution_update; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_update ON public.cq_effective_answers FOR UPDATE TO p1_ee01_runtime USING (public.cq_synthetic_can_execute(session_id)) WITH CHECK (public.cq_synthetic_can_execute(session_id));


--
-- Name: cq_sessions synthetic_execution_update; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_execution_update ON public.cq_sessions FOR UPDATE TO p1_ee01_runtime USING (public.cq_synthetic_can_execute(id)) WITH CHECK (public.cq_synthetic_can_execute(id));


--
-- Name: ee01_measurement_snapshots synthetic_generated_snapshot_read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_generated_snapshot_read ON public.ee01_measurement_snapshots FOR SELECT TO p1_ee01_runtime USING (((scope = 'ISOLATED_TEST'::text) AND ((metadata_json ->> 'origin'::text) = 'SYNTHETIC_TEST'::text) AND ((metadata_json ->> 'real_reportable'::text) = 'false'::text) AND ((metadata_json ->> 'synthetic_run_id'::text) IN ( SELECT (cq_synthetic_preview_grants.run_id)::text AS run_id
   FROM public.cq_synthetic_preview_grants))));


--
-- Name: cq_synthetic_import_runs synthetic_granted_run; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_granted_run ON public.cq_synthetic_import_runs FOR SELECT TO p1_ee01_runtime USING ((run_id IN ( SELECT cq_synthetic_preview_grants.run_id
   FROM public.cq_synthetic_preview_grants)));


--
-- Name: cq_synthetic_import_records synthetic_owner; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_owner ON public.cq_synthetic_import_records FOR SELECT TO p1_ee01_runtime USING ((run_id IN ( SELECT cq_synthetic_import_runs.run_id
   FROM public.cq_synthetic_import_runs)));


--
-- Name: cq_synthetic_import_retirements synthetic_owner; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_owner ON public.cq_synthetic_import_retirements FOR SELECT TO p1_ee01_runtime USING ((run_id IN ( SELECT cq_synthetic_import_runs.run_id
   FROM public.cq_synthetic_import_runs)));


--
-- Name: cq_synthetic_import_runs synthetic_owner; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_owner ON public.cq_synthetic_import_runs FOR SELECT TO p1_ee01_runtime USING (((owner_user_id)::text = current_setting('project1.actor_id'::text, true)));


--
-- Name: cq_effective_answers synthetic_owner_inspection; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_owner_inspection ON public.cq_effective_answers FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: cq_submission_receipts synthetic_owner_inspection; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_owner_inspection ON public.cq_submission_receipts FOR SELECT TO p1_ee01_runtime USING ((session_id IN ( SELECT cq_sessions.id
   FROM public.cq_sessions)));


--
-- Name: ee01_measurement_snapshots synthetic_snapshot_grant; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY synthetic_snapshot_grant ON public.ee01_measurement_snapshots FOR SELECT TO p1_ee01_runtime USING (public.cq_synthetic_can_read('ee01_measurement_snapshots'::text, id));


--
-- PostgreSQL database dump complete
--

\unrestrict GLa1ihYLS166RPf076pDEVtUZxNPRjQjv4vLhswWwheD6VAjJh3vewY7MA6fTox

