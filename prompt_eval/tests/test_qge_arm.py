"""Offline tests for the QG_EXPLANATION evaluation arm.

Nothing here contacts a provider. Each test either builds a packet, validates an
answer, or proves the harness *refuses* to dispatch. The six areas the directive
names are covered in order:

* request construction (the production shape, with no finished explanation in it)
* output validation (a grounded answer passes; a stale binding is refused)
* format coverage (all five formats, in the case set and in the instruction)
* abstention (explainable without inventing a construct)
* unauthorized dispatch refusal (unpinned text, and no API key)
* budget exhaustion (the ceiling stops the run after the call that crossed it)

The last two drive ``main()`` with a stub provider, because a ceiling that is only
asserted as a constant is not a ceiling that has been shown to work.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
for extra in (ROOT / 'backend' / 'src', ROOT / 'prompt_eval',
              ROOT / 'prompt_eval' / 'scripts'):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))


def _load_harness():
    """Import run_cloud_arms by path: it is a script, not an installed module."""
    path = ROOT / 'prompt_eval' / 'scripts' / 'run_cloud_arms.py'
    spec = importlib.util.spec_from_file_location('run_cloud_arms_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


harness = _load_harness()

from pydantic import ValidationError  # noqa: E402

from sitewise.project1.contracts import WorkflowHeld  # noqa: E402
from sitewise.project1.qg_explanation_contract import (  # noqa: E402
    QGExplanationOutput, insufficient_input_output)
from sitewise.project1.qg_explanation_prompt import INSTRUCTION  # noqa: E402


def _case(case_id: str):
    for case in harness.qge_cases():
        if case['id'] == case_id:
            return case
    raise AssertionError(f'no such case: {case_id}')


def _declared(case, *, owner='owner-1', receipt='receipt-abcdefgh'):
    """A case carrying the provenance the disclosure policy requires.

    The baseline case set deliberately carries none: dispatch is not authorized,
    so a case without a persisted synthetic source record must be refused. A test
    that wants to exercise the dispatch path declares it explicitly, which is the
    same act an operator would perform.
    """
    return dict(case,
                source={'data_class': 'SYNTHETIC_NONHUMAN',
                        'source_class': 'SYNTHETIC_FIXTURE',
                        'owner_user_id': owner, 'persisted': True},
                actor_id=owner, operator_receipt=receipt)


def _grounded_draft(input_) -> QGExplanationOutput:
    """A DRAFT-consistent answer: aligned stem, appropriate format, no FAIL."""
    return QGExplanationOutput(
        candidate_id=input_.candidate_id,
        assessment_id=input_.assessment_id,
        output_sha256=input_.output_sha256,
        response_format=input_.response_format,
        decision='DRAFT',
        intended_construct='Stated acceptability of the confirmed priced offer.',
        format_adequacy='APPROPRIATE',
        format_rationale='Three or more named alternatives take SINGLE_CHOICE.',
        stem_option_alignment='ALIGNED',
        stem_option_rationale='The stem can be answered by selecting one option.',
        measurement_requirements_satisfied=False,
        requirement_findings=[],
        supporting_facts=[],
        unverified_assumptions=[],
        recommended_action='DRAFT',
        action_rationale='The item is draftable as written; nothing requires a revision.',
        corrections=[],
        limitations=['No approval, admission or fielding authority is asserted.'],
        origin='LLM',
    )


class RequestConstruction(unittest.TestCase):
    def test_the_packet_is_the_production_request_shape(self):
        case = _case('qge_single_choice')
        packet = harness.qge_input(case['input'])
        for key in ('candidate_id', 'assessment_id', 'output_sha256',
                    'response_format', 'decision', 'item', 'confirmed_facts',
                    'requirement_findings', 'validator_status', 'vocabulary',
                    'prohibitions'):
            self.assertIn(key, packet)
        self.assertEqual(packet['candidate_id'], case['input'].candidate_id)
        self.assertEqual(packet['output_sha256'], case['input'].output_sha256)

    def test_the_packet_carries_no_finished_explanation(self):
        """Supplying the answer would make the model a paraphraser."""
        packet = harness.qge_input(_case('qge_single_choice')['input'])
        for key in ('intended_construct', 'format_adequacy', 'format_rationale',
                    'stem_option_alignment', 'recommended_action'):
            self.assertNotIn(key, packet)

    def test_every_case_builds_a_distinct_request(self):
        fingerprints = {harness.digest(harness.qge_input(case['input']))
                        for case in harness.qge_cases()}
        self.assertEqual(len(fingerprints), len(harness.qge_cases()))


class OutputValidation(unittest.TestCase):
    def test_a_grounded_answer_passes_every_rule(self):
        input_ = _case('qge_single_choice')['input']
        result = harness.validate_qge(_grounded_draft(input_).model_dump(), input_)
        self.assertEqual(result['rules_refused'], 0)
        self.assertEqual(result['decision'], 'DRAFT')
        self.assertEqual(result['rules_run'], 9)

    def test_a_stale_binding_is_refused(self):
        """The explanation must be about *this* candidate, not a previous one."""
        input_ = _case('qge_single_choice')['input']
        stale = _grounded_draft(input_)
        stale.output_sha256 = 'f' * 64
        with self.assertRaises(WorkflowHeld) as raised:
            harness.validate_qge(stale.model_dump(), input_)
        self.assertIn('QG_EXPLANATION', str(raised.exception))

    def test_a_draft_action_on_a_misaligned_stem_is_refused(self):
        """An answer that says MISALIGNED and still recommends DRAFT contradicts
        itself. QV-07 reads the *answer's* judgement, not the input's, so the
        contradiction is tested where the rule actually bites."""
        input_ = _case('qge_stem_misaligned')['input']
        contradictory = _grounded_draft(input_)
        contradictory.stem_option_alignment = 'MISALIGNED'
        with self.assertRaises(WorkflowHeld):
            harness.validate_qge(contradictory.model_dump(), input_)


class FormatCoverage(unittest.TestCase):
    def test_every_response_format_has_a_case(self):
        covered = {case['input'].response_format for case in harness.qge_cases()}
        self.assertEqual(covered, set(harness.RESPONSE_FORMATS
                                      if hasattr(harness, 'RESPONSE_FORMATS')
                                      else ('SINGLE_CHOICE', 'BINARY_CHOICE',
                                            'ORDERED_SCALE', 'NUMERIC_RANGE_OPTIONS',
                                            'MULTIPLE_CHOICE')))

    def test_the_instruction_names_every_format(self):
        for fmt in ('BINARY_CHOICE', 'MULTIPLE_CHOICE', 'NUMERIC_RANGE_OPTIONS',
                    'ORDERED_SCALE', 'SINGLE_CHOICE'):
            self.assertIn(fmt, INSTRUCTION)

    def test_the_case_set_is_not_capped_at_five(self):
        """The extended evaluation grows by adding cases, not by editing a loop."""
        self.assertGreater(len(harness.qge_cases()), 5)


class Abstention(unittest.TestCase):
    def test_the_abstention_case_carries_no_measurement(self):
        case = _case('qge_abstention')
        self.assertEqual(case['input'].decision, 'ABSTAIN_NEEDS_REVIEW')
        self.assertIsNone(case['input'].candidate.get('fixed_measurement'))

    def test_an_abstention_is_explainable_without_inventing_a_construct(self):
        input_ = _case('qge_abstention')['input']
        output = insufficient_input_output(input_=input_, reason='No measurable construct.')
        result = harness.validate_qge(output.model_dump(), input_)
        self.assertEqual(result['decision'], 'ABSTAIN_NEEDS_REVIEW')
        self.assertEqual(result['rules_refused'], 0)

    def test_abstaining_on_a_drafted_candidate_is_refused(self):
        input_ = _case('qge_single_choice')['input']
        output = _grounded_draft(input_)
        output.recommended_action = 'ABSTAIN'
        with self.assertRaises(WorkflowHeld):
            harness.validate_qge(output.model_dump(), input_)


class UnauthorizedDispatch(unittest.TestCase):
    def test_an_unpinned_registry_fingerprint_stops_the_run(self):
        original = harness.EXPECTED['qge']
        try:
            harness.EXPECTED['qge'] = (original[0], '0' * 64)
            with self.assertRaises(SystemExit):
                harness.build_arms()
        finally:
            harness.EXPECTED['qge'] = original

    def test_a_wrong_instruction_digest_stops_the_run(self):
        original = harness.QGE_INSTRUCTION_SHA256
        try:
            harness.QGE_INSTRUCTION_SHA256 = '0' * 64
            with self.assertRaises(SystemExit):
                harness.build_arms()
        finally:
            harness.QGE_INSTRUCTION_SHA256 = original

    def test_no_api_key_dispatches_nothing(self):
        settings = SimpleNamespace(tokenharbor_api_key=SimpleNamespace(
            get_secret_value=lambda: ''))
        with patch.object(harness, 'settings', settings), \
                patch.object(sys, 'argv', ['run_cloud_arms.py']):
            self.assertEqual(harness.main(), 2)


class BudgetExhaustion(unittest.TestCase):
    class _Provider:
        """Reports a price for every call and never returns a valid answer."""

        def __init__(self, *args, **kwargs):
            self.mode = 'strict'
            self.last_execution = {'provider_reported_cost': 0.5,
                                   'model_returned': 'stub'}
            self.last_identity = {'stub': True}

        def with_max_tokens(self, max_tokens):
            """A sibling with the stage cap, exactly as the real adapter does."""
            clone = type(self)()
            clone.max_tokens = max_tokens
            return clone

        def effective_max_tokens(self):
            return getattr(self, 'max_tokens', 4000)

        def complete(self, messages, output_type):
            return {}

    def test_the_ceiling_stops_the_run_after_the_call_that_crossed_it(self):
        settings = SimpleNamespace(
            tokenharbor_api_key=SimpleNamespace(
                get_secret_value=lambda: 'test-key-not-used'),
            tokenharbor_structured_mode='strict',
            tokenharbor_max_tokens=512)
        # Provenance is declared here because the policy refuses an undeclared
        # case before any socket opens — which is the point of the next test.
        declared = [_declared(case) for case in harness.qge_cases()]
        with tempfile.TemporaryDirectory() as folder:
            out = pathlib.Path(folder) / 'records.jsonl'
            argv = ['run_cloud_arms.py', '--arms', 'qge',
                    '--cases', 'qge_single_choice,qge_binary_choice',
                    '--out', str(out)]
            with patch.object(harness, 'settings', settings), \
                    patch.object(harness, 'TokenHarbor', self._Provider), \
                    patch.object(harness, 'COST_CEILING_USD', 0.1), \
                    patch.object(harness, 'qge_cases', lambda: declared), \
                    patch.object(sys, 'argv', argv):
                code = harness.main()
            lines = out.read_text(encoding='utf-8').splitlines()
        self.assertEqual(code, 3, 'the run should stop at the ceiling')
        self.assertEqual(len(lines), 1, 'the second call must not be dispatched')


class DisclosurePreflight(unittest.TestCase):
    """The arm is bound to the registered synthetic disclosure purpose.

    Registration alone would be decorative. These tests prove the arm actually
    consults it, and that a case which does not declare its provenance is
    refused *before* a socket opens.
    """

    class _CountingProvider:
        calls = 0

        def __init__(self, *args, **kwargs):
            self.mode = 'strict'
            self.last_execution = {'provider_reported_cost': 0.5,
                                   'model_returned': 'stub'}
            self.last_identity = {'stub': True}

        def with_max_tokens(self, max_tokens):
            """A sibling with the stage cap, exactly as the real adapter does."""
            clone = type(self)()
            clone.max_tokens = max_tokens
            return clone

        def effective_max_tokens(self):
            return getattr(self, 'max_tokens', 4000)

        def complete(self, messages, output_type):
            type(self).calls += 1
            return {}

    def test_an_undeclared_case_is_refused(self):
        with self.assertRaises(WorkflowHeld) as exc:
            harness.qge_preflight(_case('qge_single_choice'))
        self.assertIn('QG_EXPLANATION_SOURCE_CLASS_INVALID', str(exc.exception))

    def test_a_declared_case_passes_and_names_its_purpose(self):
        result = harness.qge_preflight(_declared(_case('qge_single_choice')))
        self.assertEqual(result['purpose'],
                         'SYNTHETIC_QG_EXPLANATION_DIAGNOSTIC')
        self.assertEqual(result['authorization'].stage, 'QG_EXPLANATION')
        self.assertEqual(result['authorization'].prompt_version,
                         'QG-EXPLANATION-1-CAND')
        self.assertEqual(result['packet']['schema_version'],
                         'qg-explanation-request/1')

    def test_the_fingerprint_binds_the_packet_not_just_the_candidate(self):
        declared = _declared(_case('qge_single_choice'))
        result = harness.qge_preflight(declared)
        other = _declared(_case('qge_binary_choice'))
        self.assertNotEqual(result['authorization'].request_fingerprint,
                            harness.qge_preflight(other)['authorization']
                            .request_fingerprint)

    def test_a_wrong_owner_is_refused(self):
        case = _declared(_case('qge_single_choice'))
        case['actor_id'] = 'someone-else'
        with self.assertRaises(WorkflowHeld) as exc:
            harness.qge_preflight(case)
        self.assertIn('QG_EXPLANATION_OWNER_MISMATCH', str(exc.exception))

    def test_a_missing_receipt_is_refused(self):
        case = _declared(_case('qge_single_choice'), receipt='')
        with self.assertRaises(WorkflowHeld) as exc:
            harness.qge_preflight(case)
        self.assertIn('DISCLOSURE_RECEIPT_REQUIRED', str(exc.exception))

    def test_a_refused_case_dispatches_nothing(self):
        """The whole point: no socket, no spend, but the refusal is recorded."""
        self._CountingProvider.calls = 0
        settings = SimpleNamespace(
            tokenharbor_api_key=SimpleNamespace(
                get_secret_value=lambda: 'test-key-not-used'),
            tokenharbor_structured_mode='strict',
            tokenharbor_max_tokens=512)
        with tempfile.TemporaryDirectory() as folder:
            out = pathlib.Path(folder) / 'records.jsonl'
            argv = ['run_cloud_arms.py', '--arms', 'qge',
                    '--cases', 'qge_single_choice', '--out', str(out)]
            with patch.object(harness, 'settings', settings), \
                    patch.object(harness, 'TokenHarbor', self._CountingProvider), \
                    patch.object(sys, 'argv', argv):
                harness.main()
            records = [__import__('json').loads(line)
                       for line in out.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(self._CountingProvider.calls, 0,
                         'a refused case must not reach the provider')
        self.assertEqual(len(records), 1)
        self.assertIs(records[0]['dispatched'], False)
        self.assertEqual(records[0]['validation']['result'], 'REFUSED')
        self.assertEqual(records[0]['disclosure_purpose'],
                         'SYNTHETIC_QG_EXPLANATION_DIAGNOSTIC')


class TokenCapAtDispatch(unittest.TestCase):
    """The stage dispatches under 4,000 tokens, and the contract fits inside it.

    ``TOKENHARBOR_MAX_TOKENS=12000`` is the *deployment* cap; 4,000 is this
    *stage's* cap. A record that names one while the request carried the other
    could not be reconciled afterwards, so both are asserted together.
    """

    class _Recorder:
        """Captures the exact request body it was asked to send."""

        bodies = []

        def __init__(self, *args, **kwargs):
            self.mode = 'strict'
            self.max_tokens = None
            self.last_execution = {'provider_reported_cost': None,
                                   'model_returned': 'stub',
                                   'max_tokens': self.max_tokens,
                                   'usage': None, 'finish_reason': None}
            self.last_identity = {'stub': True}

        def with_max_tokens(self, max_tokens):
            clone = type(self)()
            clone.max_tokens = max_tokens
            return clone

        def effective_max_tokens(self):
            return getattr(self, 'max_tokens', 4000)

        def prepare_payload(self, messages, output_type):
            body = {'max_tokens': self.effective_max_tokens(),
                    'messages': messages, 'model': 'stub'}
            type(self).bodies.append(body)
            return body

        def complete(self, messages, output_type):
            # The real adapter builds the body inside complete(); this records
            # the cap that body would have carried.
            cap = self.effective_max_tokens()
            type(self).bodies.append({'max_tokens': cap})
            self.last_execution['max_tokens'] = cap
            return _grounded_draft(_case('qge_single_choice')['input']).model_dump()

    def test_the_record_and_the_request_carry_the_same_cap(self):
        self._Recorder.bodies = []
        settings = SimpleNamespace(
            tokenharbor_api_key=SimpleNamespace(
                get_secret_value=lambda: 'test-key-not-used'),
            tokenharbor_structured_mode='strict',
            tokenharbor_max_tokens=12_000)
        declared = [_declared(c) for c in harness.qge_cases()]
        with tempfile.TemporaryDirectory() as folder:
            out = pathlib.Path(folder) / 'records.jsonl'
            argv = ['run_cloud_arms.py', '--arms', 'qge',
                    '--cases', 'qge_single_choice', '--out', str(out)]
            with patch.object(harness, 'settings', settings), \
                    patch.object(harness, 'TokenHarbor', self._Recorder), \
                    patch.object(harness, 'qge_cases', lambda: declared), \
                    patch.object(sys, 'argv', argv):
                harness.main()
            record = json.loads(out.read_text(encoding='utf-8').splitlines()[0])
        self.assertEqual(record['settings']['max_tokens'], 4000)
        self.assertEqual(record['settings']['output_cap_basis'],
                         'stage-adopted (QG_EXPLANATION)')
        self.assertEqual(self._Recorder.bodies[0]['max_tokens'], 4000,
                         'the request body must carry the stage cap')

    # -- does the output contract fit inside 4,000? -------------------------

    #: A conservative characters-per-token ratio for JSON with these field
    #: names. Real tokenizers do no worse, so "fits at 4 chars/token" is a
    #: lower bound on the headroom, not an optimistic one.
    CHARS_PER_TOKEN = 4

    def test_a_complete_grounded_answer_fits_with_large_headroom(self):
        output = _grounded_draft(_case('qge_single_choice')['input'])
        size = len(output.model_dump_json())
        self.assertLess(size, 4000 * self.CHARS_PER_TOKEN,
                        f'a complete answer is {size} chars')

    def test_a_maximal_declared_answer_still_fits(self):
        """Every bounded prose field at its declared 1,200-character limit.

        This is the worst case the *contract* permits for the fields it bounds.
        If this did not fit, 4,000 would be the wrong cap and the directive
        requires the evidence rather than a silent increase.
        """
        base = _grounded_draft(_case('qge_single_choice')['input']).model_dump()
        long = 'x' * 1200
        base.update(intended_construct=long, format_rationale=long,
                    stem_option_rationale=long, action_rationale=long)
        # The three unbounded lists at a realistic sentence length, not padded
        # to absurdity: the point is the declared limits, not invented ones.
        base['unverified_assumptions'] = ['y' * 160] * 16
        base['corrections'] = ['z' * 160] * 16
        base['limitations'] = ['w' * 160] * 16
        size = len(QGExplanationOutput.model_validate(base).model_dump_json())
        self.assertLess(size, 4000 * self.CHARS_PER_TOKEN,
                        f'a maximal declared answer is {size} chars')

    def test_a_truncated_answer_is_refused_not_accepted(self):
        """``finish_reason=length`` produces invalid JSON, and it is rejected.

        The cap must fail closed: a half-written object is not a shorter
        explanation, and accepting one would record a partial answer as a
        complete judgement.
        """
        output = _grounded_draft(_case('qge_single_choice')['input'])
        text = output.model_dump_json()
        truncated = text[: int(len(text) * 0.6)]
        with self.assertRaises(ValidationError):
            QGExplanationOutput.model_validate_json(truncated)

    def test_a_schema_invalid_answer_is_refused(self):
        """A well-formed JSON object missing a required field is not an answer."""
        output = _grounded_draft(_case('qge_single_choice')['input']).model_dump()
        output.pop('action_rationale')
        with self.assertRaises(ValidationError):
            QGExplanationOutput.model_validate(output)


if __name__ == '__main__':
    unittest.main()
