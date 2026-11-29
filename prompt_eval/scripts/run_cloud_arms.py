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
}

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
    }
    for key, prompt in arms.items():
        version, expected = EXPECTED[key]
        if prompt.version != version:
            raise SystemExit(f'{key}: registry version {prompt.version!r} is not {version!r}')
        if prompt.fingerprint != expected:
            raise SystemExit(
                f'{key}: digest {prompt.fingerprint} does not match published '
                f'{expected} — refusing to dispatch against an unverified text')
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
              'v622': validate_v6}

#: The output type each arm is asked for, and therefore the schema it is shown.
#: V6 needs the 2.1 candidate, because a strict schema will not let a model emit
#: a key the schema does not declare.
OUT_TYPES = {'v4': FixedOptionCandidate, 'v5': FixedOptionCandidate,
             'v6': FixedOptionCandidateV6, 'v61': FixedOptionCandidateV6,
             'v62': FixedOptionCandidateV6, 'v621': FixedOptionCandidateV6,
             'v622': FixedOptionCandidateV6}
CONTRACT_BASIS = {'v4': 'P1-QG-CONTRACT-2.0 (live)',
                  'v5': 'P1-QG-CONTRACT-2.0 (live)',
                  'v6': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  'v61': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  'v62': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  'v621': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)',
                  'v622': 'P1-QG-CONTRACT-2.1 (proposed, emulated in harness)'}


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
    if args.full:
        cases = fixtures.qg_cases() + load_matrix_cases()
    elif args.matrix:
        cases = load_matrix_cases()
    else:
        cases = fixtures.qg_cases()
    if args.cases:
        keep = {c.strip() for c in args.cases.split(',') if c.strip()}
        cases = [c for c in cases if c['id'] in keep]

    out_path = pathlib.Path(args.out) if args.out else (
        OUT_DIR / '04_CLOUD_EXECUTION_RECORDS.jsonl')
    out_path.parent.mkdir(parents=True, exist_ok=True)

    spent = 0.0
    written = 0
    with io.open(out_path, 'a', encoding='utf-8', newline='\n') as sink:
        for arm in wanted_arms:
            prompt = arms[arm]
            for case in cases:
                facts = ConfirmedFacts.model_validate(case['facts'])
                payload = qg_input(facts)
                output_type = OUT_TYPES[arm]
                schema = output_type.model_json_schema()
                messages = prompt.messages(payload, schema)
                box = capture_raw()
                started = time.monotonic()
                record = {
                    'test_case_id': case['id'], 'split': case['split'],
                    'arm': arm, 'prompt_key': 'QG_FIXED_OPTION',
                    'prompt_version': prompt.version,
                    'prompt_fingerprint': prompt.fingerprint,
                    'input_packet_fingerprint': facts.fingerprint,
                    'input_packet': payload,
                    'requested_model': MODEL, 'returned_model': None,
                    'settings': {'temperature': 0, 'timeout_seconds': TIMEOUT_SECONDS,
                                 'structured_mode': provider.mode,
                                 'max_tokens': settings.tokenharbor_max_tokens,
                                 'attempts': 1, 'retries': 0,
                                 'population_basis': POPULATION_BASIS,
                                 'output_schema': output_type.__name__,
                                 'contract_basis': CONTRACT_BASIS[arm]},
                    'request_sha256': digest({'messages': messages, 'model': MODEL,
                                              'schema': schema, 'mode': provider.mode}),
                    'expected': case.get('expected'),
                }
                try:
                    raw = provider.complete(messages, output_type)
                    record['raw_response'] = box.get('content')
                    record['parsed_response'] = raw
                    record['provider_execution'] = provider.last_execution
                    record['identity'] = provider.last_identity
                    try:
                        record['validation'] = {'result': 'PASS',
                                                'detail': VALIDATORS[arm](raw, facts)}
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
