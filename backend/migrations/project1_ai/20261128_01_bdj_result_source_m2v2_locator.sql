-- DD-184: bdj_result_sources rejects every M2V2 source locator.
--
-- `bdj_result_sources_locator_pointer_check` was written for the M2V1 catalogue:
--
--   locator ~ '^(?:M2-(?:[0-9]{2}|O-0[12])|M2V1-(?:0[1-9]|1[01]))(@...)?$'
--
-- It admits `M2-09`, `M2-O-01` and `M2V1-01`. It does **not** admit `M2V2-09`.
-- `model_assisted._sources()` builds every locator as
-- `f"{item_key}@{item_version_id}"`, and on the M2V2 instrument every item key is
-- `M2V2-01` .. `M2V2-19`. So every M2V2 source evaluation that reached
-- `BdjResultStore.persist()` failed the check, and `except SQLAlchemyError`
-- reported it as `WORKFLOW_STORAGE_UNAVAILABLE` -- one phrase with no payload,
-- which is why this survived so long.
--
-- Evidence (read-only, live PG18, 2026-11-28):
--   SELECT count(*) FROM project1_ai.bdj_result_sources;   -- 0
--   SELECT 'M2V2-09' ~ '<the old pattern>';                -- false
--   SELECT 'M2-09'   ~ '<the old pattern>';                -- true
--
-- Zero rows is the signature: no M2V2 result has ever been persisted with its
-- source pointers. Assessment df15adf3 revision 24 reached the provider
-- (TokenHarbor 200, receipt `returned`) and then lost the result to this
-- constraint, leaving an attempt spent and nothing to show.
--
-- The fix widens the pointer to the M2V2 key space and changes nothing else:
-- the `@<item_version_id>` suffix, the 512-character locator bound and the
-- "a pointer, never a quote" intent all stay. `M2V2` is a fixed 19-item
-- instrument, so the key space is `0[1-9]|1[0-9]` -- the same shape M2V1 uses.
--
-- Idempotent: the constraint is dropped by name and re-added, so re-running is a
-- no-op and a database that already carries the widened form is unaffected.
-- No row is rewritten.
BEGIN;

ALTER TABLE project1_ai.bdj_result_sources
  DROP CONSTRAINT IF EXISTS bdj_result_sources_locator_pointer_check;

ALTER TABLE project1_ai.bdj_result_sources
  ADD CONSTRAINT bdj_result_sources_locator_pointer_check
  CHECK (locator IS NULL OR locator ~
    '^(?:M2-(?:[0-9]{2}|O-0[12])|M2V1-(?:0[1-9]|1[01])|M2V2-(?:0[1-9]|1[0-9]))(@[^[:space:]]{1,128})?$');

COMMIT;
