"""Persist admitted routing-design candidates, hold them under review, adopt rules.

What this module is for
-----------------------
The evaluation harness writes one JSON record per provider call. Those records are
evidence: append-only, not queryable by review state, and unable to refuse a second
adoption of the same candidate. Persistence is a different job — it needs the
review lifecycle to be a column, so that "has this been adopted" is a fact about a
row rather than a sentence in a report.

Four rules this module will not let a caller break
-------------------------------------------------
1. **Nothing is adopted on the way in.** ``record_admitted`` writes
   ``status = 'CANDIDATE'`` and takes no status argument. A persistence function
   that accepted a status would be a way to adopt a model output by calling it.
2. **Adoption requires a named principal, a receipt and a binding.** Enforced here
   *and* by CHECK constraints in ``20261129_02_routing_design_candidates.sql``. An
   adopted rule that does not say which assessment revision, objective and question
   version it applies to is not a rule.
3. **An abstention cannot be adopted, and nothing can be published or fielded.**
4. **A rule whose meaning changed cannot be silently reused.** ``rule_fingerprint``
   is a hash of conditions, operator and effects. Adoption records it; reading
   compares it. A mismatch is ``STALE``, not a cache hit.

Why the transition check is a pure function
-------------------------------------------
``check_transition`` takes values and returns nothing, raising a fixed code. That
makes the safeguards testable without a database, and it means the rule is stated
once: ``adopt`` calls it rather than re-deriving which statuses are adoptable.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import text

from sitewise.project1.contracts import WorkflowHeld

#: Review lifecycle. ``CANDIDATE`` is the only status this module writes on
#: insert; every later status is reached through a transition that names a
#: principal.
STATUS_CANDIDATE = 'CANDIDATE'
STATUS_UNDER_REVIEW = 'UNDER_REVIEW'
STATUS_ADOPTED = 'ADOPTED'
STATUS_REJECTED = 'REJECTED'
STATUS_WITHDRAWN = 'WITHDRAWN'
STATUS_SUPERSEDED = 'SUPERSEDED'
STATUS_STALE = 'STALE'

STATUSES = (STATUS_CANDIDATE, STATUS_UNDER_REVIEW, STATUS_ADOPTED,
            STATUS_REJECTED, STATUS_WITHDRAWN, STATUS_SUPERSEDED, STATUS_STALE)

DECISION_PROPOSE = 'PROPOSE'
DECISION_ABSTAIN = 'ABSTAIN_NEEDS_REVIEW'

#: Statuses from which a target status may be reached.
#:
#: ADOPTED is reachable only from UNDER_REVIEW — not from CANDIDATE — so a
#: reviewer has to record that they looked at it. That is the difference between
#: a review safeguard and a status field.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    STATUS_CANDIDATE: (STATUS_UNDER_REVIEW, STATUS_REJECTED, STATUS_WITHDRAWN,
                       STATUS_SUPERSEDED, STATUS_STALE),
    STATUS_UNDER_REVIEW: (STATUS_ADOPTED, STATUS_REJECTED, STATUS_WITHDRAWN,
                          STATUS_SUPERSEDED, STATUS_STALE),
    STATUS_ADOPTED: (STATUS_SUPERSEDED, STATUS_WITHDRAWN, STATUS_STALE),
    STATUS_REJECTED: (),
    STATUS_WITHDRAWN: (),
    STATUS_SUPERSEDED: (),
    STATUS_STALE: (),
}

#: Statuses that require a named reviewer and a receipt.
REVIEW_EVIDENCE_STATUSES = (STATUS_UNDER_REVIEW, STATUS_ADOPTED, STATUS_REJECTED)

#: Minimum length of an adoption or review receipt. Matches the disclosure
#: predicate's own floor, so "a receipt" means the same thing in both places.
MIN_RECEIPT_LENGTH = 8

#: Refusal codes. Fixed and content-free, like every other WorkflowHeld code here.
UNKNOWN_STATUS = 'RD_CANDIDATE_UNKNOWN_STATUS'
ILLEGAL_TRANSITION = 'RD_CANDIDATE_ILLEGAL_TRANSITION'
ABSTENTION_NOT_ADOPTABLE = 'RD_ABSTENTION_NOT_ADOPTABLE'
ADOPTION_RECEIPT_REQUIRED = 'RD_ADOPTION_RECEIPT_REQUIRED'
ADOPTION_ACTOR_REQUIRED = 'RD_ADOPTION_ACTOR_REQUIRED'
ADOPTION_BINDING_REQUIRED = 'RD_ADOPTION_BINDING_REQUIRED'
SEMANTICALLY_INVALID_NOT_ADOPTABLE = 'RD_SEMANTICALLY_INVALID_NOT_ADOPTABLE'
SEMANTICALLY_UNRESOLVED_NOT_ADOPTABLE = 'RD_SEMANTICS_UNRESOLVED_NOT_ADOPTABLE'
PUBLICATION_DISABLED = 'RD_PUBLICATION_DISABLED'
FIELDING_DISABLED = 'RD_FIELDING_DISABLED'
NOT_FOUND = 'RD_CANDIDATE_NOT_FOUND'
DUPLICATE = 'RD_CANDIDATE_ALREADY_RECORDED'
RULE_STALE = 'RD_RULE_STALE'
RULE_ALREADY_ACTIVE = 'RD_RULE_ALREADY_ACTIVE'
TEST_ONLY_RECEIPT_REQUIRED = 'RD_TEST_ONLY_RECEIPT_REQUIRED'

#: A candidate that names no assessment cannot be reviewed or adopted through the
#: API. The caller is never allowed to supply the missing identity: a design that
#: does not know which assessment it belongs to is not adoptable, it is an
#: orphan, and filling the gap in would bind it to whatever the request said.
UNBOUND = 'RD_CANDIDATE_UNBOUND'

#: Receipt prefix that marks a rule as existing for testing only. The prefix and
#: the ``is_test_only`` column must agree, in both directions: a test-only rule
#: whose receipt looks scientific is a fixture that can be mistaken for an
#: adoption, and a scientific rule carrying the marker is a mislabelled
#: adoption. Neither is recoverable by inspection afterwards.
TEST_ONLY_RECEIPT_PREFIX = 'TESTONLY-'

#: An additional design may not be adopted onto a governed fixed-core question.
#:
#: The fixed core's routing is the contract's (CUST03 ``routing_model.item_show_gate``)
#: and is not an adaptive decision. An additional rule naming Q05 does not merely
#: duplicate the fixed card — it presents a second, different show condition for
#: the same question, and nothing in the runtime would honour it. The report would
#: therefore claim a rule the instrument does not implement.
#:
#: The list is a constant rather than a lookup so the store keeps working when the
#: catalogue is unavailable, and ``verify_cp43_additional_identity.py`` asserts it
#: equals CUST03's item ids so it cannot drift silently.
GOVERNED_FIXED_CORE_QUESTION_IDS = frozenset(
    f'Q{i:02d}' for i in range(1, 14))

FIXED_CORE_NOT_ROUTABLE = 'RD_FIXED_CORE_QUESTION_NOT_ROUTABLE'


# ---------------------------------------------------------------------------
# Pure safeguards
# ---------------------------------------------------------------------------

def rule_fingerprint(conditions, operator: str, effects) -> str:
    """Hash of what a rule *means*: its conditions, combination and effects.

    Presentation prose is deliberately excluded. Rewording a design title does not
    change which respondents see which question, and treating it as a change would
    make every editorial edit look like a semantic one.

    Used for the candidate column, where the question is "is this the same rule
    the model proposed". It excludes the binding on purpose: a proposal is not yet
    bound to anything.
    """
    body = json.dumps({'conditions': conditions, 'operator': operator,
                       'effects': effects}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode('utf-8')).hexdigest()


def binding_fingerprint(*, conditions, operator: str, effects, binding: dict,
                        stimulus_versions: dict | None = None) -> str:
    """Hash of what a rule means **and** what it is bound to.

    ``rule_fingerprint`` alone cannot decide whether a stored rule is still
    current. A rule whose conditions never changed is not "the same rule" if the
    assessment revision moved, the objective authority changed, the question
    version was replaced, or the stimulus it depends on was re-issued — and
    hashing only the conditions would report all four as a cache hit. The
    directive requires that a design "cannot be silently reused when its
    assessment revision, selected question, objective authority or required
    stimulus changes", and that is exactly what this covers.

    Every key is named explicitly rather than spread from the dict, so a caller
    cannot widen the scope by passing extra keys and cannot narrow it by omitting
    one: an omitted key hashes as ``None``, which is not equal to any real value.
    """
    binding = binding or {}
    body = json.dumps({
        'conditions': conditions,
        'operator': operator,
        'effects': effects,
        'assessment_id': binding.get('assessment_id'),
        'assessment_revision': binding.get('assessment_revision'),
        'business_context_id': binding.get('business_context_id'),
        'objective_id': binding.get('objective_id'),
        'question_id': binding.get('question_id'),
        'question_version': binding.get('question_version'),
        'stimulus_versions': stimulus_versions or {},
    }, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode('utf-8')).hexdigest()


def check_transition(current: str, target: str, *, decision: str,
                     actor: str | None = None,
                     receipt: str | None = None,
                     semantic_state: str | None = None,
                     binding: dict | None = None) -> None:
    """Refuse an illegal lifecycle move. Raises; returns ``None`` when allowed.

    The order is the order of who can fix the problem:

    1. Unknown statuses — a programming error.
    2. Adopting an abstention — a category error, not a sequencing one.
    3. Evidence the *caller* supplied: principal, receipt, binding. These are the
       caller's to correct, so they are reported before anything else that would
       mask them.
    4. Transition legality — the lifecycle forbids the move at all.
    5. Semantic resolution — a property of the *candidate*. Reported last because
       a caller cannot fix it by resubmitting, and because a candidate in
       ``CANDIDATE`` state should hear "review it first" rather than "its causal
       claim is unresolved", which is true but not the next step.
    """
    if current not in STATUSES:
        raise WorkflowHeld(UNKNOWN_STATUS)
    if target not in STATUSES:
        raise WorkflowHeld(UNKNOWN_STATUS)

    if target == STATUS_ADOPTED and decision != DECISION_PROPOSE:
        raise WorkflowHeld(ABSTENTION_NOT_ADOPTABLE)

    if target in REVIEW_EVIDENCE_STATUSES:
        if not isinstance(actor, str) or not actor.strip():
            raise WorkflowHeld(ADOPTION_ACTOR_REQUIRED)
        if not isinstance(receipt, str) or len(receipt.strip()) < MIN_RECEIPT_LENGTH:
            raise WorkflowHeld(ADOPTION_RECEIPT_REQUIRED)

    if target == STATUS_ADOPTED:
        required = ('assessment_id', 'assessment_revision', 'business_context_id',
                    'objective_id', 'question_id', 'question_version')
        binding = binding or {}
        if any(binding.get(key) in (None, '') for key in required):
            raise WorkflowHeld(ADOPTION_BINDING_REQUIRED)

    if target not in ALLOWED_TRANSITIONS[current]:
        raise WorkflowHeld(ILLEGAL_TRANSITION)

    if target == STATUS_ADOPTED:
        if semantic_state == 'INVALID':
            raise WorkflowHeld(SEMANTICALLY_INVALID_NOT_ADOPTABLE)
        # Adoption requires a *resolved* semantic finding, not merely the absence
        # of a disqualifying one. ``UNRESOLVED`` means the causal claim has not
        # been determined; adopting it would put a rule in front of respondents
        # whose scientific status nobody established. ``None`` -- no finding
        # recorded at all -- fails closed for the same reason.
        if semantic_state != 'VALID':
            raise WorkflowHeld(SEMANTICALLY_UNRESOLVED_NOT_ADOPTABLE)


def adoption_is_recorded(row: dict) -> bool:
    """Whether a row carries everything an adoption must carry.

    Mirrors the CHECK constraint, so a reader of the Python does not have to read
    SQL to know what adoption means, and a test can assert the two agree.
    """
    receipt = row.get('adoption_receipt')
    return (
        row.get('status') == STATUS_ADOPTED
        and bool(row.get('adopted_by'))
        and row.get('adopted_at') is not None
        and isinstance(receipt, str)
        and len(receipt.strip()) >= MIN_RECEIPT_LENGTH
    )


def is_publishable(row: dict) -> bool:
    """Always ``False``.

    Exists so that a caller asking the question gets a decision rather than
    reaching for the column and inventing a rule. Publication and fielding are
    held disabled for this programme; the value is a constant, not a predicate
    over the row.
    """
    return False


def is_current(rule_row: dict, *, expected_fingerprint: str) -> bool:
    """Whether a stored rule still describes the assessment it was adopted for.

    Fail-closed: a rule whose fingerprint no longer matches is ``STALE`` and must
    not be applied. A missing fingerprint is not treated as a match.
    """
    stored = rule_row.get('binding_fingerprint')
    return bool(stored) and stored == expected_fingerprint


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

_INSERT = text("""
INSERT INTO project1.routing_design_candidates (
    call_id, configuration_id, candidate_id, contract_version, prompt_version,
    prompt_fingerprint, context_digest, request_sha256, source, answer_origin,
    assessment_id, assessment_revision, business_context_id, objective_id,
    question_id, question_version,
    decision, payload, conditions, logical_operator, routing_effects, presentation,
    rule_fingerprint, validation_findings, semantic_state,
    reference_rule_id, reference_outcome, reference_match,
    status, owner_review_required, pretest_evidence)
VALUES (
    :call_id, :configuration_id, :candidate_id, :contract_version, :prompt_version,
    :prompt_fingerprint, :context_digest, :request_sha256, :source, :answer_origin,
    CAST(:assessment_id AS uuid), :assessment_revision, :business_context_id,
    :objective_id, :question_id, :question_version,
    :decision, CAST(:payload AS jsonb), CAST(:conditions AS jsonb), :logical_operator,
    CAST(:routing_effects AS jsonb), CAST(:presentation AS jsonb),
    :rule_fingerprint, CAST(:validation_findings AS jsonb), :semantic_state,
    :reference_rule_id, :reference_outcome, :reference_match,
    :status, :owner_review_required, CAST(:pretest_evidence AS jsonb))
RETURNING id
""")

_INSERT_EVENT = text("""
INSERT INTO project1.routing_design_events
    (candidate_id, from_status, to_status, actor, receipt, detail)
VALUES (CAST(:candidate_id AS uuid), :from_status, :to_status, :actor, :receipt,
        CAST(:detail AS jsonb))
""")


def record_admitted(session, record: dict) -> list[str]:
    """Persist every *admitted* candidate from one dispatch evidence record.

    Only candidates whose structural validation accepted them are written. A
    refused candidate is evidence of a refusal, not a design, and storing it here
    would put a row in the review queue that no reviewer can act on.

    Returns the new row ids. The caller owns the transaction: this function does
    not commit, so a partially recorded call cannot be persisted by accident.

    ``status`` is hard-coded to ``CANDIDATE``. It is not a parameter, and it must
    not become one — see the module docstring.
    """
    call_id = record.get('call_id')
    if not call_id:
        raise WorkflowHeld('RD_CANDIDATE_MISSING_CALL_ID')

    accepted = {c.get('candidate_id') for c in (record.get('structural_validation') or [])
                if c.get('outcome') == 'ACCEPTED'}
    reference = {}
    for row in record.get('reference_comparison') or []:
        if row.get('scored'):
            reference.setdefault(row.get('candidate_id'), row)

    parsed = record.get('parsed_response') or {}
    written: list[str] = []
    for kind, group in ((DECISION_PROPOSE, parsed.get('proposals') or []),
                        (DECISION_ABSTAIN, parsed.get('abstentions') or [])):
        for candidate in group:
            candidate_id = candidate.get('candidate_id')
            if candidate_id not in accepted:
                continue
            conditions = candidate.get('cause_conditions') or []
            operator = candidate.get('logical_operator') or 'ALL'
            effects = candidate.get('routing_effects') or []
            presentation = {k: candidate.get(k) for k in
                            ('design_title', 'research_contribution',
                             'research_limitation', 'measurement_implications',
                             'scientific_uncertainties')}
            ref = reference.get(candidate_id) or {}
            # The binding is persisted when the evidence carries it. A candidate
            # that names no assessment cannot be listed, reviewed or adopted
            # through the API, so recording it without one would create a row
            # nobody can act on. It is still written -- the evidence is real --
            # and the API refuses it with RD_CANDIDATE_UNBOUND rather than
            # letting a caller supply the missing identity.
            binding = {
                'assessment_id': record.get('assessment_id'),
                'assessment_revision': record.get('assessment_revision'),
                'business_context_id': record.get('business_context_id'),
                'objective_id': record.get('objective_id') or candidate.get('objective_id'),
                'question_id': record.get('question_id') or _effect_target(effects),
                'question_version': record.get('question_version'),
            }
            # Whole-pool calls carry server-resolved per-question bindings.
            # Never take version or objective authority from model prose.
            per_question=record.get('question_bindings') or {}
            target=binding['question_id']
            if not target and len(candidate.get('related_questions') or [])==1:
                target=candidate['related_questions'][0]
            if per_question:
                if target not in per_question:
                    raise WorkflowHeld('RD_CANDIDATE_POOL_BINDING_MISSING')
                pinned=per_question[target]
                binding.update(question_id=target,question_version=pinned['question_version'],
                               objective_id=pinned['objective_id'])
            params = {
                'call_id': call_id,
                'configuration_id': record.get('configuration_id'),
                'candidate_id': candidate_id,
                'contract_version': record.get('contract_version'),
                'prompt_version': record.get('prompt_version'),
                'prompt_fingerprint': record.get('prompt_fingerprint')
                                      or record.get('design_body_sha256'),
                'context_digest': record.get('context_digest'),
                'request_sha256': record.get('request_sha256'),
                'source': record.get('answer_origin') or 'CLOUD_PROVIDER',
                'answer_origin': record.get('answer_origin') or 'CLOUD_PROVIDER',
                'assessment_id': binding['assessment_id'],
                'assessment_revision': binding['assessment_revision'],
                'business_context_id': binding['business_context_id'],
                'objective_id': binding['objective_id'],
                'question_id': binding['question_id'],
                'question_version': binding['question_version'],
                'decision': kind,
                'payload': _json(candidate),
                'conditions': _json(conditions),
                'logical_operator': operator,
                'routing_effects': _json(effects),
                'presentation': _json(presentation),
                'rule_fingerprint': rule_fingerprint(conditions, operator, effects),
                'validation_findings': _json(record.get('structural_validation') or []),
                'semantic_state': _semantic_state(record, candidate_id),
                'reference_rule_id': ref.get('rule_id'),
                'reference_outcome': ref.get('outcome'),
                'reference_match': ref.get('qualified', ref.get('match')),
                'status': STATUS_CANDIDATE,
                'owner_review_required': True,
                'pretest_evidence': _json({'call_id': call_id,
                                           'configuration_id': record.get('configuration_id'),
                                           **({'transition_design':record['transition_design'],
                                               'question_bindings':record.get('question_bindings')}
                                              if record.get('transition_design') else {})}),
            }
            try:
                written.append(str(session.execute(_INSERT, params).scalar_one()))
            except Exception as exc:  # noqa: BLE001 - unique violation, reported
                # Matched on the constraint's distinguishing suffix, not its full
                # name: the name changed when the schema was consolidated, and a
                # caller should not have to track that to get DUPLICATE back.
                if 'call_candidate_uniq' in str(exc):
                    raise WorkflowHeld(DUPLICATE) from None
                raise
    return written


def _effect_target(effects) -> str | None:
    """The one question a candidate's effects address, or ``None``.

    ``None`` when there are zero or several distinct targets. An ambiguous target
    is not resolved by picking the first one: a rule that says "this design
    applies to one of these three questions" is a design nobody can bind, and the
    API refuses it as ``RD_CANDIDATE_UNBOUND`` rather than choosing for the
    reviewer.
    """
    targets = {e.get('question_id') for e in effects or [] if isinstance(e, dict)}
    targets.discard(None)
    return next(iter(targets)) if len(targets) == 1 else None


def _semantic_state(record: dict, candidate_id: str) -> str:
    """Read the recorded semantic state, defaulting to the cautious value.

    ``UNRESOLVED`` rather than ``VALID``: an absent finding is not a clean bill of
    health, and defaulting to VALID would let an unexamined candidate look reviewed.
    """
    for row in record.get('structural_validation') or []:
        if row.get('candidate_id') == candidate_id:
            state = (row.get('semantics') or {}).get('semantic_state')
            if state in ('VALID', 'UNRESOLVED', 'INVALID'):
                return state
    return 'UNRESOLVED'


_SELECT = text("""
SELECT * FROM project1.routing_design_candidates WHERE id = CAST(:id AS uuid)
""")

_UPDATE_STATUS = text("""
UPDATE project1.routing_design_candidates
   SET status = :status,
       reviewed_by = COALESCE(:actor, reviewed_by),
       reviewed_at = COALESCE(:at, reviewed_at),
       review_receipt = COALESCE(:receipt, review_receipt),
       adopted_by = COALESCE(:adopted_by, adopted_by),
       adopted_at = COALESCE(:adopted_at, adopted_at),
       adoption_receipt = COALESCE(:adoption_receipt, adoption_receipt),
       assessment_id = COALESCE(CAST(:assessment_id AS uuid), assessment_id),
       assessment_revision = COALESCE(:assessment_revision, assessment_revision),
       business_context_id = COALESCE(:business_context_id, business_context_id),
       objective_id = COALESCE(:objective_id, objective_id),
       question_id = COALESCE(:question_id, question_id),
       question_version = COALESCE(:question_version, question_version)
 WHERE id = CAST(:id AS uuid)
RETURNING id
""")

_INSERT_RULE = text("""
INSERT INTO project1.routing_design_rules
    (candidate_id, assessment_id, assessment_revision, business_context_id,
     objective_id, question_id, question_version, stimulus_versions,
     conditions, logical_operator, effect, measurement_implications,
     binding_fingerprint, status, adopted_by, adoption_receipt, is_test_only)
VALUES (CAST(:candidate_id AS uuid), CAST(:assessment_id AS uuid),
        :assessment_revision, :business_context_id, :objective_id, :question_id,
        :question_version, CAST(:stimulus_versions AS jsonb),
        CAST(:conditions AS jsonb), :logical_operator, :effect,
        :measurement_implications, :binding_fingerprint, 'ACTIVE',
        :adopted_by, :adoption_receipt, :is_test_only)
RETURNING id
""")

_SELECT_ACTIVE_RULE = text("""
SELECT id FROM project1.routing_design_rules
 WHERE assessment_id = CAST(:assessment_id AS uuid)
   AND question_id = :question_id
   AND status = 'ACTIVE'
 LIMIT 1
""")


def begin_review(session, candidate_id: str, *, actor: str, receipt: str, semantic_verdict=None) -> str:
    """CANDIDATE → UNDER_REVIEW. The act that makes adoption reachable."""
    row = _load(session, candidate_id)
    # Already reviewed. Recording the same act twice is not a second review, so
    # it is not an error: this makes "review, then confirm independence"
    # retryable, and it lets a client that cannot read the row's own status send
    # the call unconditionally instead of guessing from a display label.
    #
    # The safeguard is untouched. A candidate that has never been reviewed still
    # has to pass the transition below, and adoption still cannot be reached from
    # CANDIDATE. Only a repeat of the review is absorbed.
    #
    # A supplied ``semantic_verdict`` is a *new* finding, so it is not absorbed
    # here; it takes the normal path and records its own event.
    if row['status'] == STATUS_UNDER_REVIEW and semantic_verdict is None:
        return candidate_id
    check_transition(row['status'], STATUS_UNDER_REVIEW, decision=row['decision'],
                     actor=actor, receipt=receipt,
                     semantic_state=row.get('semantic_state'))
    _apply(session, candidate_id, STATUS_UNDER_REVIEW, actor=actor, receipt=receipt)
    _event(session, candidate_id, row['status'], STATUS_UNDER_REVIEW, actor, receipt)
    if semantic_verdict is not None:
        if semantic_verdict not in ('VALID','INVALID','UNRESOLVED'):
            raise WorkflowHeld('RD_SEMANTIC_VERDICT_INVALID')
        # A named reviewer supplies this finding; parsing or a missing defect
        # never upgrades an unresolved causal claim automatically.
        session.execute(text('UPDATE project1.routing_design_candidates SET semantic_state=:v WHERE id=CAST(:id AS uuid)'),
            {'v':semantic_verdict,'id':candidate_id})
        session.execute(_INSERT_EVENT,{'candidate_id':candidate_id,'from_status':STATUS_UNDER_REVIEW,
            'to_status':STATUS_UNDER_REVIEW,'actor':actor,'receipt':receipt,
            'detail':_json({'semantic_verdict':semantic_verdict,'owner_review_required':True})})
    return candidate_id


def adopt(session, candidate_id: str, *, actor: str, receipt: str,
          binding: dict, stimulus_versions: dict | None = None,
          test_only: bool = False, replaces: str | None = None) -> dict:
    """UNDER_REVIEW → ADOPTED, and create the rule the engine will read.

    Cannot be reached from ``CANDIDATE``: a reviewer has to record that they
    looked at the candidate first. That is the safeguard, and it is why this
    function does not accept a "skip review" flag.

    The rule row is what makes the adoption operational. A status change alone
    would say "adopted" without saying what applies where.

    The rule is written **before** the status is flipped. If the rule cannot be
    written — because another candidate already holds the active rule for this
    question — the refusal then leaves the row exactly as it was, still
    ``UNDER_REVIEW``, rather than half-adopted. A caller that catches
    ``RULE_ALREADY_ACTIVE`` and commits anyway gets a consistent state instead of
    an adopted candidate with no rule behind it.

    ``test_only=True`` writes a rule that exists so the runtime can be exercised,
    not because anyone accepted the design. It is marked as such in the rule row
    and in its receipt, and ``active_rules`` excludes it unless the caller asks.
    A TEST ONLY rule can never be presented as an adopted adaptive rule, and the
    report layer has no way to see one by accident.
    """
    row = _load(session, candidate_id)
    check_transition(row['status'], STATUS_ADOPTED, decision=row['decision'],
                     actor=actor, receipt=receipt,
                     semantic_state=row.get('semantic_state'), binding=binding)

    # The marker and the receipt must agree in both directions. A caller that
    # asks for a test rule without labelling it would create a fixture that reads
    # as a scientific adoption; a caller that labels a real adoption TESTONLY
    # would hide it from the report. Neither is fixable after the fact.
    labelled = isinstance(receipt, str) and receipt.startswith(TEST_ONLY_RECEIPT_PREFIX)
    if bool(test_only) != labelled:
        raise WorkflowHeld(TEST_ONLY_RECEIPT_REQUIRED)

    # A governed fixed-core question is routed by the contract, not by an
    # additional rule. Refused here as well as by the database, so an ordinary
    # caller gets a named refusal instead of a constraint violation.
    if str(binding.get('question_id') or '') in GOVERNED_FIXED_CORE_QUESTION_IDS:
        raise WorkflowHeld(FIXED_CORE_NOT_ROUTABLE)

    payload = row.get('payload') or {}
    effects = payload.get('routing_effects') or []
    effect = 'ADMIT'
    for e in effects:
        if isinstance(e, dict) and e.get('question_id') == binding.get('question_id'):
            effect = e.get('effect') or 'ADMIT'
            break

    conditions = row.get('conditions') or []
    operator = row.get('logical_operator') or 'ALL'
    fingerprint = binding_fingerprint(
        conditions=conditions, operator=operator, effects=effects,
        binding=binding, stimulus_versions=stimulus_versions)

    # The index ``rd_rules_one_active_per_question`` is the authority on this
    # conflict; the pre-check only exists so the ordinary case refuses without
    # a failed statement. A race between the two is still caught by the
    # savepoint below, which is why the index must not be relaxed.
    existing = session.execute(_SELECT_ACTIVE_RULE, {
        'assessment_id': binding.get('assessment_id'),
        'question_id': binding.get('question_id'),
    }).first()
    if existing is not None:
        # A replacement names the rule it retires. Without that name -- or with a
        # different one -- the conflict is real and refused exactly as before, so
        # `replaces` cannot become a way to ignore the index.
        if replaces is None or str(existing[0]) != str(replaces):
            raise WorkflowHeld(RULE_ALREADY_ACTIVE)

    if replaces is not None:
        # The index is partial on `status = 'ACTIVE'`, so the predecessor must stop
        # being ACTIVE before the successor is inserted. `rd_rules_superseded_chk`
        # then requires `superseded_by`, and that column is a FK to this same table,
        # so it is pointed at the predecessor itself for the length of this
        # transaction and repointed at the successor immediately after the insert.
        #
        # Both statements run in the caller's transaction: no other session can
        # observe the provisional pointer, and the committed state is exactly the
        # ordinary one -- predecessor SUPERSEDED pointing at an ACTIVE successor.
        session.execute(text(
            "UPDATE project1.routing_design_rules "
            "   SET status = 'SUPERSEDED', superseded_by = CAST(:id AS uuid) "
            " WHERE id = CAST(:id AS uuid) AND status = 'ACTIVE'"),
            {'id': str(replaces)})

    try:
        with session.begin_nested():
            rule_id = session.execute(_INSERT_RULE, {
                'candidate_id': candidate_id,
                'assessment_id': binding['assessment_id'],
                'assessment_revision': binding['assessment_revision'],
                'business_context_id': binding['business_context_id'],
                'objective_id': binding['objective_id'],
                'question_id': binding['question_id'],
                'question_version': binding['question_version'],
                'stimulus_versions': _json(stimulus_versions or {}),
                'conditions': _json(conditions),
                'logical_operator': operator,
                'effect': effect,
                'measurement_implications': (payload.get('measurement_implications') or ''),
                'binding_fingerprint': fingerprint,
                'adopted_by': actor,
                'adoption_receipt': receipt,
                'is_test_only': bool(test_only),
            }).scalar_one()
    except Exception as exc:  # noqa: BLE001 - unique violation, reported
        if 'rd_rules_one_active_per_question' in str(exc):
            raise WorkflowHeld(RULE_ALREADY_ACTIVE) from None
        raise

    if replaces is not None:
        # Repoint the predecessor at the successor that now exists. Done before the
        # candidate row is marked ADOPTED so a failure here unwinds the whole thing.
        repointed = session.execute(text(
            "UPDATE project1.routing_design_rules "
            "   SET superseded_by = CAST(:new AS uuid) "
            " WHERE id = CAST(:old AS uuid) AND status = 'SUPERSEDED'"),
            {'new': str(rule_id), 'old': str(replaces)}).rowcount
        if repointed != 1:
            raise WorkflowHeld(RULE_ALREADY_ACTIVE)

    _apply(session, candidate_id, STATUS_ADOPTED, actor=actor, receipt=receipt,
           adopted_by=actor, adopted_at=_now(), adoption_receipt=receipt,
           binding=binding)
    _event(session, candidate_id, row['status'], STATUS_ADOPTED, actor, receipt,
           detail={'binding': binding})

    return {'candidate_id': candidate_id, 'rule_id': str(rule_id)}


def reject(session, candidate_id: str, *, actor: str, receipt: str) -> str:
    row = _load(session, candidate_id)
    check_transition(row['status'], STATUS_REJECTED, decision=row['decision'],
                     actor=actor, receipt=receipt)
    _apply(session, candidate_id, STATUS_REJECTED, actor=actor, receipt=receipt)
    _event(session, candidate_id, row['status'], STATUS_REJECTED, actor, receipt)
    return candidate_id


def withdraw(session, candidate_id: str, *, actor: str, receipt: str) -> str:
    """Withdraw a candidate before or after adoption.

    Distinct from rejection: a withdrawal is the proponent removing a proposal, a
    rejection is a reviewer declining it. Merging them would lose who decided.
    """
    row = _load(session, candidate_id)
    check_transition(row['status'], STATUS_WITHDRAWN, decision=row['decision'],
                     actor=actor, receipt=receipt)
    _apply(session, candidate_id, STATUS_WITHDRAWN, actor=actor, receipt=receipt)
    _event(session, candidate_id, row['status'], STATUS_WITHDRAWN, actor, receipt)
    return candidate_id


def supersede(session, candidate_id: str, *, actor: str, receipt: str) -> str:
    row = _load(session, candidate_id)
    check_transition(row['status'], STATUS_SUPERSEDED, decision=row['decision'],
                     actor=actor, receipt=receipt)
    _apply(session, candidate_id, STATUS_SUPERSEDED, actor=actor, receipt=receipt)
    _event(session, candidate_id, row['status'], STATUS_SUPERSEDED, actor, receipt)
    return candidate_id


def mark_stale(session, candidate_id: str, *, actor: str, receipt: str) -> str:
    """Mark a candidate stale because the assessment it bound to has moved on."""
    row = _load(session, candidate_id)
    check_transition(row['status'], STATUS_STALE, decision=row['decision'],
                     actor=actor, receipt=receipt)
    _apply(session, candidate_id, STATUS_STALE, actor=actor, receipt=receipt)
    _event(session, candidate_id, row['status'], STATUS_STALE, actor, receipt)
    return candidate_id


def publish(*_args, **_kwargs):
    """Refuse. Publication is not authorised by this programme."""
    raise WorkflowHeld(PUBLICATION_DISABLED)


def field_customers(*_args, **_kwargs):
    """Refuse. Actual customer fielding is not authorised by this programme."""
    raise WorkflowHeld(FIELDING_DISABLED)


def pending_review(session) -> list[dict]:
    """Candidates awaiting a reviewer, newest first."""
    rows = session.execute(text("""
        SELECT id, call_id, candidate_id, decision, status, semantic_state,
               reference_rule_id, reference_outcome, reference_match,
               owner_review_required, created_at
          FROM project1.routing_design_candidates
         WHERE status IN ('CANDIDATE', 'UNDER_REVIEW')
           AND owner_review_required
         ORDER BY created_at DESC
    """)).mappings().all()
    return [dict(r) for r in rows]


def active_rules(session, assessment_id: str, *, include_test_only: bool = False) -> list[dict]:
    """Every ACTIVE rule for an assessment, with its binding fingerprint.

    The caller compares each fingerprint against the current assessment before
    applying anything. Returning the fingerprint rather than deciding currency
    here keeps the decision with the code that knows the current revision.

    TEST ONLY rules are excluded by default. A caller that needs one — the
    runtime integration exercising the engine without an accepted design — has
    to say so, which is the difference between "the system applied a rule" and
    "the system applied a fixture and said which".
    """
    rows = session.execute(text("""
        SELECT id, candidate_id, assessment_revision, business_context_id,
               objective_id, question_id, question_version, stimulus_versions,
               conditions, logical_operator, effect, measurement_implications,
               binding_fingerprint,
               adopted_by, adopted_at, is_test_only
          FROM project1.routing_design_rules
         WHERE assessment_id = CAST(:assessment_id AS uuid) AND status = 'ACTIVE'
           AND (:include_test_only OR NOT is_test_only)
         ORDER BY question_id
    """), {'assessment_id': assessment_id,
           'include_test_only': bool(include_test_only)}).mappings().all()
    return [dict(r) for r in rows]


def events_for(session, candidate_id: str) -> list[dict]:
    """The lifecycle history of one candidate, oldest first."""
    rows = session.execute(text("""
        SELECT from_status, to_status, actor, receipt, detail, created_at
          FROM project1.routing_design_events
         WHERE candidate_id = CAST(:candidate_id AS uuid)
         ORDER BY created_at
    """), {'candidate_id': candidate_id}).mappings().all()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

def _load(session, candidate_id: str) -> dict:
    row = session.execute(_SELECT, {'id': candidate_id}).mappings().first()
    if row is None:
        raise WorkflowHeld(NOT_FOUND)
    return dict(row)


def _apply(session, candidate_id: str, status: str, *, actor: str | None = None,
           receipt: str | None = None, adopted_by: str | None = None,
           adopted_at=None, adoption_receipt: str | None = None,
           binding: dict | None = None) -> None:
    binding = binding or {}
    session.execute(_UPDATE_STATUS, {
        'id': candidate_id, 'status': status, 'actor': actor,
        'at': _now() if actor else None, 'receipt': receipt,
        'adopted_by': adopted_by, 'adopted_at': adopted_at,
        'adoption_receipt': adoption_receipt,
        'assessment_id': binding.get('assessment_id'),
        'assessment_revision': binding.get('assessment_revision'),
        'business_context_id': binding.get('business_context_id'),
        'objective_id': binding.get('objective_id'),
        'question_id': binding.get('question_id'),
        'question_version': binding.get('question_version'),
    })


def _event(session, candidate_id: str, from_status: str | None, to_status: str,
           actor: str, receipt: str, detail: dict | None = None) -> None:
    session.execute(_INSERT_EVENT, {
        'candidate_id': candidate_id, 'from_status': from_status,
        'to_status': to_status, 'actor': actor, 'receipt': receipt,
        'detail': _json(detail or {}),
    })


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


__all__ = [
    'ABSTENTION_NOT_ADOPTABLE', 'ADOPTION_ACTOR_REQUIRED', 'ADOPTION_BINDING_REQUIRED',
    'ADOPTION_RECEIPT_REQUIRED', 'ALLOWED_TRANSITIONS', 'DECISION_ABSTAIN',
    'DECISION_PROPOSE', 'DUPLICATE', 'FIELDING_DISABLED', 'ILLEGAL_TRANSITION',
    'MIN_RECEIPT_LENGTH', 'NOT_FOUND', 'PUBLICATION_DISABLED', 'REVIEW_EVIDENCE_STATUSES',
    'RULE_ALREADY_ACTIVE', 'RULE_STALE', 'SEMANTICALLY_INVALID_NOT_ADOPTABLE',
    'SEMANTICALLY_UNRESOLVED_NOT_ADOPTABLE', 'TEST_ONLY_RECEIPT_PREFIX',
    'TEST_ONLY_RECEIPT_REQUIRED',
    'STATUSES', 'STATUS_ADOPTED', 'STATUS_CANDIDATE', 'STATUS_REJECTED', 'STATUS_STALE',
    'STATUS_SUPERSEDED', 'STATUS_UNDER_REVIEW', 'STATUS_WITHDRAWN', 'active_rules',
    'adopt', 'adoption_is_recorded', 'begin_review', 'check_transition', 'events_for',
    'field_customers', 'is_current', 'is_publishable', 'mark_stale', 'pending_review',
    'publish', 'record_admitted', 'reject', 'rule_fingerprint', 'binding_fingerprint',
    'supersede', 'withdraw',
]
