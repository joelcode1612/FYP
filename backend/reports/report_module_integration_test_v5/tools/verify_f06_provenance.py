"""Read-only live verification of F06 reporting-inventory provenance.

Runs against the application DATABASE_URL. Every statement is a SELECT. The
reference identifiers are the owner-supplied 2026-12-03 synthetic cohort and are
used for this investigation only; they are never written into production source.

    backend/.venv/Scripts/python.exe \
        backend/reports/report_module_integration_test_v5/tools/verify_f06_provenance.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'src'))

from sqlalchemy import create_engine, text

from sitewise.core.config import settings
from sitewise.project1 import objective_identity
from sitewise.services import report_inventory_provenance as provenance

RELEASE = 'd90251ff-b774-5da4-b4d3-0d13dc6af226'
ASSESSMENT = '15ad0136-6b51-4ce7-aeb8-762f7db41119'


def main():
    out = {}

    out['catalogue'] = {
        'permanent_ids': list(objective_identity.CANONICAL_IDS),
        'permanent_count': len(objective_identity.CANONICAL_IDS),
        'additional_ids': list(objective_identity.ADDITIONAL_IDS),
        'additional_count': len(objective_identity.ADDITIONAL_IDS),
        'legacy_ids': list(objective_identity.LEGACY_IDS),
        'overlap': sorted(set(objective_identity.CANONICAL_IDS)
                          & set(objective_identity.ADDITIONAL_IDS)),
    }
    out['catalogue_provenance'] = {
        oid: provenance.objective_provenance(oid)
        for oid in (*objective_identity.CANONICAL_IDS,
                    *objective_identity.ADDITIONAL_IDS)
    }

    engine = create_engine(settings.database_url)
    with engine.connect() as c:
        manifest_row = c.execute(text(
            'SELECT id, manifest_hash, manifest_json, policy_json, source_class '
            '  FROM cq_manifest_releases WHERE id = :r'), {'r': RELEASE}).mappings().first()
        if manifest_row is None:
            out['release'] = {'status': 'NOT_FOUND'}
            print(json.dumps(out, indent=2, default=str))
            return

        manifest = manifest_row['manifest_json']
        released_questions = manifest.get('questions') or []
        out['release'] = {
            'release_id': str(manifest_row['id']),
            'manifest_hash': manifest_row['manifest_hash'],
            'source_class': manifest_row['source_class'],
            'released_question_count': len(released_questions),
            'released_ids': [q.get('id') for q in released_questions],
        }

        # 1. Build the released inventory through the preserved ordering.
        inv = provenance.build_inventory(released_questions=released_questions)
        out['released_inventory'] = {
            'released_count': inv['released_count'],
            'by_question_provenance': inv['by_question_provenance'],
            'respondent_evidence_count': inv['respondent_evidence_count'],
            'released_objective_provenance':
                inv['released_objective_provenance']['by_class'],
            'permanent_catalogue_size':
                inv['released_objective_provenance']['permanent_catalogue_size'],
            'per_released_row': [
                {'question_id': r['question_id'],
                 'objective_id': r.get('objective_id'),
                 'provenance': r['provenance'],
                 'objective_provenance': r['objective_provenance']}
                for r in inv['released_questions']],
        }

        # 2. The current confirmed candidates at the assessment's revision.
        head = c.execute(text(
            'SELECT revision, confirmed_revision FROM m2_assessments WHERE id=:a'),
            {'a': ASSESSMENT}).mappings().first()
        candidates = c.execute(text(
            'SELECT candidate_id, objective_id, candidate_state '
            '  FROM m2_qg_candidates WHERE assessment_id=:a AND assessment_revision=:rev'),
            {'a': ASSESSMENT, 'rev': (head or {}).get('revision')}).mappings().all() \
            if head else []

        released_ids = set(out['release']['released_ids'])
        confirmed_ids = {str(r['candidate_id']) for r in candidates}
        out['confirmed'] = {
            'assessment_revision': (head or {}).get('revision'),
            'candidate_count': len(candidates),
            'candidate_ids': sorted(confirmed_ids),
            'design_record_ids': sorted(confirmed_ids - released_ids),
            'question_provenance': {
                str(r['candidate_id']): provenance.question_provenance(
                    question_id=str(r['candidate_id']),
                    released_ids=released_ids, confirmed_ids=confirmed_ids)
                for r in candidates},
        }

        # 3. Stability: the published release must still be reproduced by the
        #    Stage-4 design it was built from. The design lives in the release's
        #    own frozen policy_json, so a later revision that changed it is
        #    visible as a divergence rather than silently absorbed.
        design = ((manifest_row['policy_json'] or {}).get('confirmed_pool_transitions')
                  or {}).get('design') or {}
        design_questions = design.get('questions') or []
        design_ids = [str(q.get('question_id') or '') for q in design_questions]
        published_ids = [{'id': q.get('id'), 'version': q.get('version')}
                         for q in released_questions]
        confirmed = [{'id': qid} for qid in design_ids]
        out['published_vs_design'] = {
            'design_question_count': len(design_questions),
            'design_revision': design.get('revision'),
            'design_configuration_id': design.get('configuration_id'),
            'design_start': design.get('start'),
            'published_count': len(released_questions),
            'identity_sets_equal': sorted(q.strip() for q in design_ids if q)
            == sorted(str(q.get('id')) for q in released_questions),
        }
        out['stability'] = provenance.questionnaire_stability(published_ids, confirmed)
        # A later Stage 4 revision that dropped a question is reported, not
        # absorbed: drop the last design identity and re-run the same check.
        if confirmed:
            mutated = confirmed[:-1]
            out['stability_after_a_later_revision'] = provenance.questionnaire_stability(
                published_ids, mutated)

    print(json.dumps(out, indent=2, default=str))


if __name__ == '__main__':
    main()
