"""BDJ objective-proposal contract v1 (candidate).

Additive: `bdj-objective-proposal/1` sits beside `bdj-output/1`. It does not
replace it, does not migrate anything, and does not touch historical rows.

Two recommendation statuses only. `CLARIFY` is deliberately absent: it was a
review action, not a recommendation category, and historical records that used
it stay as they are.

Every recommendation is candidate-only. Nothing here approves an objective,
authorises fielding, or generates a questionnaire question.
"""
from typing import Literal

from pydantic import Field

from sitewise.project1.contracts import StrictModel, WorkflowHeld, digest

CONTRACT_VERSION = 'bdj-objective-proposal/2'

#: The previous contract. Still accepted, because a payload that was valid when
#: it was produced does not become invalid because a later revision raised a
#: ceiling. Historical rows keep their own label.
LEGACY_CONTRACT_VERSION = 'bdj-objective-proposal/1'

ACCEPTED_CONTRACT_VERSIONS = (LEGACY_CONTRACT_VERSION, CONTRACT_VERSION)

#: How many recommendations one proposal may carry (owner decision, 2026-11-26).
#:
#: Raised 5 -> 6. This is a **capacity** limit, not a shape: the field set, the
#: two statuses and the validation rules are unchanged. That distinction is why
#: the ceiling can move without the model having to relabel its output -- the
#: version identifies the payload's shape, and the item ceiling is policy that
#: was always enforced by the schema rather than by the label.
#:
#: No historical record changes meaning: a ``/1`` payload could never have
#: carried six items, because the schema it was validated against forbade it.
MAX_RECOMMENDATIONS = 6

#: What ``/1`` permitted. Kept as a named constant so the difference between the
#: two revisions is a fact in the code rather than a comment.
HISTORICAL_MAX_RECOMMENDATIONS = 5

#: There is deliberately **no minimum**. The owner's target of four to six
#: suitable recommendations is a research goal, not a validation rule: a review
#: that finds fewer genuine research needs must be able to say so rather than
#: invent proposals to reach a quota. ``min_length`` is therefore unset on
#: ``recommendations`` and a test pins that.

# Status -> the only problem_type it may carry.
PROBLEM_TYPE_FOR_STATUS = {
    'MOST_SUGGESTED': 'SOURCE_CONFIRMED_INFORMATION_GAP',
    'SUGGESTED': 'EXPLORATORY_RESEARCH_NEED',
}

# A source may only support a gap if its confirmed value is itself an
# uncertainty literal. This is what stops "M2V1-02 = DINE_IN" being dressed up
# as an information gap.
SUPPORTING_LITERALS = {
    'M2V1-08': frozenset({'UNKNOWN', 'NONE'}),
    # DD-064. The adopted objective prompt declares a *second* valid source
    # shape: a confirmed declaration that states an unresolved CUSTOMER
    # uncertainty. The declaration is definite; what it states is unresolved.
    # These entries are that shape, transcribed from the adopted prompt:
    #
    #   M2V2-11  "a declared validation requirement or exploration priority"
    #   M2V2-18  "an identified but untested hypothesis"
    #
    # Before this, only the first shape (an uncertainty *literal*) was
    # accepted, so a proposal the adopted prompt explicitly permits could
    # never pass: it was refused as BDJ_OBJECTIVE_SOURCE_NOT_SUPPORTING no
    # matter how faithfully the model followed the prompt. Demonstrated with
    # backend/var/e2e/tmp/probe_dd064.py cases B and C.
    #
    # M2V2-18 accepts only HYPOTHESIS_IDENTIFIED. NOT_ESTABLISHED is not an
    # identified hypothesis, and accepting it would let every unanswered
    # hypothesis pass as a gap.
    'M2V2-11': frozenset({'VALIDATE_CHOICE', 'EXPLORE'}),
    'M2V2-18': frozenset({'HYPOTHESIS_IDENTIFIED'}),
    # H-3, reviewed 2026-11-28 against the authoritative rule rather than the
    # brief. The brief proposed adding NONE to this item. It must not be added:
    # rule M2V2-A2-IG-07 (rules/bdj_m2v2_expanded_a.py) names
    # "M2V2-08 = [NONE]" as its *negative* example and states "NONE and UNKNOWN
    # are exclusive", so NONE is explicitly not a gap trigger. Its own rationale
    # is "Not knowing the sources is not the same as having no sources."
    #
    # What the rule does justify is narrowing this item to its single trigger.
    # M2V2-08's option set is NONE, PERSONAL_OBSERVATION, INFORMAL_FEEDBACK,
    # CUSTOMER_INTERVIEWS, CUSTOMER_SURVEY, PUBLISHED_RESEARCH, UNKNOWN
    # (instruments/m2v2_20261122/definition.json), so the default set's
    # UNDECIDED and UNSURE are not values this item can carry. Excluding them
    # cannot reject a well-formed answer and stops a malformed one from
    # establishing a research gap.
    'M2V2-08': frozenset({'UNKNOWN'}),
    # H-4, reviewed and NOT changed. The brief reported that "M2V2-19 = UNSURE"
    # was wrongly accepted as establishing. Rule M2V2-A2-IG-11 makes
    # "M2V2-19.stage is UNSURE" an INFORMATION_GAP trigger in its own right and
    # states "UNSURE is a valid structured response". Accepting it is therefore
    # correct, and narrowing it here would refuse a gap the instrument defines.
}
DEFAULT_SUPPORTING_LITERALS = frozenset({'UNDECIDED', 'UNSURE', 'UNKNOWN'})

#: Items whose *content* is a declared research topic rather than a status.
#: DD-064 names "a declared research topic (M2V2-09) naming what the
#: entrepreneur wants to learn" as the third form of the second shape, and the
#: value is a multi-select list, so it establishes when it carries at least one
#: topic code.
#:
#: This is the one entry that *broadens* eligibility beyond a conditional
#: status: the instrument collects a topic list from every respondent, so any
#: assessment that answered M2V2-09 can support a MOST_SUGGESTED proposal.
#: That is what the adopted prompt says, and implementing the prompt is the
#: point -- but it is a scientific consequence the owner should confirm, not
#: something a validator may quietly decide. Recorded as DD-099.
DECLARED_TOPIC_ITEMS = frozenset({'M2V2-09'})

#: Definite business decisions that establish a *customer-response* gap for their
#: own construct. Adopted 2026-11-30 by owner decision (Option B).
#:
#: The distinction the rule encodes: a decided price is certainty about the
#: entrepreneur's own decision, and says nothing about whether customers accept
#: it. That customer response is a legitimate, unverified gap — but only for the
#: construct the decision belongs to. A priced offer therefore establishes a
#: *price-acceptance* gap and nothing else, so the objective text must resolve to
#: that construct (``issue_resolution.resolve_candidate``) before the citation
#: counts. Without the construct check, one definite declaration would establish
#: any gap at all, which is the inflation this rule exists to prevent.
DEFINITE_DECISION_SOURCES: dict[tuple[str, str], dict] = {
    ('M2V2-14', 'PRICED'): {
        'objective_id': 'O3',
        'construct': 'PRICE_ACCEPTABILITY',
    },
}

CLAIM_PHRASES = (
    'guarantee', 'guaranteed', 'will definitely', 'proves demand', 'proven demand',
    'market demand', 'profitable', 'profitability', 'willingness to pay',
    'market size', 'scientifically proven',
)
ALLOWED_OPENERS = ('to investigate', 'to explore', 'to understand', 'to assess',
                   'to determine', 'to establish', 'to identify', 'to evaluate')


class ObjectiveSourceRef(StrictModel):
    """Answer-level pointer. `item_version_id` is required on purpose: an answer
    revision alone does not prove which registered item definition produced it.

    The key space is the union of the two registered instrument families and
    nothing else: ``M2V1-01..11`` and ``M2V2-01..19``. Widening it further would
    let a proposal cite an item that no instrument registers, so the pattern
    stays an enumeration rather than becoming a prefix match.
    """
    item_key: str = Field(
        pattern=r'^(?:M2V1-(?:0[1-9]|1[01])|M2V2-(?:0[1-9]|1[0-9]))$')
    answer_revision_id: str = Field(min_length=1, max_length=64)
    item_version_id: str = Field(min_length=1, max_length=64)


class Recommendation(StrictModel):
    recommendation_status: Literal['MOST_SUGGESTED', 'SUGGESTED']
    problem_type: Literal['SOURCE_CONFIRMED_INFORMATION_GAP',
                          'EXPLORATORY_RESEARCH_NEED']
    # Both fields are REQUIRED, including when they are empty/null. With a
    # default they dropped out of the JSON schema's `required` list, and the
    # live model then omitted `source_refs` entirely on a MOST_SUGGESTED
    # recommendation (observed 2026-11-21, BDJ-OBJECTIVE-1-CAND). A field the
    # model may omit is a field it will omit.
    problem: str | None = Field(max_length=1000)
    research_objective: str = Field(min_length=12, max_length=500)
    source_refs: list[ObjectiveSourceRef] = Field(max_length=8)
    reason: str = Field(min_length=1, max_length=1000)
    authority: Literal['CANDIDATE_ONLY'] = 'CANDIDATE_ONLY'


class ObjectiveProposal(StrictModel):
    contract_version: Literal['bdj-objective-proposal/1',
                              'bdj-objective-proposal/2']
    #: Capacity only: at most MAX_RECOMMENDATIONS (6), and no minimum. A review
    #: with one genuine research need, or none, is a valid outcome.
    recommendations: list[Recommendation] = Field(max_length=MAX_RECOMMENDATIONS)


BOUND_CONTRACT_VERSION = 'bdj-objective-proposal-bound/1'


class BoundObjectiveProposal(StrictModel):
    """A proposal attached to one persisted business context.

    The identifiers are supplied by the server, never by the model: a model
    cannot verify a context hash, and asking it to echo one would create a
    second, competing claim about provenance.
    """
    contract_version: Literal['bdj-objective-proposal-bound/1']
    context_id: str = Field(min_length=1, max_length=64)
    context_packet_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    confirmation_id: str = Field(min_length=1, max_length=64)
    confirmation_digest: str = Field(pattern=r'^[0-9a-f]{64}$')
    proposals: list[Recommendation]
    binding_authority: Literal['SERVER_DETERMINISTIC'] = 'SERVER_DETERMINISTIC'


def bind_to_business_context(proposal: ObjectiveProposal, *,
                             context_packet: dict, context_id: str) -> BoundObjectiveProposal:
    """Attach a validated proposal to a persisted business context.

    Fails closed when the context is not the current confirmed one, when its
    packet hash does not recompute, or when any cited answer is absent from the
    context's own `m2_answers`. That last check is the real link: a proposal may
    only be bound to a context built from the same answers it cites.
    """
    if not isinstance(context_packet, dict) or not isinstance(context_id, str) or not context_id:
        raise WorkflowHeld('BDJ_OBJECTIVE_CONTEXT_INVALID')

    from sitewise.services.business_context_v1 import source_hash

    claimed = context_packet.get('packet_hash')
    content = {k: v for k, v in context_packet.items() if k != 'packet_hash'}
    if not isinstance(claimed, str) or source_hash(content) != claimed:
        raise WorkflowHeld('BDJ_OBJECTIVE_CONTEXT_HASH_INVALID')

    confirmation = context_packet.get('confirmation') or {}
    if confirmation.get('status') != 'CURRENT_CONFIRMED':
        raise WorkflowHeld('BDJ_OBJECTIVE_CONTEXT_NOT_CURRENT')

    answers = {row.get('item_key'): row
               for row in (context_packet.get('m2_answers') or [])
               if isinstance(row, dict)}
    for rec in proposal.recommendations:
        for ref in rec.source_refs:
            row = answers.get(ref.item_key)
            if (row is None or row.get('answer_revision_id') != ref.answer_revision_id or
                    row.get('item_version_id') != ref.item_version_id or
                    row.get('answer_state') != 'ANSWERED'):
                raise WorkflowHeld('BDJ_OBJECTIVE_CONTEXT_SOURCE_MISMATCH')

    return BoundObjectiveProposal(
        contract_version=BOUND_CONTRACT_VERSION,
        context_id=context_id,
        context_packet_hash=claimed,
        confirmation_id=str(confirmation.get('id') or ''),
        confirmation_digest=str(confirmation.get('digest') or ''),
        proposals=proposal.recommendations,
    )


def _normalise(text: str) -> str:
    return ' '.join(text.casefold().split())


def _string_leaves(value):
    """Every string inside a declared value, whatever its shape.

    The M2 V2 instrument mixes scalar, multi-select (list) and structured
    (object) answers, and an uncertainty can live in one *field* of an object.
    Comparing only the top-level value meant a structured declaration could
    never satisfy any literal set, so ``M2V2-18 HYPOTHESIS_IDENTIFIED`` was
    unreachable even after its literal was registered. Keys are deliberately
    excluded: a field *name* is not a declared value.
    """
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for inner in value.values():
            yield from _string_leaves(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _string_leaves(inner)


def _objective_targets(objective_text: str, objective_id: str) -> bool:
    """Does this objective resolve to the given fixed construct?

    Uses the same text resolver the admission policy uses, so the validator and
    the admission cannot disagree about what an objective is about. A resolver
    that cannot run is a refusal, never a pass: an unproven construct match must
    not let a definite declaration establish a gap.
    """
    text = (objective_text or '').strip()
    if not text:
        return False
    try:
        from sitewise.project1.issue_resolution import resolve_candidate
        return resolve_candidate(text).get('covered_by') == objective_id
    except Exception:  # noqa: BLE001 - an unresolvable construct is not a match
        return False


def _establishes_uncertainty(item_key: str, value, objective_text: str = '') -> bool:
    """Does this confirmed declaration state an unresolved uncertainty?

    Both shapes DD-064 defines, and nothing else:

    *first* — the value itself is an uncertainty literal (UNDECIDED / UNSURE /
    UNKNOWN), or the item's own registered literal set says so (M2V1-08).

    *second* — a **declared** uncertainty: a validation requirement, an
    identified but untested hypothesis, or a declared research topic. The
    declaration is definite; the thing it states is not yet resolved.

    *third* — ADOPTED 2026-11-30: a definite business decision establishes the
    **customer-response** gap for its own construct, because the decision is
    certain and the customer response to it is not (``M2V2-14 = PRICED`` →
    price acceptance, O3). This is construct-scoped: the objective must resolve
    to that construct, or the citation establishes nothing.

    A definite operational choice (DINE_IN, TAKEAWAY, a chosen product) outside
    that table is establishing under none of the shapes. It may still be *cited*
    — the prompt allows it as the subject of the uncertainty — but it cannot be
    the sole reason a gap exists.
    """
    leaves = list(_string_leaves(value))
    allowed = SUPPORTING_LITERALS.get(item_key, DEFAULT_SUPPORTING_LITERALS)
    if any(leaf in allowed for leaf in leaves):
        return True
    if item_key in DECLARED_TOPIC_ITEMS:
        return any(leaf.strip() for leaf in leaves)
    for leaf in leaves:
        spec = DEFINITE_DECISION_SOURCES.get((item_key, leaf))
        if spec and _objective_targets(objective_text, spec['objective_id']):
            return True
    return False


def establishing_item_keys(declarations) -> frozenset[str]:
    """The declarations in this packet that *can* establish a research gap.

    The same predicate :func:`validate_objective_proposal` applies to a
    ``MOST_SUGGESTED`` recommendation, evaluated over the whole packet instead of
    over one response. Exposing it is what lets a caller answer "is there any
    supported gap left?" before paying for a dispatch, with the identical rule
    the validator will use afterwards -- so the pre-check and the enforcement
    cannot disagree.
    """
    keys = set()
    for declaration in declarations or ():
        key = (declaration or {}).get('item_key')
        if isinstance(key, str) and _establishes_uncertainty(
                key, declaration.get('value')):
            keys.add(key)
    return frozenset(keys)


#: Refusal when every declaration that could support a research objective is
#: already cited by an objective in force. Distinct from the per-response
#: ``BDJ_OBJECTIVE_SOURCE_NOT_SUPPORTING``: that one says "this answer cited the
#: wrong declaration", this one says "there is no supported gap left to cite".
NO_SUPPORTED_GAP = 'BDJ_OBJECTIVE_NO_SUPPORTED_GAP_REMAINS'


def _cited_keys(row) -> set[str]:
    refs = (row or {}).get('source_refs')
    if isinstance(refs, str):
        try:
            refs = json.loads(refs or '[]')
        except ValueError:
            refs = []
    keys = set()
    for ref in refs or ():
        key = ref.get('item_key') if isinstance(ref, dict) else None
        if isinstance(key, str):
            keys.add(key)
    return keys


def unsupported_gap(declarations, rows) -> dict | None:
    """Is every supported research gap already covered? (None = a gap remains)

    Evidence, not a counter. It reads the confirmed declarations and the
    objectives in force at this confirmation, and reports exhaustion only when
    the set of declarations that can establish a gap is empty, or every one of
    them is already cited by an ``APPROVED`` or ``CANDIDATE`` objective.

    Why a rejected objective does not count: a rejection commits no scope, so the
    declaration it cited is free again. That is what makes the refusal
    self-healing -- rejecting an objective re-opens the evidence and a further
    pass is a genuinely different, supported request.

    Observed case (MD-03209, revision 25): only M2V2-09, M2V2-11 and M2V2-18
    establish a gap in that packet, and the two approved objectives between them
    cite all three. A pass was then dispatched anyway, the model had to cite a
    definite declaration (a priced offer), and validation correctly refused it
    with ``BDJ_OBJECTIVE_SOURCE_NOT_SUPPORTING`` -- a paid call that could never
    have succeeded. This function is what makes that ending explicit instead.
    """
    establishing = establishing_item_keys(declarations)
    if not establishing:
        return {'code': NO_SUPPORTED_GAP, 'establishing': [],
                'consumed': [], 'reason': 'NO_DECLARATION_ESTABLISHES_A_GAP'}
    consumed = set()
    for row in rows or ():
        state = str((row or {}).get('review_state') or '').upper()
        if state not in ('APPROVED', 'CANDIDATE'):
            continue
        consumed |= (_cited_keys(row) & set(establishing))
    if consumed != set(establishing):
        return None
    return {'code': NO_SUPPORTED_GAP,
            'establishing': sorted(establishing),
            'consumed': sorted(consumed),
            'reason': 'EVERY_ESTABLISHING_DECLARATION_IS_ALREADY_COVERED'}


def validate_objective_proposal(raw, packet: dict, *,
                               max_recommendations: int | None = None) -> ObjectiveProposal:
    """Fail-closed validation of a candidate proposal against the source packet.

    Passing this proves structure and source binding only. It is not semantic
    approval, not a finding, and not an authorised objective.

    ``max_recommendations`` is the *pass* ceiling, supplied by the caller from
    ``objective_cardinality.plan()['propose']``. It exists because
    ``MAX_RECOMMENDATIONS`` is a payload-shape ceiling (six, what a historical
    row was allowed to contain) and is not today's policy: the owner's current
    instruction is at most one additional objective per generation pass. A model
    can ignore a request, so the request has to be re-applied to its output.

    ``None`` means the caller has no pass plan -- an offline or historical
    validation -- and only the schema ceiling applies. It is not defaulted to
    ``PER_PASS`` on purpose: a default would let a caller that forgot to pass the
    plan silently enforce a number the server never asked for.
    """
    output = ObjectiveProposal.model_validate(raw)
    if max_recommendations is not None:
        if isinstance(max_recommendations, bool) or not isinstance(max_recommendations, int):
            raise WorkflowHeld('BDJ_OBJECTIVE_CAPACITY_INVALID')
        if len(output.recommendations) > max_recommendations:
            # Distinct from the approval cap: this is an oversized response, not
            # an exhausted budget. Refused rather than truncated -- silently
            # dropping the model's extra items would persist a proposal the owner
            # never saw and the model never meant to rank.
            raise WorkflowHeld('BDJ_OBJECTIVE_TOO_MANY_FOR_PASS')
    sources = {d['item_key']: d for d in packet.get('declarations', [])}
    seen: set[str] = set()

    for rec in output.recommendations:
        # 1. status / problem_type must agree.
        if rec.problem_type != PROBLEM_TYPE_FOR_STATUS[rec.recommendation_status]:
            raise WorkflowHeld('BDJ_OBJECTIVE_PROBLEM_TYPE_MISMATCH')

        # 2. no prohibited business claim. Checked before phrasing so a
        # claim-laden objective reports the more serious violation.
        low = _normalise(rec.research_objective)
        if any(phrase in low for phrase in CLAIM_PHRASES):
            raise WorkflowHeld('BDJ_OBJECTIVE_CLAIM_NOT_ALLOWED')

        # 3. the objective is a research statement, not a questionnaire question.
        if low.endswith('?'):
            raise WorkflowHeld('BDJ_OBJECTIVE_PHRASING_INVALID')
        if not low.startswith(ALLOWED_OPENERS):
            raise WorkflowHeld('BDJ_OBJECTIVE_PHRASING_INVALID')

        if rec.recommendation_status == 'MOST_SUGGESTED':
            # 4a. a source-confirmed gap must name the problem and the source.
            if not (rec.problem or '').strip():
                raise WorkflowHeld('BDJ_OBJECTIVE_PROBLEM_REQUIRED')
            if not rec.source_refs:
                raise WorkflowHeld('BDJ_OBJECTIVE_SOURCE_REQUIRED')
            # Every ref must still be a real, exactly-matching, ANSWERED
            # declaration -- a citation is never accepted on trust.
            #
            # What changed (DD-064): *one* ref must establish the uncertainty,
            # not all of them. The adopted prompt lets a proposal cite the
            # definite declaration the uncertainty is *about* (a priced offer,
            # a chosen product) alongside the declaration that establishes it.
            # Requiring every ref to be an uncertainty literal refused exactly
            # that permitted combination. A definite value on its own still
            # fails, because nothing in the set then establishes a gap.
            establishing = False
            for ref in rec.source_refs:
                source = sources.get(ref.item_key)
                if (source is None or source.get('answer_state') != 'ANSWERED' or
                        source.get('answer_revision_id') != ref.answer_revision_id or
                        source.get('item_version_id') != ref.item_version_id):
                    raise WorkflowHeld('BDJ_OBJECTIVE_SOURCE_INVALID')
                if _establishes_uncertainty(ref.item_key, source.get('value'),
                                            rec.research_objective):
                    establishing = True
            if not establishing:
                raise WorkflowHeld('BDJ_OBJECTIVE_SOURCE_NOT_SUPPORTING')
        else:
            # 4b. an exploratory proposal may not pretend a problem was found.
            if rec.problem is not None:
                raise WorkflowHeld('BDJ_OBJECTIVE_PROBLEM_NOT_ALLOWED')
            if rec.source_refs:
                raise WorkflowHeld('BDJ_OBJECTIVE_SOURCE_NOT_ALLOWED')

        signature = digest({'status': rec.recommendation_status,
                            'objective': _normalise(rec.research_objective)})
        if signature in seen:
            raise WorkflowHeld('BDJ_OBJECTIVE_DUPLICATE_RECOMMENDATION')
        seen.add(signature)

    return output
