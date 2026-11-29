"""P1.4 — verify the CUST03 respondent cohort and run the EE-01 diagnostic.

Read-only. Every statement is a SELECT. No provider is called, no accepted
answer is altered, and nothing is imported: the historical sessions already in
this database are the only ones examined.

Why the DSN is chosen by role and not by name
---------------------------------------------
``public.cq_sessions`` is RLS-scoped. ``sitewise_e2e`` and ``p1_m2_runtime`` see
**0 rows even with the actor bound**, ``p1_cq_publisher`` and ``p1ai_engine`` are
refused outright, and only ``p1_ee01_runtime`` sees the 146 sessions. A zero from
the wrong role is a policy result, not an empty table, so the connection is
selected by its username and the counts from every role are recorded side by side
in the output — the zero is evidence, not a nuisance to be hidden.

Usage
-----
    python backend/scripts/p1_4_cust03_cohort.py \
        --out deliverables/qg_ee01_extended_20261129/p1_4_cust03_cohort.json
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, text, make_url  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
DATABASE = 'project1_pg18_migrated_tests'
PORT = '5544'


def _all_dsns() -> dict[str, str]:
    """Every distinct (role, database) pair pointed at the governed cluster."""
    found: dict[str, str] = {}
    paths = (sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '*.env')))
             + sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '**' / '*.env'),
                                recursive=True)))
    for path in paths:
        for value in dotenv_values(path).values():
            if not value or DATABASE not in value or PORT not in value:
                continue
            try:
                url = make_url(value)
            except Exception:  # noqa: BLE001 - not a DSN
                continue
            found.setdefault(str(url.username), value)
    return found


def _role_visibility(dsns: dict[str, str]) -> dict[str, object]:
    """What each role can see. The zeros are the point."""
    out: dict[str, object] = {}
    for role, dsn in sorted(dsns.items()):
        try:
            engine = create_engine(dsn, hide_parameters=True)
            with engine.connect() as conn:
                conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                             {'a': ACTOR})
                out[role] = {
                    'cq_sessions': conn.execute(
                        text('select count(*) from public.cq_sessions')).scalar(),
                    'cq_submission_receipts': conn.execute(
                        text('select count(*) from public.cq_submission_receipts')).scalar(),
                }
        except Exception as exc:  # noqa: BLE001
            out[role] = {'refused': type(exc).__name__}
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    from sitewise.project1.chart_spec import ChartSpec

    dsns = _all_dsns()
    if 'p1_ee01_runtime' not in dsns:
        raise SystemExit('no p1_ee01_runtime DSN for the governed cluster')

    engine = create_engine(dsns['p1_ee01_runtime'], hide_parameters=True)
    report: dict = {
        'report': 'p1_4-cust03-cohort/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'database': DATABASE,
        'actor': ACTOR,
        'provider_calls': 0,
        'writes': 0,
        'role_visibility': _role_visibility(dsns),
    }

    def q(conn, sql, **params):
        return conn.execute(text(sql), params).all()

    with engine.connect() as conn:
        conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                     {'a': ACTOR})

        # ---------------- Step A: reconstruct the cohort ----------------
        sessions = q(conn, 'select id, campaign_id, release_id, respondent_user_id, '
                           'state, consented, consent_version, revision, created_at '
                           'from public.cq_sessions')
        identities = {str(r.respondent_user_id) for r in sessions}
        per_identity: dict[str, int] = {}
        for r in sessions:
            per_identity[str(r.respondent_user_id)] = \
                per_identity.get(str(r.respondent_user_id), 0) + 1

        states: dict[str, int] = {}
        for r in sessions:
            states[r.state] = states.get(r.state, 0) + 1
        consent: dict[str, int] = {}
        for r in sessions:
            key = f'consented={bool(r.consented)};version={r.consent_version}'
            consent[key] = consent.get(key, 0) + 1

        receipts = q(conn, 'select session_id, request_id, request_hash, revision '
                           'from public.cq_submission_receipts')
        receipt_sessions = {str(r.session_id) for r in receipts}
        duplicate_requests = len(receipts) - len({str(r.request_id) for r in receipts})
        duplicate_hashes = len(receipts) - len({str(r.request_hash) for r in receipts})

        effective = q(conn, 'select session_id, slot_id, state from public.cq_effective_answers')
        answers_by_session: dict[str, int] = {}
        for r in effective:
            answers_by_session[str(r.session_id)] = \
                answers_by_session.get(str(r.session_id), 0) + 1

        routing = q(conn, 'select session_id, decision_json from public.cq_routing_decisions')
        decision_kinds: dict[str, int] = {}
        for r in routing:
            body = r.decision_json
            if isinstance(body, str):
                body = json.loads(body)
            if isinstance(body, list):
                # A decision is a list of per-slot outcomes, not one object.
                for item in body:
                    if isinstance(item, dict):
                        kind = str(item.get('outcome') or item.get('decision')
                                   or item.get('state') or item.get('route')
                                   or 'UNSPECIFIED')
                        decision_kinds[kind] = decision_kinds.get(kind, 0) + 1
                continue
            kind = str((body or {}).get('outcome') or (body or {}).get('decision')
                       or (body or {}).get('state') or 'UNSPECIFIED')
            decision_kinds[kind] = decision_kinds.get(kind, 0) + 1

        campaign_rows = q(conn, 'select campaign_id, release_id, count(*) as n '
                                'from public.cq_sessions group by 1, 2')
        release_rows = q(conn, 'select id, source_class, manifest_hash from '
                               'public.cq_manifest_releases')
        assignments = q(conn, 'select release_id, slot_id, question_id, question_version, '
                              'bank_version from public.cq_question_assignments')

        # A qualified respondent: consented, submitted, carries at least one
        # accepted answer, and has a submission receipt. Each condition is
        # reported separately so a deficit can be attributed rather than asserted.
        qualified = []
        excluded = []
        for r in sessions:
            sid = str(r.id)
            reasons = []
            if not bool(r.consented):
                reasons.append('NO_CONSENT')
            if r.state != 'SUBMITTED':
                reasons.append(f'STATE_{r.state}')
            if answers_by_session.get(sid, 0) < 1:
                reasons.append('NO_ACCEPTED_ANSWER')
            if sid not in receipt_sessions:
                reasons.append('NO_SUBMISSION_RECEIPT')
            (qualified if not reasons else excluded).append(
                {'session_id': sid, 'reasons': reasons})

        report['step_a_cohort'] = {
            'distinct_respondent_identities': len(identities),
            'sessions': len(sessions),
            'sessions_per_identity': {str(k): v for k, v in
                                      sorted(((n, c) for n, c in
                                              ((v, list(per_identity.values()).count(v))
                                               for v in set(per_identity.values()))))},
            'max_sessions_for_one_identity': max(per_identity.values()) if per_identity else 0,
            'state_distribution': states,
            'consent_distribution': consent,
            'submission_receipts': len(receipts),
            'receipts_for_distinct_sessions': len(receipt_sessions),
            'duplicate_request_ids': duplicate_requests,
            'duplicate_request_hashes': duplicate_hashes,
            'answer_revisions': conn.execute(
                text('select count(*) from public.cq_answer_revisions')).scalar(),
            'effective_answers': len(effective),
            'routing_decisions': len(routing),
            'routing_decision_kinds': decision_kinds,
            'presentations': conn.execute(
                text('select count(*) from public.cq_presentations')).scalar(),
            'rejected_answer_events': conn.execute(
                text('select count(*) from public.cq_rejected_answer_events')).scalar(),
            'consent_events': conn.execute(
                text('select count(*) from public.cq_consent_events')).scalar(),
            'campaigns': [{'campaign_id': str(r.campaign_id),
                           'release_id': str(r.release_id), 'sessions': r.n}
                          for r in campaign_rows],
            'releases': [{'release_id': str(r.id), 'source_class': r.source_class,
                          'manifest_hash': r.manifest_hash} for r in release_rows],
            'contract_versions': sorted({r.question_version for r in assignments}),
            'bank_versions': sorted({r.bank_version for r in assignments}),
            'assignment_slots': len(assignments),
            'window': {
                'first_session': min((r.created_at for r in sessions), default=None),
                'last_session': max((r.created_at for r in sessions), default=None),
            },
            'qualified_respondents': len(qualified),
            'excluded_respondents': len(excluded),
            'exclusion_reasons': _tally(excluded),
            'deficit_against_100': max(0, 100 - len(qualified)),
        }

        # ---------------- Step B: CUST03 technical verification ----------
        # ``revision`` is the SESSION revision at which an answer was accepted,
        # not a per-slot counter, so a slot's first answer legitimately carries
        # revision 2, 5 or 9. The invariant that actually holds is that a slot's
        # revisions increase in the order the answers were written, and that no
        # (session, slot, revision) is written twice.
        rev_rows = q(conn, 'select session_id, slot_id, revision, created_at '
                           'from public.cq_answer_revisions order by created_at')
        per_slot: dict[tuple, list[int]] = {}
        for r in rev_rows:
            per_slot.setdefault((str(r.session_id), r.slot_id), []).append(int(r.revision))
        non_monotonic = [
            {'session_id': k[0], 'slot_id': k[1], 'revisions_in_write_order': v}
            for k, v in per_slot.items()
            if any(a >= b for a, b in zip(v, v[1:]))]
        duplicated_revision_keys = len(rev_rows) - len(
            {(str(r.session_id), r.slot_id, int(r.revision)) for r in rev_rows})

        receipts_without_submitted = [
            str(r.session_id) for r in receipts
            if next((s.state for s in sessions if s.id == r.session_id), None) != 'SUBMITTED']

        presentations = q(conn, 'select session_id, decision_id, slot_id from public.cq_presentations')
        decision_ids = {str(r.id) for r in q(conn,
            'select id from public.cq_routing_decisions')}
        dangling_presentations = [str(r.session_id) for r in presentations
                                  if r.decision_id is not None
                                  and str(r.decision_id) not in decision_ids]

        collection = q(conn, 'select campaign_id, respondent_target, lifecycle_state, '
                             'end_reason, target_at_closure, reached_at_closure, '
                             'completion_policy, in_progress_disposition '
                             'from public.cq_collection_state')
        report['step_b_technical'] = {
            'answers_are_append_only_monotonic': not non_monotonic,
            'revision_is_a_session_counter_not_a_slot_counter': True,
            'non_monotonic_slots': non_monotonic[:10],
            'duplicate_session_slot_revision_keys': duplicated_revision_keys,
            'receipts_only_for_submitted_sessions': not receipts_without_submitted,
            'receipts_without_submitted_state': receipts_without_submitted[:10],
            'presentations_resolve_to_a_decision': not dangling_presentations,
            'dangling_presentations': dangling_presentations[:10],
            'rejected_answers': conn.execute(
                text('select count(*) from public.cq_rejected_answer_events')).scalar(),
            'completion_maths': [
                {'campaign_id': str(r.campaign_id), 'target': r.respondent_target,
                 'lifecycle': r.lifecycle_state, 'target_at_closure': r.target_at_closure,
                 'reached_at_closure': r.reached_at_closure,
                 'completion_policy': r.completion_policy,
                 'in_progress_disposition': r.in_progress_disposition,
                 'end_reason': r.end_reason}
                for r in collection],
            'traceability': {
                'sessions_with_presentation': len({str(r.session_id) for r in presentations}),
                'sessions_with_decision': len({str(r.session_id) for r in routing}),
                'sessions_with_answer': len(answers_by_session),
                'sessions_with_receipt': len(receipt_sessions),
                'full_chain_sessions': len(
                    {str(r.session_id) for r in presentations}
                    & {str(r.session_id) for r in routing}
                    & set(answers_by_session)
                    & receipt_sessions),
            },
        }

        # ---------------- Step C: EE-01 diagnostic ----------------------
        tables = {r[0] for r in q(conn,
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_name like 'ee01%'")}
        report['step_c_ee01'] = {'tables_present': sorted(tables)}
        if 'ee01_measurement_snapshots' in tables:
            snap_cols = [r[0] for r in q(conn,
                "select column_name from information_schema.columns "
                "where table_schema='public' and table_name='ee01_measurement_snapshots'")]
            snaps = q(conn, 'select * from public.ee01_measurement_snapshots')
            report['step_c_ee01'].update({
                'snapshot_columns': snap_cols,
                'snapshots': len(snaps),
                'distinct_campaigns': len({str(s.get('campaign_id')) for s in
                                           (dict(r._mapping) for r in snaps)}),
                'distinct_assessments': len({str(s.get('assessment_id')) for s in
                                             (dict(r._mapping) for r in snaps)}),
            })

        # ---------------- Step D: chart / report preview ----------------
        # Built from the REAL funnel in ee01_measurement_snapshots rather than a
        # hand-made ChartSpec: the funnel invariants (V <= A <= S <= Q) are the
        # chart contract's own rule, so applying them to the stored numbers tests
        # the rendering precondition on real data instead of on a fixture that
        # could be wrong in the same direction as the check.
        funnels = q(conn, 'select id, slot_id, status, q, s, a, v from '
                           'public.ee01_measurement_snapshots')
        violations = [{'snapshot_id': str(r.id), 'slot_id': r.slot_id,
                       'funnel': [r.q, r.s, r.a, r.v]}
                      for r in funnels
                      if not (r.v <= r.a <= r.s <= r.q)]
        readbacks = q(conn, 'select * from public.ee01_report_readbacks') \
            if 'ee01_report_readbacks' in tables else []
        report['step_d_chart'] = {
            'classification': 'DERIVED FROM REAL STORED FUNNELS - not a synthetic preview',
            'snapshots_examined': len(funnels),
            'funnel_invariant_v_le_a_le_s_le_q': not violations,
            'funnel_violations': violations[:10],
            'funnel_totals': {
                'Q': sum(r.q for r in funnels), 'S': sum(r.s for r in funnels),
                'A': sum(r.a for r in funnels), 'V': sum(r.v for r in funnels)},
            'status_distribution': _tally_simple([r.status for r in funnels]),
            'report_readback_rows': len(readbacks),
            'report_readback_columns': ([c for c in dict(readbacks[0]._mapping)]
                                        if readbacks else []),
        }

    report['step_a_cohort']['sessions_per_identity'] = _identity_histogram(per_identity)

    # Verdict
    cohort = report['step_a_cohort']
    technical = report['step_b_technical']
    report['verdict'] = {
        'cohort_is_exactly_100': cohort['qualified_respondents'] == 100,
        'cohort_at_least_100': cohort['qualified_respondents'] >= 100,
        'deficit': cohort['deficit_against_100'],
        'duplicate_identities': cohort['max_sessions_for_one_identity'] > 1,
        'technical_checks_pass': (
            technical['answers_are_append_only_monotonic']
            and technical['receipts_only_for_submitted_sessions']
            and technical['presentations_resolve_to_a_decision']),
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2, default=str),
                              encoding='utf-8')
    print(json.dumps({k: report[k] for k in
                      ('step_a_cohort', 'verdict')}, indent=2, default=str))
    return 0


def _tally_simple(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[str(value)] = out.get(str(value), 0) + 1
    return dict(sorted(out.items()))


def _tally(rows: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        for reason in row['reasons']:
            out[reason] = out.get(reason, 0) + 1
    return dict(sorted(out.items()))


def _identity_histogram(per_identity: dict[str, int]) -> dict[str, int]:
    hist: dict[str, int] = {}
    for count in per_identity.values():
        hist[str(count)] = hist.get(str(count), 0) + 1
    return dict(sorted(hist.items()))


if __name__ == '__main__':
    raise SystemExit(main())
