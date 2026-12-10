"""CP-R09 — per-question measurement reconciliation, chart admission and explanation.

Three things are verified here, all offline (no DB, no provider):

1. **Per-question measurement reconciliation.** The synthetic Q01 fixture is the
   one place a complete EE-01-shaped snapshot exists without a database. Its
   funnel must satisfy ``0 <= V <= A <= S <= Q``; its counts are *derived* from
   the respondent records (a drift alarm fires otherwise); and the item's
   denominator is the snapshot's own ``V`` — every cell carries it, never a
   per-cell figure.

2. **Chart admission discipline.** ``chart_spec.from_ee01`` turns a verified
   snapshot into ``chart-spec/1`` and must *refuse*, never repair, every
   malformed or non-synthetic input. Each guard below is exercised with the
   valid preview as the baseline, so the refusals are meaningful.

3. **Explanation provenance.** The preview narrative is built from the registry's
   own template filled with the chart's own counts — never model prose — and the
   preview module exposes no provider/dispatch seam. (The governed service's
   mocked-provider behaviour is covered by ``tests/api/test_ee01_explanation.py``.)
"""
from __future__ import annotations

import copy
import inspect

import pytest

from sitewise.project1.chart_spec import (
    EE01_DIAGNOSTIC_VERSION,
    EE01_READBACK_VERSION,
    ChartRefused,
    from_ee01,
)
from sitewise.project1 import q01_synthetic_preview as preview

# --------------------------------------------------------------------------- #
# 1. Per-question measurement reconciliation                                   #
# --------------------------------------------------------------------------- #


def test_funnel_satisfies_the_measurement_invariant():
    snapshot = preview.build_snapshot()
    q, s, a, v = snapshot['q'], snapshot['s'], snapshot['a'], snapshot['v']
    assert 0 <= v <= a <= s <= q, (q, s, a, v)
    # The fixture's declared funnel. V counts valid answers (40), including the
    # six exclusive-terminal-only respondents.
    assert (q, s, a, v) == (44, 41, 40, 40)


def test_counts_are_derived_from_records_not_declared():
    counts = preview.aggregate_counts()
    assert counts == preview.EXPECTED_COUNTS
    # Editing a record would change the counts and raise SYNTHETIC_PREVIEW_COUNT_DRIFT.
    broken = preview._RECORDS[:-1]
    with pytest.raises(preview.SyntheticPreviewRefused, match='SYNTHETIC_PREVIEW_COUNT_DRIFT'):
        preview.aggregate_counts(broken)


def test_every_cell_carries_the_item_denominator():
    """EE-01 stores one denominator per snapshot; a per-cell V is a different fault."""
    snapshot = preview.build_snapshot()
    assert snapshot['cells'], 'the fixture must carry cells'
    assert {cell['v'] for cell in snapshot['cells']} == {snapshot['v']}


def test_exclusive_only_respondents_reconcile_against_the_funnel():
    summary = preview.respondent_summary()
    assert summary['respondents'] == 40
    assert summary['substantive_respondents'] == 34
    assert summary['exclusive_only'] == 6
    # Every respondent is either substantive or exclusive-only, never both.
    assert summary['substantive_respondents'] + summary['exclusive_only'] == summary['respondents']
    # Overlapping affiliation selections: 53 selections over 34 respondents.
    assert summary['affiliation_selections'] == 53
    assert summary['overlap_selections'] == summary['affiliation_selections'] - summary['substantive_respondents']
    # Exclusive terminals are counted separately and never folded into affiliations.
    assert summary['exclusive_selections'] == 6


def test_exclusive_codes_never_appear_as_affiliations():
    counts = preview.aggregate_counts()
    for code in preview.EXCLUSIVE_CODES:
        assert code in counts, 'exclusive codes are their own cells'
    # The substantive total is the affiliation codes only.
    substantive_codes = set(preview.EXPECTED_COUNTS) - set(preview.EXCLUSIVE_CODES)
    assert sum(counts[c] for c in substantive_codes) == preview.EXPECTED_AFFILIATION_SELECTIONS


# --------------------------------------------------------------------------- #
# 2. Chart admission discipline                                               #
# --------------------------------------------------------------------------- #


def _baseline():
    snapshot = preview.build_snapshot()
    readback = preview.build_readback(snapshot)
    question = preview._question()
    return snapshot, readback, question


def _attempt(*, snapshot=None, readback=None, question=None, **kwargs):
    base_snap, base_rb, base_q = _baseline()
    snap = snapshot(base_snap) if callable(snapshot) else (snapshot or base_snap)
    rb = readback(base_rb) if callable(readback) else (readback or base_rb)
    q = question(base_q) if callable(question) else (question or base_q)
    return from_ee01(snap, rb, q, title='reconciliation', **kwargs)


def test_the_valid_preview_chart_is_built_and_stays_held():
    spec = preview.build_chart(allow_synthetic=True)
    assert spec.render_state == 'SYNTHETIC_PREVIEW_ONLY'
    assert spec.measurement.V == 40
    # Counts are disclosed under the development-only state...
    assert all(option.percentage is not None for option in spec.options)
    # ...but the line is held: admission is never upgraded from the readback.
    assert spec.admission.status == 'HELD'
    assert spec.admission.real_reportable is False
    assert spec.admission.authority == 'AUTHORITY_UNVERIFIED'


def test_chart_cannot_be_built_without_an_explicit_synthetic_optin():
    with pytest.raises(preview.SyntheticPreviewRefused):
        preview.build_chart()  # allow_synthetic defaults to False


@pytest.mark.parametrize('mutate, code', [
    (dict(snapshot=lambda s: {**s, 'contract_version': 'ee01-diagnostic/2'}),
     'CHART_SNAPSHOT_VERSION_MISMATCH'),
    (dict(readback=lambda r: {**r, 'contract_version': 'ee01-report-readback/2'}),
     'CHART_READBACK_VERSION_MISMATCH'),
    (dict(render_state_override='RENDERABLE'), 'CHART_OVERRIDE_CANNOT_AUTHORIZE'),
    (dict(render_state_override='NOT_A_STATE'), 'CHART_OVERRIDE_UNKNOWN'),
    (dict(readback=lambda r: {**r, 'context': {}}), 'CHART_READBACK_CONTEXT_MISSING'),
    (dict(readback=lambda r: {**r, 'context': {**r['context'], 'snapshot_id': 'other'}}),
     'CHART_READBACK_STALE_SNAPSHOT'),
    (dict(readback=lambda r: {**r, 'context': {**r['context'], 'fingerprint': 'x' * 64}}),
     'CHART_READBACK_FINGERPRINT_MISMATCH'),
    (dict(readback=lambda r: {**r, 'context_hash': 'f' * 64}),
     'CHART_READBACK_INTEGRITY_INVALID'),
    (dict(snapshot=lambda s: {**s, 'scope': 'PRODUCTION'}),
     'CHART_MEASUREMENT_AUTHORITY_UNVERIFIED'),
    (dict(snapshot=lambda s: {**s, 'scope': 'ELSEWHERE'}),
     'CHART_MEASUREMENT_AUTHORITY_UNVERIFIED'),
    (dict(snapshot=lambda s: {**s, 'metadata_json': {**s['metadata_json'], 'origin': 'REAL'}}),
     'CHART_SYNTHETIC_ORIGIN_MISSING'),
    (dict(snapshot=lambda s: {**s, 'v': -1}), 'CHART_COUNTS_NEGATIVE'),
    (dict(snapshot=lambda s: {**s, 'status': 'MADE_UP'}), 'CHART_STATUS_UNKNOWN'),
    (dict(question=lambda q: {**q, 'codes': []}), 'CHART_QUESTION_CODES_MISSING'),
    (dict(snapshot=lambda s: {**s, 'cells': []}), 'CHART_CELLS_MISSING'),
    (dict(snapshot=lambda s: {**s, 'cells': s['cells'] + [{'code': 'ZZZ', 'x': 1, 'v': s['v']}]}),
     'CHART_UNKNOWN_CELL_CODE'),
    (dict(snapshot=lambda s: {**s, 'cells': [{**s['cells'][0], 'v': s['v'] + 1}] + s['cells'][1:]}),
     'CHART_CELL_DENOMINATOR_MISMATCH'),
    (dict(question=lambda q: {**q, 'type': 'ordinal_matrix'}), 'PER_FEATURE_SLOT_UNSUPPORTED'),
    (dict(question=lambda q: {**q, 'type': 'not_a_type'}), 'CHART_RESPONSE_KIND_UNSUPPORTED'),
    (dict(question=lambda q: {**q, 'report_sections': []}), 'CHART_REPORT_SECTION_MISSING'),
    (dict(question=lambda q: {**q, 'coverage_limitation': ''}, limitation=None),
     'CHART_LIMITATION_MISSING'),
])
def test_chart_refusal_discipline(mutate, code):
    kwargs = {k: v for k, v in mutate.items() if k in {'snapshot', 'readback', 'question'}}
    extra = {k: v for k, v in mutate.items() if k not in {'snapshot', 'readback', 'question'}}
    with pytest.raises(ChartRefused, match='^' + code + '$'):
        _attempt(**kwargs, **extra)


def test_the_readback_hash_binds_the_evidence_context():
    """A changed context with a stale hash is refused, not silently accepted."""
    snapshot, readback, question = _baseline()
    readback = {**readback, 'context': {**readback['context'], 'authority': 'AUTHORITY_VERIFIED'}}
    with pytest.raises(ChartRefused, match='^CHART_READBACK_INTEGRITY_INVALID$'):
        from_ee01(snapshot, readback, question, title='x')
    # Rehashing the same (upgraded) context moves the failure to the authority guard.
    from sitewise.domain.customer_questionnaire import digest
    readback = {**readback, 'context_hash': digest(readback['context'])}
    with pytest.raises(ChartRefused, match='^CHART_ADMISSION_AUTHORITY_UNEXPECTED$'):
        from_ee01(snapshot, readback, question, title='x')


def test_override_cannot_manufacture_a_renderable_line():
    """The preview is a presentation state, never a report-authorised one."""
    snapshot, readback, question = _baseline()
    spec = from_ee01(snapshot, readback, question, title='x',
                     render_state_override='SYNTHETIC_PREVIEW_ONLY')
    assert spec.render_state == 'SYNTHETIC_PREVIEW_ONLY'
    assert spec.admission.status == 'HELD'


# --------------------------------------------------------------------------- #
# 3. Explanation provenance (deterministic, no provider)                       #
# --------------------------------------------------------------------------- #


def test_preview_explanation_is_registry_template_not_model_prose():
    explanation = preview.build_explanation()
    assert explanation['narrative_basis'] == (
        'REGISTRY_VALID_TEMPLATE_FILLED_WITH_VERIFIED_SYNTHETIC_COUNTS')
    assert explanation['claim_scope'] == 'SYNTHETIC_PREVIEW_ONLY_NOT_A_REPORT_FINDING'
    assert explanation['not_a_report_finding'], 'the preview must declare what it is not'
    # Provenance is the registry template and no LLM origin appears anywhere.
    assert 'LLM' not in explanation['narrative_basis']
    assert 'origin' not in explanation or explanation.get('origin') != 'LLM'


def test_preview_explanation_counts_equal_the_snapshot_counts():
    explanation = preview.build_explanation()
    counts = preview.aggregate_counts()
    by_code = {sentence['code']: sentence['count'] for sentence in explanation['sentences']}
    assert by_code == counts
    assert explanation['V'] == preview.build_snapshot()['v']
    assert explanation['affiliation_total'] + explanation['exclusive_total'] == sum(counts.values())


def test_preview_module_exposes_no_provider_or_dispatch_seam():
    """A synthetic demonstration must have no way to call a model."""
    for fn in (preview.build_chart, preview.build_explanation, preview.build_preview_payload):
        params = set(inspect.signature(fn).parameters)
        assert not (params & {'provider', 'dispatch', 'model', 'runner', 'client', 'api_key'}), (
            f'{fn.__name__} must not accept a provider seam')
    source = inspect.getsource(preview)
    for forbidden in ('ModelRunner', 'configured_runner', 'provider.complete', 'TokenHarbor'):
        assert forbidden not in source


def test_preview_payload_is_byte_reproducible():
    """The generator uses the fixture cutoff, so a diff is always a real change."""
    first = preview.build_preview_payload(allow_synthetic=True)
    second = preview.build_preview_payload(allow_synthetic=True)
    assert first['generated_at'] == preview.CUTOFF
    assert first == second
    # The three presentation states are all built from the same records.
    variants = first['chart_variants']
    assert set(variants) == {'SYNTHETIC_PREVIEW_ONLY', 'WITHHELD_NOT_AUTHORIZED', 'NOT_ESTIMABLE'}
    assert variants['NOT_ESTIMABLE']['measurement']['V'] == 0
