-- Owner-authorized narrow append-only denominator projection correction.
-- No historical content, receipts, RLS policies or dispatch accounting changes.
BEGIN;
ALTER TABLE public.m2_qg_live_question_revisions DROP CONSTRAINT m2_qg_live_question_revisions_correction_kind_check;
ALTER TABLE public.m2_qg_live_question_revisions ADD CONSTRAINT m2_qg_live_question_revisions_correction_kind_check CHECK(correction_kind IN ('MEASUREMENT_INTERPRETATION','DERIVED_DENOMINATOR','CAPTURED_REVALIDATION','DERIVED_ORDERING'));
ALTER TABLE public.m2_qg_live_question_revisions ALTER COLUMN parent_question_id DROP NOT NULL;
CREATE OR REPLACE FUNCTION public.m2_qg_live_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
END $$;
COMMIT;
