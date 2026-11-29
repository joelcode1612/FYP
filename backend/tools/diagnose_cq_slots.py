"""Why is a questionnaire not publishable? Read-only diagnosis.

Prints the resolved slot values the publication service would compute for an
assessment, so a refusal names a cause instead of a code. Actor-bound: the
M2 policies return only the bound actor's rows.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))


def profile() -> dict:
    values = {}
    for line in (BACKEND / 'var/e2e/pg18/app_pg18.env').read_text(
            encoding='utf-8').splitlines():
        match = re.match(r'^([A-Za-z0-9_]+)=(.*)$', line)
        if match:
            values[match.group(1)] = match.group(2)
    return values


ENV = profile()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--assessment', required=True)
    parser.add_argument('--actor', required=True)
    args = parser.parse_args()

    from sqlalchemy import create_engine, text

    engine = create_engine(ENV['M2_DATABASE_URL'])
    with engine.connect() as conn:
        conn.execute(text('SET project1.actor_id = :a'), {'a': args.actor})
        assessment = conn.execute(text(
            'SELECT id, owner_user_id, revision, confirmed_revision '
            'FROM m2_assessments WHERE id = :i'), {'i': args.assessment}).mappings().first()
        print('assessment:', dict(assessment) if assessment else None)
        if assessment is None:
            return 1
        revision = int(assessment['revision'])
        rows = conn.execute(text(
            "SELECT i.item_key, a.answer_state, a.value_json, a.assessment_revision "
            "  FROM m2_answer_revisions a JOIN m2_item_versions i ON i.id = a.item_version_id "
            " WHERE a.assessment_id = :aid AND a.assessment_revision <= :rev "
            " ORDER BY i.item_key, a.assessment_revision DESC"),
            {'aid': args.assessment, 'rev': revision}).mappings().all()
        latest = {}
        for row in rows:
            latest.setdefault(row['item_key'], row)
        for key in ('M2V2-01', 'M2V2-02', 'M2V2-13', 'M2V2-14', 'M2V2-19'):
            row = latest.get(key)
            print(f"  {key}: {None if row is None else (row['answer_state'], json.dumps(row['value_json'])[:120])}")
        context = conn.execute(text(
            "SELECT context_id, assessment_revision, concept_version, packet_hash, lifecycle_status "
            "  FROM m2_business_contexts WHERE assessment_id = :a "
            " ORDER BY assessment_revision DESC LIMIT 3"),
            {'a': args.assessment}).mappings().all()
        print('contexts:', [dict(c) for c in context])
        conn.rollback()

    from sitewise.cq_successor.preview_catalogue import build_slot_values

    area = latest.get('M2V2-01')
    offer = latest.get('M2V2-14')
    concept_version = context[0]['concept_version'] if context else None
    slots = build_slot_values(
        study_area=(area['value_json'] if area and area['answer_state'] == 'ANSWERED' else None),
        concept_version=concept_version,
        priced_offer=(offer['value_json'] if offer and offer['answer_state'] == 'ANSWERED' else None))
    print('slot_values:', json.dumps(slots, indent=2, default=str))

    required = ('named_area', 'exact_rm_price', 'product_spec', 'defined_item',
                'concept_card_version')
    missing = [name for name in required if not slots.get(name)]
    print('missing:', missing)
    return 0 if not missing else 2


if __name__ == '__main__':
    raise SystemExit(main())
