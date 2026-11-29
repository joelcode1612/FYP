"""Phase 4 evidence: the five-format explanation matrix, and the two open questions.

Why this exists
---------------
The directive asks for verification of all five response formats across nine
outcomes (valid, invalid, mismatch, requirement-mismatch, unsupported, unverified,
correction, limitation, abstention), and for two specific investigations: whether
``7574311c`` is a contract violation, a quality concern or an owner decision, and
why ``NUMERIC_RANGE_OPTIONS`` was never generated.

None of that can be answered from the persisted record alone, because only four of
the five formats appear in it. So this script does two separate things and keeps
them apart:

* **Real records** — every persisted candidate, explained through the production
  entry point. This is evidence about *this* database.
* **Synthetic cases** — bodies built here and pushed through the same renderer and
  the same validator. This is evidence about *the mechanism*, and it is labelled
  as synthetic everywhere it appears so it can never be read as a record.

What it will not do
-------------------
* It never writes. Every statement is a ``SELECT``, and every case is built in
  memory.
* It never reports a synthetic pass as if a real record had produced it. The two
  sections are separate keys with separate counts.
* It never calls a provider. The renderer is deterministic and offline; the cloud
  half of QG explanation is a separate, still-unauthorised capability.

Usage
-----
    python backend/scripts/qg_explanation_format_matrix.py \
        --out deliverables/qg_ee01_integration_20261129/phase4_format_matrix.json
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from sitewise.project1.contracts import digest  # noqa: E402
from sitewise.project1.qg_contract import ConfirmedFacts  # noqa: E402
from sitewise.project1.qg_explanation_contract import (  # noqa: E402
    RESPONSE_FORMATS,
    QGExplanationInput,
)
from sitewise.project1.qg_explanation_renderer import (  # noqa: E402
    _family_position,
    degree_family,
    explain,
)
from sitewise.project1.qg_explanation_validation import (  # noqa: E402
    refused,
    validate,
)

#: The actor whose candidates are explained. ``m2_qg_candidates`` is RLS-scoped to
#: ``project1.actor_id``; an unbound session sees zero rows and would report the
#: policy as an empty table.
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

#: Two ordinal families in opposite stored directions. Used to show that the
#: renderer states the direction it observes and refuses to call a descending
#: order a defect, because the construct may legitimately count down.
ASCENDING = ['very slow', 'slow', 'moderate', 'fast', 'very fast']
DESCENDING = list(reversed(ASCENDING))


def _dsn() -> str:
    """The M2 runtime DSN for the migrated cluster. Never the stale ``.env`` one."""
    for path in sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '*.env'))) + \
            sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '**' / '*.env'),
                             recursive=True)):
        value = dotenv_values(path).get('DATABASE_URL')
        if value and '5544' in value and 'migrated_tests' in value:
            return value
    raise SystemExit('no migrated-cluster DATABASE_URL found under var/e2e/pg18')


def _facts(**overrides) -> ConfirmedFacts:
    base = dict(
        assessment_id='assess-synthetic',
        objective_id='O1',
        objective_text='Understand how quickly customers are served at the counter.',
        uncertainty_id='unc-synthetic',
        uncertainty_version='unc-v1',
        uncertainty_text='The business does not know how service speed is perceived.',
        bcb_version='bcb-1',
        context_hash='ctx-synthetic',
        m2_answer_revision_ids=['rev-1'],
        bdj_findings=[{'finding_id': 'F1'}],
        source_refs=['objective:O1'],
        confirmed_numbers=[],
        confirmed_currency=[],
        confirmed_offers=[],
    )
    base.update(overrides)
    return ConfirmedFacts(**base)


def _body(*, question: str, labels: list[str], fixed: dict | None = None,
          codes: list[str] | None = None) -> dict:
    body = {
        'decision': 'DRAFT',
        'question': question,
        'justification': 'Synthetic case built for the format matrix.',
        'construct_interpretation': 'Perceived speed of service at the counter.',
        'response_options': list(labels),
        'response_codes': codes or [f'C{i}' for i in range(len(labels))],
        # A candidate body must state its own limits. The generation contract
        # refuses one under 20 characters (``QG_LIMITATIONS_INCOMPLETE``), so a
        # fixture without this field is not a *valid* candidate however it is
        # labelled. The five ``valid:`` cases expected DRAFT while carrying no
        # limitations at all — an expectation that held only because the action
        # selection ignored the MV-08 failure it had computed itself (F3). Fixing
        # F3 exposed the fixture; the fixture is what was wrong.
        'limitations': 'Synthetic case for the format matrix: no fielding, approval '
                       'or viability is asserted by this item.',
        'reference_period': 'The most recent visit.',
    }
    if fixed is not None:
        body['fixed_measurement'] = fixed
    return body


def _input(fmt: str, body: dict, *, decision: str = 'DRAFT',
           structural: str = 'PASS', semantic: str = 'PASS',
           report: dict | None = None, facts: ConfirmedFacts | None = None
           ) -> QGExplanationInput:
    return QGExplanationInput(
        candidate_id='cand-synthetic',
        assessment_id='assess-synthetic',
        # The binding hash must be the digest of the body, or QV-09 reports the
        # case stale and every other rule is then read against a mismatched pair.
        output_sha256=digest(body),
        response_format=fmt,
        decision=decision,
        execution_mode='SYNTHETIC',
        candidate=body,
        measurement_basis='PROPOSED_NOT_CONFIRMED',
        confirmed_facts=facts or _facts(),
        measurement_report=report or {},
        structural_status=structural,
        semantic_status=semantic,
        provenance_status='SOURCE_BOUND',
    )


def _case(name: str, fmt: str, input_: QGExplanationInput, *,
          expect: dict) -> dict:
    """Render one synthetic case, validate it, and check the expectation.

    ``validate`` returns all nine rules whether they pass or fail, so the verdict
    is ``refused`` — the rules that actually rejected the output. Counting the raw
    list would report every case as failing all nine.
    """
    output = explain(input_)
    all_findings = validate(output, input_)
    failed = refused(all_findings)
    record = {
        'case': name,
        'format': fmt,
        'synthetic': True,
        'format_adequacy': output.format_adequacy,
        'stem_option_alignment': output.stem_option_alignment,
        'recommended_action': output.recommended_action,
        'requirements_satisfied': output.measurement_requirements_satisfied,
        'requirement_statuses': dict(Counter(f.status for f in output.requirement_findings)),
        'corrections': len(output.corrections),
        'limitations': len(output.limitations),
        'rules_run': [f.rule_id for f in all_findings],
        'refused_rules': [f.as_record() for f in failed],
        'grounded': not failed,
        'expect': expect,
    }
    record['matches_expectation'] = all(
        record.get(key) == value for key, value in expect.items())
    return record


def synthetic_cases() -> list[dict]:
    """The nine outcomes the directive names, across the five formats."""
    cases: list[dict] = []

    # -- 1. valid, one per format ------------------------------------------
    cases.append(_case(
        'valid:BINARY_CHOICE', 'BINARY_CHOICE',
        _input('BINARY_CHOICE', _body(
            question='Did you collect your order from the counter today?',
            labels=['Yes', 'No'])),
        expect={'format_adequacy': 'APPROPRIATE',
                'stem_option_alignment': 'ALIGNED',
                'recommended_action': 'DRAFT'}))

    cases.append(_case(
        'valid:SINGLE_CHOICE', 'SINGLE_CHOICE',
        _input('SINGLE_CHOICE', _body(
            question='Where did you first see the offer?',
            labels=['Counter', 'Facebook', 'Shop sign'])),
        expect={'format_adequacy': 'APPROPRIATE',
                'stem_option_alignment': 'ALIGNED',
                'recommended_action': 'DRAFT'}))

    cases.append(_case(
        'valid:MULTIPLE_CHOICE', 'MULTIPLE_CHOICE',
        _input('MULTIPLE_CHOICE', _body(
            question='Which of these did you use during your visit?',
            labels=['Counter', 'Table service', 'Pickup shelf'],
            fixed={'min_selections': 1, 'max_selections': 3,
                   'exclusive_codes': []})),
        expect={'format_adequacy': 'APPROPRIATE',
                'stem_option_alignment': 'ALIGNED',
                'recommended_action': 'DRAFT'}))

    # Deliberately stored descending: the case that must NOT be called a defect.
    cases.append(_case(
        'valid:ORDERED_SCALE_descending', 'ORDERED_SCALE',
        _input('ORDERED_SCALE', _body(
            question='How fast was the service at the counter?',
            labels=DESCENDING)),
        expect={'format_adequacy': 'APPROPRIATE',
                'stem_option_alignment': 'ALIGNED',
                'recommended_action': 'DRAFT'}))

    cases.append(_case(
        'valid:NUMERIC_RANGE_OPTIONS', 'NUMERIC_RANGE_OPTIONS',
        _input('NUMERIC_RANGE_OPTIONS', _body(
            question='How much did you spend on this visit?',
            labels=['Under RM10', 'RM10 to RM20', 'Above RM20'],
            fixed={'unit': 'RM', 'min_selections': 1, 'max_selections': 1,
                   'exclusive_codes': [], 'options': [
                       # F5, Owner decision 7: the bounds must say what the
                       # labels say. "Under RM10" is [0,10) and "Above RM20" is
                       # (20,100]; with both endpoints inclusive, RM10 and RM20
                       # each fall in two bands and the item is ambiguous. The
                       # fixture previously omitted the inclusivity flags, which
                       # default to inclusive, so its *bounds* contradicted its
                       # own labels. That is a fixture defect, not a rule error:
                       # the renderer now reports it, and the fix is to declare
                       # the exclusivity the labels already imply.
                       {'order': 0, 'code': 'C0', 'label': 'Under RM10',
                        'lower': 0, 'upper': 10, 'upper_inclusive': False},
                       {'order': 1, 'code': 'C1', 'label': 'RM10 to RM20',
                        'lower': 10, 'upper': 20},
                       {'order': 2, 'code': 'C2', 'label': 'Above RM20',
                        'lower': 20, 'upper': 100, 'lower_inclusive': False}]},
            codes=['C0', 'C1', 'C2'])),
        expect={'format_adequacy': 'APPROPRIATE',
                'stem_option_alignment': 'ALIGNED',
                'recommended_action': 'DRAFT'}))

    # -- 2. invalid, one per format ----------------------------------------
    cases.append(_case(
        'invalid:BINARY_CHOICE_three_options', 'BINARY_CHOICE',
        _input('BINARY_CHOICE', _body(
            question='Did you collect your order from the counter today?',
            labels=['Yes', 'No', 'Not sure'])),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    cases.append(_case(
        'invalid:BINARY_CHOICE_two_scale_points', 'BINARY_CHOICE',
        _input('BINARY_CHOICE', _body(
            question='Was the service fast or very fast?',
            labels=['fast', 'very fast'])),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    cases.append(_case(
        'invalid:SINGLE_CHOICE_two_options', 'SINGLE_CHOICE',
        _input('SINGLE_CHOICE', _body(
            question='Where did you first see the offer?',
            labels=['Counter', 'Facebook'])),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    cases.append(_case(
        'invalid:MULTIPLE_CHOICE_single_selection', 'MULTIPLE_CHOICE',
        _input('MULTIPLE_CHOICE', _body(
            question='Which of these did you use during your visit?',
            labels=['Counter', 'Table service', 'Pickup shelf'],
            fixed={'min_selections': 1, 'max_selections': 1,
                   'exclusive_codes': []})),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    # F4, Owner decision 6: likelihood responses are an ordinal scale. The three
    # labels below are the ones three real candidates persist
    # (fe3c3644 / 554f0a03 / 426f96ee). Declared as SINGLE_CHOICE they are a
    # genuine degree flattened into unordered categories, which is the defect the
    # standard names; declared as ORDERED_SCALE they are correct. Both directions
    # are pinned so the family cannot be removed without failing here.
    cases.append(_case(
        'invalid:SINGLE_CHOICE_likelihood_flattened', 'SINGLE_CHOICE',
        _input('SINGLE_CHOICE', _body(
            question='How likely would you be to visit this cafe in its first month?',
            labels=['Very likely', 'Likely', 'Unlikely'])),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    cases.append(_case(
        'valid:ORDERED_SCALE_likelihood', 'ORDERED_SCALE',
        _input('ORDERED_SCALE', _body(
            question='How likely would you be to visit this cafe in its first month?',
            labels=['Very likely', 'Likely', 'Unlikely'])),
        expect={'format_adequacy': 'APPROPRIATE'}))

    # Not INAPPROPRIATE: the option set carries no family the renderer knows, so
    # whether it is a scale cannot be established. Withheld, not guessed.
    cases.append(_case(
        'invalid:ORDERED_SCALE_no_family', 'ORDERED_SCALE',
        _input('ORDERED_SCALE', _body(
            question='Which of these describes your visit?',
            labels=['Counter', 'Facebook', 'Shop sign'])),
        expect={'format_adequacy': 'UNDETERMINED'}))

    cases.append(_case(
        'invalid:NUMERIC_RANGE_OPTIONS_no_unit', 'NUMERIC_RANGE_OPTIONS',
        _input('NUMERIC_RANGE_OPTIONS', _body(
            question='How much did you spend on this visit?',
            labels=['Under RM10', 'RM10 to RM20', 'Above RM20'],
            fixed={'unit': '', 'min_selections': 1, 'max_selections': 1,
                   'exclusive_codes': [], 'options': [
                       # Same exclusivity as the valid case, so the *only*
                       # defect this fixture carries is the missing unit. Leaving
                       # the bands ambiguous would make the case pass for the
                       # wrong reason once the unit check moved.
                       {'order': 0, 'code': 'C0', 'label': 'Under RM10',
                        'lower': 0, 'upper': 10, 'upper_inclusive': False},
                       {'order': 1, 'code': 'C1', 'label': 'RM10 to RM20',
                        'lower': 10, 'upper': 20},
                       {'order': 2, 'code': 'C2', 'label': 'Above RM20',
                        'lower': 20, 'upper': 100, 'lower_inclusive': False}]},
            codes=['C0', 'C1', 'C2'])),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    cases.append(_case(
        'invalid:NUMERIC_RANGE_OPTIONS_inverted_bound', 'NUMERIC_RANGE_OPTIONS',
        _input('NUMERIC_RANGE_OPTIONS', _body(
            question='How much did you spend on this visit?',
            labels=['Under RM10', 'RM10 to RM20'],
            fixed={'unit': 'RM', 'min_selections': 1, 'max_selections': 1,
                   'exclusive_codes': [], 'options': [
                       {'order': 0, 'code': 'C0', 'label': 'Under RM10',
                        'lower': 10, 'upper': 0},
                       {'order': 1, 'code': 'C1', 'label': 'RM10 to RM20',
                        'lower': 10, 'upper': 20}]},
            codes=['C0', 'C1'])),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    # -- 2b. F5, Owner decision 7: bands must partition the scale ----------
    # Two cases rather than one, because overlap and gap are different defects
    # with different corrections: an overlap double-counts a value, a gap leaves
    # one unanswerable. A single case would not distinguish them.
    cases.append(_case(
        'invalid:NUMERIC_RANGE_OPTIONS_overlap', 'NUMERIC_RANGE_OPTIONS',
        _input('NUMERIC_RANGE_OPTIONS', _body(
            question='How much did you spend on this visit?',
            labels=['Under RM10', 'RM5 to RM20'],
            fixed={'unit': 'RM', 'min_selections': 1, 'max_selections': 1,
                   'exclusive_codes': [], 'options': [
                       {'order': 0, 'code': 'C0', 'label': 'Under RM10',
                        'lower': 0, 'upper': 10},
                       # RM5–RM10 falls in both bands.
                       {'order': 1, 'code': 'C1', 'label': 'RM5 to RM20',
                        'lower': 5, 'upper': 20}]},
            codes=['C0', 'C1'])),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    cases.append(_case(
        'invalid:NUMERIC_RANGE_OPTIONS_gap', 'NUMERIC_RANGE_OPTIONS',
        _input('NUMERIC_RANGE_OPTIONS', _body(
            question='How much did you spend on this visit?',
            labels=['Under RM10', 'RM20 to RM30'],
            fixed={'unit': 'RM', 'min_selections': 1, 'max_selections': 1,
                   'exclusive_codes': [], 'options': [
                       {'order': 0, 'code': 'C0', 'label': 'Under RM10',
                        'lower': 0, 'upper': 10},
                       # RM10–RM20 is in no band; the separation is 10 units, well
                       # beyond the one-unit integer tolerance.
                       {'order': 1, 'code': 'C1', 'label': 'RM20 to RM30',
                        'lower': 20, 'upper': 30}]},
            codes=['C0', 'C1'])),
        expect={'format_adequacy': 'INAPPROPRIATE',
                'recommended_action': 'REVISE'}))

    # -- 3. stem/option mismatch -------------------------------------------
    cases.append(_case(
        'mismatch:open_stem', 'SINGLE_CHOICE',
        _input('SINGLE_CHOICE', _body(
            question='Describe what you thought of the service at the counter.',
            labels=['Counter', 'Facebook', 'Shop sign'])),
        expect={'stem_option_alignment': 'MISALIGNED',
                'recommended_action': 'REVISE'}))

    cases.append(_case(
        'mismatch:bundled_stem', 'SINGLE_CHOICE',
        _input('SINGLE_CHOICE', _body(
            question='Where did you first see the offer, and how often do you visit?',
            labels=['Counter', 'Facebook', 'Shop sign'])),
        expect={'stem_option_alignment': 'MISALIGNED',
                'recommended_action': 'REVISE'}))

    cases.append(_case(
        'mismatch:enumerating_stem', 'SINGLE_CHOICE',
        _input('SINGLE_CHOICE', _body(
            question='Did you see it at the Counter or on Facebook?',
            labels=['Counter', 'Facebook', 'Shop sign'])),
        expect={'stem_option_alignment': 'MISALIGNED',
                'recommended_action': 'REVISE'}))

    # -- 4. requirement mismatch: a persisted report with a FAILED check ----
    failing_report = {'checks': [
        {'check_id': 'MV-01', 'title': 'Applicable measurement specification exists',
         'status': 'PASS', 'reason_code': ''},
        {'check_id': 'MV-04', 'title': 'Supported fixed-option response format',
         'status': 'FAIL', 'reason_code': 'FORMAT_NOT_SUPPORTED'},
        {'check_id': 'MV-10', 'title': 'Scientific approval state',
         'status': 'UNVERIFIED', 'reason_code': 'NO_SCIENTIFIC_APPROVAL'},
    ]}
    cases.append(_case(
        'requirement-mismatch:failed_check', 'SINGLE_CHOICE',
        _input('SINGLE_CHOICE', _body(
            question='Where did you first see the offer?',
            labels=['Counter', 'Facebook', 'Shop sign']),
            report=failing_report),
        expect={'format_adequacy': 'APPROPRIATE',
                'recommended_action': 'REVISE'}))

    # -- 5. unverified must NOT become a defect ----------------------------
    unverified_report = {'checks': [
        {'check_id': 'MV-01', 'title': 'Applicable measurement specification exists',
         'status': 'UNVERIFIED', 'reason_code': 'MEASUREMENT_PROPOSED_NOT_CONFIRMED'},
        {'check_id': 'MV-10', 'title': 'Scientific approval state',
         'status': 'UNVERIFIED', 'reason_code': 'NO_SCIENTIFIC_APPROVAL'},
    ]}
    cases.append(_case(
        'unverified:does_not_change_draft', 'SINGLE_CHOICE',
        _input('SINGLE_CHOICE', _body(
            question='Where did you first see the offer?',
            labels=['Counter', 'Facebook', 'Shop sign']),
            report=unverified_report),
        expect={'format_adequacy': 'APPROPRIATE',
                'recommended_action': 'DRAFT',
                'corrections': 0}))

    # -- 6. abstention ------------------------------------------------------
    # A justified abstention names one of the two supported reasons AND the facts
    # that are missing. The reason code is what the verdict is decided from, so a
    # case that used an invented code would test the refusal, not the abstention.
    abstain_body = _body(
        question='',
        labels=['Under RM10', 'RM10 to RM20'])
    abstain_body['decision'] = 'ABSTAIN_NEEDS_REVIEW'
    abstain_body['abstention_code'] = 'QG_OBJECTIVE_NOT_MEASURABLE'
    abstain_body['missing_business_facts'] = ['price_myr']
    cases.append(_case(
        'abstention:justified', 'NUMERIC_RANGE_OPTIONS',
        _input('NUMERIC_RANGE_OPTIONS', abstain_body,
               decision='ABSTAIN_NEEDS_REVIEW'),
        expect={'recommended_action': 'ABSTAIN'}))

    # An abstention whose reason code is not one of the two supported reasons is
    # reported as REVISE. This is the pair to the case above: ABSTAIN is earned by
    # the recorded reason, not by the decision field alone.
    bogus = dict(abstain_body)
    bogus['abstention_code'] = 'MISSING_CONFIRMED_PRICE'
    cases.append(_case(
        'abstention:unsupported_reason', 'NUMERIC_RANGE_OPTIONS',
        _input('NUMERIC_RANGE_OPTIONS', bogus, decision='ABSTAIN_NEEDS_REVIEW'),
        expect={'recommended_action': 'REVISE'}))

    return cases


def unsupported_format_case() -> dict:
    """A format outside the vocabulary must be refused at the boundary.

    ``response_format`` is a ``Literal`` on the input contract, so an unsupported
    value never reaches the renderer. That is the correct behaviour and the reason
    there is no renderer branch to test: coercion would let an unknown format be
    explained as if it were a known one.
    """
    try:
        _input('LIKERT_7', _body(question='How was it?', labels=['a', 'b', 'c']))
    except Exception as exc:  # noqa: BLE001 - the refusal is the finding
        return {'case': 'unsupported:LIKERT_7', 'synthetic': True,
                'refused_at': 'QGExplanationInput.response_format',
                'exception': type(exc).__name__,
                'accepted': False,
                'note': ('An unsupported format is refused by the input contract '
                         'rather than explained. No renderer branch exists, so there '
                         'is nothing further to verify.')}
    return {'case': 'unsupported:LIKERT_7', 'synthetic': True, 'accepted': True,
            'note': 'UNEXPECTED: the contract accepted a format outside RESPONSE_FORMATS.'}


def real_records(engine) -> dict:
    """Explain every persisted candidate, through the production entry point."""
    from sitewise.project1 import qg_explanation_service as service

    with engine.connect() as conn:
        conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                     {'a': ACTOR})
        # The service select is single-candidate by design, so ids are enumerated
        # here and each explanation then goes through the same builder the API
        # uses. Re-implementing the select would test a copy, not the route.
        ids = conn.execute(text("""
            SELECT c.candidate_id::text, c.assessment_id::text
              FROM public.m2_qg_candidates c
              JOIN public.m2_assessments m ON m.id = c.assessment_id
             WHERE m.owner_user_id = :actor
             ORDER BY c.candidate_id"""), {'actor': ACTOR}).all()

    records = []
    for candidate_id, assessment_id in ids:
        result = service.explain_candidate(
            engine, actor_id=ACTOR, assessment_id=assessment_id,
            candidate_id=candidate_id)
        explanation = result.get('explanation') or {}
        records.append({
            'candidate_id': candidate_id,
            'assessment_id': assessment_id,
            'response_format': explanation.get('response_format'),
            'state': result.get('explanation_state'),
            'refusal_code': result.get('refusal_code'),
            'grounded': result.get('grounded'),
            'format_adequacy': explanation.get('format_adequacy'),
            'stem_option_alignment': explanation.get('stem_option_alignment'),
            'recommended_action': explanation.get('recommended_action'),
            'requirements_satisfied': explanation.get(
                'measurement_requirements_satisfied'),
            'requirement_statuses': dict(Counter(
                f.get('status') for f in explanation.get('requirement_findings') or [])),
            'corrections': len(explanation.get('corrections') or []),
            'limitations': len(explanation.get('limitations') or []),
            'grounding_findings': len(result.get('grounding') or []),
        })
    return {'count': len(records), 'records': records}


def format_reachability(engine) -> dict:
    """Why ``NUMERIC_RANGE_OPTIONS`` does not appear in this database.

    Three separate facts, each measured rather than argued:

    1. the storage CHECK admits all five formats;
    2. no business-context packet carries a confirmed number or currency amount;
    3. the option builder refuses a numeric range without a unit and bounds.
    """
    with engine.connect() as conn:
        conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                     {'a': ACTOR})
        check = conn.execute(text("""
            SELECT pg_get_constraintdef(oid) FROM pg_constraint
             WHERE conrelid = 'public.m2_qg_candidates'::regclass AND contype = 'c'
               AND pg_get_constraintdef(oid) ILIKE '%response_format%'""")).scalar()
        admitted = {fmt: (fmt in (check or '')) for fmt in RESPONSE_FORMATS}
        packets = conn.execute(text("""
            SELECT packet_json FROM public.m2_business_contexts""")).all()
        with_numbers = []
        for (raw,) in packets:
            packet = json.loads(raw) if isinstance(raw, str) else (raw or {})
            if packet.get('confirmed_numbers') or packet.get('confirmed_currency'):
                with_numbers.append(packet.get('context_id'))
        specs = conn.execute(text("""
            SELECT response_format, status, count(*)
              FROM public.m2_measurement_specs GROUP BY 1, 2 ORDER BY 1, 2""")).all()
    return {
        'storage_admits_all_five': admitted,
        'business_context_packets': len(packets),
        'packets_with_a_confirmed_number': len(with_numbers),
        'approved_measurement_specs': [
            {'response_format': f, 'status': s, 'count': n} for f, s, n in specs],
        'conclusion': (
            'NUMERIC_RANGE_OPTIONS is reachable in storage, in the eligibility set '
            'and in the renderer, but not reachable from this record: the format '
            'requires anchored bands in a stated unit, and no business-context '
            'packet carries a single confirmed number or currency amount. Producing '
            'one would require inventing the quantity that NEVER_INVENTED forbids. '
            'The absence is therefore correct behaviour, not a defect.'),
    }


def ordered_scale_adjudication(engine, candidate_id: str) -> dict:
    """The ``7574311c`` question, answered from the record rather than from taste.

    Three outcomes are possible and they are not interchangeable: a definitive
    contract violation, a semantic quality concern, or an owner measurement
    decision. The renderer's own verdict decides which, and the direction is read
    from the persisted option order rather than assumed.
    """
    from sitewise.project1 import qg_explanation_service as service

    with engine.connect() as conn:
        conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                     {'a': ACTOR})
        row = conn.execute(text("""
            SELECT c.candidate_id::text, c.assessment_id::text, c.candidate_json,
                   c.response_format
              FROM public.m2_qg_candidates c
             WHERE c.candidate_id = :cid"""), {'cid': candidate_id}).mappings().first()
    if row is None:
        return {'candidate_id': candidate_id, 'found': False}

    body = row['candidate_json']
    body = json.loads(body) if isinstance(body, str) else (body or {})
    fixed = body.get('fixed_measurement') or {}
    options = fixed.get('options') or []
    labels = ([str(o.get('label') or '') for o in options]
              or list(body.get('response_options') or []))

    result = service.explain_candidate(
        engine, actor_id=ACTOR, assessment_id=row['assessment_id'],
        candidate_id=candidate_id)
    explanation = result.get('explanation') or {}

    _, family = degree_family(labels)
    direction = None
    if family:
        # The direction is the sequence of *family positions*, not the sequence of
        # list indices. Reading indices makes every scale look ascending, because
        # a list index always increases — the mistake this comment exists to
        # prevent having been made once already.
        positions = [_family_position(label, family) for label in labels]
        positions = [p for p in positions if p >= 0]
        ascending = all(a < b for a, b in zip(positions, positions[1:]))
        direction = 'ascending' if ascending else 'descending'

    return {
        'candidate_id': candidate_id,
        'found': True,
        'response_format': row['response_format'],
        'question': body.get('question'),
        'stored_labels': labels,
        'family_matched': list(family),
        'observed_direction': direction,
        'format_adequacy': explanation.get('format_adequacy'),
        'format_rationale': explanation.get('format_rationale'),
        'recommended_action': explanation.get('recommended_action'),
        'action_rationale': explanation.get('action_rationale'),
        'corrections': explanation.get('corrections') or [],
        'unverified_assumptions': [
            u for u in (explanation.get('unverified_assumptions') or [])
            if 'direction' in u.lower()],
        'classification': (
            'OWNER_MEASUREMENT_DECISION'
            if explanation.get('format_adequacy') == 'APPROPRIATE'
            else 'NEEDS_OWNER_REVIEW'),
    }


def findings() -> list[dict]:
    """What the matrix proves, stated as findings rather than as a verdict.

    Each one is a disagreement between the renderer and the standard it publishes,
    or between two parts of the renderer. None is fixed here: three of the four
    turn on a governed constant or a construct judgement, and the fourth is
    unreachable, so a fix could not be verified against a record.
    """
    return [
        {
            'id': 'F1',
            'title': 'The unanchored-magnitude rule cannot see the anchor',
            'classification': 'DEFINITIVE_CONTRACT_VIOLATION',
            'where': 'qg_explanation_renderer.py:_UNANCHORED_MAGNITUDE / stem_alignment',
            'evidence': ('valid:NUMERIC_RANGE_OPTIONS is reported MISALIGNED for the '
                         'stem "How much did you spend on this visit?" with three RM '
                         'bands. The rule is the regex '
                         '"\\bhow much (?:do|would|are|is|did)\\b" and never inspects '
                         'the unit or the bounds, though its own comment defines the '
                         'condition as "with no confirmed unit or scale".'),
            'why_it_matters': ('The standard assigns "a quantity whose bands are '
                               'anchored" to NUMERIC_RANGE_OPTIONS, and the canonical '
                               'stem for that format begins "how much". Every such '
                               'item would be reported as a defect it does not have.'),
            'reach_on_current_data': 'NONE — no persisted candidate is NUMERIC_RANGE_OPTIONS.',
            'minimal_fix': ('Skip the unanchored-magnitude branch when every option '
                            'carries both a lower and an upper bound; the option set '
                            'then supplies the anchor the rule is testing for.'),
        },
        {
            'id': 'F2',
            'title': 'The BINARY_CHOICE truncated-scale rule can never fire',
            'classification': 'DEFINITIVE_CONTRACT_VIOLATION',
            'where': 'qg_explanation_renderer.py:format_fit BINARY_CHOICE branch',
            'evidence': ('A two-option scale ("fast", "very fast") is reported '
                         'APPROPRIATE. The branch tests is_degree, but degree_family '
                         'returns no family below three matching labels, so with two '
                         'options is_degree is always False and the '
                         '"two points of a scale are a truncated scale" rule is dead.'),
            'why_it_matters': ('The rule is written, documented in the prompt and '
                               'unreachable. A reader of the code would believe the '
                               'case is handled.'),
            'reach_on_current_data': ('NONE — both persisted BINARY_CHOICE items carry '
                                      '"Yes"/"No" and two named alternatives.'),
            'minimal_fix': ('In the BINARY_CHOICE branch, test the two labels for '
                            'membership of one known family at distinct positions, '
                            'instead of relying on the three-member threshold.'),
        },
        {
            'id': 'F3',
            'title': 'A failed requirement yields a correction but not a REVISE',
            'classification': 'LATENT_INCONSISTENCY',
            'where': 'qg_explanation_renderer.py:explain action selection',
            'evidence': ('requirement-mismatch:failed_check emits one correction for '
                         'MV-04 FAIL while recommending DRAFT, and QV-07 passes '
                         'because it only inspects format adequacy and stem '
                         'alignment.'),
            'why_it_matters': ('The standard names a FAILED requirement as a defect. '
                               'Emitting a correction and recommending DRAFT in the '
                               'same payload is internally contradictory.'),
            'reach_on_current_data': ('NONE, and unreachable by design — build_input '
                                      'never populates measurement_report, which the '
                                      'requirement_findings docstring states '
                                      'explicitly: no MV report is persisted '
                                      'alongside a candidate.'),
            'minimal_fix': ('Include a FAILED finding in the defect condition, and '
                            'add the same check to QV-07 as defence in depth. Not '
                            'fixed here: the path is dead, so a fix could not be '
                            'verified against a record.'),
        },
        {
            'id': 'F4',
            'title': 'The ordinal vocabulary does not contain a likelihood scale',
            'classification': 'OWNER_MEASUREMENT_DECISION',
            'where': 'qg_explanation_renderer.py:ORDINAL_FAMILIES',
            'evidence': ('Three persisted SINGLE_CHOICE items carry '
                         '"Very likely"/"Likely"/"Unlikely" (426f96ee, 554f0a03, '
                         'fe3c3644). The only likelihood family is '
                         '"not at all likely … extremely likely", which matches one '
                         'of the three labels, so no family is detected and '
                         'SINGLE_CHOICE is judged APPROPRIATE.'),
            'why_it_matters': ('The standard forbids flattening a genuine degree into '
                               'unordered categories. Whether "unlikely/likely/very '
                               'likely" is a degree is a construct judgement, and '
                               'ORDINAL_FAMILIES is a governed constant, so this is '
                               'an owner decision rather than a patch.'),
            'reach_on_current_data': ('MASKED — all three items are withheld for '
                                      'QG_EXPLANATION_WITHHELD_NO_CONTEXT_PACKET, so '
                                      'no verdict is produced for them today.'),
            'minimal_fix': ('Add the likelihood family to ORDINAL_FAMILIES, or record '
                            'the construct direction for these items. Owner call.'),
        },
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    parser.add_argument('--candidate', default='7574311c-bf0c-539c-8315-2837e1a7f392')
    args = parser.parse_args()

    engine = create_engine(_dsn())
    real = real_records(engine)
    reach = format_reachability(engine)
    ordered = ordered_scale_adjudication(engine, args.candidate)
    cases = synthetic_cases()
    unsupported = unsupported_format_case()

    by_format: dict[str, list[str]] = {}
    for case in cases:
        by_format.setdefault(case['format'], []).append(case['case'])

    report = {
        'report': 'qg-explanation-format-matrix/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'actor': ACTOR,
        'provider_calls': 0,
        'synthetic_cases': len(cases) + 1,
        # A mismatch here is not a broken case: three expectations deliberately
        # record where the renderer disagrees with its own standard. They are
        # listed by name so a reader can tell that apart from a case that failed
        # to run, which would raise rather than be counted.
        'synthetic_expectation_mismatches': [
            c['case'] for c in cases if not c['matches_expectation']],
        'synthetic_all_match': all(c['matches_expectation'] for c in cases)
                               and unsupported.get('accepted') is False,
        'formats_covered_by_synthetic_cases': sorted(by_format),
        'formats_covered_by_real_records': sorted(
            {r['response_format'] for r in real['records'] if r['response_format']}),
        'real_records': real,
        'format_reachability': reach,
        'ordered_scale_adjudication': ordered,
        'cases': cases,
        'unsupported_case': unsupported,
        'findings': findings(),
    }

    out = ROOT.parent / args.out if not Path(args.out).is_absolute() else Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding='utf-8')

    print(f'synthetic cases        : {len(cases) + 1}')
    print(f'synthetic disagreements: {report["synthetic_expectation_mismatches"]}')
    print(f'real records explained : {real["count"]}')
    print(f'formats in real data   : {report["formats_covered_by_real_records"]}')
    print(f'formats in synthetic   : {report["formats_covered_by_synthetic_cases"]}')
    print(f'packets w/ a number    : {reach["packets_with_a_confirmed_number"]}'
          f' of {reach["business_context_packets"]}')
    print(f'7574311c direction     : {ordered.get("observed_direction")}')
    print(f'7574311c adequacy      : {ordered.get("format_adequacy")}')
    print(f'7574311c action        : {ordered.get("recommended_action")}')
    print(f'7574311c class         : {ordered.get("classification")}')
    print(f'wrote {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
