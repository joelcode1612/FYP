"""Read-only probe: what does build_question_charts actually emit per row?

Calls the exact function the report route calls, with the same EE-01 service
and a stand-in owner, then reports for each released question whether an
entrepreneur narrative is attached and, when it is not, the refusal state.
Writes nothing.
"""
from __future__ import annotations

import json
from uuid import UUID

from sitewise.api.v1.customer_questionnaire import build_question_charts, get_ee01_service

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('c019c67f-1bb9-4df1-8abe-09caa1b38912')
M2 = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')


class _User:
    user_id = OWNER
    email = 'probe@local'
    role = 'ENTREPRENEUR'


def main() -> int:
    payload = build_question_charts(
        get_ee01_service(), _User(), ASSESSMENT, resolve_m2=lambda: str(M2))
    rows = payload.get('questions') or []
    print('row_count:', len(rows))
    print('dynamic_binding:', json.dumps(payload.get('dynamic_binding'), default=str)[:300])
    for row in rows:
        exp = row.get('explanation') or {}
        ent = row.get('entrepreneur_explanation') or exp.get('entrepreneur_explanation')
        ctx = row.get('context_aware_explanation')
        print('-' * 70)
        print('qid:', row.get('question_id'), '| state:', row.get('state'),
              '| reason:', row.get('reason_code'))
        print('  explanation.state:', exp.get('state'),
              '| code:', exp.get('reason_code') or exp.get('code'))
        print('  prompt_version:', (exp.get('result') or {}).get('prompt_version'))
        print('  entrepreneur_explanation:', 'YES' if ent else 'no',
              ('| keys=' + ','.join(sorted(ent.keys()))) if isinstance(ent, dict) else '')
        print('  context_aware_explanation:', 'YES' if ctx else 'no')
        if isinstance(ent, dict):
            print('  finding:', str(ent.get('sections', {}).get('finding'))[:160])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
