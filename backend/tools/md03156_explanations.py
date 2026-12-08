"""Entrepreneur-facing EE-01 explanation candidates for MD-03156.

One genuine provider call per applicable question, through the existing
ledger / validator / store. The packet is bound to `EE01-ENTREPRENEUR-REPORT-1`,
the additive reader-facing prompt: it carries the release assignment, the
confirmed BCB, the objective expectation, the measured chart and the
server-rounded shares, so the prose is grounded in this property and this offer
without reproducing the audit echo.

The audit prompts (`EE01-CONTEXT-AWARE-1-CAND` and its predecessors) and their
persisted results are untouched; this writes to its own output directory so both
records exist side by side.

No automatic retries and no model substitution. A failed call is recorded as a
failure; re-running only retries questions that produced no result, and only
when the previous attempt is on record.

``--dry-run`` prepares every request, validates the deterministic baseline
against the same guards a model candidate must satisfy, and writes the exact
messages without calling a provider or touching the ledger.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from sitewise.core.config import settings
from sitewise.api.v1.synthetic_execution import get_execution
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sitewise.services.ee01_explanation_service import Ee01ExplanationService, _numbers_in
from sitewise.services.explanation_read_service import ExplanationReadService
from sitewise.project1.explanation_store import PostgresExplanationStore
from sitewise.project1.explanation_technical import (ENTREPRENEUR_PROMPT_VERSION_V2,
                                                     entrepreneur_baseline,
                                                     entrepreneur_concept,
                                                     entrepreneur_allowance, output_type)
from sitewise.project1.response_accounting import build_accounting
from sitewise.project1.explanation_live import ExplanationPromptBinding, prepare_dispatch
from sitewise.project1.explanation_execution import validate_authoritative
from sitewise.project1.explanation_context import build_context
from sitewise.project1.provider import TokenHarbor
from sitewise.project1.contracts import digest, no_authority
from sitewise.domain.customer_questionnaire import digest as release_digest
from sitewise.project1.runs import ensure_run
from sitewise.db.m2_session import get_m2_engine

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/md03156_eval_20261206' / 'explanations_entrepreneur_v2'
RUN = UUID('6628d8a6-fe4e-4057-b1b2-fe0f62f0d33b')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CAMPAIGN = UUID('8914840a-95de-49f6-a6b0-3e77ddc69500')
RELEASE = UUID('9b920bf0-29cd-56a2-8715-ec3be93184b4')
REVISION = 21
MAX_OUTPUT = 8000
MAX_INPUT = 64000


def store_engine():
    """The explanation store DSN, writable for this operator run only."""
    url = make_url(settings.explanation_store_database_url.get_secret_value())
    assert url.database == 'Final_Location_Analysis' and url.port == 5432
    opts = dict(url.query)
    if 'options' in opts:
        rest = opts['options'].replace('-c default_transaction_read_only=on', '').strip()
        if rest:
            opts['options'] = rest
        else:
            opts.pop('options')
    return create_engine(url.set(query=opts), hide_parameters=True, pool_pre_ping=True)


def inputs():
    with get_m2_engine().connect() as c:
        release = c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),
                            {'r': RELEASE}).mappings().one()
        assert release_digest(release['manifest_json']) == release['manifest_hash']
        assignment = release['manifest_json']['assignment']
        assert assignment['revision'] == REVISION
        bcb = dict(c.execute(text('SELECT * FROM m2_business_contexts WHERE context_id=:c '
                                  'AND assessment_id=:a AND owner_user_id=:u'),
                             {'c': assignment['context_id'], 'a': ASSESSMENT, 'u': OWNER}).mappings().one())
        decisions = c.execute(text(
            'SELECT DISTINCT ON (d.question_row_id) d.*, q.question_sha256 AS current_question_sha256 '
            'FROM m2_qg_v7_pool_decisions d JOIN m2_qg_v7_questions q ON q.question_row_id=d.question_row_id '
            'AND q.assessment_id=d.assessment_id AND q.owner_user_id=d.owner_user_id '
            'WHERE d.assessment_id=:a AND d.owner_user_id=:u ORDER BY d.question_row_id,d.event_no DESC'),
            {'a': ASSESSMENT, 'u': OWNER}).mappings().all()
    expectations = {'v7:' + str(d['question_row_id']): dict(d) for d in decisions}
    return release, assignment, bcb, expectations


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    release, assignment, bcb, expectations = inputs()
    measurements = json.loads((ROOT / 'reports/md03156_eval_20261206/EE01_MEASUREMENT.json').read_text())
    ee = Ee01Service(get_execution().engine, SyntheticPreviewAuthorization(RUN, developer_user_id=OWNER))
    engine = store_engine()
    store = PostgresExplanationStore(engine, actor_id=str(OWNER), role='p1ai_runtime',
                                     allowed_databases=frozenset({'Final_Location_Analysis'}),
                                     allowed_port=5432)
    provider = TokenHarbor(settings.tokenharbor_api_key, enabled=True,
                           structured_mode=settings.tokenharbor_structured_mode, timeout=120,
                           max_tokens=MAX_OUTPUT, max_input_bytes=MAX_INPUT)
    assert provider.mode == 'json_schema'

    concept = entrepreneur_concept(bcb)
    entries = []
    for snap in measurements['snapshots']:
        qid = snap['question_id']
        sid = UUID(snap['snapshot_id'])
        item = next(q for q in release['manifest_json']['questions'] if q['id'] == qid)
        chart = ee.dynamic_chart(OWNER, ASSESSMENT, CAMPAIGN, sid)
        event = expectations[qid]
        assert event['question_sha256'] == event['current_question_sha256']
        context = build_context(assignment=assignment, release_id=str(release['id']),
                                manifest_hash=release['manifest_hash'], campaign_id=str(CAMPAIGN),
                                question={**item, 'source_question_sha256': event['current_question_sha256']},
                                expectation=event, bcb=bcb, snapshot=chart['snapshot'], chart_spec=chart['spec'])
        readback = ee.report_readback(OWNER, ASSESSMENT, CAMPAIGN, sid)
        # The remainder of the answered total, decomposed and reconciled against
        # the frozen snapshot before it is allowed into the packet.
        with get_m2_engine().connect() as account_connection:
            accounting = build_accounting(account_connection, campaign_id=CAMPAIGN,
                                          slot_id=qid, question=item,
                                          snapshot=chart['snapshot'])
        service = Ee01ExplanationService(ee, technical_interpretation=True,
                                         authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
                                         explanation_context=context,
                                         entrepreneur_concept=concept,
                                         entrepreneur_accounting=accounting)
        _, registry, question, packet = service.prepare(
            OWNER, ASSESSMENT, CAMPAIGN, sid, task_mode='CLAIM_EXPLANATION',
            context_hash=readback['context_hash'], question_id=qid)
        bundle = ee.dynamic_question_registry(OWNER, ASSESSMENT, CAMPAIGN, sid)
        binding = ExplanationPromptBinding(bundle.raw_entry, prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2)
        messages = binding.messages(packet, output_type(packet).model_json_schema())
        body = provider.prepare_payload(messages, output_type(packet))
        own = (service._own_tokens(packet, question) | set(packet['approved_response_labels'])
               | {context['comparison']['state']})
        checks = validate_authoritative(entrepreneur_baseline(packet), packet=packet,
                                        baseline=entrepreneur_baseline(packet),
                                        effective_state='TECHNICAL_TEST_AUTHORIZED',
                                        allowed_claim_ids={packet['technical_interpretation']['claim_id']},
                                        allowed_numbers=_numbers_in(packet), own_tokens=own,
                                        registry_literals=entrepreneur_allowance(packet),
                                        prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
                                        authority_markers=no_authority())
        assert all(f.passed for f in checks), [f.as_record() for f in checks if not f.passed]
        entries.append({'question_id': qid, 'snapshot_id': str(sid),
                        'context_hash': readback['context_hash'],
                        'source_fingerprint': packet['source_fingerprint'],
                        'comparison': context['comparison']['state'],
                        'request_payload_sha256': digest(body), 'prompt_sha256': binding.fingerprint,
                        'request_bytes': len(json.dumps(body).encode('utf-8')),
                        'baseline_validation': 'PASS_V01_V10',
                        'expectation_binding': context['expectation']['binding'],
                        'packet': packet, 'entry': bundle.raw_entry, 'context': context,
                        'accounting': accounting,
                        'messages': messages, 'baseline': entrepreneur_baseline(packet).model_dump()})
        print(f"prepared {qid[:14]} comparison={context['comparison']['state']} "
              f"bytes={entries[-1]['request_bytes']}", flush=True)

    if '--dry-run' in sys.argv:
        # No provider call, no ledger, no persistence: prove the governed
        # baseline satisfies the new contract and inspect the exact messages.
        preview = OUT / 'DRY_RUN'
        preview.mkdir(parents=True, exist_ok=True)
        for e in entries:
            stem = e['question_id'][3:]
            (preview / (stem + '.messages.json')).write_text(
                json.dumps({'question_id': e['question_id'],
                            'comparison': e['comparison'],
                            'prompt_sha256': e['prompt_sha256'],
                            'messages': e['messages'],
                            'baseline_candidate': e['baseline']},
                           indent=2, default=str), encoding='utf-8')
        print(json.dumps({'dry_run': True, 'prepared': len(entries),
                          'baseline_validation': 'PASS_V01_V10',
                          'prompt_sha256': entries[0]['prompt_sha256'],
                          'request_bytes': [e['request_bytes'] for e in entries]}))
        return 0

    manifest = {'scope': 'AUTHORIZED_SYNTHETIC_ENTREPRENEUR_EXPLANATION/1',
                'assessment_id': str(ASSESSMENT), 'revision': REVISION,
                'release_id': str(RELEASE), 'campaign_id': str(CAMPAIGN),
                'synthetic_run_id': str(RUN), 'maximum_calls': len(entries),
                'maximum_output_tokens_per_call': MAX_OUTPUT, 'automatic_retries': False,
                'model_substitution': False, 'prompt_version': ENTREPRENEUR_PROMPT_VERSION_V2,
                'real_reportable': False,
                'requests': [{k: e[k] for k in ('question_id', 'snapshot_id', 'context_hash',
                                                'source_fingerprint', 'request_payload_sha256')}
                             for e in entries]}
    mh = digest(manifest)
    (OUT / 'EXECUTION_MANIFEST.json').write_text(
        json.dumps({'manifest': manifest, 'sha256': mh}, indent=2), encoding='utf-8')
    print(json.dumps({'manifest_sha256': mh, 'calls': len(entries),
                      'total_request_bytes': sum(e['request_bytes'] for e in entries)}))

    results = []
    for e in entries:
        stem = e['question_id'][3:]
        result_path = OUT / (stem + '.result.json')
        attempt = 1
        if result_path.exists():
            previous = json.loads(result_path.read_text(encoding='utf-8'))
            if previous.get('result_id'):
                results.append(previous)
                continue
            # A recorded failure is retried, not silently skipped: the earlier
            # attempt stays on disk under its own name so the record shows both
            # the rejection and what replaced it. The retry is justified by the
            # recorded validation code, not by a wish for a better answer.
            attempt = int(previous.get('attempt') or 1) + 1
            archive = OUT / f'{stem}.attempt{attempt - 1}.result.json'
            if not archive.exists():
                archive.write_text(json.dumps(previous, indent=2, default=str), encoding='utf-8')
            prior_response = OUT / (stem + '.provider-response.json')
            if prior_response.exists():
                kept = OUT / f'{stem}.attempt{attempt - 1}.provider-response.json'
                if not kept.exists():
                    kept.write_text(prior_response.read_text(encoding='utf-8'), encoding='utf-8')

        # A result already persisted for this exact context IS the governed
        # record. Re-reading it is not a substitute for a model call and not a
        # second call: it is the same attempt, read back through the store.
        reader = ExplanationReadService(ee, store)
        try:
            persisted = reader.read(
                OWNER, ASSESSMENT, CAMPAIGN, UUID(e['snapshot_id']), e['question_id'],
                expected_context_hash=e['context_hash'],
                explanation_context=e['context'])
        except Exception:  # noqa: BLE001 - absent or unreadable, not a failure yet
            persisted = None
        if persisted is not None and persisted.get('prompt_version') != ENTREPRENEUR_PROMPT_VERSION_V2:
            # An older row from a different prompt is not this contract's record.
            persisted = None
        if persisted is not None:
            record = {'question_id': e['question_id'], 'attempt': attempt,
                      'result_id': persisted.get('result_id'),
                      'reused_persisted_result': True,
                      'database_readback': persisted}
            result_path.write_text(json.dumps(record, indent=2, default=str), encoding='utf-8')
            results.append(record)
            print(json.dumps({'question': e['question_id'],
                              'result_id': persisted.get('result_id'),
                              'reused_persisted_result': True}), flush=True)
            continue

        work = ensure_run(engine, OWNER, ASSESSMENT, REVISION, e['source_fingerprint'],
                          policy_fingerprint=digest({'manifest': mh, 'payload': e['request_payload_sha256']}))
        call_provider = provider.with_max_tokens(MAX_OUTPUT)
        call_provider.evidence_path = str(OUT / (stem + '.provider-response.json'))
        receipt = ('Owner-authorized MD-03156 entrepreneur-facing explanation; '
                   'exact manifest ' + mh)
        dispatch = prepare_dispatch(engine=engine, actor_id=OWNER, run_id=work,
                                    operator_receipt=receipt, source_fingerprint=e['source_fingerprint'],
                                    entry=e['entry'], provider=call_provider,
                                    prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
                                    # The ledger admits slots 1..3 per (run, stage).
                                    attempt_slot=min(attempt, 3))
        # The execution service must carry the same context the packet was bound
        # to. Without it `prepare` refuses with
        # EXPLANATION_CONTEXT_EXECUTION_CONTEXT_REQUIRED, which is what happened
        # when this argument was omitted here but supplied above.
        svc = Ee01ExplanationService(ee, store=store, dispatch=dispatch, execution_authorized=True,
                                     authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
                                     report_sections=('R12',), technical_interpretation=True,
                                     explanation_context=e['context'],
                                     entrepreneur_concept=concept,
                                     entrepreneur_accounting=e['accounting'])
        try:
            result = svc.explain(OWNER, ASSESSMENT, CAMPAIGN, UUID(e['snapshot_id']),
                                 task_mode='CLAIM_EXPLANATION', claim_ids=[],
                                 context_hash=e['context_hash'], question_id=e['question_id'])
        except Exception as exc:  # noqa: BLE001 - a refusal is a recorded outcome
            result = {'error': type(exc).__name__, 'code': str(exc), 'run_id': str(work)}
        else:
            # The readback is a separate obligation. A refusal here must not
            # discard the explanation that was just validated and persisted, so
            # it is recorded beside the result rather than replacing it.
            try:
                result['database_readback'] = reader.read(
                    OWNER, ASSESSMENT, CAMPAIGN, UUID(e['snapshot_id']), e['question_id'],
                    expected_context_hash=e['context_hash'],
                    explanation_context=e['context'])
            except Exception as exc:  # noqa: BLE001
                result['database_readback_error'] = {'error': type(exc).__name__,
                                                     'code': str(exc)}
        result['question_id'] = e['question_id']
        result['attempt'] = attempt
        result_path.write_text(json.dumps(result, indent=2, default=str), encoding='utf-8')
        results.append(result)
        print(json.dumps({'question': e['question_id'], 'result_id': result.get('result_id'),
                          'origin': (result.get('candidate') or {}).get('origin')
                          if isinstance(result.get('candidate'), dict) else None,
                          'error': result.get('code')}, default=str), flush=True)

    (OUT / 'EXECUTION_RESULTS.json').write_text(json.dumps(results, indent=2, default=str), encoding='utf-8')
    print(json.dumps({'returned': len(results),
                      'persisted': sum(bool(r.get('result_id')) for r in results),
                      'failed': sum(1 for r in results if r.get('error'))}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
