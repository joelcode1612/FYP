CREATE OR REPLACE FUNCTION public.cq_release_authority_guard()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM public.cq_campaigns c JOIN public.cq_manifest_releases r ON r.id=c.release_id
  WHERE c.id=NEW.campaign_id AND c.release_id=NEW.release_id AND c.assessment_id=NEW.assessment_id
  AND c.owner_user_id=NEW.owner_user_id AND NEW.owner_user_id=public.project1_actor()
  AND r.manifest_hash=NEW.manifest_hash AND r.source_class='ADOPTED')
 THEN RAISE EXCEPTION 'CQ_AUTHORITY_RELEASE_BINDING_INVALID'; END IF;
 RETURN NEW;
END $function$
