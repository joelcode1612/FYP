"""Show what the vocabulary defect did to a real ledger-shaped row.

``classify_primary`` compared ``execution_outcome`` against ``'unknown'`` and
``'failed'`` and accepted ``'abstained'``. ``result_contracts.EXECUTION_OUTCOMES``
permits only ``('returned', 'rejected', 'unknown_outcome')``, so all three
literals were unreachable from a persisted row.

This script classifies the real row shape with the current function and with a
faithful copy of the pre-fix branch order, so the difference is visible rather
than asserted. Read-only: it imports the module and calls a pure function.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from sitewise.project1 import bdj_fallback as fb  # noqa: E402


def pre_fix_classify(result: dict | None) -> tuple[str, str | None]:
    """The branch order as it stood before the vocabulary fix."""
    if not result:
        return fb.FALLBACK_ELIGIBLE, fb.REASON_PRIMARY_FAILED
    outcome = result.get('review_outcome')
    execution = result.get('execution_outcome')
    validation = result.get('validation_status')

    if outcome in fb.INELIGIBLE_REASONS:
        return fb.INELIGIBLE, outcome
    if outcome in fb._ACCEPTED_REVIEW_OUTCOMES and execution in ('returned', 'abstained'):
        return fb.ACCEPTED, None
    if outcome in fb._FALLBACK_REVIEW_OUTCOMES:
        return fb.FALLBACK_ELIGIBLE, fb.REASON_PRIMARY_REJECTED
    if execution == 'unknown':                     # unreachable: no such value
        return fb.UNKNOWN_OUTCOME, fb.REASON_PRIMARY_UNKNOWN
    if validation == 'invalid':
        return fb.FALLBACK_ELIGIBLE, fb.REASON_PRIMARY_REJECTED
    if execution in ('failed', None) and outcome is None:   # 'failed' unreachable
        return fb.FALLBACK_ELIGIBLE, fb.REASON_PRIMARY_FAILED
    return fb.INELIGIBLE, 'unclassified'


#: Row shapes the ledger can actually hold, per the CHECK constraints on
#: project1_ai.bdj_results.
CASES = [
    ('unknown dispatch (execution_outcome=unknown_outcome)',
     {'review_outcome': None, 'execution_outcome': 'unknown_outcome',
      'validation_status': 'not_validated'}),
    ('provider rejected (execution_outcome=rejected, no review)',
     {'review_outcome': None, 'execution_outcome': 'rejected',
      'validation_status': 'not_validated'}),
    ('returned + reviewed (zero findings)',
     {'review_outcome': 'reviewed', 'execution_outcome': 'returned',
      'validation_status': 'valid'}),
    ('returned + rejected validation',
     {'review_outcome': 'rejected', 'execution_outcome': 'returned',
      'validation_status': 'invalid'}),
    ('returned + stale',
     {'review_outcome': 'stale', 'execution_outcome': 'returned',
      'validation_status': 'valid'}),
]


def main() -> int:
    print(f'{"row shape":52} {"before fix":26} {"after fix":26} changed')
    print('-' * 118)
    changed = 0
    for label, row in CASES:
        before = pre_fix_classify(row)
        after = fb.classify_primary(row)
        differs = before != after
        changed += differs
        print(f'{label:52} {str(before):26} {str(after):26} {"YES" if differs else "-"}')

    print(f'\nrows whose verdict changed: {changed}/{len(CASES)}')
    eligible = (fb.FALLBACK_ELIGIBLE, fb.UNKNOWN_OUTCOME)
    print('before fix, fallback allowed for an unknown dispatch:',
          pre_fix_classify(CASES[0][1])[0] in eligible)
    print('after  fix, fallback allowed for an unknown dispatch:',
          fb.classify_primary(CASES[0][1])[0] in eligible)
    return 0


if __name__ == '__main__':
    sys.exit(main())
