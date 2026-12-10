"""A10 gate register: which admission gates exist, and whether any is closed.

Derived from ``CUST03`` rather than transcribed, so a gate cannot be omitted from
a report by forgetting to type it. Dispositions are computed from the decision
register in ``a10_decisions``; a gate that no decision would close is reported as
a gap instead of disappearing.

Two defects in the source contract that this module surfaces
------------------------------------------------------------
**1. Two different gate namespaces.** ``report_availability.*.blocking_gates``
lists gate *identifiers* (``G03``, ``G10``), while
``approval_gate_matrix.rows[].gate`` lists gate *names* (``G04 expert-panel
content validity``). Comparing them by string silently matches only three of the
eight identifiers used, so a naive lookup concludes that most sections have no
open gates. This module resolves identifiers against the matrix by their leading
token and reports what it cannot resolve.

**2. Five identifiers are undefined.** ``G01``, ``G03``, ``G07``, ``G08`` and
``G10`` appear in ``blocking_gates`` and in ``items[].gate_dependencies`` but have
**no row in the approval gate matrix at all**: no owner, no status, no closing
decision. They block R03, R04, R06, R07 and R08 — every substantive section. The
earlier reconciliation counted the 19 matrix rows and therefore could not see
them. The true count of distinct gate identities blocking publication is 24, of
which 5 are undefined and 0 are closed.

A naming defect corrected here
------------------------------
The earlier matrix labelled nine gates ``CLOSED_BY_DECISION``. That string reads
as "this gate is closed". It is not: it means *a decision exists that would close
this gate if it were adopted*. ``gates_closed`` was 0 the whole time the label was
in use. The disposition is named ``CLOSING_DECISION_IDENTIFIED`` here, and the
legacy string is kept only as ``disposition_legacy`` so earlier reports stay
traceable.

Nothing in this module can close a gate. A gate closes only when a dated,
attributed act with an evidence hash is recorded against it, and no such act
exists in this checkout.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sitewise.project1 import a10_decisions

# ---------------------------------------------------------------------------
# Two vocabularies that were being compared as one
# ---------------------------------------------------------------------------
#
# ``report_availability.<section>.state`` classifies a section at DESIGN time.
# ``report_render_status.statuses`` names what a section may do at RENDER time.
# They are different namespaces and share no value.
#
# ``Section.state`` was filled from the first and tested against the second
# (``== 'REPORTABLE_WITH_VALID_EVIDENCE'``), so the predicate was unsatisfiable
# for every section the contract defines: ``report_availability`` never emits a
# render status. That made A10's C4 refuse every section for a reason that could
# never change -- the silent permanent refusal this correction removes.
#
# The fix is not to reinterpret availability as render status. It is to name
# each vocabulary, keep the availability value as the design ceiling, and let
# the *adopted* render status (decision D-03, ``a10_registers``) be the only
# thing that can make a section reportable. Absent an adoption, no section is
# reportable and that fact is stated in the right vocabulary.

#: ``report_render_status.statuses`` -- the render-time vocabulary.
RENDER_STATUS_REPORTABLE = 'REPORTABLE_WITH_VALID_EVIDENCE'

#: ``report_availability`` states that are not a customer report section.
NON_CUSTOMER_SECTION_STATES = frozenset({
    'NEVER',
    'NOT_A_CUSTOMER_SECTION',
    'SEPARATE_INPUT_PUBLISHER',
    'SEPARATE_INPUT_ENTREPRENEUR_PLAN',
})
#: Renderable, but administrative -- not a measured customer finding.
ADMINISTRATIVE_ONLY_STATE = 'RENDERABLE_ADMINISTRATIVE'
#: Blocked on a stimulus the package does not yet contain (R05).
MISSING_STIMULUS_STATE = 'UNAVAILABLE_MISSING_APPROVED_STIMULUS'

#: ``section_admissibility`` verdicts. ``EVALUABLE`` means the section is a real
#: customer section whose *gates* decide admission; it is not a promise that a
#: gate is closed.
ADMISSIBILITY_EVALUABLE = 'EVALUABLE'
ADMISSIBILITY_NO_CUSTOMER_SECTION = 'NOT_A_CUSTOMER_SECTION'
ADMISSIBILITY_ADMINISTRATIVE_ONLY = 'ADMINISTRATIVE_ONLY'
ADMISSIBILITY_MISSING_STIMULUS = 'MISSING_APPROVED_STIMULUS'

# ---------------------------------------------------------------------------
# Gate taxonomy (CP-R03 §5.2)
# ---------------------------------------------------------------------------
#
# The 24 identities were previously described only by whether the contract
# defined them. That answered "is this a real row" but not "what does this gate
# protect, and is closing it something the owner can actually do". Each identity
# now carries one category and the reason for it.

#: A safety or integrity control that must stay closed until evidence exists.
ESSENTIAL_PRODUCTION_SAFEGUARD = 'ESSENTIAL_PRODUCTION_SAFEGUARD'
#: Restricts what one specific item or claim may say; not a whole-report block.
CLAIM_SPECIFIC_RESTRICTION = 'CLAIM_SPECIFIC_RESTRICTION'
#: Open, but its target can never be published, so it blocks nothing real.
OBSOLETE_DEVELOPMENT_RESTRICTION = 'OBSOLETE_DEVELOPMENT_RESTRICTION'
#: The identifier does not name a gate the contract defines (G01, G03, G07, ...).
INCORRECT_REFERENCE = 'INCORRECT_REFERENCE'
#: Enforced elsewhere in the funnel, so the gate adds no independent control.
REDUNDANT_VALIDATION = 'REDUNDANT_VALIDATION'
#: A decision only the owner (or owner + scientific) can take.
GENUINE_OWNER_POLICY_DECISION = 'GENUINE_OWNER_POLICY_DECISION'
#: Requires a body outside the project (panel, institution, DPO, IRB).
EXTERNAL_INSTITUTIONAL_DEPENDENCY = 'EXTERNAL_INSTITUTIONAL_DEPENDENCY'

_CATEGORIES = frozenset({
    ESSENTIAL_PRODUCTION_SAFEGUARD, CLAIM_SPECIFIC_RESTRICTION,
    OBSOLETE_DEVELOPMENT_RESTRICTION, INCORRECT_REFERENCE,
    REDUNDANT_VALIDATION, GENUINE_OWNER_POLICY_DECISION,
    EXTERNAL_INSTITUTIONAL_DEPENDENCY,
})

#: Category and rationale per matrix gate *name*.
_CATEGORY = {
    'P-1/SD-03 report scope R03-R08': (
        GENUINE_OWNER_POLICY_DECISION,
        'D-03: which R-sections are in scope is an owner adoption, not a defect.'),
    'SD-01 descriptive-only': (
        GENUINE_OWNER_POLICY_DECISION,
        'D-01: the adopted claim register decides which descriptive claims publish.'),
    'SD-02 formal geography': (
        GENUINE_OWNER_POLICY_DECISION,
        'Owner approves the geography vocabulary the report text may use.'),
    'SD-05 area catalogue': (
        GENUINE_OWNER_POLICY_DECISION,
        'Owner approves the published area catalogue.'),
    'SD-09 Q / denominators': (
        ESSENTIAL_PRODUCTION_SAFEGUARD,
        'Fixes the per-question Q/S/A/V denominator definitions the funnel rests on.'),
    'SD-11 minimum publishable cell': (
        ESSENTIAL_PRODUCTION_SAFEGUARD,
        'The privacy floor itself. Its value requires D-02; the control is not optional.'),
    'G04 expert-panel content validity': (
        EXTERNAL_INSTITUTIONAL_DEPENDENCY,
        'Requires the scientific panel; not an act the owner can take alone.'),
    'G05 cognitive/bilingual pretest': (
        EXTERNAL_INSTITUTIONAL_DEPENDENCY,
        'Requires the fielding institution.'),
    'G06 F and feature bank': (
        GENUINE_OWNER_POLICY_DECISION,
        'Feature-bank adoption (Task C + Owner).'),
    'M2 exact offer and R05': (
        GENUINE_OWNER_POLICY_DECISION,
        'Owner + scientific sign-off of the exact offer wording.'),
    'OD-07 unique-response rule': (
        ESSENTIAL_PRODUCTION_SAFEGUARD,
        'One accepted response per respondent; a data-integrity control.'),
    'OD-08 privacy/consent/withdrawal/retention': (
        EXTERNAL_INSTITUTIONAL_DEPENDENCY,
        'Requires DPO and committee sign-off.'),
    'institutional review': (
        EXTERNAL_INSTITUTIONAL_DEPENDENCY,
        'Requires the institutional review board.'),
    'B-17 canonical-spine choice': (
        GENUINE_OWNER_POLICY_DECISION,
        'Owner chooses the canonical spine.'),
    'P-3 demand benchmark for R11': (
        OBSOLETE_DEVELOPMENT_RESTRICTION,
        'R11 is NEVER published, so no benchmark can unblock a customer section.'),
    'ROUTING-01 Q09 route (Q04-gated vs independent)': (
        GENUINE_OWNER_POLICY_DECISION,
        'WS2 scientific + Owner routing decision.'),
    'ROUTING-02 Q10 route (no gate declared)': (
        GENUINE_OWNER_POLICY_DECISION,
        'WS2 scientific + Owner routing decision.'),
    'ROUTING-03 unapproved concept card on Q05/Q10': (
        GENUINE_OWNER_POLICY_DECISION,
        'Approval of the concept card used as Q05/Q10 stimulus.'),
    'ROUTING-04 Q03 hypothetical stem under ESSENTIAL class': (
        CLAIM_SPECIFIC_RESTRICTION,
        'Item-specific stem classification for Q03.'),
}

#: Category and corrected reference per identifier the contract never defines.
#: ``corrected_reference`` is what the source *should* say; ``None`` means the
#: intended gate cannot be recovered from the package and an owner act
#: (D-05..D-20) has to supply it. Nothing here is deleted: an incorrect
#: reference is corrected or reported, never dropped silently.
_UNDEFINED_CATEGORY = {
    'G01': (
        INCORRECT_REFERENCE,
        'G01 is the construct family G01_AREA_ELIGIBILITY in construct_registry: '
        'respondent-answered by Q01/Q02 and measured, never approved. A construct '
        'is measured, not gated, so it must not appear in blocking_gates. Its real '
        'dependency is on measurement, not on an approval act.',
        'G01 is a measurement dependency, not a gate; remove it from '
        'blocking_gates and record it as a construct dependency.'),
    'G03': (
        INCORRECT_REFERENCE,
        'No approval_gate_matrix row: no owner, no status, no closing decision. '
        'Referenced by R03/R06 and by items 2-4 (Q03, Q04, Q05).',
        None),
    'G07': (
        INCORRECT_REFERENCE,
        'No approval_gate_matrix row. Referenced by R03/R08 and by items 0, 1 and 11.',
        None),
    'G08': (
        INCORRECT_REFERENCE,
        'No approval_gate_matrix row. Referenced by R03/R04/R08 and item 0.',
        None),
    'G10': (
        INCORRECT_REFERENCE,
        'No approval_gate_matrix row, and referenced by no item: R03/R04 only.',
        None),
}

#: ``.../backend/src/sitewise/project1/a10_gates.py`` → ``.../backend``.
BACKEND = Path(__file__).resolve().parents[3]
CUST03 = (BACKEND / 'src' / 'sitewise' / 'customer_contracts' / 'reference'
          / 'CUST_RECOVERY_20261027'
          / 'CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json')

CLOSING_DECISION_IDENTIFIED = 'CLOSING_DECISION_IDENTIFIED'
EXTERNAL_APPROVAL_REQUIRED = 'EXTERNAL_APPROVAL_REQUIRED'
NO_CLOSING_DECISION = 'NO_CLOSING_DECISION'
TARGET_UNREACHABLE = 'TARGET_UNREACHABLE'
GATE_ID_UNDEFINED = 'GATE_ID_UNDEFINED'
#: The identifier names a *construct*, not a gate, but appears in a gate field.
#: ``G01`` is ``G01_AREA_ELIGIBILITY`` in ``construct_registry`` — respondent-
#: answered, implemented by Q01/Q02, and measured rather than approved. It has
#: no matrix row because it was never a gate; it is a category error in the
#: source contract, which is a different defect from an undefined gate and calls
#: for a different correction.
CONSTRUCT_ID_IN_GATE_FIELD = 'CONSTRUCT_ID_IN_GATE_FIELD'

_LEGACY = {CLOSING_DECISION_IDENTIFIED: 'CLOSED_BY_DECISION'}

#: Gate names no owner decision in this register can close.
EXTERNAL = {
    'G05 cognitive/bilingual pretest': 'requires the fielding institution',
    'institutional review': 'requires the institutional review board',
    'OD-08 privacy/consent/withdrawal/retention': 'requires DPO and committee sign-off',
}

#: Gates formally open whose target cannot be published at all.
UNREACHABLE = {
    'P-3 demand benchmark for R11': 'R11 is NEVER in report_availability',
}


@dataclass(frozen=True)
class Gate:
    #: The full matrix name, or the bare identifier when the matrix omits it.
    gate: str
    #: The identifier sections reference (``G04``, ``SD-11``, ``ROUTING-02``).
    gate_id: str
    owner: str
    status: str
    closing_decision: str | None
    disposition: str
    note: str | None = None
    defined: bool = True
    #: One of the seven categories. Every identity has one, including the
    #: undefined references, so a reader never has to infer "is this real".
    category: str = INCORRECT_REFERENCE
    #: Why this category was chosen. Required for a classification to be usable.
    rationale: str = ''
    #: What an incorrect reference should say instead, when recoverable.
    corrected_reference: str | None = None

    @property
    def closed(self) -> bool:
        """A gate is never closed by a disposition. No closure evidence exists."""
        return False

    @property
    def disposition_legacy(self) -> str | None:
        return _LEGACY.get(self.disposition)

    def as_dict(self) -> dict:
        return {
            'gate': self.gate,
            'gate_id': self.gate_id,
            'owner': self.owner,
            'status': self.status,
            'closing_decision': self.closing_decision,
            'disposition': self.disposition,
            'disposition_legacy': self.disposition_legacy,
            'defined': self.defined,
            'closed': self.closed,
            'category': self.category,
            'rationale': self.rationale,
            'corrected_reference': self.corrected_reference,
            'note': self.note,
        }


@dataclass(frozen=True)
class Section:
    section: str
    #: The contract's ``report_availability`` state -- the design ceiling.
    availability_state: str
    requires_v: bool | None
    blocking_gate_ids: tuple[str, ...]
    items: tuple[str, ...]
    may_render_a_measurement: bool
    #: The render status the owner has adopted for this section (D-03), or
    #: ``None`` when D-03 has decided nothing. Only an adopted
    #: ``REPORTABLE_WITH_VALID_EVIDENCE`` makes the section reportable: the
    #: availability value alone never does.
    adopted_report_status: str | None = None

    @property
    def state(self) -> str:
        """What a reader should see: the adopted render status if any, else the
        design availability. Kept under the old name so existing renderers and
        the section contract keep reading the same attribute."""
        return self.adopted_report_status or self.availability_state

    @property
    def reportable_with_valid_evidence(self) -> bool:
        """True only when D-03 adopted ``REPORTABLE_WITH_VALID_EVIDENCE``.

        The availability state is deliberately not consulted: it is a different
        vocabulary, and comparing it here was the unsatisfiable predicate this
        property used to be.
        """
        return self.adopted_report_status == RENDER_STATUS_REPORTABLE

    @property
    def admissibility(self) -> str:
        """Whether the section is a real customer section at all."""
        return _admissibility_of(self.availability_state)

    @property
    def is_customer_section(self) -> bool:
        return self.admissibility == ADMISSIBILITY_EVALUABLE


def _admissibility_of(availability: str | None) -> str:
    state = str(availability or '')
    if state in NON_CUSTOMER_SECTION_STATES:
        return ADMISSIBILITY_NO_CUSTOMER_SECTION
    if state == ADMINISTRATIVE_ONLY_STATE:
        return ADMISSIBILITY_ADMINISTRATIVE_ONLY
    if state == MISSING_STIMULUS_STATE:
        return ADMISSIBILITY_MISSING_STIMULUS
    return ADMISSIBILITY_EVALUABLE


def admissibility_of_availability(state: str | None) -> str:
    """Public form of the availability -> admissibility mapping."""
    return _admissibility_of(state)


def section_admissibility(section: object) -> str:
    """Admissibility for any section-like object.

    Accepts the production :class:`Section`, the synthetic section, or a plain
    object: the availability value is read from ``availability_state`` when
    present and from ``state`` otherwise, because the synthetic provider records
    its render status in ``state``.
    """
    if section is None:
        return ADMISSIBILITY_NO_CUSTOMER_SECTION
    availability = getattr(section, 'availability_state', None)
    if availability is None:
        candidate = getattr(section, 'state', None)
        if candidate == RENDER_STATUS_REPORTABLE:
            return ADMISSIBILITY_EVALUABLE
        availability = candidate
    return _admissibility_of(availability)


@lru_cache(maxsize=1)
def _contract() -> dict:
    return json.loads(CUST03.read_text(encoding='utf-8'))


def _gate_id(name: str) -> str:
    return name.split(' ', 1)[0]


def contract_version() -> str:
    """The instrument contract's own spec version, used as the section version.

    ``report_availability`` carries no per-section version, so the contract's
    ``spec_version`` is the only honest version identity available. Recording it
    is better than leaving the field empty, and it is named as what it is.
    """
    contract = _contract()
    return str(contract.get('spec_version') or 'UNKNOWN')


@lru_cache(maxsize=1)
def _matrix_gates() -> tuple[Gate, ...]:
    rows = _contract()['approval_gate_matrix']['rows']
    out: list[Gate] = []
    for row in rows:
        name = row['gate']
        decision = a10_decisions.gate_decision(name)
        if decision is not None:
            disposition = CLOSING_DECISION_IDENTIFIED
        elif name in EXTERNAL:
            disposition = EXTERNAL_APPROVAL_REQUIRED
        elif name in UNREACHABLE:
            disposition = TARGET_UNREACHABLE
        else:
            disposition = NO_CLOSING_DECISION
        category, rationale = _CATEGORY.get(
            name, (GENUINE_OWNER_POLICY_DECISION,
                   'Matrix gate without an explicit classification.'))
        out.append(Gate(
            gate=name, gate_id=_gate_id(name), owner=row['owner'],
            status=row['status'], closing_decision=decision,
            disposition=disposition,
            category=category, rationale=rationale,
            note=EXTERNAL.get(name) or UNREACHABLE.get(name)))
    return tuple(out)


@lru_cache(maxsize=1)
def referenced_gate_ids() -> tuple[str, ...]:
    """Every gate identifier a section or item depends on, sorted."""
    contract = _contract()
    ids: set[str] = set()
    for state in contract['report_availability'].values():
        if isinstance(state, dict):
            ids.update(state.get('blocking_gates') or ())
    for item in contract.get('items') or ():
        ids.update(item.get('gate_dependencies') or ())
    return tuple(sorted(ids))


@lru_cache(maxsize=1)
def construct_families() -> frozenset[str]:
    """The construct identifier families the contract actually defines.

    ``construct_registry`` keys look like ``G01_AREA_AFFILIATION``; the family
    is the leading token. ``G01`` and ``G02`` are the only G-families defined,
    and both are constructs — one respondent-answered, one a rule-based
    administrative control (``taxonomy_crosswalk.QUALITY_OR_CONTEXT``).
    """
    registry = _contract().get('construct_registry') or {}
    return frozenset(str(key).split('_', 1)[0] for key in registry)


@lru_cache(maxsize=1)
def gate_dependencies() -> dict[str, dict]:
    """Where each referenced identifier is used, resolved to real rows.

    The earlier count of "five undefined gates" was right about the count and
    silent about the usage: ``G01`` is a dependency of 11 of the 13 items and
    ``G10`` of none. A reader cannot judge which of the five matters without
    that difference, so it is computed rather than summarised.
    """
    contract = _contract()
    out: dict[str, dict] = {}
    for gate_id in referenced_gate_ids():
        sections = sorted(
            section_id
            for section_id, state in contract['report_availability'].items()
            if isinstance(state, dict)
            and gate_id in (state.get('blocking_gates') or ()))
        items = sorted(
            str(item.get('id'))
            for item in (contract.get('items') or ())
            if gate_id in (item.get('gate_dependencies') or ()))
        out[gate_id] = {
            'sections': sections,
            'items': items,
            'item_count': len(items),
            'blocks_sections': bool(sections),
        }
    return out


@lru_cache(maxsize=1)
def gates() -> tuple[Gate, ...]:
    """All gate identities: matrix rows first, then the unresolved identifiers."""
    known = {g.gate_id for g in _matrix_gates()}
    families = construct_families()
    undefined: list[Gate] = []
    for gate_id in referenced_gate_ids():
        if gate_id in known:
            continue
        category, rationale, corrected = _UNDEFINED_CATEGORY.get(
            gate_id, (INCORRECT_REFERENCE,
                      'Referenced but not classified; treat as an incorrect '
                      'reference until an owner act supplies the mapping.', None))
        if gate_id in families:
            undefined.append(Gate(
                gate=f'{gate_id} (a construct identifier, not a gate)',
                gate_id=gate_id, owner='UNASSIGNED',
                status='CONSTRUCT_NOT_A_GATE',
                closing_decision=None,
                disposition=CONSTRUCT_ID_IN_GATE_FIELD,
                category=category, rationale=rationale,
                corrected_reference=corrected,
                note=(f'{gate_id} is defined in construct_registry as a '
                      'construct family, not as an approval gate. It appears in '
                      'blocking_gates/gate_dependencies, where a gate identifier '
                      'is expected. A construct is measured, not approved, so no '
                      'decision can close it: the reference has to be corrected '
                      'to the gate that actually governs it.'),
                defined=False))
            continue
        undefined.append(Gate(
            gate=f'{gate_id} (undefined in approval_gate_matrix)',
            gate_id=gate_id, owner='UNASSIGNED', status='UNDEFINED_IN_CONTRACT',
            closing_decision=None, disposition=GATE_ID_UNDEFINED,
            category=category, rationale=rationale,
            corrected_reference=corrected,
            note='Referenced by blocking_gates/gate_dependencies but has no '
                 'approval_gate_matrix row: no owner, no status, no closing '
                 'decision. Cannot be closed until the contract defines it.',
            defined=False))
    return _matrix_gates() + tuple(undefined)


@lru_cache(maxsize=1)
def gate_map() -> dict[str, Gate]:
    """Keyed by identifier, because that is what sections reference."""
    return {g.gate_id: g for g in gates()}


def adopted_report_status_map() -> dict[str, str]:
    """Decision D-03: sections the owner declared ``REPORTABLE_WITH_VALID_EVIDENCE``.

    Returns ``{}`` whenever no adoption record is present or readable -- the
    documented state before an owner act, and the state of this checkout. A
    record that exists but is unusable is surfaced by
    :func:`a10_registers.load_adopted_reportable_sections` (as a defect) rather
    than swallowed here; this function still returns ``{}`` so an unreadable
    record can never invent an admission.
    """
    try:
        from sitewise.project1 import a10_registers

        outcome = a10_registers.load_adopted_reportable_sections()
    except Exception:  # noqa: BLE001 - a section read must not raise
        return {}
    if not outcome.usable or not isinstance(outcome.payload, dict):
        return {}
    return {str(k): str(v) for k, v in outcome.payload.items()}


@lru_cache(maxsize=1)
def sections() -> tuple[Section, ...]:
    from sitewise.project1.explanation_registry import load_registry
    availability = _contract()['report_availability']
    adopted = adopted_report_status_map()
    reg = load_registry()
    items_by_section: dict[str, list[str]] = {}
    for question_id, entry in reg.questions.items():
        for section in entry.report_sections:
            items_by_section.setdefault(section, []).append(question_id)
    out: list[Section] = []
    for section_id, state in availability.items():
        if not isinstance(state, dict):
            out.append(Section(section=section_id, availability_state=str(state),
                               requires_v=None, blocking_gate_ids=(), items=(),
                               may_render_a_measurement=False,
                               adopted_report_status=adopted.get(section_id)))
            continue
        resolved = str(state.get('state') or state.get('render_state') or '')
        requires_v = state.get('requires_V')
        out.append(Section(
            section=section_id,
            availability_state=resolved,
            requires_v=requires_v,
            blocking_gate_ids=tuple(state.get('blocking_gates') or ()),
            items=tuple(items_by_section.get(section_id, ())),
            may_render_a_measurement=bool(
                requires_v is not False
                and resolved not in ('NEVER', 'NOT_A_CUSTOMER_SECTION',
                                     'SEPARATE_INPUT_PUBLISHER',
                                     'SEPARATE_INPUT_ENTREPRENEUR_PLAN')),
            adopted_report_status=adopted.get(section_id),
        ))
    return tuple(out)


@lru_cache(maxsize=1)
def section_map() -> dict[str, Section]:
    return {s.section: s for s in sections()}


def reload_sections() -> None:
    """Drop the cached section view so a newly adopted D-03 is picked up.

    ``sections()`` and ``section_map()`` are cached for the hot admission path.
    An adoption is a restart-scale event, but a readiness read or a test must be
    able to observe a record that was configured after first use, so both caches
    are cleared here.
    """
    sections.cache_clear()
    section_map.cache_clear()


def open_gates_for_section(section_id: str) -> tuple[Gate, ...]:
    """Every gate blocking ``section_id`` that is not closed.

    All of them, always — because no closure evidence exists. The filter on
    ``closed`` stays so that the day an act is recorded the adapter honours it
    without a code change.
    """
    section = section_map().get(section_id)
    if section is None:
        return ()
    resolved = (gate_map().get(gid) for gid in section.blocking_gate_ids)
    return tuple(g for g in resolved if g is not None and not g.closed)


def undefined_gate_ids() -> tuple[str, ...]:
    return tuple(g.gate_id for g in gates() if not g.defined)


def substantive_gates_for_section(section_id: str) -> tuple[Gate, ...]:
    """Open gates for a section that represent a *real* control.

    ``INCORRECT_REFERENCE`` identifiers are excluded: an undefined or
    misapplied identifier is a contract defect, not a substantive hold, and
    must not be reported as though closing it were possible.
    """
    return tuple(g for g in open_gates_for_section(section_id)
                 if g.category != INCORRECT_REFERENCE)


def defective_gates_for_section(section_id: str) -> tuple[Gate, ...]:
    """Open gates for a section whose identifier does not name a real gate."""
    return tuple(g for g in open_gates_for_section(section_id)
                 if g.category == INCORRECT_REFERENCE)


def admission_defects() -> tuple[dict, ...]:
    """Every referenced identifier that is not a gate the contract defines.

    Reported, never deleted: an incorrect reference has to be corrected in the
    contract or named by an owner act, and until then a section blocked only by
    one must not look permanently and substantively refused.
    """
    deps = gate_dependencies()
    out: list[dict] = []
    for gate in gates():
        if gate.category != INCORRECT_REFERENCE:
            continue
        out.append({
            'gate_id': gate.gate_id,
            'appears_as': gate.gate,
            'disposition': gate.disposition,
            'rationale': gate.rationale,
            'corrected_reference': gate.corrected_reference,
            'blocks_sections': list(deps.get(gate.gate_id, {}).get('sections', [])),
        })
    return tuple(out)


def gate_category_map() -> dict[str, str]:
    """Identifier -> category, for the whole register."""
    return {g.gate_id: g.category for g in gates()}


@lru_cache(maxsize=1)
def canonical_section_ids() -> frozenset[str]:
    """The canonical R-ids the contract permits as section identifiers."""
    obj = _contract().get('report_sections') or {}
    return frozenset(str(x) for x in (obj.get('canonical_ids') or ()))


@lru_cache(maxsize=1)
def render_statuses() -> frozenset[str]:
    """The ``report_render_status`` vocabulary -- what a section may do at render."""
    obj = _contract().get('report_render_status') or {}
    return frozenset(str(x) for x in (obj.get('statuses') or {}))


def counts() -> dict[str, object]:
    gs = gates()
    by_disposition: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for gate in gs:
        by_disposition[gate.disposition] = by_disposition.get(gate.disposition, 0) + 1
        by_category[gate.category] = by_category.get(gate.category, 0) + 1
    matrix = [g for g in gs if g.defined]
    return {
        'gate_identities_total': len(gs),
        'matrix_gates': len(matrix),
        'undefined_gate_ids': len(gs) - len(matrix),
        # Split the five into what they actually are. Both counts are needed:
        # one says how many identifiers are unclosable, the other says why.
        'construct_id_references': sorted(
            g.gate_id for g in gs
            if g.disposition == CONSTRUCT_ID_IN_GATE_FIELD),
        'truly_undefined_gate_ids': sorted(
            g.gate_id for g in gs if g.disposition == GATE_ID_UNDEFINED),
        'gates_closed': sum(1 for g in gs if g.closed),
        'gates_with_a_closing_decision': sum(1 for g in gs if g.closing_decision),
        'gates_without_a_closing_decision': sum(1 for g in gs if not g.closing_decision),
        'by_disposition': dict(sorted(by_disposition.items())),
        'by_category': dict(sorted(by_category.items())),
        'incorrect_references': sorted(
            g.gate_id for g in gs if g.category == INCORRECT_REFERENCE),
        'owner_decisions': sorted(
            g.gate_id for g in gs
            if g.category == GENUINE_OWNER_POLICY_DECISION),
        'dependencies': gate_dependencies(),
        'defects': [d['gate_id'] for d in admission_defects()],
        'decisions': a10_decisions.counts(),
    }


__all__ = [
    'ADMINISTRATIVE_ONLY_STATE', 'ADMISSIBILITY_ADMINISTRATIVE_ONLY',
    'ADMISSIBILITY_EVALUABLE', 'ADMISSIBILITY_MISSING_STIMULUS',
    'ADMISSIBILITY_NO_CUSTOMER_SECTION', 'CLAIM_SPECIFIC_RESTRICTION',
    'CLOSING_DECISION_IDENTIFIED', 'CONSTRUCT_ID_IN_GATE_FIELD',
    'ESSENTIAL_PRODUCTION_SAFEGUARD', 'EXTERNAL', 'EXTERNAL_APPROVAL_REQUIRED',
    'EXTERNAL_INSTITUTIONAL_DEPENDENCY', 'GATE_ID_UNDEFINED',
    'GENUINE_OWNER_POLICY_DECISION', 'INCORRECT_REFERENCE',
    'MISSING_STIMULUS_STATE', 'NON_CUSTOMER_SECTION_STATES',
    'NO_CLOSING_DECISION', 'OBSOLETE_DEVELOPMENT_RESTRICTION',
    'REDUNDANT_VALIDATION', 'RENDER_STATUS_REPORTABLE', 'TARGET_UNREACHABLE',
    'UNREACHABLE', 'Gate', 'Section', 'admission_defects',
    'admissibility_of_availability', 'adopted_report_status_map',
    'canonical_section_ids', 'construct_families',
    'counts', 'defective_gates_for_section', 'gate_category_map',
    'gate_dependencies', 'gate_map', 'gates', 'open_gates_for_section',
    'referenced_gate_ids', 'reload_sections', 'render_statuses',
    'section_admissibility', 'section_map', 'sections',
    'substantive_gates_for_section', 'undefined_gate_ids',
]
