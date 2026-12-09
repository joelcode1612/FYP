"""Bounded automatic shortfall recovery for the active Stage 4 QG generator.

Why this module exists
----------------------
The active generator (``legacy_qg_generation.generate``) plans one provider call
per requested question, runs them concurrently, and then stops. A shortfall is
reported honestly and nothing is done about it, so an owner who asked for ten
questions and received seven has to press the button again — which spends a
fresh consent, produces a new campaign and leaves the first campaign's shortfall
as history.

This module supplies the two decisions that a bounded recovery needs, and
nothing else:

* **What is worth asking again.** Not every unsuccessful request is a failure of
  the model. A duplicate rejection, a malformed response and a rate limit are
  all worth another dispatch; a missing exact offer, an ineligible objective and
  a rejected credentials set are not, and asking again spends money to learn the
  same answer. :func:`classify` makes that call once, in one place, so the
  generator and the owner-facing report cannot disagree about it.
* **Whether another dispatch is still authorized.** :class:`Budget` holds the
  ceilings the owner consented to — provider calls and total tokens — and refuses
  a dispatch that would cross either one.

What this module deliberately does not do
-----------------------------------------
It does not dispatch, persist, route or decide applicability. It reads the
outcome vocabulary the campaign accounting already produces and returns a
verdict; the caller owns execution. That keeps the recovery rule testable
without a database, a provider or a paid call.

The one rule that is not negotiable
-----------------------------------
``Remaining = MAX(0, Requested - Successfully Persisted)``. A question that was
generated but withheld by validation is not a question, and a question that was
already in the pool is not a new one. Recovery asks only for the difference, so
the system can never persist more unique questions than were requested.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from threading import RLock

#: Automatic rounds *after* the initial round. One initial + two recovery rounds
#: is the proposed default: enough to ride out a transient provider fault and a
#: correctable formatting error, short enough that a systemic problem is
#: reported rather than retried indefinitely.
MAX_RECOVERY_ROUNDS = 2

# -- dispositions -----------------------------------------------------------

#: The slot produced a persisted, unique question.
COMPLETE = 'COMPLETE'
#: Another dispatch for this slot could still produce a question.
RECOVERABLE = 'RECOVERABLE'
#: Another dispatch cannot change the answer: the blocker is the stimulus, the
#: objective, the credentials or the authorization, not the model's attempt.
TERMINAL = 'TERMINAL'
#: The outcome of the previous dispatch is unknown. Another dispatch must not be
#: authorized until the existing one is reconciled against persisted runs.
RECONCILE_FIRST = 'RECONCILE_FIRST'

# -- provider codes ---------------------------------------------------------

#: A transient condition at the provider. The same request may succeed later.
_TRANSIENT_PROVIDER = frozenset({
    'PROVIDER_RATE_LIMITED',
    'PROVIDER_TEMPORARILY_UNAVAILABLE',
    'PROVIDER_HTTP_REJECTED',
})

#: The dispatch may or may not have been executed. Retrying without
#: reconciliation could pay twice for one question.
_UNKNOWN_PROVIDER_OUTCOME = frozenset({
    'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',
    'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN',
    'PROVIDER_TIMEOUT',
})

#: The model answered, but not in a shape the contract accepts. These are
#: correctable: the recovery call carries the validator's own reason so the next
#: attempt knows what was wrong.
_CORRECTABLE_VALIDATION = frozenset({
    'QG_FIXED_OPTION_SCHEMA_INVALID',
    'QG_MEASUREMENT_CONTEXT_REQUIRED',
    'QG_REFERENCE_PERIOD_REQUIRED',
    'QG_INTERPRETATION_REQUIRED',
    'QG_RESPONSE_CODING_DRIFT',
    'QG_OPTION_ORDER_INVALID',
    'QG_SELECTION_CONSTRAINT_INVALID',
    'QG_BINARY_OPTION_COUNT_INVALID',
    'QG_RANGE_UNIT_REQUIRED',
    'QG_RANGE_INVALID',
    'QG_RANGE_OVERLAP',
    'QG_RANGE_GAP_OR_DOUBLE_COVERED_BOUNDARY',
    'QG_RANGE_LABEL_BOUNDARY_MISMATCH',
    'QG_RANGE_METADATA_UNEXPECTED',
    'QG_RESPONSE_EMPTY',
    'QG_RESPONSE_CODE_UNKNOWN',
    'QG_RESPONSE_DUPLICATE_CODE',
    'QG_RESPONSE_CARDINALITY',
    'QG_RESPONSE_EXCLUSIVE_VIOLATED',
    'QG_FREE_TEXT_REQUESTED',
    'QG_OPTION_REQUIRES_FREE_TEXT',
    'QG_DOUBLE_BARRELLED_WORDING',
    'QG_UNDECLARED_FULFILMENT_MODE',
    'LEGACY_POOL_DENOMINATOR_MAPPING_REQUIRED',
    'PROVIDER_SCHEMA_MISMATCH',
    'PROVIDER_INVALID_STRUCTURED_RESPONSE',
    'PROVIDER_NON_JSON_CONTENT',
    'PROVIDER_INCOMPLETE_RESPONSE',
    'PROVIDER_INVALID_ENVELOPE',
    'PROVIDER_UNEXPECTED_ACTION',
})

#: Answers that cannot be fixed by asking again. Each one names something the
#: owner must change — the declaration, the objective set or the credentials.
_TERMINAL_CODES = frozenset({
    # stimulus / eligibility
    'MISSING_EXACT_OFFER_TERMS',
    'SERVICE_MODEL_CONFLICT',
    'ADDITIONAL_OBJECTIVE_NOT_AUTHORIZED',
    'ADDITIONAL_OBJECTIVE_MEASUREMENT_NOT_READY',
    'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE',
    'QG_OBJECTIVE_NOT_MEASURABLE',
    'QG_ABSTENTION_CONTAINS_MEASUREMENT',
    'QG_FIXED_MEASUREMENT_REQUIRED',
    'QG_APPROVED_OBJECTIVE_REQUIRED',
    'QG_POPULATION_NOT_DECLARED',
    'QG_POPULATION_AUTHORITY_MISMATCH',
    'QG_FIXED_OPTION_MISMATCH',
    'QG_ROUTING_TARGET_UNVERIFIED',
    'QG_CONTEXT_HASH_INVALID',
    # provider / authorization
    'PROVIDER_CREDENTIALS_REJECTED',
    'PROVIDER_PAYMENT_REQUIRED',
    'PROVIDER_NOT_CONFIGURED',
    'PROVIDER_MODEL_MISMATCH',
    'PROVIDER_INPUT_TOO_LARGE',
    'PROVIDER_RESPONSE_TOO_LARGE',
    'PROVIDER_MAX_TOKENS_EXCEEDS_CEILING',
    'QG_V7_EXECUTION_CONSENT_REQUIRED',
    'QG_V7_EXECUTION_CONSENT_NOT_VALID',
    'QG_CONSENT_ALREADY_CONSUMED',
    'QG_AUTHORIZATION_CONSUMED',
    'QG_V7_EXECUTION_CONSENT_BINDING_MISMATCH',
    'QG_EXECUTION_BUDGET_EXHAUSTED',
    'LEGACY_QG_OUTPUT_LIMIT_NOT_SUPPORTED',
})

#: Duplicates are their own case: the measurement already exists, so the *same*
#: intent cannot yield a new question — but a different intent might.
_DUPLICATE_CODES = frozenset({
    'QG_DUPLICATE_EXISTING_QUESTION',
    'QG_DUPLICATE_MEASUREMENT',
})

#: Human-readable category labels. These are the strings the Stage 4 panel
#: groups by, so they are stable identifiers rather than sentences.
CATEGORY_LABELS = {
    'TRANSIENT_PROVIDER': 'Provider was temporarily unavailable',
    'UNKNOWN_OUTCOME': 'Execution outcome unknown — reconcile first',
    'CORRECTABLE_VALIDATION': 'Response did not meet the measurement contract',
    'DUPLICATE': 'Measurement already exists',
    'STIMULUS_HELD': 'Required business information is missing',
    'OBJECTIVE_HELD': 'Objective is not eligible for generation',
    'PROVIDER_ACCOUNT': 'The provider account cannot be charged for this model',
    'AUTHORIZATION': 'Execution is not authorized',
    'BUDGET': 'Execution budget exhausted',
    'PERSISTENCE': 'Question could not be stored',
    'ABSTAINED': 'Model declined to measure this construct',
    'UNKNOWN': 'Unclassified failure',
}


def classify(outcome: str, reason: str | None = None) -> dict:
    """Verdict for one requested slot.

    ``outcome`` is a campaign-accounting category (``SUCCESSFULLY_PERSISTED``,
    ``DUPLICATE_REJECTED``, ``PROVIDER_EXECUTION_FAILED`` …) and ``reason`` is
    the code the failure carried. The pair is what the accounting already
    records, so no new instrumentation is needed to classify a run.
    """
    code = (reason or '').strip()
    category = 'UNKNOWN'
    disposition = TERMINAL
    feedback: str | None = None

    if outcome == 'SUCCESSFULLY_PERSISTED':
        return {'outcome': outcome, 'reason': code or None, 'category': 'COMPLETE',
                'label': 'Question generated and saved', 'disposition': COMPLETE,
                'recoverable': False, 'feedback': None}

    if outcome == 'PERSISTENCE_FAILED':
        # The question may exist in a half-written run. Reconciling is a read;
        # dispatching again is a payment. Read first.
        return {'outcome': outcome, 'reason': code or None, 'category': 'PERSISTENCE',
                'label': CATEGORY_LABELS['PERSISTENCE'], 'disposition': RECONCILE_FIRST,
                'recoverable': False, 'feedback': None}

    if outcome == 'CANCELLED_OR_INTERRUPTED':
        return {'outcome': outcome, 'reason': code or None, 'category': 'UNKNOWN_OUTCOME',
                'label': CATEGORY_LABELS['UNKNOWN_OUTCOME'], 'disposition': RECONCILE_FIRST,
                'recoverable': False, 'feedback': None}

    # Abstention is a scientific verdict, not a failed attempt. It is decided by
    # the outcome, not by the code, because the abstention codes also appear in
    # the terminal set and a code-first lookup would file a deliberate "not
    # measurable" answer as a missing stimulus.
    if outcome == 'ABSTAINED':
        return {'outcome': outcome, 'reason': code or None, 'category': 'ABSTAINED',
                'label': CATEGORY_LABELS['ABSTAINED'], 'disposition': TERMINAL,
                'recoverable': False, 'feedback': None}

    # The question exists, so nothing new can be produced for this slot. Checked
    # before the duplicate-code branch: the code says "duplicate", but there is
    # no open purpose left to ask for.
    if outcome == 'ALREADY_EXISTED':
        return {'outcome': outcome, 'reason': code or None, 'category': 'DUPLICATE',
                'label': CATEGORY_LABELS['DUPLICATE'], 'disposition': TERMINAL,
                'recoverable': False, 'feedback': None}

    if code in _UNKNOWN_PROVIDER_OUTCOME:
        return {'outcome': outcome, 'reason': code, 'category': 'UNKNOWN_OUTCOME',
                'label': CATEGORY_LABELS['UNKNOWN_OUTCOME'], 'disposition': RECONCILE_FIRST,
                'recoverable': False, 'feedback': None}

    if code in _TRANSIENT_PROVIDER:
        return {'outcome': outcome, 'reason': code, 'category': 'TRANSIENT_PROVIDER',
                'label': CATEGORY_LABELS['TRANSIENT_PROVIDER'], 'disposition': RECOVERABLE,
                'recoverable': True, 'feedback': None}

    if code in _DUPLICATE_CODES:
        # A different measurement purpose may still be open; the caller decides
        # whether one remains before spending a call on it.
        return {'outcome': outcome, 'reason': code, 'category': 'DUPLICATE',
                'label': CATEGORY_LABELS['DUPLICATE'], 'disposition': RECOVERABLE,
                'recoverable': True,
                'feedback': ('A previous item already measures this construct. Produce a '
                             'distinct measurement within the same purpose, or use the other '
                             'authorized purpose. Do not paraphrase the existing item.')}

    if code in _CORRECTABLE_VALIDATION:
        return {'outcome': outcome, 'reason': code, 'category': 'CORRECTABLE_VALIDATION',
                'label': CATEGORY_LABELS['CORRECTABLE_VALIDATION'], 'disposition': RECOVERABLE,
                'recoverable': True, 'feedback': _validation_feedback(code)}

    if code in _TERMINAL_CODES:
        category = _terminal_category(code)
        return {'outcome': outcome, 'reason': code, 'category': category,
                'label': CATEGORY_LABELS.get(category, CATEGORY_LABELS['UNKNOWN']),
                'disposition': TERMINAL, 'recoverable': False, 'feedback': None}

    if outcome == 'HELD_BEFORE_DISPATCH':
        category = ('OBJECTIVE_HELD' if 'OBJECTIVE' in code or 'ADDITIONAL' in code
                    else 'STIMULUS_HELD')
        return {'outcome': outcome, 'reason': code or None, 'category': category,
                'label': CATEGORY_LABELS[category], 'disposition': TERMINAL,
                'recoverable': False, 'feedback': None}

    if outcome in ('VALIDATION_REJECTED', 'PROVIDER_EXECUTION_FAILED'):
        # An unlisted code under a known failure family: recoverable only when
        # the provider produced something and the contract refused it.
        recoverable = outcome == 'VALIDATION_REJECTED'
        return {'outcome': outcome, 'reason': code or None,
                'category': 'CORRECTABLE_VALIDATION' if recoverable else 'UNKNOWN',
                'label': (CATEGORY_LABELS['CORRECTABLE_VALIDATION'] if recoverable
                          else CATEGORY_LABELS['UNKNOWN']),
                'disposition': RECOVERABLE if recoverable else TERMINAL,
                'recoverable': recoverable,
                'feedback': ('The previous response was rejected by the measurement '
                             'contract. Correct the stated reason and return a complete '
                             'fixed-measurement candidate.') if recoverable else None}

    return {'outcome': outcome, 'reason': code or None, 'category': 'UNKNOWN',
            'label': CATEGORY_LABELS['UNKNOWN'], 'disposition': TERMINAL,
            'recoverable': False, 'feedback': None}


def _terminal_category(code: str) -> str:
    # Billing is separated from the other provider refusals: "the account has
    # no plan or balance" is acted on in a different place from "the key is
    # wrong" or "the request is too large".
    if code == 'PROVIDER_PAYMENT_REQUIRED':
        return 'PROVIDER_ACCOUNT'
    if code.startswith('PROVIDER_'):
        return 'AUTHORIZATION'
    if 'CONSENT' in code or 'AUTHORIZATION' in code:
        return 'AUTHORIZATION'
    if 'BUDGET' in code:
        return 'BUDGET'
    if 'OBJECTIVE' in code or 'ADDITIONAL' in code:
        return 'OBJECTIVE_HELD'
    return 'STIMULUS_HELD'


def _validation_feedback(code: str) -> str:
    """Turn the validator's code into an instruction the next call can act on."""
    return {
        'QG_REFERENCE_PERIOD_REQUIRED': (
            'The previous attempt omitted the reference period this construct needs. '
            'State the period explicitly in the question stem.'),
        'QG_MEASUREMENT_CONTEXT_REQUIRED': (
            'The previous attempt did not state the measurement context. Name the '
            'construct and population in the measurement block.'),
        'QG_INTERPRETATION_REQUIRED': (
            'The previous attempt omitted the interpretation. State how the answers '
            'may and may not be read.'),
        'QG_RESPONSE_CARDINALITY': (
            'The previous attempt declared a selection constraint its options do not '
            'satisfy. Make min/max selections consistent with the option set.'),
        'QG_RESPONSE_EXCLUSIVE_VIOLATED': (
            'The previous attempt marked exclusive options that can be selected with '
            'others. Keep exclusive codes exclusive.'),
        'QG_SELECTION_CONSTRAINT_INVALID': (
            'The previous attempt declared an impossible selection constraint. Use a '
            'range the option count supports.'),
        'QG_BINARY_OPTION_COUNT_INVALID': (
            'A binary item must offer exactly two substantive options.'),
        'QG_OPTION_ORDER_INVALID': (
            'The previous attempt ordered options in a way the contract rejects. Use '
            'a readable, non-leading order.'),
        'QG_RANGE_UNIT_REQUIRED': (
            'The previous numeric bands had no unit. State the unit once for the item.'),
        'QG_RANGE_OVERLAP': (
            'The previous numeric bands overlapped. Make them mutually exclusive.'),
        'QG_RANGE_GAP_OR_DOUBLE_COVERED_BOUNDARY': (
            'The previous numeric bands left a gap or covered a boundary twice. Make '
            'them exhaustive and exclusive.'),
        'QG_RANGE_LABEL_BOUNDARY_MISMATCH': (
            'The previous band labels disagreed with their bounds. Make each label '
            'state its own bounds.'),
        'QG_RANGE_INVALID': (
            'The previous numeric bands were not ordered ascending.'),
        'QG_RANGE_METADATA_UNEXPECTED': (
            'The previous attempt attached range metadata to a non-range item.'),
        'QG_RESPONSE_EMPTY': (
            'The previous attempt returned no response options. Provide at least two.'),
        'QG_RESPONSE_CODE_UNKNOWN': (
            'The previous attempt referenced an option code it did not declare.'),
        'QG_RESPONSE_DUPLICATE_CODE': (
            'The previous attempt declared the same option code twice.'),
        'QG_RESPONSE_CODING_DRIFT': (
            'The previous attempt changed option codes between sections. Keep one '
            'code set for the item.'),
        'QG_DOUBLE_BARRELLED_WORDING': (
            'The previous stem asked two things at once. Ask one question.'),
        'QG_FREE_TEXT_REQUESTED': (
            'This instrument is fixed-option only. Do not request free text.'),
        'QG_OPTION_REQUIRES_FREE_TEXT': (
            'An option required free text, which this instrument cannot collect.'),
        'QG_UNDECLARED_FULFILMENT_MODE': (
            'The previous attempt asserted a fulfilment mode the declaration does not '
            'confirm. Drop it or mark it explicitly hypothetical.'),
        'LEGACY_POOL_DENOMINATOR_MAPPING_REQUIRED': (
            'The previous denominator did not map onto every response code. State '
            'which codes are excluded from the denominator.'),
        'QG_FIXED_OPTION_SCHEMA_INVALID': (
            'The previous response did not match the required schema. Return a '
            'complete candidate with every required field.'),
        'PROVIDER_SCHEMA_MISMATCH': (
            'The previous response did not match the required schema. Return only the '
            'structured candidate object.'),
        'PROVIDER_NON_JSON_CONTENT': (
            'The previous response was not JSON. Return only the structured object.'),
        'PROVIDER_INCOMPLETE_RESPONSE': (
            'The previous response was truncated. Keep the candidate compact.'),
        'PROVIDER_INVALID_STRUCTURED_RESPONSE': (
            'The previous response was not a valid structured candidate.'),
        'PROVIDER_INVALID_ENVELOPE': (
            'The previous response envelope was malformed.'),
        'PROVIDER_UNEXPECTED_ACTION': (
            'The previous response used an action this contract does not define.'),
    }.get(code, (
        'The previous response was rejected by the measurement contract for '
        f'{code}. Correct that defect and return a complete candidate.'))


def remaining_by_objective(requested: dict[str, int], persisted: dict[str, int]) -> dict[str, int]:
    """``MAX(0, Requested - Successfully Persisted)``, per objective.

    Only persisted questions count. A generated-but-withheld question is not a
    question, and a duplicate of an existing one is not a new one, so neither
    reduces the remaining quantity.
    """
    out: dict[str, int] = {}
    for objective_id, wanted in requested.items():
        done = max(0, int(persisted.get(objective_id, 0)))
        out[objective_id] = max(0, int(wanted) - done)
    return out


def total(values: dict[str, int]) -> int:
    return sum(max(0, int(v)) for v in values.values())


@dataclass
class Budget:
    """The ceilings the owner consented to, enforced before each dispatch.

    Two numbers, both deterministic from the manifest: how many provider calls
    the envelope permits, and how many output tokens those calls can emit. Cost
    is not invented here — this deployment has no price table — so the budget is
    expressed in the units the deployment can actually enforce.
    """

    maximum_provider_calls: int
    maximum_total_tokens: int
    calls: int = 0
    tokens: int = 0
    by_objective: dict[str, int] = field(default_factory=dict)
    reservations: dict[str, dict] = field(default_factory=dict)
    _lock: object = field(default_factory=RLock, repr=False, compare=False)

    def reserve(self, reservation_id: str, *, objective_id: str,
                estimated_tokens: int) -> tuple[bool, str | None]:
        """Atomically retain one call and its output ceiling before consent spend.

        Unknown or undispatched reservations remain conservatively charged.
        Neither a timeout nor a failed persistence operation refunds a slot.
        """
        with self._lock:
            if reservation_id in self.reservations:
                return False, 'QG_EXECUTION_BUDGET_RESERVATION_EXISTS'
            allowed, reason = self.can_dispatch(estimated_tokens=estimated_tokens)
            if not allowed:
                return allowed, reason
            ceiling = max(0, int(estimated_tokens))
            self.calls += 1
            self.tokens += ceiling
            self.by_objective[objective_id] = self.by_objective.get(objective_id, 0) + 1
            self.reservations[reservation_id] = {
                'objective_id': objective_id, 'output_ceiling': ceiling,
                'charged_output_tokens': ceiling, 'state': 'RESERVED',
                'attempted': False, 'usage': None}
            return True, None

    def reconcile(self, reservation_id: str, execution: dict | None, *, attempted: bool) -> None:
        """Record terminal local evidence exactly once; never invent missing usage."""
        with self._lock:
            row = self.reservations[reservation_id]
            if row['state'] != 'RESERVED':
                return
            usage = (execution or {}).get('usage')
            if not isinstance(usage, dict):
                usage = None
            known = {key: value for key, value in (usage or {}).items()
                     if key in ('prompt_tokens', 'completion_tokens', 'total_tokens')
                     and type(value) is int and value >= 0}
            row.update(attempted=bool(attempted), usage=known or None,
                       state='ATTEMPTED' if attempted else 'NOT_DISPATCHED')
            # The manifest bounds output, not input + output. Missing output usage
            # retains the full reservation, even when the local call has failed.
            if attempted and 'completion_tokens' in known:
                actual = known['completion_tokens']
                self.tokens += actual - row['charged_output_tokens']
                row['charged_output_tokens'] = actual

    def can_dispatch(self, *, objective_id: str | None = None,
                     estimated_tokens: int = 0) -> tuple[bool, str | None]:
        if self.calls >= self.maximum_provider_calls:
            return False, 'EXECUTION_BUDGET_EXHAUSTED'
        if self.tokens + max(0, estimated_tokens) > self.maximum_total_tokens:
            return False, 'TOKEN_BUDGET_EXHAUSTED'
        return True, None

    def charge(self, usage: dict | None = None, *, objective_id: str | None = None) -> None:
        self.calls += 1
        used = int((usage or {}).get('total_tokens') or 0)
        self.tokens += max(0, used)
        if objective_id:
            self.by_objective[objective_id] = self.by_objective.get(objective_id, 0) + 1

    @property
    def calls_remaining(self) -> int:
        return max(0, self.maximum_provider_calls - self.calls)

    @property
    def tokens_remaining(self) -> int:
        return max(0, self.maximum_total_tokens - self.tokens)

    def snapshot(self) -> dict:
        return {'maximum_provider_calls': self.maximum_provider_calls,
                'provider_calls_used': self.calls,
                'provider_calls_remaining': self.calls_remaining,
                'maximum_total_tokens': self.maximum_total_tokens,
                'total_tokens_used': self.tokens,
                'total_tokens_remaining': self.tokens_remaining,
                'calls_by_objective': dict(self.by_objective),
                'token_budget_basis': 'OUTPUT_TOKENS_WITH_CONSERVATIVE_RESERVATIONS',
                'reserved_calls': len(self.reservations),
                'attempted_calls': sum(r['attempted'] for r in self.reservations.values()),
                'pending_reservations': sum(r['state']=='RESERVED' for r in self.reservations.values()),
                'not_dispatched_reservations': sum(r['state']=='NOT_DISPATCHED' for r in self.reservations.values()),
                'unknown_usage_calls': sum(r['attempted'] and r['usage'] is None for r in self.reservations.values()),
                'known_usage': {key: sum((r['usage'] or {}).get(key, 0) for r in self.reservations.values())
                    for key in ('prompt_tokens','completion_tokens','total_tokens')}}


def next_round(*, round_index: int, maximum_rounds: int, remaining: dict[str, int],
               verdicts: list[dict], budget: Budget, unresolved: bool,
               progress: bool) -> dict:
    """Whether a further round should run, and the reason if it should not.

    Every stop condition is named, because "we stopped" is not an explanation an
    owner can act on. The order matters: an unresolved execution blocks before a
    budget question is asked, and a met target outranks a remaining round.
    """
    outstanding = total(remaining)
    if outstanding == 0:
        return {'run': False, 'stopped_because': 'TARGET_MET',
                'detail': 'Every requested question is persisted.', 'requested': 0}
    if unresolved:
        return {'run': False, 'stopped_because': 'UNRESOLVED_EXECUTION',
                'detail': ('A previous dispatch has no reconciled outcome. Another paid '
                           'dispatch is not authorized until it is reconciled.'),
                'requested': 0}
    if round_index >= maximum_rounds:
        return {'run': False, 'stopped_because': 'RECOVERY_ROUND_LIMIT',
                'detail': f'{maximum_rounds} automatic recovery round(s) already used.',
                'requested': 0}
    recoverable = [v for v in verdicts if v.get('disposition') == RECOVERABLE]
    if not recoverable:
        return {'run': False, 'stopped_because': 'NO_RECOVERABLE_FAILURE',
                'detail': ('No outstanding slot failed for a reason another dispatch could '
                           'change.'),
                'requested': 0}
    if not progress:
        return {'run': False, 'stopped_because': 'NO_MEASUREMENT_CAPACITY',
                'detail': ('The previous round produced no new question for the remaining '
                           'slots, so the authorized measurement capacity is exhausted.'),
                'requested': 0}
    if budget.calls_remaining <= 0:
        return {'run': False, 'stopped_because': 'EXECUTION_BUDGET_EXHAUSTED',
                'detail': 'The authorized provider-call budget is spent.', 'requested': 0}
    if budget.tokens_remaining <= 0:
        return {'run': False, 'stopped_because': 'TOKEN_BUDGET_EXHAUSTED',
                'detail': 'The authorized token budget is spent.', 'requested': 0}
    wanted = min(outstanding, budget.calls_remaining)
    return {'run': True, 'stopped_because': None,
            'detail': f'Recovery round {round_index + 1} of {maximum_rounds}.',
            'requested': wanted}


def recovery_targets(*, remaining: dict[str, int], verdicts: list[dict],
                     budget: Budget) -> dict[str, int]:
    """How many slots to ask for per objective in the next round.

    A slot is only retried when its own failure was recoverable, so an objective
    held for missing stimulus is not quietly re-asked because a different
    objective failed transiently. The call budget is shared across objectives in
    the order the owner selected them.
    """
    open_slots: dict[str, int] = {}
    for verdict in verdicts:
        if verdict.get('disposition') != RECOVERABLE:
            continue
        objective_id = verdict.get('objective_id')
        if not objective_id:
            continue
        open_slots[objective_id] = open_slots.get(objective_id, 0) + 1
    targets: dict[str, int] = {}
    allowance = budget.calls_remaining
    for objective_id, wanted in remaining.items():
        if allowance <= 0:
            break
        take = min(wanted, open_slots.get(objective_id, 0), allowance)
        if take > 0:
            targets[objective_id] = take
            allowance -= take
    return targets


__all__ = [
    'Budget', 'CATEGORY_LABELS', 'COMPLETE', 'MAX_RECOVERY_ROUNDS', 'RECONCILE_FIRST',
    'RECOVERABLE', 'TERMINAL', 'classify', 'next_round', 'recovery_targets',
    'remaining_by_objective', 'total',
]
