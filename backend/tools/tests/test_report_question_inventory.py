"""Hermetic report projection tests: no database or model execution."""
import pytest
from sitewise.domain.cq_runtime import CqRefused
from sitewise.services.report_question_inventory import released_report_rows


def test_interleaved_permanent_and_additional_questions_follow_release_order():
    manifest = [
        {'id': 'Q03', 'stem': 'Third item', 'version': 'fixed-3'},
        {'id': 'v7:additional', 'wording': {'EN': 'Additional item'},
         'version': 'extra-1', 'objective_id': 'AO03', 'validation': {'type': 'single_select'}},
        {'id': 'Q01', 'stem': 'First item', 'version': 'fixed-1'},
    ]
    built = [{'question_id': qid, 'state': 'NOT_SHOWN'}
             for qid in ('Q01', 'Q03', 'v7:additional')]
    rows = released_report_rows(manifest, built)
    assert [r['question_id'] for r in rows] == ['Q03', 'v7:additional', 'Q01']
    assert [r['question_number'] for r in rows] == [1, 2, 3]
    assert rows[1]['objective_id'] == 'AO03'
    assert all(r['state'] == 'NOT_SHOWN' for r in rows)


def test_unknown_released_contract_is_present_once_without_invented_measurement():
    rows = released_report_rows([{'id': 'new-permanent', 'stem': 'Frozen stem'}], [])
    assert len(rows) == 1
    assert rows[0]['title'] == 'Frozen stem'
    assert rows[0]['state'] == 'CONTRACT_UNAVAILABLE'
    assert rows[0]['spec'] is None
    assert rows[0]['admission']['real_reportable'] is False


@pytest.mark.parametrize('release,rows', [
    ([{'id': 'same'}, {'id': 'same'}], []),
    ([{'id': 'same'}], [{'question_id': 'same'}, {'question_id': 'same'}]),
    ([{'id': ''}], []),
])
def test_duplicate_or_missing_identity_is_refused(release, rows):
    with pytest.raises(CqRefused):
        released_report_rows(release, rows)


def test_measurement_and_explanation_bindings_survive_projection_unchanged():
    spec = {'evidence_context_hash': 'immutable-context'}
    explanation = {'state': 'STALE', 'context_hash': 'old-context'}
    rows = released_report_rows([{'id': 'q', 'objective_id': 'O01', 'version': 'released-v2'}],
        [{'question_id': 'q', 'spec': spec, 'explanation': explanation, 'snapshot': {'question_version': 'v1'}}])
    assert rows[0]['spec'] is spec
    assert rows[0]['explanation'] is explanation
    assert rows[0]['question_version'] == 'released-v2'
    assert rows[0]['snapshot']['question_version'] == 'v1'
