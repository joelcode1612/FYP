"""CP-B06B/C/D: one controlled arm of the QG budget experiment.

Usage:
    run_arm.py --label B06B-t40 --timeout 40 --cap 4000 --n 12

Dispatches the SAME frozen prompt `n` times through the real provider adapter and
the real validator, appending one JSON object per call to the arm's JSONL. Held
constant: prompt bytes, model identity, temperature, ordering, concurrency (1).
Varied: only the arm's own parameter.

This is deliberately OUTSIDE the QG execution-consent ledger. It is a measurement,
not a questionnaire generation: it persists no question, consumes no
authorization and reserves no campaign budget. A rescue arm may additionally
dispatch the disclosed alternate model, which is why the arm records which
identity answered.

Never fabricates a result: a call that fails records its failure code, and an
interrupted arm leaves the partial JSONL on disk for inspection.
"""
import argparse, hashlib, json, sys, time, traceback
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / 'backend'
sys.path.insert(0, str(BACKEND / 'src'))

from sqlalchemy import create_engine
from sitewise.core.config import settings
from sitewise.services import legacy_qg_generation as legacy
from sitewise.services import qg_v7_execution
from sitewise.project1 import provider as provider_module
from sitewise.project1.qg_fixed_options import CompactFixedOptionCandidate

HERE = Path(__file__).parent
FIXTURE = json.loads((HERE / 'fixture.json').read_text(encoding='utf-8'))
RESULTS = HERE / 'results'
RESULTS.mkdir(exist_ok=True)

parser = argparse.ArgumentParser()
parser.add_argument('--label', required=True)
parser.add_argument('--timeout', type=int, required=True)
parser.add_argument('--cap', type=int, required=True)
parser.add_argument('--n', type=int, required=True)
parser.add_argument('--stop-on-402', action='store_true')
parser.add_argument('--no-backup', action='store_true',
                    help='primary only: a rescue must not mask the budget effect, '
                         'so the timeout and cap arms measure the primary alone')
args = parser.parse_args()

engine = create_engine(settings.database_url)
source, provenance = legacy.build_input(engine, actor_id=FIXTURE['owner_user_id'],
                                        assessment_id=FIXTURE['assessment_id'],
                                        objective_ids=[FIXTURE['objective_id']],
                                        requested_count=1)
prompt = legacy.PROMPTS[legacy.active_prompt_key()]
messages = prompt.messages(source.payload, CompactFixedOptionCandidate.model_json_schema())

prompt_digest = hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()[:16]
backup_model = qg_v7_execution.qg_backup_model()

out_path = RESULTS / f'{args.label}.jsonl'
header = {
    'label': args.label, 'timeout': args.timeout, 'cap': args.cap, 'n': args.n,
    'prompt_version': prompt.version, 'prompt_sha256': prompt.fingerprint,
    'prompt_digest': prompt_digest,
    'primary_model': settings.qg_model, 'backup_model': backup_model,
    'rescue_enabled': not args.no_backup,
    'ledger': 'OUT_OF_LEDGER_EXPERIMENT_NO_CONSENT_NO_PERSISTENCE',
    'concurrency': 1,
}
print(json.dumps(header, indent=1))
print(f'\n--- arm {args.label}: timeout={args.timeout}s cap={args.cap} n={args.n} ---')


def make_adapter(model):
    return provider_module.TokenHarbor(
        settings.tokenharbor_api_key, enabled=True, model=model,
        structured_mode=settings.tokenharbor_structured_mode,
        timeout=args.timeout,
        identity_exception=settings.tokenharbor_model_identity_exception,
        max_tokens=args.cap)


adapter = make_adapter(settings.qg_model)
stopped = None
with out_path.open('a', encoding='utf-8') as sink:
    for i in range(args.n):
        record = {'call': i + 1, 'started_at': time.strftime('%Y-%m-%dT%H:%M:%S')}
        answered_by = settings.qg_model
        started = time.perf_counter()
        raw = None
        try:
            raw = adapter.complete(messages, CompactFixedOptionCandidate)
            record['outcome'] = 'RETURNED'
        except provider_module.WorkflowHeld as exc:
            record['outcome'] = 'REFUSED'
            record['refusal_code'] = str(exc)
            # A rescue is a separate disclosed consent in the product. Here it is
            # measured explicitly, so the arm reports which identity answered.
            if (not args.no_backup and str(exc) not in ('E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',
                                'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN') and backup_model):
                sibling = make_adapter(backup_model)
                try:
                    raw = sibling.complete(messages, CompactFixedOptionCandidate)
                    record['outcome'] = 'RETURNED_BY_BACKUP'
                    record['rescued_from'] = str(exc)
                    answered_by = backup_model
                    record['backup_execution'] = {
                        k: sibling.last_execution.get(k) for k in
                        ('http_status', 'model_returned', 'finish_reason', 'max_tokens',
                         'timeout_seconds', 'identity_verified', 'identity_classification',
                         'failure_code', 'usage')}
                except Exception as bexc:                            # noqa: BLE001
                    record['backup_refusal_code'] = str(bexc)
        except Exception as exc:                                     # noqa: BLE001
            record['outcome'] = 'ERROR'
            record['error'] = f'{type(exc).__name__}: {exc}'
            record['traceback'] = traceback.format_exc()[-600:]

        record['seconds'] = round(time.perf_counter() - started, 3)
        ex = dict(adapter.last_execution or {})
        record['http_status'] = ex.get('http_status')
        record['finish_reason'] = ex.get('finish_reason')
        record['model_requested'] = ex.get('model_requested')
        record['model_returned'] = ex.get('model_returned')
        record['identity_verified'] = ex.get('identity_verified')
        record['identity_classification'] = ex.get('identity_classification')
        record['usage'] = ex.get('usage')
        record['max_tokens'] = ex.get('max_tokens')
        record['timeout_seconds'] = ex.get('timeout_seconds')
        record['failure_code'] = ex.get('failure_code')
        record['partial_chars'] = ex.get('partial_chars')
        record['answered_by'] = answered_by

        # The business metric: does this budget produce a question the real
        # validator accepts? Pure function; persists nothing.
        if raw is not None:
            try:
                candidate = legacy.validate_fixed_candidate(
                    raw, source.facts,
                    supported_formats=frozenset({'SINGLE_CHOICE', 'BINARY_CHOICE',
                                                 'ORDERED_SCALE', 'NUMERIC_RANGE_OPTIONS',
                                                 'MULTIPLE_CHOICE'}),
                    approved_population=None, period_required=False,
                    population_basis='PROPOSED_NOT_CONFIRMED')
                record['validator_decision'] = getattr(candidate, 'decision', None)
                record['validator_abstention'] = getattr(candidate, 'abstention_code', None)
            except Exception as exc:                                 # noqa: BLE001
                record['validator_decision'] = 'REJECTED'
                record['validator_error'] = str(getattr(exc, 'code', exc))[:200]
        else:
            record['validator_decision'] = 'NOT_RUN'

        sink.write(json.dumps(record, ensure_ascii=False) + '\n')
        sink.flush()
        print(f"  {record['call']:>3}/{args.n}  {record['outcome']:<20}"
              f"http={record['http_status']}  finish={record['finish_reason']}  "
              f"{record['seconds']}s  tokens={(record['usage'] or {}).get('completion_tokens')}  "
              f"validator={record['validator_decision']}"
              + (f"  code={record.get('refusal_code')}" if record.get('refusal_code') else ''))

        if args.stop_on_402 and record.get('http_status') == 402:
            stopped = 'HTTP_402_ALLOWANCE_EXHAUSTED'
            break

rows = [json.loads(l) for l in out_path.read_text(encoding='utf-8').splitlines() if l.strip()]
print(f'\n--- arm {args.label} summary ({len(rows)} calls) ---')
print('  outcomes        :', dict(Counter(r['outcome'] for r in rows)))
print('  refusal codes   :', dict(Counter(r['refusal_code'] for r in rows if r.get('refusal_code'))))
print('  finish reasons  :', dict(Counter(str(r['finish_reason']) for r in rows)))
print('  http statuses   :', dict(Counter(str(r['http_status']) for r in rows)))
print('  validator       :', dict(Counter(str(r['validator_decision']) for r in rows)))
print('  answered_by     :', dict(Counter(r['answered_by'] for r in rows)))
if stopped:
    print('  STOPPED         :', stopped)
(HERE / f'summary_{args.label}.json').write_text(json.dumps({
    'header': header, 'calls': rows, 'stopped': stopped,
}, ensure_ascii=False, indent=1), encoding='utf-8')
print('  artifact        :', out_path)
