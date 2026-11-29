"""READ-ONLY: why is the foot-traffic objective classified NOT_CUSTOMER_RESEARCH_SUITABLE?

Calls the same read path the card uses (``policy_binding``), which the module
documents as report-only. No writes: the session is rolled back.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BACKEND / 'src'))

from sqlalchemy import create_engine  # noqa: E402

from sitewise.project1 import issue_resolution  # noqa: E402
from sitewise.project1 import objective_admission as oa  # noqa: E402

DSN = ('postgresql+psycopg2://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/'
       'project1_pg18_migrated_tests')

PROPOSALS = [
    '3bb74170-0000-0000-0000-000000000000',
]


def main() -> None:
    engine = create_engine(DSN)
    with engine.connect() as conn:
        rows = conn.execute(__import__('sqlalchemy').text("""
            SELECT proposal_id, research_objective, source_refs, problem, reason,
                   evidence_limitation, review_state
              FROM public.m2_bdj_objective_proposals
             WHERE assessment_id::text LIKE '1ec3e873%'
             ORDER BY created_at
        """)).mappings().all()

        for row in rows:
            text = row['research_objective'] or ''
            print('=' * 76)
            print(f"proposal {str(row['proposal_id'])[:8]}  state={row['review_state']}")
            print(f"  text: {text[:110]}")
            print(f"  anchor hit: {issue_resolution.has_anchor(text)}")
            print(f"  unrelated : {issue_resolution.is_unrelated(text)}")
            print(f"  construct scores: "
                  f"{ {k: v for k, v in issue_resolution.construct_matches(text).items() if v} }")
            verdict = issue_resolution.resolve_candidate(text)
            print(f"  resolve_candidate -> resolution={verdict['resolution']} "
                  f"reason={verdict['reason']}")
            print(f"  source_refs={len(json.loads(row['source_refs']) if isinstance(row['source_refs'], str) else (row['source_refs'] or []))}")
            print(f"  problem is null: {row['problem'] is None}")
            same = (row['reason'] or '').strip() == (row['evidence_limitation'] or '').strip()
            print(f"  reason == evidence_limitation: {same}")
            print(f"  reason            : {(row['reason'] or '')[:100]}")
            print(f"  evidence_limitation: {(row['evidence_limitation'] or '')[:100]}")

        # The card's badge comes from policy_binding, not from resolve_candidate
        # directly. Show what it actually returns for the foot-traffic row.
        print('\n' + '=' * 76)
        print('policy_binding() on the foot-traffic proposal')
        target = next(r for r in rows
                      if (r['research_objective'] or '').startswith('To explore how nearby'))
        loaded = oa._load_proposal(conn, target['proposal_id'])
        policy = oa.policy_binding(conn, loaded)
        for key in ('classification', 'disposition', 'resolution', 'reason',
                    'admissible', 'cited_items', 'candidate_objectives'):
            print(f'  {key}: {policy.get(key)}')
        conn.rollback()


if __name__ == '__main__':
    main()
