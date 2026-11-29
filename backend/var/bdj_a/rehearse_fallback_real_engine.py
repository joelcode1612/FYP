"""CP-BDJ-COMPAT-03/05: drive the coordinator with the REAL deterministic engine.

The 22-test coordinator suite injects callables that *look like* a BDJ response.
That is the right way to cover the 13 controlled scenarios, but it cannot prove
the one thing that matters most for correctness in production:

    a genuine zero-finding deterministic evaluation must be ACCEPTED,
    not treated as a failure that justifies another evaluation.

The pinned catalogue really does emit zero findings for a healthy revision, so
that case is reachable with real data and is checked here against the real
``BDJEngine``, the real ruleset binding and the real ``result_contracts``
classifier -- no stand-in for any of the three.

What is *not* exercised here, and is not claimed: the INSERT. ``run_deterministic``
persists through ``BdjResultStore``; this harness stops at ``classify()`` and
therefore has no database-assigned ``result_id``. The rehearsal identity below is
a digest of the evaluation and is labelled as such, so nothing here reads as
evidence of a stored row or of a provider dispatch.

This module is read-only with respect to the deployment: it never writes
``PROJECT1_BDJ_POLICY`` and passes ``policy=`` explicitly, which is the
parameter ``BDJEngine.review`` already accepts.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve()
BACKEND = HERE.parents[2]
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(HERE.parent))

# Name the disposable clone before any project module resolves settings, so an
# accidental connect cannot reach a protected database.
_env = (BACKEND / '.env').read_text(encoding='utf-8', errors='replace')
_url = re.search(r'^DATABASE_URL=(.*)$', _env, re.M).group(1).strip()
_password = re.match(r'^[^:]+://[^:]+:([^@]+)@', _url).group(1)
os.environ['DATABASE_URL'] = (
    f'postgresql+psycopg2://postgres:{_password}@127.0.0.1:5433/project1_workflow_tests')

import test_rules as R                                            # noqa: E402
from sitewise.project1 import bdj_fallback as fb                  # noqa: E402
from sitewise.project1.bdj import BDJEngine                       # noqa: E402
from sitewise.project1.contracts import (                         # noqa: E402
    POLICY_APPROACH_B, POLICY_EXPANDED_A, digest,
)
from sitewise.project1.result_contracts import classify           # noqa: E402
from sitewise.project1.rules import bdj_m2v2_expanded_a as rules  # noqa: E402

ROWS: list[tuple[bool, str, str]] = []


def check(name: str, ok: bool, detail='') -> None:
    ROWS.append((bool(ok), name, str(detail)))


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), default=str)


def real_deterministic(overrides=None, drop=()):
    """Run the pinned catalogue for real and shape the result like a response.

    The three steps are the ones ``run_deterministic`` takes -- engine review,
    output digest, ``classify`` -- in the same order, over the same inputs.
    """
    packet = R.packet(R.revision(overrides, drop))
    # ``verify_m2v2_projection`` requires every answered declaration to name the
    # revision it came from; ``test_rules.revision`` omits that field because
    # ``validate_candidates`` does not read it.
    for row in packet['declarations']:
        row.setdefault('answer_revision', 1)
    # ``test_rules.packet`` names a label that only ``validate_candidates`` reads.
    # ``BDJEngine.review`` resolves the source contract first, and refuses any
    # schema_version it does not recognise, so the real projection version is
    # named here rather than smuggled through.
    packet['schema_version'] = 'project1-m2v2-projection/1-candidate'
    # The projection re-derives its own fingerprint from the packet body and
    # refuses a packet whose stated fingerprint does not match. ``test_rules``
    # uses a placeholder, so the real one is computed here the same way
    # ``m2v2_projection.verify_m2v2_projection`` recomputes it.
    packet['source_fingerprint'] = digest(
        {k: v for k, v in packet.items() if k != 'source_fingerprint'})
    verdict = BDJEngine(rules, model_runner=None).review(
        packet,
        recheck_current=lambda: packet['source_fingerprint'],
        policy=POLICY_EXPANDED_A,
    )
    output_digest = hashlib.sha256(canonical({
        'outcome': verdict['outcome'],
        'findings': verdict['findings'],
        'policy': verdict['policy'],
        'source_fingerprint': packet['source_fingerprint'],
    }).encode('utf-8')).hexdigest()
    body = classify(verdict, 'returned', output_digest=output_digest)
    return {
        # Rehearsal identity, not a database-assigned one. Prefixed so it can
        # never be mistaken for a ``project1_ai.bdj_results.result_id``.
        'result_id': f'rehearsal-{output_digest[:12]}',
        'assessment_id': packet['assessment_id'],
        'assessment_revision': packet['assessment_revision'],
        'review_outcome': body['review_outcome'],
        'execution_outcome': body['execution_outcome'],
        # ``store.read`` supplies this in production; this harness does not persist.
        'validation_status': 'validated',
        'finding_authority': 'CANDIDATE_ONLY',
        'findings': verdict['findings'],
        'source_fingerprint': packet['source_fingerprint'],
        'output_digest': output_digest,
    }


def coordinator(**kwargs):
    base = dict(requested_policy=POLICY_APPROACH_B,
                primary_policy=POLICY_APPROACH_B,
                fallback_policy=POLICY_EXPANDED_A)
    base.update(kwargs)
    return fb.FallbackCoordinator(**base)


def main() -> int:
    lines: list[str] = []
    say = lines.append

    # -- the real evaluator's two extremes ----------------------------------
    healthy = real_deterministic()
    say(f'healthy: outcome={healthy["review_outcome"]} '
        f'findings={len(healthy["findings"])} digest={healthy["output_digest"][:12]}')
    check('real engine emits zero findings for a healthy revision',
          healthy['review_outcome'] == 'reviewed' and not healthy['findings'],
          f'{healthy["review_outcome"]} / {len(healthy["findings"])}')

    defect = real_deterministic({'M2V2-14': {'decision': 'PRICE_NOT_DECIDED'}})
    say(f'defect : outcome={defect["review_outcome"]} '
        f'findings={len(defect["findings"])} '
        f'ids={[f.get("rule_id") for f in defect["findings"]]}')
    check('real engine emits at least one finding for a defective revision',
          defect['review_outcome'] == 'reviewed' and bool(defect['findings']),
          f'{len(defect["findings"])} finding(s)')

    # -- the requirement fakes cannot prove ---------------------------------
    invoked = {'fallback': 0}

    def never_used():
        invoked['fallback'] += 1
        raise AssertionError('fallback must not run')

    zero = coordinator(run_primary=lambda: healthy, run_fallback=never_used).run()
    check('a real zero-finding result is ACCEPTED, not fallback-eligible',
          zero['fallback']['primary_verdict'] == fb.ACCEPTED,
          zero['fallback']['primary_verdict'])
    check('a real zero-finding result triggers no second evaluation',
          zero['fallback']['fallback_used'] is False and invoked['fallback'] == 0,
          f'fallback_used={zero["fallback"]["fallback_used"]} calls={invoked["fallback"]}')
    check('a real zero-finding result is reported as model-assisted',
          zero['fallback']['executed_mechanism'] == fb.MODEL_ASSISTED
          and zero['fallback']['provider_dispatched'] is True,
          zero['fallback']['executed_mechanism'])

    with_findings = coordinator(run_primary=lambda: defect, run_fallback=never_used).run()
    check('a real finding-bearing result is also ACCEPTED, not a failure',
          with_findings['fallback']['primary_verdict'] == fb.ACCEPTED
          and with_findings['fallback']['fallback_used'] is False,
          with_findings['fallback']['primary_verdict'])

    # -- a governed primary failure falls back to the real evaluator --------
    fell_back = coordinator(run_primary=lambda: None,
                            run_fallback=lambda: healthy).run()
    check('a primary that produced nothing falls back',
          fell_back['fallback']['fallback_used'] is True
          and fell_back['fallback']['fallback_reason'] == fb.REASON_PRIMARY_FAILED,
          fell_back['fallback']['fallback_reason'])
    check('the fallback result is the real deterministic evaluation',
          fell_back['fallback']['executed_mechanism'] == fb.DETERMINISTIC
          and fell_back['result']['output_digest'] == healthy['output_digest'],
          fell_back['fallback']['executed_mechanism'])
    check('the fallback claims no provider dispatch',
          fell_back['fallback']['provider_dispatched'] is False
          and fell_back['fallback']['deterministic_evaluation'] is True,
          str(fell_back['fallback']['provider_dispatched']))
    check('requested policy and executed mechanism stay distinguishable',
          fell_back['provenance']['requested_policy'] == POLICY_APPROACH_B
          and fell_back['provenance']['executed_mechanism'] == fb.DETERMINISTIC,
          f'{fell_back["provenance"]["requested_policy"]} / '
          f'{fell_back["provenance"]["executed_mechanism"]}')
    check('the superseded primary identity is recorded',
          fell_back['fallback']['primary_execution_id'] is None
          and fell_back['fallback']['accepted_execution_id'] == healthy['result_id'],
          str(fell_back['fallback']['accepted_execution_id']))

    # -- an unknown provider outcome is not retried, but may be replaced ----
    unknown = dict(healthy, review_outcome=None, execution_outcome='unknown',
                   findings=[])
    replaced = coordinator(run_primary=lambda: unknown,
                           run_fallback=lambda: healthy).run()
    check('an unknown provider outcome is classified UNKNOWN_OUTCOME',
          replaced['fallback']['primary_verdict'] == fb.UNKNOWN_OUTCOME,
          replaced['fallback']['primary_verdict'])
    check('an unknown outcome is replaced by a deterministic evaluation',
          replaced['fallback']['fallback_used'] is True
          and replaced['fallback']['fallback_reason'] == fb.REASON_PRIMARY_UNKNOWN,
          replaced['fallback']['fallback_reason'])

    raised = {'fallback': 0}

    def boom():
        raise RuntimeError('provider socket closed')

    def count_fallback():
        raised['fallback'] += 1
        return healthy

    try:
        coordinator(run_primary=boom, run_fallback=count_fallback).run()
    except RuntimeError:
        raised_through = True
    else:
        raised_through = False
    check('an escaping primary exception is not converted into a fallback',
          raised_through and raised['fallback'] == 0,
          f'propagated={raised_through} fallback_calls={raised["fallback"]}')

    # -- modes --------------------------------------------------------------
    b_only = coordinator(mode=fb.B_ONLY, run_primary=lambda: None,
                         run_fallback=never_used).run()
    check('B_ONLY never falls back',
          b_only['fallback']['fallback_used'] is False
          and b_only['fallback']['executed_mechanism'] == fb.MODEL_ASSISTED,
          b_only['fallback']['executed_mechanism'])

    a_only_primary = {'calls': 0}

    def primary_counted():
        a_only_primary['calls'] += 1
        return healthy

    a_only = coordinator(mode=fb.A_ONLY, run_primary=primary_counted,
                         run_fallback=lambda: defect).run()
    check('A_ONLY never runs the primary',
          a_only_primary['calls'] == 0
          and a_only['fallback']['executed_mechanism'] == fb.DETERMINISTIC,
          f'primary_calls={a_only_primary["calls"]}')

    # -- late completion ----------------------------------------------------
    guard = fb.LateResultGuard()
    guard.accept(execution_id='fallback-1', mechanism=fb.DETERMINISTIC,
                 superseded_primary_id='primary-1')
    check('a late primary completion is refused after an accepted fallback',
          guard.late_result_allowed(primary_execution_id='primary-1') is False,
          'refused')
    check('an unrelated completion is still allowed',
          guard.late_result_allowed(primary_execution_id='primary-2') is True,
          'allowed')

    # -- provenance makes no provider claims --------------------------------
    claims = {'token', 'tokens', 'token_count', 'model', 'model_returned',
              'model_requested', 'provider_receipt'}
    leaked = sorted(claims & set(fell_back['provenance']))
    check('deterministic provenance carries no token or model claim',
          not leaked, leaked or 'none')

    # -- report -------------------------------------------------------------
    width = max(len(name) for _, name, _ in ROWS)
    passed = sum(1 for ok, _, _ in ROWS if ok)
    say('')
    for ok, name, detail in ROWS:
        say(f'{"PASS" if ok else "FAIL"}  {name.ljust(width)}  {detail}')
    say('')
    say(f'{passed}/{len(ROWS)} checks passed')
    out = HERE.parent / 'rehearse_fallback_real_engine.out'
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    return 0 if passed == len(ROWS) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
