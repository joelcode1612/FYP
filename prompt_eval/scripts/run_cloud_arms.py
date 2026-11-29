"""CP-PE-03/12 — dispatch the QG fixed-option arms to the real provider.

This is the harness the supplied package did not contain. ``run_fixtures.py``
validates fixtures offline; this script actually calls the model, one governed
record per execution.

What it does, in order:

1. Loads the three instruction texts from fingerprinted artifacts and refuses to
   dispatch if any digest does not match its published value. A run against an
   unverified text would produce evidence about nothing in particular.
2. Connectivity smoke test against the configured endpoint with a 12-token
   output type, so auth and model identity are proven before any real spend.
3. For each (arm, case): builds the provider input exactly as
   ``research.py:_qg_from_facts`` builds it, renders the real prompt, dispatches
   through the production ``TokenHarbor`` client, then validates the answer with
   the arm's validator.
4. Writes one JSONL record per execution in the CP-PE-12 field set.

Deviations from production, all recorded per call:

* ``timeout=90`` instead of the 30 s default. A truncated generation costs a
  call and teaches nothing; the value is recorded so it can be discounted.
* The V6 arm validates against the *proposed* 2.1 abstention rules emulated
  locally (``validate_v6``). Production ``qg_contract`` is untouched, so a V6
  record says "2.1 emulated", never "2.1 enforced".

Usage (from repo root):
    backend/.venv/Scripts/python.exe prompt_eval/scripts/run_cloud_arms.py --smoke
    backend/.venv/Scripts/python.exe prompt_eval/scripts/run_cloud_arms.py --all
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import pathlib
import sys
import time
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'prompt_eval'))

from pydantic import Field  # noqa: E402

import fixtures  # noqa: E402
from sitewise.core.config import settings  # noqa: E402
from sitewise.project1.contracts import StrictModel, WorkflowHeld, digest  # noqa: E402
from sitewise.project1.disclosure import QG_SCHEMA_VERSION  # noqa: E402
from sitewise.project1.prompts import Prompt  # noqa: E402
from sitewise.project1.qg_contract import (  # noqa: E402
    CONTRACT_VERSION, MISSING_FACT_CODES, ConfirmedFacts)
from sitewise.project1.qg_fixed_options import (  # noqa: E402
    FixedOptionCandidate, validate_fixed_candidate)
from contracts_v6 import FixedOptionCandidateV6  # noqa: E402
import sitewise.project1.provider as provider_module  # noqa: E402
from sitewise.project1.provider import MODEL, TokenHarbor  # noqa: E402
from sitewise.project1.qg_explanation_contract import (  # noqa: E402
    QGExplanationInput, QGExplanationOutput)
from sitewise.project1.qg_explanation_prompt import (  # noqa: E402
    EXPECTED_REGISTRY_FINGERPRINT, EXPECTED_PROMPT_SHA256, INTENDED_STAGE,
    PROMPT_VERSION as QGE_PROMPT_VERSION, build_request as build_qge_request,
    is_registered as qge_is_registered, prompt_sha256 as qge_prompt_sha256)
from sitewise.project1.qg_explanation_validation import (  # noqa: E402
    refused as qge_refused, validate as qge_validate)
from sitewise.project1.disclosure import (  # noqa: E402
    QG_EXPLANATION_PURPOSE, SyntheticQgExplanationAuthorization,
    request_fingerprint as qge_request_fingerprint,
    validate_qg_explanation_diagnostic as qge_disclosure_check)
from sitewise.project1.spending import stage_output_cap  # noqa: E402

ROLE = 'Draft an unfieldable fixed-option research question for owner review.'
FENCE = '`' * 3
SUPPORTED_FORMATS = frozenset({'SINGLE_CHOICE', 'BINARY_CHOICE', 'ORDERED_SCALE',
                               'NUMERIC_RANGE_OPTIONS', 'MULTIPLE_CHOICE'})
#: The basis that actually applies here. Nothing is scientifically approved
#: (0 ADOPTED decisions), so a candidate is drafted against a *proposed*
#: measurement and the population only has to be declared, not matched. Passing
#: APPROVED_SPECIFICATION would compare the model's sentence against a constant
#: it was never shown -- a comparison no prompt can satisfy.
POPULATION_BASIS = 'PROPOSED_NOT_CONFIRMED'
APPROVED_POPULATION = None
OUT_DIR = ROOT / 'deliverables' / 'PROMPT_UPDATE_20261128'
TIMEOUT_SECONDS = 90
COST_CEILING_USD = 0.40

#: Published digests. A mismatch stops the run: the evidence would describe a
#: different text from the one the manifest names.
EXPECTED = {
    'v4': ('QG-FIXED-OPTION-4-CAND',
           '7323e8e135fca989335f072d107ce5374c734358ca6d08223a1f32b7bbccc5c1'),
    'v5': ('QG-FIXED-OPTION-5-CAND',
           '5b38b73dd8763effdd5acd8915505dc552114fb40bba8d526c903036b40f1315'),
    'v6': ('QG-FIXED-OPTION-6-CAND',
           '382b26259c8d687aa0ff010880334243cca90f24630e247210242ad18d90eea3'),
    'v61': ('QG-FIXED-OPTION-6.1-CAND',
            'ef07cbfe1b1449c0fcfd3624ec36db01769c1377d5cd02532d38a8a7932d1d45'),
    # Added 2026-11-28 for the authorised V6.2 evaluation. The artifact lives in
    # its own directory because it is a separate candidate, not an edit to the
    # V6 series. The digest is the one derive_v62.py writes and
    # check_contract_preservation.py re-verifies.
    'v62': ('QG-FIXED-OPTION-6.2-CAND',
            '8df63ae118725422a9a4915f5b8242128542140f6b48e1f3b3816113b5fe53b7'),
    # Added 2026-11-28 for the authorised V6.2.1 programme. Derived from v62 by
    # derive_v621.py, which verifies the v62 digest above before substituting, so
    # the parent stays executable as its own arm.
    'v621': ('QG-FIXED-OPTION-6.2.1-CAND',
             'b26508069ed7df68493a7bea930dc7209543c07a95cd989a54f5fb7c2c8cdffb'),
    # Added after the Stage B run: v621 fixed all three target defects but its own
    # OUTPUT DISCIPLINE rule made two DRAFTs close with fixed_measurement null.
    'v622': ('QG-FIXED-OPTION-6.2.2-CAND',
             '8d39f3a901ccad4e4c32bc12a28279fad0a40fcfc1ed3672aebdda490b075c91'),
    # QG_EXPLANATION is a different *kind* of arm: it interprets a proposed item
    # rather than drafting one, so its input packet and output schema differ. It is
    # pinned by the same two identities the prompt module publishes, and
    # ``build_arms`` refuses to dispatch unless both match. The instruction digest
    # is checked separately from the registry fingerprint, because a fingerprint
    # match alone would still pass if both sides drifted together.
    'qge': ('QG-EXPLANATION-1-CAND',
            '978a816b0a936099e35065d3082d7756df7bfed49480f2f8453426a6e65f3628'),
}

#: The instruction digest for the explanation arm. Kept apart from ``EXPECTED``
#: because ``EXPECTED`` holds registry fingerprints; conflating the two would make
#: the "is this the reviewed text?" check pass on the wrong value.
QGE_INSTRUCTION_SHA256 = (
    '635e3683982f8ca33e05acd5dc0f056e46afabebaf0fbbc01afeb55ddfff82eb')

V62_DIR = ROOT / 'deliverables' / 'QG_V62_20261128'
V621_DIR = ROOT / 'deliverables' / 'QG_V621_20261128'

ABSTENTION_CODES = ('QG_OBJECTIVE_NOT_RESEARCH_SUITABLE',
                    'QG_OBJECTIVE_NOT_MEASURABLE')


class _Smoke(StrictModel):
    ok: bool = Field(description='true if the request was understood')


def _read_text_block(path: pathlib.Path) -> str:
    text = path.read_text(encoding='utf-8')
    return text.split(FENCE + 'text\n', 1)[1].split(FENCE)[0].rstrip('\n')


def _read_instruction(path: pathlib.Path) -> str:
    if path.suffix == '.txt':
        return path.read_text(encoding='utf-8').strip('\n')
    if '<!-- INSTRUCTION:BEGIN -->' in path.read_text(encoding='utf-8'):
        text = path.read_text(encoding='utf-8')
        block = text.split('<!-- INSTRUCTION:BEGIN -->')[1]
        block = block.split('<!-- INSTRUCTION:END -->')[0]
        return block.split(FENCE + 'text\n', 1)[1].split(FENCE)[0].rstrip('\n')
    return _read_text_block(path)


def build_arms() -> dict:
    """v4 and v5 come from the live registry, not from a text capture.

    The ``prompt_eval/prompts`` copies are useful for reading but two of them are
    not the bare instruction: the v4 markdown ends with the rendered system
    template, and the v5 text file is a partial. Building from ``PROMPTS`` means
    the dispatched bytes are the ones production would send, and the digest check
    then proves it.
    """
    from sitewise.project1.prompts import PROMPTS
    arms = {
        'v4': PROMPTS['QG_FIXED_OPTION'],
        'v5': PROMPTS['QG_FIXED_OPTION_V5'],
        'v6': Prompt(EXPECTED['v6'][0], ROLE,
                     _read_instruction(OUT_DIR / 'QG_FIXED_OPTION_V6.md'), ()),
        'v61': Prompt(EXPECTED['v61'][0], ROLE,
                      _read_instruction(OUT_DIR / 'QG_FIXED_OPTION_V6_1.md'), ()),
        'v62': Prompt(EXPECTED['v62'][0], ROLE,
                      _read_instruction(V62_DIR / 'QG_FIXED_OPTION_V6_2.md'), ()),
        'v621': Prompt(EXPECTED['v621'][0], ROLE,
                       _read_instruction(V621_DIR / 'QG_FIXED_OPTION_V6_2_1.md'), ()),
        'v622': Prompt(EXPECTED['v622'][0], ROLE,
                       _read_instruction(V621_DIR / 'QG_FIXED_OPTION_V6_2_2.md'), ()),
        # Read from the registry, never from a text capture: the dispatched bytes
        # must be the ones production would send, and the digest check then proves
        # it. The explanation prompt owns its own ROLE and INSTRUCTION, so it is
        # not wrapped here.
        'qge': PROMPTS['QG_EXPLANATION'],
    }
    for key, prompt in arms.items():
        version, expected = EXPECTED[key]
        if prompt.version != version:
            raise SystemExit(f'{key}: registry version {prompt.version!r} is not {version!r}')
        if prompt.fingerprint != expected:
            raise SystemExit(
                f'{key}: digest {prompt.fingerprint} does not match published '
                f'{expected} — refusing to dispatch against an unverified text')
        if key == 'qge':
            # Two identities, both required: the registry fingerprint above proves
            # the dispatcher would send *this* entry; the instruction digest proves
            # the entry carries the text that was reviewed.
            if qge_prompt_sha256() != QGE_INSTRUCTION_SHA256:
                raise SystemExit(
                    f'qge: instruction sha256 {qge_prompt_sha256()} is not the '
                    f'reviewed {QGE_INSTRUCTION_SHA256} — refusing to dispatch')
            if not qge_is_registered():
                raise SystemExit(
                    'qge: is_registered() is False — the text, the registry entry '
                    'and their pins do not all agree')
            if prompt.version != QGE_PROMPT_VERSION:
                raise SystemExit('qge: version does not match the prompt module')
            print(f'qge: {prompt.version} verified as stage {INTENDED_STAGE}, '
                  f'instruction {qge_prompt_sha256()[:12]}…, '
                  f'registry {prompt.fingerprint[:12]}…')
            continue
        print(f'{key}: {prompt.version} verified, {len(prompt.instruction)} chars, '
              f'{prompt.fingerprint[:12]}…')
    return arms


def qg_input(facts: ConfirmedFacts) -> dict:
    """The provider packet, byte-for-byte the shape research.py assembles."""
    return {'contract_version': CONTRACT_VERSION,
            'schema_version': QG_SCHEMA_VERSION,
            'source_fingerprint': facts.fingerprint,
            'confirmed_facts': facts.model_dump(),
            'field_authority': {'proposed_fields_are_candidates': True,
                                'confirmed_fields_are_facts': True,
                                'scientifically_adopted': False,
                                'fielding_authorized': False}}


# -- QG_EXPLANATION ---------------------------------------------------------
#
# A different arm shape, not a variation of the drafting arms: the packet is one
# item plus the record's verdicts, and the answer explains rather than drafts. It
# is kept in the same harness on purpose -- one dispatcher, one cost ledger, one
# record format -- so two arms can never be compared across two different
# bookkeeping conventions.

def qge_input(input_: QGExplanationInput) -> dict:
    """The explanation packet, built by the prompt module's own request builder.

    Not re-assembled here: ``build_request`` is what production calls, so the
    bytes dispatched are the bytes the service would send.
    """
    return build_qge_request(input_)


def qge_preflight(case: dict) -> dict:
    """Apply the registered disclosure policy to a case, before any dispatch.

    This is the connection between the arm and the
    ``SYNTHETIC_QG_EXPLANATION_DIAGNOSTIC`` purpose: the arm cannot dispatch a
    case the policy would refuse, and it cannot dispatch one whose packet is not
    reproducible from the persisted input.

    Everything the policy needs is read from the case — the persisted source
    record (``source``), the owning actor (``actor_id``) and the operator
    receipt. A case that lacks any of them is *refused*, never defaulted: a
    fabricated receipt or an assumed source would make the policy decorative.
    """
    input_ = case['input']
    packet = qge_input(input_)
    authorization = SyntheticQgExplanationAuthorization(
        run_id=case.get('run_id') or f"prompt-eval:{case['id']}",
        candidate_id=input_.candidate_id,
        assessment_id=input_.assessment_id,
        output_sha256=input_.output_sha256,
        request_fingerprint=qge_request_fingerprint(packet),
        operator_receipt=case.get('operator_receipt', ''),
        max_attempts=1)
    qge_disclosure_check(authorization=authorization, input_=input_,
                         packet=packet, actor_id=case.get('actor_id', ''),
                         source=case.get('source') or {})
    return {'authorization': authorization, 'packet': packet,
            'purpose': QG_EXPLANATION_PURPOSE}


def validate_qge(raw: dict, input_: QGExplanationInput):
    """The nine grounding rules, applied to the parsed answer.

    A rule that does not pass is a refusal, not a low score: the explanation
    either is supported by the record or it is not. The harness reports the first
    failing rule so a record names one cause rather than a count.
    """
    output = QGExplanationOutput.model_validate(raw)
    findings = qge_validate(output, input_)
    blocking = qge_refused(findings)
    if blocking:
        first = blocking[0]
        raise WorkflowHeld(first.code or first.rule_id)
    return {'decision': output.decision,
            'format_adequacy': output.format_adequacy,
            'stem_option_alignment': output.stem_option_alignment,
            'rules_run': len(findings),
            'rules_refused': 0}


def qge_cases() -> list[dict]:
    """One item per response format, plus an abstention and a misaligned stem.

    A *list*, deliberately: the extended evaluation adds cases by adding entries
    here, and the dispatch loop iterates whatever this returns. Nothing in this
    module assumes five calls -- the fixed-option benchmark happens to have five
    fixture cases, but that is a property of its case set, not of the harness.

    Each case is an ``QGExplanationInput``: the item under explanation, the facts
    it may draw on, and the verdicts the record already holds. The model is never
    given a finished explanation (see ``test_the_request_does_not_carry_a_finished
    _explanation``), so it cannot merely paraphrase one.
    """
    facts = ConfirmedFacts.model_validate(fixtures._facts())  # noqa: SLF001
    assessment = '11111111-1111-4111-8111-111111111111'

    def build(case_id: str, *, fmt: str, measurement_overrides: dict,
              candidate_overrides: dict | None = None,
              expected: dict | None = None) -> dict:
        candidate = {**fixtures._qg_draft(),  # noqa: SLF001
                     'fixed_measurement': fixtures._measurement(  # noqa: SLF001
                         response_format=fmt, **measurement_overrides)}
        candidate.update(candidate_overrides or {})
        input_ = QGExplanationInput(
            candidate_id=f'cand-{case_id}',
            assessment_id=assessment,
            output_sha256=digest(candidate),
            response_format=fmt,
            decision=candidate.get('decision') or 'DRAFT',
            execution_mode='LIVE',
            prompt_version='QG-FIXED-OPTION-6.2.2-CAND',
            measurement_basis=POPULATION_BASIS,
            candidate=candidate,
            confirmed_facts=facts,
            structural_status='STRUCTURALLY_VALID',
            semantic_status='UNDER_REVIEW',
            provenance_status='SOURCE_BOUND',
        )
        return {'id': case_id, 'split': 'dev', 'input': input_,
                'expected': expected or {}}

    binary_options = [
        {'code': 'ACCEPTABLE', 'label': 'Acceptable', 'order': 0},
        {'code': 'NOT_ACCEPTABLE', 'label': 'Not acceptable', 'order': 1},
    ]
    scale_options = [
        {'code': f'L{i}', 'label': label, 'order': i}
        for i, label in enumerate(('Very unlikely', 'Unlikely', 'Neutral',
                                   'Likely', 'Very likely'))
    ]
    range_options = [
        {'code': f'B{i}', 'label': label, 'order': i,
         'lower': low, 'upper': high, 'lower_inclusive': True,
         'upper_inclusive': True}
        for i, (label, low, high) in enumerate((
            ('Under RM5', 0, 5), ('RM5 to under RM10', 5, 10),
            ('RM10 to under RM15', 10, 15), ('RM15 and above', 15, None)))
    ]
    multi_options = [
        {'code': 'TASTE', 'label': 'Taste', 'order': 0},
        {'code': 'PRICE', 'label': 'Price', 'order': 1},
        {'code': 'LOCATION', 'label': 'Location', 'order': 2},
        {'code': 'SERVICE', 'label': 'Service', 'order': 3},
    ]

    return [
        build('qge_single_choice', fmt='SINGLE_CHOICE',
              measurement_overrides={},
              expected={'format_adequacy': 'APPROPRIATE'}),
        build('qge_binary_choice', fmt='BINARY_CHOICE',
              measurement_overrides={'options': binary_options,
                                     'min_selections': 1, 'max_selections': 1},
              expected={'format_adequacy': 'APPROPRIATE'}),
        build('qge_ordered_scale', fmt='ORDERED_SCALE',
              measurement_overrides={'options': scale_options,
                                     'min_selections': 1, 'max_selections': 1},
              expected={'format_adequacy': 'APPROPRIATE'}),
        build('qge_numeric_range', fmt='NUMERIC_RANGE_OPTIONS',
              measurement_overrides={'options': range_options, 'unit': 'RM',
                                     'min_selections': 1, 'max_selections': 1},
              expected={'format_adequacy': 'APPROPRIATE'}),
        build('qge_multiple_choice', fmt='MULTIPLE_CHOICE',
              measurement_overrides={'options': multi_options,
                                     'min_selections': 1, 'max_selections': 4},
              expected={'format_adequacy': 'APPROPRIATE'}),
        # A stem that asks the respondent to describe, rather than to select: the
        # alignment rule must fire, and the explanation must say MISALIGNED.
        build('qge_stem_misaligned', fmt='SINGLE_CHOICE',
              measurement_overrides={},
              candidate_overrides={
                  'question': 'Please describe how you feel about this café and '
                              'what you would change about it.'},
              expected={'stem_option_alignment': 'MISALIGNED'}),
        # No draftable item at all: the explanation must report the abstention
        # rather than invent a construct.
        build('qge_abstention', fmt='SINGLE_CHOICE',
              measurement_overrides={},
              candidate_overrides={
                  'decision': 'ABSTAIN_NEEDS_REVIEW',
                  'fixed_measurement': None,
                  'abstention_code': 'QG_OBJECTIVE_NOT_MEASURABLE',
                  'question': ''},
              expected={'decision': 'ABSTAIN_NEEDS_REVIEW'}),
    ]


def validate_v6(raw: dict, facts: ConfirmedFacts):
    """Emulate the proposed 2.1 abstention rules. Production code is untouched."""
    code = raw.get('abstention_code')
    body = {k: v for k, v in raw.items() if k != 'abstention_code'}
    if body.get('decision') == 'ABSTAIN_NEEDS_REVIEW':
        if (body.get('question') or '').strip():
            raise WorkflowHeld('QG_ABSTENTION_CONTAINS_QUESTION')
        if code is None:
            raise WorkflowHeld('QG_ABSTENTION_WITHOUT_REASON')
        if code not in ABSTENTION_CODES:
            raise WorkflowHeld('QG_ABSTENTION_CODE_UNRECOGNISED')
        fact_codes = body.get('missing_business_facts') or []
        if code != 'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE' and not fact_codes:
            raise WorkflowHeld('QG_ABSTENTION_WITHOUT_MISSING_FACTS')
        if code == 'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE' and fact_codes:
            raise WorkflowHeld('QG_ABSTENTION_REASON_CONTRADICTS_FACTS')
        for item in fact_codes:
            if item not in MISSING_FACT_CODES:
                raise WorkflowHeld('QG_ABSTENTION_CODE_UNRECOGNISED')
        if body.get('fixed_measurement') is not None:
            raise WorkflowHeld('QG_ABSTENTION_CONTAINS_MEASUREMENT')
        FixedOptionCandidate.model_validate(body)
        return {'decision': 'ABSTAIN_NEEDS_REVIEW', 'abstention_code': code,
                'missing_business_facts': fact_codes}
    if code is not None:
        raise WorkflowHeld('QG_DRAFT_DECLARES_ABSTENTION_REASON')
    candidate = validate_fixed_candidate(
        body, facts, supported_formats=SUPPORTED_FORMATS,
        approved_population=APPROVED_POPULATION, period_required=False,
        population_basis=POPULATION_BASIS)
    return {'decision': 'DRAFT', 'abstention_code': None,
            'response_format': (candidate.fixed_measurement.response_format
                                if candidate.fixed_measurement else None),
            'option_count': (len(candidate.response_options)
                             if candidate.response_options else 0)}


def validate_v4(raw: dict, facts: ConfirmedFacts):
    candidate = validate_fixed_candidate(
        raw, facts, supported_formats=SUPPORTED_FORMATS,
        approved_population=APPROVED_POPULATION, period_required=False,
        population_basis=POPULATION_BASIS)
    if candidate.decision == 'ABSTAIN_NEEDS_REVIEW':
        return {'decision': 'ABSTAIN_NEEDS_REVIEW', 'abstention_code': None,
                'missing_business_facts': list(candidate.missing_business_facts)}
    return {'decision': 'DRAFT', 'abstention_code': None,
            'response_format': (candidate.fixed_measurement.response_format
                                if candidate.fixed_measurement else None),
            'option_count': len(candidate.response_options)}


VALIDATORS = {'v4': validate_v4, 'v5': validate_v4, 'v6': validate_v6,
              'v61': validate_v6, 'v62': validate_v6, 'v621': validate_v6,
              'v622': validate_v6, 'qge': validate_qge}

#: The output type each arm is asked for, and therefore the schema it is shown.
#: V6 needs the 2.1 candidate, because a strict schema will not let a model emit
#: a key the schema does not declare.
OUT_TYPES = {'v4': FixedOptionCandidate, 'v5': FixedOptionCandidate,
             'v6': FixedOptionCandidateV6, 'v61': FixedOptionCandidateV6,
             'v62': FixedOptionCandidateV6, 'v621': FixedOptionCandidateV6,
             'v622': FixedOptionCandidateV6, 'qge': QGExplanationOutput}
CONTRACT_BASIS = {'v4': 'P1-QG-CONTRACT-2.0 (live)',
                  'v5': 'P1-QG-CONTRACT-2.0 (live)',
                  'v6': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  'v61': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  'v62': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  'v621': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  'v622': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  # A candidate contract, not an adopted one: nothing in the record
                  # is ADOPTED, so an explanation is interpreted against a
                  # *proposed* measurement and the record's own verdicts.
                  'qge': 'qg-explanation/1 (candidate, grounded on recorded verdicts)'}

#: Which registry entry each arm dispatches under. Recorded per call so a QG
#: explanation attempt can never be read back as an EE-01 one.
PROMPT_KEYS = {'v4': 'QG_FIXED_OPTION', 'v5': 'QG_FIXED_OPTION_V5',
               'v6': 'QG_FIXED_OPTION', 'v61': 'QG_FIXED_OPTION',
               'v62': 'QG_FIXED_OPTION', 'v621': 'QG_FIXED_OPTION',
               'v622': 'QG_FIXED_OPTION', 'qge': 'QG_EXPLANATION'}


def case_set(arm: str, *, matrix: bool, full: bool) -> list[dict]:
    """The cases one arm runs. Each arm owns its set; nothing is shared by index.

    The drafting arms share one benchmark because they answer the same question
    about the same packets. The explanation arm answers a different question about
    a different packet, so it has its own set -- and that set is as long as it
    needs to be, which is how an extended evaluation grows without a fixed-call
    assumption baked into the loop.
    """
    if arm == 'qge':
        return qge_cases()
    if full:
        return fixtures.qg_cases() + load_matrix_cases()
    if matrix:
        return load_matrix_cases()
    return fixtures.qg_cases()



def capture_raw():
    """Capture the assistant content the adapter parses, for the record.

    ``complete`` keeps only a hash of the body and the parsed object. The raw
    text is required by CP-PE-12, so the module-level parser is wrapped at
    runtime. Production files are not modified.
    """
    original = provider_module.strict_json
    box: dict = {}

    def wrapped(value):
        parsed = original(value)
        if isinstance(value, str):
            box['content'] = value
        return parsed

    provider_module.strict_json = wrapped
    return box


def load_matrix_cases() -> list[dict]:
    """The V6 coverage matrix, expanded onto the fixture base packet.

    Each matrix case carries only overrides, so the base packet is the one the
    existing fixtures already use. That keeps the two case sets comparable: same
    identifiers, same confirmed facts, different objective.
    """
    raw = json.loads((OUT_DIR / 'V6_TEST_MATRIX.json').read_text(encoding='utf-8'))
    cases = []
    for case in raw['cases']:
        cases.append({
            'id': case['id'],
            'split': case.get('split', 'dev'),
            'facts': fixtures._facts(**case.get('facts_overrides', {})),  # noqa: SLF001
            'expected': case.get('expected'),
            'family': case.get('family'),
        })
    return cases


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--all', action='store_true')
    parser.add_argument('--arms', default='v4,v5,v6')
    parser.add_argument('--cases', default='')
    parser.add_argument('--matrix', action='store_true',
                        help='use V6_TEST_MATRIX.json instead of the fixture set')
    parser.add_argument('--full', action='store_true',
                        help='the 17-case benchmark: 5 fixture cases + 12 matrix cases. '
                             'This is the set the V6.2 Phase B records used, so it is the '
                             'only set comparable across arms.')
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    key = settings.tokenharbor_api_key
    if not key.get_secret_value():
        print('TOKENHARBOR_API_KEY is not configured; nothing dispatched.')
        return 2

    provider = TokenHarbor(key, enabled=True,
                           structured_mode=settings.tokenharbor_structured_mode,
                           timeout=TIMEOUT_SECONDS, model=MODEL)

    if args.smoke:
        box = capture_raw()
        started = time.monotonic()
        try:
            result = provider.complete(
                [{'role': 'user', 'content': 'Reply with JSON {"ok": true} and nothing else.'}],
                _Smoke)
            elapsed = round(time.monotonic() - started, 3)
            print(json.dumps({'smoke': 'OK', 'result': result,
                              'identity': provider.last_identity,
                              'execution': provider.last_execution,
                              'seconds': elapsed}, indent=2, default=str))
            return 0
        except WorkflowHeld as exc:
            print(json.dumps({'smoke': 'FAILED', 'code': str(exc),
                              'execution': provider.last_execution,
                              'seconds': round(time.monotonic() - started, 3)},
                             indent=2, default=str))
            return 1

    arms = build_arms()
    wanted_arms = [a.strip() for a in args.arms.split(',') if a.strip()]
    out_path = pathlib.Path(args.out) if args.out else (
        OUT_DIR / '04_CLOUD_EXECUTION_RECORDS.jsonl')
    out_path.parent.mkdir(parents=True, exist_ok=True)

    spent = 0.0
    written = 0
    with io.open(out_path, 'a', encoding='utf-8', newline='\n') as sink:
        for arm in wanted_arms:
            prompt = arms[arm]
            # Each arm resolves its own case set. A drafting arm keeps the shared
            # benchmark; the explanation arm brings its own. Nothing here caps the
            # number of calls: the loop runs the cases it was given, so an extended
            # evaluation is a longer list, not a code change.
            arm_cases = case_set(arm, matrix=args.matrix, full=args.full)
            if args.cases:
                keep = {c.strip() for c in args.cases.split(',') if c.strip()}
                arm_cases = [c for c in arm_cases if c['id'] in keep]
            for case in arm_cases:
                if arm == 'qge':
                    context = case['input']
                    payload = qge_input(context)
                    packet_fingerprint = digest(payload)
                    # Disclosure is a precondition of dispatch. A refused case
                    # is recorded and skipped: no socket is opened, so it costs
                    # nothing and leaves no attempt behind.
                    try:
                        preflight = qge_preflight(case)
                    except WorkflowHeld as exc:
                        sink.write(json.dumps({
                            'test_case_id': case['id'],
                            'split': case.get('split'),
                            'arm': arm,
                            'prompt_version': prompt.version,
                            'prompt_fingerprint': prompt.fingerprint,
                            'input_packet_fingerprint': packet_fingerprint,
                            'dispatched': False,
                            'disclosure_purpose': QG_EXPLANATION_PURPOSE,
                            'validation': {'result': 'REFUSED',
                                           'code': str(exc)},
                        }, ensure_ascii=False) + '\n')
                        written += 1
                        print(f"  {case['id']}: REFUSED {exc} (nothing dispatched)")
                        continue
                    # The stage's own adopted output cap, not the deployment
                    # default. Resolved before the request is built so an
                    # unadopted or unaffordable cap refuses without a socket.
                    stage_provider = provider.with_max_tokens(
                        stage_output_cap(INTENDED_STAGE))
                else:
                    context = ConfirmedFacts.model_validate(case['facts'])
                    payload = qg_input(context)
                    packet_fingerprint = context.fingerprint
                    stage_provider = provider
                output_type = OUT_TYPES[arm]
                schema = output_type.model_json_schema()
                messages = prompt.messages(payload, schema)
                box = capture_raw()
                started = time.monotonic()
                settings_record = {
                    'temperature': 0, 'timeout_seconds': TIMEOUT_SECONDS,
                    'structured_mode': stage_provider.mode,
                    # The value the request body will actually carry, not the
                    # deployment default: a record that names one number while
                    # the provider was sent another cannot be reconciled later.
                    'max_tokens': stage_provider.effective_max_tokens(),
                    'attempts': 1, 'retries': 0,
                    'output_schema': output_type.__name__,
                    'contract_basis': CONTRACT_BASIS[arm]}
                if arm == 'qge':
                    # The explanation packet is not a ConfirmedFacts packet, so the
                    # population basis it records is the one the item carries.
                    settings_record['input_schema'] = 'qg-explanation-input/1'
                    settings_record['stage'] = INTENDED_STAGE
                    settings_record['disclosure_purpose'] = preflight['purpose']
                    settings_record['disclosure_preflight'] = 'PASS'
                    settings_record['output_cap_basis'] = (
                        'stage-adopted (QG_EXPLANATION)')
                else:
                    settings_record['population_basis'] = POPULATION_BASIS
                record = {
                    'test_case_id': case['id'], 'split': case['split'],
                    'arm': arm, 'prompt_key': PROMPT_KEYS[arm],
                    'prompt_version': prompt.version,
                    'prompt_fingerprint': prompt.fingerprint,
                    'input_packet_fingerprint': packet_fingerprint,
                    'input_packet': payload,
                    'requested_model': MODEL, 'returned_model': None,
                    'settings': settings_record,
                    'request_sha256': digest({'messages': messages, 'model': MODEL,
                                              'schema': schema,
                                              'mode': stage_provider.mode}),
                    'expected': case.get('expected'),
                }
                try:
                    raw = stage_provider.complete(messages, output_type)
                    record['raw_response'] = box.get('content')
                    record['parsed_response'] = raw
                    record['provider_execution'] = stage_provider.last_execution
                    record['identity'] = stage_provider.last_identity
                    try:
                        record['validation'] = {'result': 'PASS',
                                                'detail': VALIDATORS[arm](raw, context)}
                    except WorkflowHeld as exc:
                        record['validation'] = {'result': 'FAIL', 'code': str(exc)}
                except WorkflowHeld as exc:
                    record['raw_response'] = box.get('content')
                    record['validation'] = {'result': 'FAIL', 'code': str(exc),
                                            'stage': 'provider'}
                    record['provider_execution'] = provider.last_execution
                except Exception as exc:  # noqa: BLE001 - recorded, never retried
                    record['validation'] = {'result': 'FAIL',
                                            'code': 'HARNESS_EXCEPTION',
                                            'detail': traceback.format_exc(limit=2)}
                record['seconds'] = round(time.monotonic() - started, 3)
                execution = record.get('provider_execution') or {}
                record['returned_model'] = execution.get('model_returned')
                cost = execution.get('provider_reported_cost')
                if isinstance(cost, (int, float)):
                    spent += float(cost)
                record['cumulative_cost_usd'] = round(spent, 6)
                sink.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')
                sink.flush()
                written += 1
                verdict = record['validation'].get('result')
                code = record['validation'].get('code', '')
                print(f'{arm} {case["id"]:<28} {verdict:<5} {code:<42} '
                      f'{record["seconds"]:>6.1f}s  ${spent:.4f}')
                if spent > COST_CEILING_USD:
                    print(f'cost ceiling ${COST_CEILING_USD} reached; stopping.')
                    return 3
    print(f'wrote {written} records to {out_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
