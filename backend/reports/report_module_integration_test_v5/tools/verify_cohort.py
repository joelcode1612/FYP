"""Read-only verification of the 2026-12-03 synthetic cohort chain.

Reference identifiers are supplied by the owner for this investigation only and
must never appear in production source. Run with the application DATABASE_URL:

    backend/.venv/Scripts/python.exe backend/reports/report_module_integration_test_v5/tools/verify_cohort.py

Every statement is a SELECT. No writes, no locks beyond the implicit read.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'src'))

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

MARKETPLACE = 'bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2'
ASSESSMENT = '15ad0136-6b51-4ce7-aeb8-762f7db41119'
REVISION = 44
CAMPAIGN = 'a8cf9ac8-0c11-561a-810d-e58b363ee0e4'
RELEASE = 'd90251ff-b774-5da4-b4d3-0d13dc6af226'
RUN = 'b41300e7-7c71-5079-a8ec-a18e3f0c2c30'
MANIFEST = 'f42e19f0e034406a3b1509a7aa391907041258ddc6bebb40fa231d285243931c'


def main():
    engine = create_engine(settings.database_url)
    out = {}
    with engine.connect() as c:
        q = lambda sql, **p: c.execute(text(sql), p).mappings().all()

        out['assessment'] = [dict(r) for r in q(
            'SELECT id, owner_user_id, instrument_id, revision, confirmed_revision FROM m2_assessments WHERE id=:a',
            a=ASSESSMENT)]
        out['links'] = [dict(r) for r in q(
            'SELECT * FROM m2_assessment_links WHERE m2_assessment_id=:a', a=ASSESSMENT)]
        out['campaign'] = [dict(r) for r in q(
            'SELECT id, assessment_id, release_id, owner_user_id FROM cq_campaigns WHERE id=:c',
            c=CAMPAIGN)]
        out['release'] = [dict(r) for r in q(
            'SELECT id, manifest_hash, source_class, created_at FROM cq_manifest_releases WHERE id=:r',
            r=RELEASE)]
        out['questions'] = [dict(r) for r in q(
            'SELECT count(*) AS n FROM cq_question_assignments WHERE release_id=:r', r=RELEASE)]
        out['participants'] = [dict(r) for r in q(
            'SELECT count(*) AS n, count(DISTINCT respondent_user_id) AS distinct_users FROM cq_participants WHERE campaign_id=:c',
            c=CAMPAIGN)]
        out['sessions_by_state'] = [dict(r) for r in q(
            """SELECT state, count(*) AS n FROM cq_sessions
               WHERE campaign_id=:c GROUP BY state ORDER BY state""", c=CAMPAIGN)]
        out['receipts'] = [dict(r) for r in q(
            'SELECT count(*) AS n FROM cq_submission_receipts r JOIN cq_sessions s ON s.id=r.session_id WHERE s.campaign_id=:c',
            c=CAMPAIGN)]
        out['effective_answers'] = [dict(r) for r in q(
            'SELECT count(*) AS n FROM cq_effective_answers a JOIN cq_sessions s ON s.id=a.session_id WHERE s.campaign_id=:c',
            c=CAMPAIGN)]
        out['synthetic_cases'] = [dict(r) for r in q(
            'SELECT count(*) AS n FROM cq_synthetic_cases k JOIN cq_sessions s ON s.id=k.session_id WHERE s.campaign_id=:c', c=CAMPAIGN)]
        out['import_runs'] = [dict(r) for r in q(
            'SELECT * FROM cq_synthetic_import_runs WHERE run_id=:run', run=RUN)]
        out['execution_events'] = [dict(r) for r in q(
            'SELECT count(*) AS n FROM cq_synthetic_execution_events WHERE run_id=:run', run=RUN)]
        out['snapshots'] = [dict(r) for r in q(
            """SELECT id, campaign_id, release_id, slot_id, status, q, s, a, v, cutoff,
                      created_at, metadata_json->>'authority' AS authority,
                      metadata_json->>'real_reportable' AS real_reportable
               FROM ee01_measurement_snapshots
               WHERE campaign_id=:c OR release_id=:r ORDER BY created_at DESC""",
            c=CAMPAIGN, r=RELEASE)]
        out['source_units'] = [dict(r) for r in q(
            'SELECT count(*) AS n FROM ee01_source_units u WHERE u.snapshot_id IN (SELECT id FROM ee01_measurement_snapshots WHERE campaign_id=:c)',
            c=CAMPAIGN)]
        out['category_cells'] = [dict(r) for r in q(
            'SELECT count(*) AS n FROM ee01_category_cells x WHERE x.snapshot_id IN (SELECT id FROM ee01_measurement_snapshots WHERE campaign_id=:c)',
            c=CAMPAIGN)]
        out['readbacks'] = [dict(r) for r in q(
            """SELECT snapshot_id, status, created_at FROM ee01_report_readbacks
               WHERE snapshot_id IN (SELECT id FROM ee01_measurement_snapshots WHERE campaign_id=:c)""",
            c=CAMPAIGN)]

    # relationship assertions, reported rather than raised
    checks = {
        'assessment_exists': len(out['assessment']) == 1,
        'campaign_points_at_assessment': bool(out['campaign']) and str(out['campaign'][0]['assessment_id']) == ASSESSMENT,
        'campaign_points_at_release': bool(out['campaign']) and str(out['campaign'][0]['release_id']) == RELEASE,
        'manifest_hash_matches': bool(out['release']) and out['release'][0]['manifest_hash'] == MANIFEST,
        'released_questions_is_11': out['questions'][0]['n'] == 11 if out['questions'] else False,
        'participants_is_60': out['participants'][0]['n'] == 60 if out['participants'] else False,
        'distinct_participants_is_60': out['participants'][0]['distinct_users'] == 60 if out['participants'] else False,
        'synthetic_cases_is_60': out['synthetic_cases'][0]['n'] == 60 if out['synthetic_cases'] else False,
    }
    print(json.dumps({'checks': checks, 'evidence': out}, indent=2, default=str))


if __name__ == '__main__':
    main()
