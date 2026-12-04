-- 360° capture: complete geometric matching evidence on capture_frame_matches.
-- Migration: 20261201_0100_capture_frame_match_evidence
--
-- WHY THIS EXISTS
-- ---------------
-- fyp.capture_frame_matches previously held only the verdict STATISTICS
-- (state, inlier counts, error percentiles, confidence). Those numbers are
-- enough for the capture screen, but not enough for the panorama worker to
-- REUSE a pair's verification: the global rotation solver consumes the
-- measured relative rotation, and safe reuse additionally requires proof that
-- the verdict describes exactly the photographs and camera geometry currently
-- in the manifest.
--
-- These columns are ADDITIVE and all nullable:
--
-- * relative_rotation  — [x, y, z, w] of the measured R_b⁻¹ R_a; the solver's
--                        edge constraint. NULL for a refused pair (correct:
--                        there is nothing to solve with).
-- * detector           — which cascade detector produced the verdict.
-- * rotation_disagreement_deg — measured-vs-recorded orientation angle.
-- * a/b_checksum_sha256 — the exact photograph bytes the verdict describes.
--                          A replaced (recaptured) photograph fails this
--                          comparison and the pair is recomputed.
-- * a/b_geometry_sha256 — digest of (width, height, focal, principal point,
--                          recorded orientation) at match time. Changed
--                          camera metadata invalidates the row.
-- * match_config_sha256 — fingerprint of the cascade version + thresholds;
--                          a tuning change recomputes rather than mixes
--                          verdicts from two configurations.
-- * plan_geometry_sha256 — digest of the session's stored capture plan.
--
-- Existing rows keep their statistics columns and read as "statistics only":
-- the loader treats missing evidence as NOT reusable, never as an error.
-- No row is rewritten, no NOT NULL is introduced, and the primary key and
-- foreign keys are untouched.
-- Target: the application's capture database. Safe to re-run.

ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS relative_rotation JSONB;
ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS detector VARCHAR(8);
ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS rotation_disagreement_deg DOUBLE PRECISION;
ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS a_checksum_sha256 VARCHAR(64);
ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS b_checksum_sha256 VARCHAR(64);
ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS a_geometry_sha256 VARCHAR(64);
ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS b_geometry_sha256 VARCHAR(64);
ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS match_config_sha256 VARCHAR(64);
ALTER TABLE fyp.capture_frame_matches
    ADD COLUMN IF NOT EXISTS plan_geometry_sha256 VARCHAR(64);
