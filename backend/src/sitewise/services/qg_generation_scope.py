"""Cumulative QG scope across automatic and manual recovery campaigns.

``qg_generation_status`` reads one campaign at a time. That is correct for a
campaign receipt but wrong for the owner's question: after a manual retry the
new campaign's ``requested_count`` is the retry size, not the original scope.
This module derives one scope from server-written campaign artifacts and
owner-bound authorization rows. It never trusts a client-side sum.

The original requested count comes from the first campaign in the scope. Saved
questions are distinct question-row ids proved by committed runs. Outstanding
slots are planned measurements whose authorization never produced a persisted
question; their current eligibility is the *latest* verdict for that
objective/purpose, so a superseded failure cannot authorize another dispatch.
"""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import bindparam, text

from sitewise.project1.contracts import WorkflowHeld
from sitewise.services.qg_recovery import (
    COMPLETE,
    RECOVERABLE,
    RECONCILE_FIRST,
    TERMINAL,
    classify,
)

INITIAL = 'INITIAL'
MANUAL_RECOVERY = 'MANUAL_RECOVERY'


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return None


def _verdict(outcome, reason, *, cloud_attempted):
    """Classify one slot without calling an unspent outcome an unknown outcome.

    A campaign refused before issuing any authorization has no provider outcome
    to reconcile. Consent that was refused because its descriptor changed is
    therefore an authorization defect the owner can correct, not an unknown paid
    dispatch. The governed preview/grant path still has to issue exact consent
    before the slot may be retried.
    """
    code = str(reason or '').strip()
    if (not cloud_attempted
            and code in ('QG_V7_EXECUTION_CONSENT_REQUIRED',
                         'QG_V7_EXECUTION_CONSENT_BINDING_MISMATCH')):
        return {
            'outcome': outcome or 'AUTHORIZATION_REFUSED',
            'reason': code,
            'category': 'AUTHORIZATION',
            'label': 'Authorization refused before dispatch',
            'disposition': RECOVERABLE,
            'recoverable': True,
            'feedback': None,
        }
    return classify(outcome or 'CANCELLED_OR_INTERRUPTED', reason)


def _campaign_slots(campaign, saved_by_auth):
    """The measurement slots a campaign planned, in stable slot order.

    Most campaigns carry their exact plan rows in ``plan.json``. A campaign that
    was refused before it created a run can end with requests in the summary
    but no result files; those slots still belong to the outstanding scope, so
    they are read from the summary's accounting rather than silently dropped.
    """
    results_by_auth = {
        str(r.get('authorization_id')): r for r in campaign['results']
    }
    ordinals = {}
    for request in campaign['plan'].get('requests', []) or []:
        auth_id = str(request.get('authorization_id') or '')
        result = results_by_auth.get(auth_id) or {}
        question_ids = set(saved_by_auth.get(auth_id, set()))
        measurement_plan = result.get('measurement_plan') or {}
        reason = result.get('reason') or result.get('persistence_error')
        if not reason and not result.get('cloud_attempted'):
            for round_report in reversed(campaign['summary'].get('rounds') or []):
                if round_report.get('refused_because'):
                    reason = round_report['refused_because']
                    break
        key = (str(request.get('objective_id') or ''),
               str(request.get('purpose') or ''))
        ordinal = int(request.get('ordinal') or ordinals.get(key, 0))
        ordinals[key] = ordinal + 1
        yield {
            'objective_id': key[0],
            'purpose': key[1],
            'ordinal': ordinal,
            'round': int(request.get('round') or result.get('round') or 0),
            'authorization_id': auth_id,
            'campaign_id': campaign['campaign_id'],
            'measurement_intent_id': str(
                request.get('measurement_intent_id')
                or measurement_plan.get('intent_id') or ''),
            'measurement_intent': str(
                measurement_plan.get('construct')
                or request.get('measurement_intent') or ''),
            'measurement_role': str(
                measurement_plan.get('measurement_role') or ''),
            'applicability': str(measurement_plan.get('applicability') or ''),
            'applicability_prerequisites': list(
                measurement_plan.get('applicability_prerequisites') or []),
            'evidence_tier': str(measurement_plan.get('evidence_tier') or ''),
            'persisted_question_ids': sorted(question_ids),
            'verdict': (_verdict('SUCCESSFULLY_PERSISTED', None,
                                 cloud_attempted=True)
                        if question_ids else
                        _verdict(result.get('validation_result'),
                                 reason,
                                 cloud_attempted=result.get('cloud_attempted') is True)),
        }
    if campaign['plan'].get('requests'):
        return
    # Artifact-only campaign: no authorization issue happened, but the summary
    # still records each requested slot and its terminal accounting category.
    fallback_reason = None
    for round_report in reversed(campaign['summary'].get('rounds') or []):
        if round_report.get('refused_because'):
            fallback_reason = round_report['refused_because']
            break
    for round_report in campaign['summary'].get('rounds') or []:
        outcomes = ((round_report.get('accounting') or {}).get('outcomes') or [])
        for outcome in outcomes:
            key = (str(outcome.get('objective_id') or ''),
                   str(outcome.get('purpose') or ''))
            ordinal = ordinals.get(key, 0)
            ordinals[key] = ordinal + 1
            auth_id = str(outcome.get('authorization_id') or '')
            question_ids = set(saved_by_auth.get(auth_id, set()))
            reason = outcome.get('reason') or fallback_reason
            yield {
                'objective_id': key[0],
                'purpose': key[1],
                'ordinal': ordinal,
                'round': int(round_report.get('round') or 0),
                'authorization_id': auth_id,
                'campaign_id': campaign['campaign_id'],
                'measurement_intent_id': '',
                'measurement_intent': '',
                'measurement_role': '',
                'applicability': '',
                'applicability_prerequisites': [],
                'evidence_tier': '',
                'persisted_question_ids': sorted(question_ids),
                'verdict': (_verdict('SUCCESSFULLY_PERSISTED', None,
                                     cloud_attempted=True)
                            if question_ids else
                            _verdict(outcome.get('outcome'), reason,
                                     cloud_attempted=False)),
            }


def slot_ordinals_from_scope(scope):
    """The ordinal queues a manual retry must address, per (objective, purpose).

    A retry is not a new measurement plan: it completes named slots of the
    parent scope. ``prepare_requests`` numbers ordinals from zero inside the
    campaign it is planning, so a retry for the tenth question of a ten-question
    scope produced ordinal 0 and ``assert_plan_matches_scope`` refused it — the
    retry could only ever address a shortfall that happened to be the leading
    ordinals. Passing this map into the planner makes the retry's descriptor the
    scope's descriptor, which is also what the granted consent rows carry.

    The queues are in the scope's own order, so the k-th request the planner
    makes for a given (objective, purpose) takes the k-th eligible ordinal for
    it. That is exactly the shape ``assert_plan_matches_scope`` requires: a
    valid retry plan is every eligible slot, in that order.
    """
    queues: dict[tuple[str, str], list[int]] = {}
    for slot in (scope or {}).get('eligible_slots') or []:
        queues.setdefault((slot['objective_id'], slot['purpose']), []).append(
            int(slot['ordinal']))
    return queues


def bind_recovery_slots(rows, slot_ordinals):
    """Address a planned retry onto the parent scope's slot numbers.

    ``rows`` are the planner's slot descriptors in plan order, and
    ``slot_ordinals`` is what :func:`slot_ordinals_from_scope` returned. The k-th
    row for a given ``(objective_id, purpose)`` takes the k-th eligible ordinal
    for that pair, so the plan describes exactly the slots the scope owns rather
    than a fresh 0..n-1 enumeration of this campaign's own plan.

    Numbering from zero was not a cosmetic difference: a retry for the tenth
    question of a ten-question scope presented ordinal 0, and
    :func:`assert_plan_matches_scope` refused it as ``QG_RECOVERY_SCOPE_MISMATCH``.
    A retry could therefore only ever address a shortfall that happened to be
    the leading ordinals.

    Running past a queue means the plan asks for more slots than the scope has.
    That is the widening the exactness check exists to refuse, so it is refused
    here, before a slot descriptor is minted.
    """
    taken: dict[tuple[str, str], int] = {}
    rebound = []
    for row in rows:
        key = (str(row.get('objective_id') or ''), str(row.get('purpose') or ''))
        queue = slot_ordinals.get(key) or []
        index = taken.get(key, 0)
        if index >= len(queue):
            raise WorkflowHeld('QG_RECOVERY_SCOPE_MISMATCH')
        taken[key] = index + 1
        rebound.append({**row, 'ordinal': queue[index]})
    return rebound


def rebind_requests(requests, slot_ordinals):
    """Apply :func:`bind_recovery_slots` to a planner's ``(source, prov, info)``.

    ``None`` or an empty map leaves the plan exactly as the planner built it.
    ``None`` is the initial-generation case: a first campaign numbers its own
    slots from zero and nothing about that path moves. An empty map means the
    assessment has no readable scope at all, which
    :func:`assert_plan_matches_scope` already refuses with its own, more specific
    code (``QG_RECOVERY_SCOPE_CAMPAIGN_NOT_FOUND``) -- raising here instead would
    replace a precise refusal with a generic one.
    """
    if not slot_ordinals:
        return requests
    rebound = bind_recovery_slots([info for _source, _prov, info in requests],
                                  slot_ordinals)
    return [(source, prov, info)
            for (source, prov, _original), info in zip(requests, rebound)]


def assert_plan_matches_scope(scope, requests, recovery_of_campaign_id):
    """Refuse a retry that does not describe the server's eligible slots.

    The client may render the scope, but it may not widen, reorder or relabel
    it. Preview, consent and dispatch all call this with the plan derived from
    the same request, so the descriptor the owner grants is the descriptor the
    generator spends.
    """
    campaign = str(recovery_of_campaign_id or '')
    if not scope or not campaign:
        raise WorkflowHeld('QG_RECOVERY_SCOPE_CAMPAIGN_NOT_FOUND')
    if campaign not in scope.get('campaign_ids', []):
        raise WorkflowHeld('QG_RECOVERY_SCOPE_BINDING_MISMATCH')
    expected = [(s['objective_id'], s['purpose'], int(s['ordinal']))
                for s in scope.get('eligible_slots', [])]
    actual = [(str(info.get('objective_id') or ''),
               str(info.get('purpose') or ''),
               int(info.get('ordinal') or 0))
              for info in requests]
    if not expected or actual != expected:
        raise WorkflowHeld('QG_RECOVERY_SCOPE_MISMATCH')


def _campaigns(root: Path, rows, confirmation_id, context_id):
    """Server-written campaigns whose authorization ids belong to this binding."""
    authorized = {str(r['authorization_id']) for r in rows}
    if not root.exists() or not authorized:
        return []
    issued = {str(r['authorization_id']): r['issued_at'] for r in rows}
    campaigns = []
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        summary = _load(folder / 'summary.json')
        plan = _load(folder / 'plan.json')
        if not summary and not plan:
            continue
        results = [r for r in (_load(p) for p in folder.glob('*/result.json')) if r]
        requests = (plan or {}).get('requests', []) or []
        ids = {str(r.get('authorization_id')) for r in results + requests}
        ids.discard('None')
        # A campaign refused before it issued authorizations has no ids. It is
        # still part of the scope when its own summary records requested slots;
        # otherwise an unrelated artifact could enter the cumulative account.
        summary_outcomes = any(
            ((r.get('accounting') or {}).get('outcomes'))
            for r in (summary or {}).get('rounds') or []
            if isinstance(r, dict)
        )
        if ids:
            if not ids <= authorized:
                continue
        elif not summary_outcomes:
            continue
        plan_confirmation = str((plan or {}).get('confirmation_id')
                                or (summary or {}).get('confirmation_id') or '')
        plan_context = str((plan or {}).get('context_id')
                           or (summary or {}).get('context_id') or '')
        if confirmation_id and plan_confirmation and plan_confirmation != str(confirmation_id):
            continue
        if context_id and plan_context and plan_context != str(context_id):
            continue
        recovery_of = str((summary or {}).get('recovery_of_campaign_id') or '')
        fallback = recovery_of or folder.name
        scope_id = str((summary or {}).get('scope_id')
                       or (plan or {}).get('scope_id') or fallback)
        campaigns.append({
            'campaign_id': folder.name,
            'summary': summary or {},
            'plan': plan or {},
            'results': results,
            'ids': ids,
            'kind': MANUAL_RECOVERY if recovery_of else INITIAL,
            'scope_id': scope_id,
            'created_at': folder.stat().st_mtime,
            'issued_at': min((issued.get(i) for i in ids if issued.get(i) is not None),
                             default=None),
        })
    campaigns.sort(key=lambda c: (c['issued_at'] is None,
                                  c['issued_at'] or c['created_at']))
    return campaigns


def _superseded_predicate(conn) -> str:
    """SQL fragment that excludes a question a recorded revision supersedes.

    ``superseded_by_question_id`` is not a column on ``m2_qg_v7_questions``; it
    is a *derived annotation* that ``live_question_revision.annotate`` adds from
    the append-only lineage table (``parent_question_id`` -> ``child_question_id``).
    Selecting it directly raised ``UndefinedColumn`` and took the whole
    generation-status read down with it. The lineage table is additive, so an
    older deployment without it simply has nothing superseded.
    """
    from sitewise.services.live_question_revision import adopted
    if not adopted(conn):
        return ''
    # The corrected child row shares its parent's run, so excluding only the
    # parent keeps exactly one current version per persisted question.
    return ('AND NOT EXISTS (SELECT 1 FROM public.m2_qg_live_question_revisions l'
            ' WHERE l.parent_question_id = q.question_row_id)')


def _persisted_by_authorization(conn, campaigns):
    ids = sorted({i for c in campaigns for i in c['ids']})
    if not ids:
        return {}
    statement = text(f"""
        SELECT r.qg_authorization_id AS authorization_id,
               q.question_row_id AS question_id
          FROM public.m2_qg_v7_runs r
          JOIN public.m2_qg_v7_questions q ON q.run_id = r.run_id
         WHERE r.qg_authorization_id IN :ids
           {_superseded_predicate(conn)}
    """).bindparams(bindparam('ids', expanding=True))
    result = {}
    for row in conn.execute(statement, {'ids': ids}).mappings().all():
        result.setdefault(str(row['authorization_id']), set()).add(
            str(row['question_id']))
    return result


def compute(campaigns, *, persisted_by_authorization=None,
            acknowledged_authorizations=None):
    """Derive one cumulative scope. Pure over its arguments; safe to unit test."""
    if not campaigns:
        return None
    saved_by_auth = persisted_by_authorization or {}
    latest_campaign = campaigns[-1]['campaign_id']
    groups = {}
    for campaign in campaigns:
        groups.setdefault(campaign['scope_id'], []).append(campaign)
    active_scope = next(
        (sid for sid, members in groups.items()
         if any(m['campaign_id'] == latest_campaign for m in members)),
        campaigns[-1]['scope_id'],
    )
    members = groups[active_scope]
    initial = members[0]
    original = int((initial['summary'].get('requested_count')
                    or initial['plan'].get('requested_count') or 0))
    slots = []
    saved_ids = set()
    dispatches = 0
    for campaign_order, campaign in enumerate(members):
        for slot in _campaign_slots(campaign, saved_by_auth):
            saved_ids.update(slot['persisted_question_ids'])
            slots.append({**slot, 'campaign_order': campaign_order})
        dispatches += sum(1 for r in campaign['results'] if r.get('cloud_attempted'))
    saved_keys = {
        (slot['objective_id'], slot['purpose'], slot['ordinal'])
        for slot in slots if slot['persisted_question_ids']
    }
    # The measurement slot is (objective, purpose, ordinal), not just the
    # objective. Ten questions for one objective are ten separately consented
    # slots, so collapsing them would make a ten-question shortfall look like
    # one recoverable objective.
    latest_by_slot = {}
    for slot in slots:
        key = (slot['objective_id'], slot['purpose'], slot['ordinal'])
        if not key[0] or key in saved_keys:
            continue
        order = (slot['campaign_order'], slot['round'], slot['ordinal'])
        previous = latest_by_slot.get(key)
        if previous is None or order > previous['_order']:
            latest_by_slot[key] = {**slot, '_order': order}
    outstanding_slots = [
        {k: v for k, v in slot.items() if k != '_order'}
        for slot in latest_by_slot.values()
    ]
    outstanding_slots.sort(key=lambda s: (s['objective_id'], s['purpose'],
                                          s['ordinal']))
    outstanding_count = max(0, original - len(saved_ids))
    # An acknowledged unknown outcome is no longer a reason to refuse. The owner
    # has stated that the output is unavailable and that its consumed authority
    # stays consumed, so the slot becomes a legitimate target for a new
    # dispatch — which is what makes a timeout recoverable instead of terminal.
    # Nothing is rewritten: the receipt keeps its unknown outcome and the
    # reservation keeps its place in the dispatch accounting. Only the *current*
    # eligibility of the slot changes, and only for the exact authorization the
    # acknowledgement named.
    acknowledged = {str(a) for a in (acknowledged_authorizations or ())}
    if acknowledged:
        for slot in outstanding_slots:
            if (str(slot.get('authorization_id') or '') in acknowledged
                    and slot['verdict']['disposition'] == RECONCILE_FIRST):
                slot['verdict'] = {**slot['verdict'],
                    'disposition': RECOVERABLE, 'recoverable': True,
                    'category': 'ACKNOWLEDGED_UNAVAILABLE_OUTPUT',
                    'label': ('Previous dispatch abandoned by the owner: its output '
                              'is unavailable and its consumed authority is retained')}
    recoverable = [s for s in outstanding_slots
                   if s['verdict']['disposition'] == RECOVERABLE]
    unknown = [s for s in outstanding_slots
               if s['verdict']['disposition'] == RECONCILE_FIRST]
    blocked = [s for s in outstanding_slots
               if s['verdict']['disposition'] == TERMINAL]
    # A cumulative shortfall can exceed the number of identifiable slots only
    # when an older campaign's artifact is incomplete. Those slots are not
    # evidence for another dispatch, so they are reported as blocked rather
    # than silently becoming recoverable.
    unattributed = max(0, outstanding_count - len(recoverable)
                       - len(unknown) - len(blocked))
    eligible_slots = recoverable[:outstanding_count]
    return {
        'scope_id': active_scope,
        'active_campaign_id': latest_campaign,
        'initial_campaign_id': initial['campaign_id'],
        'campaign_ids': [c['campaign_id'] for c in members],
        'campaign_kind': MANUAL_RECOVERY if any(
            c['kind'] == MANUAL_RECOVERY for c in members) else INITIAL,
        'manual_recovery_campaigns': sum(
            1 for c in members if c['kind'] == MANUAL_RECOVERY),
        'original_requested': original,
        'persisted_unique': len(saved_ids),
        'persisted_question_ids': sorted(saved_ids),
        'outstanding': outstanding_count,
        'eligible': len(eligible_slots),
        'blocked': len(blocked) + unattributed,
        'unknown': len(unknown),
        'terminal': len(blocked),
        'unattributed': unattributed,
        'percent': (min(100, round(100 * len(saved_ids) / original))
                    if original else 0),
        'eligible_slots': [{
            'objective_id': s['objective_id'],
            'purpose': s['purpose'],
            'ordinal': s['ordinal'],
            'measurement_intent_id': s['measurement_intent_id'],
            'measurement_intent': s['measurement_intent'],
            'measurement_role': s['measurement_role'],
            'applicability': s['applicability'],
            'applicability_prerequisites': s['applicability_prerequisites'],
            'evidence_tier': s['evidence_tier'],
            'reason': s['verdict'].get('reason'),
            'category': s['verdict'].get('category'),
            'label': s['verdict'].get('label'),
        } for s in eligible_slots],
        'outstanding_slots': [{
            'objective_id': s['objective_id'],
            'purpose': s['purpose'],
            'ordinal': s['ordinal'],
            'disposition': s['verdict']['disposition'],
            'category': s['verdict'].get('category'),
            'label': s['verdict'].get('label'),
            'reason': s['verdict'].get('reason'),
            'campaign_id': s['campaign_id'],
        } for s in outstanding_slots],
        'automatic_recovery_rounds': int(
            initial['summary'].get('maximum_recovery_rounds')
            or initial['plan'].get('maximum_recovery_rounds') or 0),
        'recovery_rounds_used': max(
            0, len(initial['summary'].get('rounds') or []) - 1),
        'total_provider_dispatches': dispatches,
        'outcome': COMPLETE if outstanding_count == 0 else (
            'PARTIAL' if saved_ids else 'NONE'),
    }


def read(conn, *, actor_id, assessment_id, confirmation_id, context_id, rows,
         acknowledged_authorizations=None):
    """Read-only scope derivation for the current owner/revision/context."""
    root = (Path(__file__).resolve().parents[3] / 'var' / 'legacy_qg_individual'
            / str(assessment_id))
    campaigns = _campaigns(root, rows, confirmation_id, context_id)
    if not campaigns:
        return None
    return compute(campaigns,
                   persisted_by_authorization=_persisted_by_authorization(
                       conn, campaigns),
                   acknowledged_authorizations=acknowledged_authorizations)


def _root(assessment_id) -> Path:
    return (Path(__file__).resolve().parents[3] / 'var' / 'legacy_qg_individual'
            / str(assessment_id))


def _assessment_authorizations(conn, *, actor_id, assessment_id):
    """Every owner-issued QG authorization for this assessment.

    The generation scope is a property of the assessment's campaign history, not
    of one confirmation binding: a full regeneration reuses the same
    ``confirmation_id`` and ``assessment_revision``, so only the campaign can
    tell attempt *n* from attempt *n+1*.
    """
    return conn.execute(text("""
        SELECT authorization_id, issued_at
          FROM public.m2_qg_authorizations
         WHERE assessment_id = :a AND issued_by = :u
         ORDER BY issued_at, authorization_id
    """), {'a': str(assessment_id), 'u': str(actor_id)}).mappings().all()


def _has_persisted_questions(conn, *, assessment_id, authorization_ids):
    if not authorization_ids:
        return False
    statement = text("""
        SELECT 1
          FROM public.m2_qg_v7_questions q
          JOIN public.m2_qg_v7_runs r ON r.run_id = q.run_id
         WHERE q.assessment_id = :a AND r.qg_authorization_id IN :ids
         LIMIT 1
    """).bindparams(bindparam('ids', expanding=True))
    return conn.execute(statement, {'a': str(assessment_id),
                                    'ids': list(authorization_ids)}).first() is not None


def active_generation(conn, *, actor_id, assessment_id):
    """The one active generation scope, or ``None`` when none is recorded.

    ``None`` means the assessment has no campaign artifacts at all (a synthetic
    or pre-campaign assessment). Callers must then leave their query unscoped
    rather than treat every question as historical.

    A full regeneration opens its own campaign, so its ``scope_id`` differs from
    every earlier one and the newest campaign group *is* the active generation.
    A targeted retry joins the parent's ``scope_id`` and therefore keeps the
    questions it did not ask for.

    A campaign that persisted no question did not establish a generation: an
    attempt that was refused, failed or is still running must not retroactively
    erase the questions of the generation before it. Only a group that actually
    produced questions can supersede an earlier one.
    """
    root = _root(assessment_id)
    if not root.is_dir():
        return None
    rows = _assessment_authorizations(conn, actor_id=actor_id,
                                      assessment_id=assessment_id)
    campaigns = _campaigns(root, rows, None, None)
    if not campaigns:
        return None
    order = {c['campaign_id']: index for index, c in enumerate(campaigns)}
    groups: dict[str, list] = {}
    for campaign in campaigns:
        groups.setdefault(campaign['scope_id'], []).append(campaign)
    ordered = sorted(groups.items(),
                     key=lambda item: max(order[m['campaign_id']] for m in item[1]),
                     reverse=True)
    chosen = None
    for scope_id, members in ordered:
        ids = sorted({i for m in members for i in m['ids']})
        if _has_persisted_questions(conn, assessment_id=assessment_id,
                                    authorization_ids=ids):
            chosen = (scope_id, members, ids)
            break
    if chosen is None:
        scope_id, members = ordered[0]
        chosen = (scope_id, members, sorted({i for m in members for i in m['ids']}))
    scope_id, members, ids = chosen
    return {'scope_id': scope_id,
            'active_campaign_id': members[-1]['campaign_id'],
            'campaign_ids': [m['campaign_id'] for m in members],
            'authorization_ids': ids,
            'campaign_kind': MANUAL_RECOVERY if any(
                m['kind'] == MANUAL_RECOVERY for m in members) else INITIAL,
            'manual_recovery_campaigns': sum(
                1 for m in members if m['kind'] == MANUAL_RECOVERY)}


def active_question_ids(conn, *, actor_id, assessment_id):
    """Question-row ids that belong to the active generation, or ``None``.

    ``None`` propagates "this assessment has no generation history", which every
    caller must interpret as "do not filter". An empty set is a real answer: the
    new campaign exists but has persisted nothing yet.
    """
    scope = active_generation(conn, actor_id=actor_id, assessment_id=assessment_id)
    if scope is None:
        return None
    ids = scope['authorization_ids']
    if not ids:
        return set()
    statement = text("""
        SELECT q.question_row_id AS question_id
          FROM public.m2_qg_v7_questions q
          JOIN public.m2_qg_v7_runs r ON r.run_id = q.run_id
         WHERE q.assessment_id = :a
           AND (r.qg_authorization_id IN :ids OR r.qg_authorization_id IS NULL)
    """).bindparams(bindparam('ids', expanding=True))
    return {str(row['question_id'])
            for row in conn.execute(statement, {'a': str(assessment_id),
                                                'ids': ids}).mappings().all()}


__all__ = ['INITIAL', 'MANUAL_RECOVERY', 'active_generation', 'active_question_ids',
           'assert_plan_matches_scope', 'bind_recovery_slots', 'compute', 'read',
           'rebind_requests', 'slot_ordinals_from_scope']
