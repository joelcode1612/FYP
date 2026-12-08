CREATE OR REPLACE FUNCTION public.cq_release_authority_guard()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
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
END $function$
