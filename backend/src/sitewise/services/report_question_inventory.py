"""Order report rows by the verified released questionnaire, never by objective."""
from sitewise.domain.cq_runtime import CqRefused


def released_report_rows(released_questions, measured_rows):
    """Represent each released identity once, including unsupported contracts.

    The caller verifies the persisted manifest/assignment digests first. This
    function only projects that inventory; it grants no measurement authority.
    """
    ids = [item.get('id') for item in released_questions]
    if any(not isinstance(qid, str) or not qid for qid in ids) or len(set(ids)) != len(ids):
        raise CqRefused('REPORT_RELEASE_QUESTION_IDENTITIES_INVALID', 503)
    by_id = {}
    for row in measured_rows:
        qid = row.get('question_id')
        if qid in by_id:
            raise CqRefused('REPORT_QUESTION_ROWS_DUPLICATED', 503)
        by_id[qid] = row
    result = []
    for number, item in enumerate(released_questions, 1):
        validation = item.get('validation') or {}
        measurement = item.get('measurement_specification') or {}
        qid = item['id']
        row = dict(by_id.get(qid) or {
            'question_id': qid, 'state': 'CONTRACT_UNAVAILABLE',
            'reason_code': 'RELEASED_QUESTION_CHART_CONTRACT_UNAVAILABLE',
            'chart_supported': False, 'spec': None, 'snapshot': None,
            'denominator': None, 'explanation': None,
            'admission': {'status': 'HELD', 'real_reportable': False},
        })
        objective_id = item.get('objective_id') or validation.get('objective_id')
        row.update(
            question_number=number,
            question_version=item.get('version'),
            title=(item.get('wording') or {}).get('EN') or item.get('stem') or row.get('title', ''),
            objective_id=objective_id,
            research_objective=objective_id or row.get('research_objective', ''),
            measurement_intent_id=item.get('measurement_intent_id') or measurement.get('measurement_intent_id'),
            question_purpose=item.get('question_purpose') or validation.get('question_purpose'),
            construct_id=row.get('construct_id') or measurement.get('construct', ''),
            response_kind=row.get('response_kind') or validation.get('type') or item.get('type', ''),
        )
        result.append(row)
    return result
