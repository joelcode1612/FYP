"""Offline positive / negative / boundary tests for P1-QG-FIXED-OPTION-1.0.

Pure contract validation: no database, no provider, no FastAPI. Each case names
the refusal code it expects, so a passing run proves the specific control rather
than merely that "something raised".
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from sitewise.project1.contracts import WorkflowHeld          # noqa: E402
from sitewise.project1.qg_fixed_options import (              # noqa: E402
    VERIFIED_RESPONDENT_FORMATS, validate_fixed_measurement)

ALL = frozenset({'SINGLE_CHOICE', 'BINARY_CHOICE', 'ORDERED_SCALE',
                 'NUMERIC_RANGE_OPTIONS', 'MULTIPLE_CHOICE'})
rows = []


def base(fmt='SINGLE_CHOICE', codes=('A', 'B'), **over):
    spec = {
        'contract_version': 'P1-QG-FIXED-OPTION-1.0',
        'response_format': fmt,
        'construct': 'Price acceptability',
        'population': 'Students in Kuala Lumpur',
        'reference_period': 'last 30 days',
        'options': [{'code': c, 'label': f'Option {c}', 'order': i}
                    for i, c in enumerate(codes)],
        'min_selections': 1, 'max_selections': 1,
        'exclusive_codes': [],
        'interpretation': 'Higher selection means stronger acceptance.',
        'limitations': 'Self-reported; not observed purchase.',
        'unit': '',
    }
    spec.update(over)
    return spec


def case(name, spec, expect_ok, expect_code=None, **kw):
    args = {'supported_formats': ALL, 'period_required': False}
    args.update(kw)
    try:
        validate_fixed_measurement(spec, **args)
        got, code = True, None
    except WorkflowHeld as exc:
        got, code = False, str(exc)
    except Exception as exc:                                  # noqa: BLE001
        got, code = False, f'{type(exc).__name__}:{exc}'
    ok = (got == expect_ok) and (expect_code is None or code == expect_code)
    rows.append(f"{'PASS' if ok else 'FAIL'}  {name:52} expect={expect_ok} got={got} code={code}")
    return ok


# ---- positive -------------------------------------------------------------
case('P1 SINGLE_CHOICE 2 options', base(), True)
case('P2 BINARY_CHOICE exactly 2', base('BINARY_CHOICE'), True)
case('P3 ORDERED_SCALE 4', base('ORDERED_SCALE', ('A', 'B', 'C', 'D')), True)
case('P4 MULTIPLE_CHOICE min1 max2', base('MULTIPLE_CHOICE', ('A', 'B', 'C'),
                                          min_selections=1, max_selections=2), True)
case('P5 range contiguous w/ unit', base(
    'NUMERIC_RANGE_OPTIONS', ('A', 'B'), unit='MYR',
    options=[{'code': 'A', 'label': 'RM0 to RM10', 'order': 0, 'lower': 0, 'upper': 10},
             {'code': 'B', 'label': 'RM10 to RM20', 'order': 1, 'lower': 10, 'upper': 20,
              'lower_inclusive': False}]), True,
    require_contiguous=True)

# ---- negative: each refusal code -----------------------------------------
case('N1 whitespace construct', base(construct=' '), False, 'QG_MEASUREMENT_CONTEXT_REQUIRED')
case('N2 whitespace population', base(population=' '), False, 'QG_MEASUREMENT_CONTEXT_REQUIRED')
case('N3 period required but blank', base(reference_period=''), False,
     'QG_REFERENCE_PERIOD_REQUIRED', period_required=True)
case('N4 whitespace interpretation', base(interpretation=' '), False, 'QG_INTERPRETATION_REQUIRED')
case('N5 whitespace limitations', base(limitations=' '), False, 'QG_INTERPRETATION_REQUIRED')
case('N6 duplicate labels', base(options=[
    {'code': 'A', 'label': 'Same', 'order': 0},
    {'code': 'B', 'label': 'same', 'order': 1}]), False, 'QG_RESPONSE_CODING_DRIFT')
case('N7 duplicate codes', base(codes=('A', 'A')), False, 'QG_RESPONSE_CODING_DRIFT')
case('N8 bad order sequence', base(options=[
    {'code': 'A', 'label': 'x', 'order': 1},
    {'code': 'B', 'label': 'y', 'order': 0}]), False, 'QG_OPTION_ORDER_INVALID')
case('N9 multi min>max', base('MULTIPLE_CHOICE', ('A', 'B', 'C'),
                              min_selections=3, max_selections=2), False,
     'QG_SELECTION_CONSTRAINT_INVALID')
case('N10 single-choice with max 2', base(max_selections=2), False,
     'QG_SELECTION_CONSTRAINT_INVALID')
case('N11 binary with 3 codes', base('BINARY_CHOICE', ('A', 'B', 'C')), False,
     'QG_BINARY_OPTION_COUNT_INVALID')
case('N12 range without unit', base('NUMERIC_RANGE_OPTIONS', ('A', 'B'),
    options=[{'code': 'A', 'label': 'RM0 to RM10', 'order': 0, 'lower': 0, 'upper': 10},
             {'code': 'B', 'label': 'RM10 to RM20', 'order': 1, 'lower': 10, 'upper': 20}],
    ), False, 'QG_RANGE_UNIT_REQUIRED')
case('N13 range lo>hi', base('NUMERIC_RANGE_OPTIONS', ('A', 'B'), unit='MYR',
    options=[{'code': 'A', 'label': 'x', 'order': 0, 'lower': 20, 'upper': 10},
             {'code': 'B', 'label': 'y', 'order': 1, 'lower': 30, 'upper': 40}]), False,
     'QG_RANGE_INVALID')
case('N14 range overlap', base('NUMERIC_RANGE_OPTIONS', ('A', 'B'), unit='MYR',
    options=[{'code': 'A', 'label': 'RM0 to RM10', 'order': 0, 'lower': 0, 'upper': 10},
             {'code': 'B', 'label': 'RM10 to RM20', 'order': 1, 'lower': 10, 'upper': 20}]), False,
     'QG_RANGE_OVERLAP')
case('N15 range gap when contiguous', base('NUMERIC_RANGE_OPTIONS', ('A', 'B'), unit='MYR',
    options=[{'code': 'A', 'label': 'x', 'order': 0, 'lower': 0, 'upper': 10},
             {'code': 'B', 'label': 'y', 'order': 1, 'lower': 11, 'upper': 20}]), False,
     'QG_RANGE_GAP_OR_DOUBLE_COVERED_BOUNDARY', require_contiguous=True)
case('N16 range metadata on single choice', base(options=[
    {'code': 'A', 'label': 'x', 'order': 0, 'lower': 0, 'upper': 10},
    {'code': 'B', 'label': 'y', 'order': 1}]), False, 'QG_RANGE_METADATA_UNEXPECTED')
case('N17 format outside supported set', base(), False, 'UNSUPPORTED_FORMAT',
     supported_formats=frozenset())
case('N18 only one option', base(codes=('A',)), False)
case('N19 exclusive codes on single choice', base(exclusive_codes=['A']), False,
     'QG_SELECTION_CONSTRAINT_INVALID')

# ---- boundary ------------------------------------------------------------
case('B1 exactly 12 options', base(codes=tuple('ABCDEFGHIJKL')), True)
case('B2 lo==hi both inclusive ok', base('NUMERIC_RANGE_OPTIONS', ('A', 'B'), unit='MYR',
    options=[{'code': 'A', 'label': 'x', 'order': 0, 'lower': 5, 'upper': 5},
             {'code': 'B', 'label': 'y', 'order': 1, 'lower': 6, 'upper': 9}]), True)
case('B3 lo==hi one exclusive fails', base('NUMERIC_RANGE_OPTIONS', ('A', 'B'), unit='MYR',
    options=[{'code': 'A', 'label': 'x', 'order': 0, 'lower': 5, 'upper': 5,
              'lower_inclusive': True, 'upper_inclusive': False},
             {'code': 'B', 'label': 'y', 'order': 1, 'lower': 6, 'upper': 9}]), False,
     'QG_RANGE_INVALID')
case('B4 multi min==max==len', base('MULTIPLE_CHOICE', ('A', 'B'),
                                    min_selections=2, max_selections=2), True)

print('\n'.join(rows))
print('-' * 70)
print(f'total={len(rows)} passed={sum(1 for r in rows if r.startswith("PASS"))}')
print(f'VERIFIED_RESPONDENT_FORMATS={sorted(VERIFIED_RESPONDENT_FORMATS)}')
(ROOT / 'var/qg/fixed_options_offline.out').write_text('\n'.join(rows), encoding='utf-8')
