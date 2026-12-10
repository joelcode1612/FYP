"""A10 adoption loading: the path from a policy record to the evaluator.

The gap this closes
-------------------
``AdmissionEvaluator`` defaults to ``AdoptedClaimRegister.empty()`` and to an
``AdmissionPolicy`` whose ``floor_value`` is ``None``. Both defaults are correct
— they refuse everything — but they are *indistinguishable* from a deployment
whose adoption record exists, is valid, and simply failed to load. Two very
different situations produced the same observable output ("nothing is
admitted"):

* no owner act has been recorded, so the system is behaving exactly as designed;
* an owner act exists, the process cannot read it, and the report is silently
  withholding evidence the owner already authorised.

Only the first is acceptable. This module makes the difference observable. It
loads an adoption record from a declared location, verifies it, and returns a
status that says which of the two happened. It does not, and cannot, create an
adoption: every record must carry a dated, attributed act with an evidence
hash, and every claim it approves must already exist in the proposal.

Why a file and not a table
--------------------------
The adoption acts are governance documents — a panel sign-off, a DPO
memorandum, an owner minute. Their identity is the document, not a row. Pinning
the file's own SHA-256 is what makes "the policy in force" a checkable claim
rather than a convention, and it needs no schema change: the two settings below
are configuration, not storage. When an adoption is eventually stored in the
database, this module is the single place that has to learn to read it, and
every caller keeps its current shape.

The record formats
------------------
Claim register (decision D-01)::

    {
      "contract_version": "a10-claim-register-adoption/1",
      "decision_id": "D-01",
      "adopted_by": "<attributed person or body>",
      "adopted_at": "<ISO-8601 instant>",
      "authority_basis": "<the document this act is recorded in>",
      "evidence_hash": "<64 hex>",
      "claims": [
        {"claim_id": "<an id from PROPOSED_CLAIMS>",
         "authority_basis": "<where this claim is approved>",
         "evidence_hash": "<64 hex>"}
      ]
    }

A claim entry may only *reference* a proposed claim. It cannot supply claim
text, a section, or a construct: an adoption approves a proposal, it never
authors one. That is enforced here rather than trusted.

Suppression policy (decision D-02)::

    {
      "contract_version": "a10-suppression-policy-adoption/1",
      "decision_id": "D-02",
      "policy_version": "<version string recorded on every decision>",
      "floor_value": <integer >= 2>,
      "adopted_by": "<attributed person or body>",
      "adopted_at": "<ISO-8601 instant>",
      "authority_basis": "<the document this act is recorded in>",
      "evidence_hash": "<64 hex>",
      "structural_controls": ["COMPLEMENTARY_SUPPRESSION", ...],
      "expected_cohort_scope": "<optional>",
      "max_snapshot_age_days": <integer or null>
    }

``floor_value: null`` is a valid record of an undecided policy and loads as
``NOT_ADOPTED``, because a floor nobody set is not a floor. It is kept distinct
from a malformed record so an operator can tell "the DPO has not decided" from
"the DPO's decision is unreadable".
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from sitewise.project1.a10 import AdmissionEvaluator, AdmissionPolicy
from sitewise.project1.a10_claims import (
    PROPOSED_BY_ID,
    AdoptedClaimRegister,
    Claim,
)

ADOPTION_CONTRACT_VERSION = 'a10-adoption/1'
CLAIM_RECORD_VERSION = 'a10-claim-register-adoption/1'
POLICY_RECORD_VERSION = 'a10-suppression-policy-adoption/1'
REPORTABLE_SECTIONS_RECORD_VERSION = 'a10-reportable-sections-adoption/1'

#: A record was found, verified, and yields a usable policy object.
ADOPTED = 'ADOPTED'
#: No source is declared, so no record was looked for. Not an error.
NOT_CONFIGURED = 'NOT_CONFIGURED'
#: A source is declared and no record exists there.
NO_RECORD = 'NO_RECORD'
#: A source is declared and the record cannot be read.
SOURCE_UNREADABLE = 'SOURCE_UNREADABLE'
#: The record exists but does not satisfy its own contract.
RECORD_INVALID = 'RECORD_INVALID'
#: The record exists and reads, but its digest is not the pinned one.
HASH_MISMATCH = 'HASH_MISMATCH'
#: The record is well formed and records that the decision has not been taken.
NOT_ADOPTED = 'NOT_ADOPTED'

#: Statuses that mean "the decision exists and is usable".
_USABLE = frozenset({ADOPTED})
#: Statuses that mean "the question was not answered by a missing file".
#: ``NOT_CONFIGURED`` and ``NO_RECORD`` are the ordinary state of this
#: checkout; they are reported, never raised.
_ABSENCE = frozenset({NOT_CONFIGURED, NO_RECORD})

_HEX = frozenset('0123456789abcdef')

#: The decision each record answers. Named so a report can tell an operator
#: which act is outstanding instead of printing an empty list.
CLAIM_REGISTER_DECISION = 'D-01'
SUPPRESSION_POLICY_DECISION = 'D-02'
REPORTABLE_SECTIONS_DECISION = 'D-03'

#: A floor below 2 cannot protect anything: a cell of 1 is a person. The same
#: bound ``evaluate_suppression`` enforces, restated where the record is
#: validated so a bad record is refused at load rather than at first admission.
MINIMUM_FLOOR = 2


@dataclass(frozen=True)
class AdoptionOutcome:
    """The result of looking for one adoption record.

    ``payload`` is the usable object when ``status == ADOPTED`` and ``None``
    otherwise. It is typed ``object`` because the two records yield different
    things — an ``AdoptedClaimRegister`` and an ``AdmissionPolicy`` — and a
    caller that has not checked the status must not be able to assume which.
    """

    kind: str
    decision_id: str
    status: str
    reason: str
    source: str = ''
    source_sha256: str = ''
    expected_sha256: str = ''
    adopted_by: str = ''
    adopted_at: str = ''
    authority_basis: str = ''
    #: The act's own evidence digest, distinct from the file digest: the file
    #: says which document is in force, this says what the act was recorded
    #: against.
    evidence_hash: str = ''
    item_count: int = 0
    payload: object | None = None

    @property
    def usable(self) -> bool:
        return self.status in _USABLE

    @property
    def absent(self) -> bool:
        """True when nothing was found because nothing was declared or stored."""
        return self.status in _ABSENCE

    @property
    def is_defect(self) -> bool:
        """True when a record was expected and the attempt to use it failed.

        A ``NO_RECORD`` is not a defect: it is the documented state before an
        owner act. A ``SOURCE_UNREADABLE``, ``RECORD_INVALID`` or
        ``HASH_MISMATCH`` is: something exists and the process cannot honour it.
        """
        return self.status in (SOURCE_UNREADABLE, RECORD_INVALID, HASH_MISMATCH)

    def as_dict(self) -> dict:
        return {
            'kind': self.kind,
            'decision_id': self.decision_id,
            'status': self.status,
            'reason': self.reason,
            'source': self.source,
            'source_sha256': self.source_sha256,
            'expected_sha256': self.expected_sha256,
            'adopted_by': self.adopted_by,
            'adopted_at': self.adopted_at,
            'authority_basis': self.authority_basis,
            'evidence_hash': self.evidence_hash,
            'item_count': self.item_count,
            'usable': self.usable,
            'is_defect': self.is_defect,
        }


# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------

def _settings():
    from sitewise.core.config import settings

    return settings


def claim_register_source() -> tuple[str, str]:
    """The declared claim-register path and its pinned digest, if any."""
    s = _settings()
    return (str(getattr(s, 'project1_a10_claim_register_path', '') or ''),
            str(getattr(s, 'project1_a10_claim_register_sha256', '') or ''))


def suppression_policy_source() -> tuple[str, str]:
    """The declared suppression-policy path and its pinned digest, if any."""
    s = _settings()
    return (str(getattr(s, 'project1_a10_suppression_policy_path', '') or ''),
            str(getattr(s, 'project1_a10_suppression_policy_sha256', '') or ''))


def reportable_sections_source() -> tuple[str, str]:
    """The declared D-03 reportable-sections path and its pinned digest, if any."""
    s = _settings()
    return (str(getattr(s, 'project1_a10_reportable_sections_path', '') or ''),
            str(getattr(s, 'project1_a10_reportable_sections_sha256', '') or ''))


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_hex64(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _HEX


def _is_instant(value: object) -> bool:
    if not isinstance(value, str) or len(value) < 10:
        return False
    try:
        datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return False
    return True


def _read(
    *, kind: str, decision_id: str, path: str, expected_sha256: str,
) -> tuple[dict | None, AdoptionOutcome]:
    """Read and parse one record, or return the outcome that explains why not."""
    base = dict(kind=kind, decision_id=decision_id, source=path,
                expected_sha256=expected_sha256)

    if not path:
        return None, AdoptionOutcome(
            **base, status=NOT_CONFIGURED,
            reason=f'NO_ADOPTION_SOURCE_CONFIGURED:{decision_id}')

    resolved = Path(path)
    if not resolved.is_file():
        return None, AdoptionOutcome(
            **base, status=NO_RECORD,
            reason=f'NO_ADOPTION_RECORD_AT_DECLARED_SOURCE:{decision_id}')

    try:
        raw = resolved.read_bytes()
        actual = hashlib.sha256(raw).hexdigest()
    except OSError:
        return None, AdoptionOutcome(
            **base, status=SOURCE_UNREADABLE,
            reason=f'ADOPTION_RECORD_UNREADABLE:{decision_id}')

    base['source_sha256'] = actual

    if expected_sha256 and actual != expected_sha256:
        # The pin is what makes "the policy in force" checkable. A record whose
        # bytes changed is not the document that was adopted, even if it parses.
        return None, AdoptionOutcome(
            **base, status=HASH_MISMATCH,
            reason=f'ADOPTION_RECORD_DIGEST_MISMATCH:{decision_id}')

    try:
        document = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, AdoptionOutcome(
            **base, status=RECORD_INVALID,
            reason=f'ADOPTION_RECORD_NOT_JSON:{decision_id}')

    if not isinstance(document, dict):
        return None, AdoptionOutcome(
            **base, status=RECORD_INVALID,
            reason=f'ADOPTION_RECORD_NOT_AN_OBJECT:{decision_id}')

    return document, AdoptionOutcome(**base, status=ADOPTED, reason='')


def _act(document: dict) -> tuple[dict, str] | tuple[None, str]:
    """The common act fields every record must carry, or the reason it fails."""
    adopted_by = document.get('adopted_by')
    adopted_at = document.get('adopted_at')
    authority_basis = document.get('authority_basis')
    evidence_hash = document.get('evidence_hash')

    if not isinstance(adopted_by, str) or len(adopted_by.strip()) < 3:
        return None, 'ADOPTION_ACT_NOT_ATTRIBUTED'
    if not _is_instant(adopted_at):
        return None, 'ADOPTION_ACT_NOT_DATED'
    if not isinstance(authority_basis, str) or len(authority_basis.strip()) < 8:
        return None, 'ADOPTION_ACT_WITHOUT_AUTHORITY_BASIS'
    if not _is_hex64(evidence_hash):
        return None, 'ADOPTION_ACT_WITHOUT_EVIDENCE_HASH'
    return {'adopted_by': adopted_by, 'adopted_at': adopted_at,
            'authority_basis': authority_basis,
            'evidence_hash': evidence_hash}, ''


# ---------------------------------------------------------------------------
# The claim register
# ---------------------------------------------------------------------------

def load_adopted_claim_register(
    path: str | None = None, *, expected_sha256: str | None = None,
) -> AdoptionOutcome:
    """Load decision D-01's adopted claim register, or say why it is absent.

    A claim entry may only reference an id that already exists in
    ``PROPOSED_CLAIMS``. The returned claim is the *proposed* claim with the
    act's approval attached, so an adoption record cannot introduce claim text,
    move a claim to another section, or attach it to another item. A record that
    tries is refused whole — a partial adoption would be worse than none,
    because it would make the register look fuller than the owner approved.
    """
    default_path, default_sha = claim_register_source()
    path = default_path if path is None else path
    expected_sha256 = default_sha if expected_sha256 is None else expected_sha256

    document, outcome = _read(
        kind='CLAIM_REGISTER', decision_id=CLAIM_REGISTER_DECISION,
        path=path, expected_sha256=expected_sha256)
    if document is None:
        return outcome

    if document.get('contract_version') != CLAIM_RECORD_VERSION:
        return replace(outcome, status=RECORD_INVALID,
                       reason='CLAIM_REGISTER_VERSION_UNRECOGNISED')
    if document.get('decision_id') not in (None, CLAIM_REGISTER_DECISION):
        # A record for a different decision must not be accepted here, or D-03
        # could be satisfied by filing it under D-01's name.
        return replace(outcome, status=RECORD_INVALID,
                       reason='CLAIM_REGISTER_DECISION_MISMATCH')

    act, failure = _act(document)
    if act is None:
        return replace(outcome, status=RECORD_INVALID, reason=failure)

    entries = document.get('claims')
    if not isinstance(entries, list) or not entries:
        # An adopted register with no claims would satisfy C2 while authorising
        # nothing, which reads as "approved" everywhere downstream.
        return replace(outcome, status=RECORD_INVALID,
                       reason='CLAIM_REGISTER_EMPTY')

    adopted: list[Claim] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            return replace(outcome, status=RECORD_INVALID,
                           reason='CLAIM_ENTRY_NOT_AN_OBJECT')
        claim_id = entry.get('claim_id')
        if not isinstance(claim_id, str) or not claim_id:
            return replace(outcome, status=RECORD_INVALID,
                           reason='CLAIM_ENTRY_WITHOUT_ID')
        if claim_id in seen:
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'CLAIM_ENTRY_DUPLICATED:{claim_id}')
        seen.add(claim_id)

        proposed = PROPOSED_BY_ID.get(claim_id)
        if proposed is None:
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'CLAIM_NOT_IN_PROPOSAL:{claim_id}')

        entry_basis = entry.get('authority_basis')
        entry_hash = entry.get('evidence_hash')
        if not isinstance(entry_basis, str) or len(entry_basis.strip()) < 8:
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'CLAIM_ENTRY_WITHOUT_AUTHORITY_BASIS:{claim_id}')
        if not _is_hex64(entry_hash):
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'CLAIM_ENTRY_WITHOUT_EVIDENCE_HASH:{claim_id}')

        # The text, section and construct come from the proposal, never from
        # the record. ``approved`` is the only field the act may set.
        adopted.append(replace(proposed, approved=True,
                               authority_basis=entry_basis,
                               evidence_hash=entry_hash))

    try:
        register = AdoptedClaimRegister.from_adoption(adopted)
    except ValueError as exc:  # the register's own guard, surfaced as a status
        return replace(outcome, status=RECORD_INVALID,
                       reason=str(exc).split(':', 1)[0])

    return replace(outcome, payload=register, item_count=len(register), **act)


# ---------------------------------------------------------------------------
# The suppression policy
# ---------------------------------------------------------------------------

def load_admission_policy(
    path: str | None = None, *, expected_sha256: str | None = None,
) -> AdoptionOutcome:
    """Load decision D-02's approved suppression policy, or say why it is absent.

    ``floor_value: null`` is recorded as ``NOT_ADOPTED`` rather than as an
    invalid record: it is a true statement that the DPO has not set a floor, and
    the evaluator already refuses on it. A floor of 0 or 1 is ``RECORD_INVALID``
    instead, because such a policy claims to be approved while being unable to
    protect a single respondent.
    """
    default_path, default_sha = suppression_policy_source()
    path = default_path if path is None else path
    expected_sha256 = default_sha if expected_sha256 is None else expected_sha256

    document, outcome = _read(
        kind='SUPPRESSION_POLICY', decision_id=SUPPRESSION_POLICY_DECISION,
        path=path, expected_sha256=expected_sha256)
    if document is None:
        return outcome

    if document.get('contract_version') != POLICY_RECORD_VERSION:
        return replace(outcome, status=RECORD_INVALID,
                       reason='SUPPRESSION_POLICY_VERSION_UNRECOGNISED')
    if document.get('decision_id') not in (None, SUPPRESSION_POLICY_DECISION):
        return replace(outcome, status=RECORD_INVALID,
                       reason='SUPPRESSION_POLICY_DECISION_MISMATCH')

    act, failure = _act(document)
    if act is None:
        return replace(outcome, status=RECORD_INVALID, reason=failure)

    policy_version = document.get('policy_version')
    if not isinstance(policy_version, str) or not policy_version:
        return replace(outcome, status=RECORD_INVALID,
                       reason='SUPPRESSION_POLICY_WITHOUT_VERSION')

    floor = document.get('floor_value', 'MISSING')
    if floor is None:
        return replace(outcome, status=NOT_ADOPTED,
                       reason='SUPPRESSION_FLOOR_NOT_SET_IN_RECORD',
                       item_count=0, **act)
    if not isinstance(floor, int) or isinstance(floor, bool):
        return replace(outcome, status=RECORD_INVALID,
                       reason='SUPPRESSION_FLOOR_NOT_AN_INTEGER')
    if floor < MINIMUM_FLOOR:
        return replace(outcome, status=RECORD_INVALID,
                       reason='SUPPRESSION_FLOOR_BELOW_MINIMUM')

    controls = document.get('structural_controls')
    if controls is None:
        # A record that names no controls is read as the default set, and the
        # set is recorded on the policy so a reader can see what was applied.
        controls = list(AdmissionPolicy(policy_version=policy_version,
                                        floor_value=floor).structural_controls)
    if (not isinstance(controls, list) or not controls
            or not all(isinstance(c, str) and c for c in controls)):
        return replace(outcome, status=RECORD_INVALID,
                       reason='SUPPRESSION_CONTROLS_INVALID')

    max_age = document.get('max_snapshot_age_days')
    if max_age is not None and (not isinstance(max_age, int)
                                or isinstance(max_age, bool) or max_age < 0):
        return replace(outcome, status=RECORD_INVALID,
                       reason='SUPPRESSION_MAX_AGE_INVALID')

    cohort_scope = document.get('expected_cohort_scope') or ''
    if not isinstance(cohort_scope, str):
        return replace(outcome, status=RECORD_INVALID,
                       reason='SUPPRESSION_COHORT_SCOPE_INVALID')

    policy = AdmissionPolicy(
        policy_version=policy_version,
        floor_value=floor,
        structural_controls=tuple(controls),
        test_only=False,
        expected_cohort_scope=cohort_scope,
        max_snapshot_age_days=max_age,
    )
    return replace(outcome, payload=policy, item_count=1, **act)


# ---------------------------------------------------------------------------
# The reportable sections
# ---------------------------------------------------------------------------

def load_adopted_reportable_sections(
    path: str | None = None, *, expected_sha256: str | None = None,
) -> AdoptionOutcome:
    """Load decision D-03's declared reportable sections, or say why it is absent.

    The payload is a ``{section_id: render_status}`` map. Only a section whose
    adopted status is exactly ``REPORTABLE_WITH_VALID_EVIDENCE`` becomes
    reportable; each section's *availability* value is a different vocabulary
    and never satisfies this on its own. That separation is the point: before
    this record existed there was no operational way for an owner act to make a
    section reportable at all.

    Every section id must be a canonical R-id the instrument contract already
    names, and every render status must come from ``report_render_status``.
    A record cannot introduce a section or invent a status, so an adoption
    approves the contract's own vocabulary rather than extending it.
    """
    default_path, default_sha = reportable_sections_source()
    path = default_path if path is None else path
    expected_sha256 = default_sha if expected_sha256 is None else expected_sha256

    document, outcome = _read(
        kind='REPORTABLE_SECTIONS', decision_id=REPORTABLE_SECTIONS_DECISION,
        path=path, expected_sha256=expected_sha256)
    if document is None:
        return outcome

    if document.get('contract_version') != REPORTABLE_SECTIONS_RECORD_VERSION:
        return replace(outcome, status=RECORD_INVALID,
                       reason='REPORTABLE_SECTIONS_VERSION_UNRECOGNISED')
    if document.get('decision_id') not in (None, REPORTABLE_SECTIONS_DECISION):
        return replace(outcome, status=RECORD_INVALID,
                       reason='REPORTABLE_SECTIONS_DECISION_MISMATCH')

    act, failure = _act(document)
    if act is None:
        return replace(outcome, status=RECORD_INVALID, reason=failure)

    try:
        from sitewise.project1 import a10_gates

        canonical = a10_gates.canonical_section_ids()
        statuses = a10_gates.render_statuses()
    except Exception:  # noqa: BLE001 - validated against the contract or refused
        return replace(outcome, status=RECORD_INVALID,
                       reason='REPORTABLE_SECTIONS_CONTRACT_UNREADABLE')

    entries = document.get('sections')
    if not isinstance(entries, list) or not entries:
        # An empty adoption would satisfy D-03 while declaring nothing, and
        # read as "the owner has decided" everywhere downstream.
        return replace(outcome, status=RECORD_INVALID,
                       reason='REPORTABLE_SECTIONS_EMPTY')

    adopted: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            return replace(outcome, status=RECORD_INVALID,
                           reason='REPORTABLE_SECTION_ENTRY_NOT_AN_OBJECT')
        section_id = entry.get('section_id')
        if not isinstance(section_id, str) or section_id not in canonical:
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'SECTION_NOT_CANONICAL:{section_id}')
        render_status = entry.get('render_status')
        if render_status not in statuses:
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'RENDER_STATUS_UNRECOGNISED:{section_id}')
        entry_basis = entry.get('authority_basis')
        entry_hash = entry.get('evidence_hash')
        if not isinstance(entry_basis, str) or len(entry_basis.strip()) < 8:
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'SECTION_WITHOUT_AUTHORITY_BASIS:{section_id}')
        if not _is_hex64(entry_hash):
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'SECTION_WITHOUT_EVIDENCE_HASH:{section_id}')
        if section_id in adopted:
            return replace(outcome, status=RECORD_INVALID,
                           reason=f'SECTION_DUPLICATED:{section_id}')
        adopted[section_id] = render_status

    return replace(outcome, payload=adopted, item_count=len(adopted), **act)


# ---------------------------------------------------------------------------
# Readiness
# ---------------------------------------------------------------------------

def admission_readiness(
    *, claim_path: str | None = None, policy_path: str | None = None,
    claim_sha256: str | None = None, policy_sha256: str | None = None,
    sections_path: str | None = None, sections_sha256: str | None = None,
) -> dict:
    """All three adoption outcomes, and what still blocks a real admission.

    ``can_admit`` is deliberately computed from the whole A10 chain, not from
    the records alone. A valid claim register, an approved floor and a
    reportable section still admit nothing while every blocking gate is open,
    and a report that said "adoptions complete" without saying so would be the
    exact overstatement this module exists to prevent.
    """
    claims = load_adopted_claim_register(claim_path, expected_sha256=claim_sha256)
    policy = load_admission_policy(policy_path, expected_sha256=policy_sha256)
    sections_record = load_adopted_reportable_sections(
        sections_path, expected_sha256=sections_sha256)

    blocking: list[str] = []
    if not claims.usable:
        blocking.append(claims.decision_id)
    if not policy.usable:
        blocking.append(policy.decision_id)
    if not sections_record.usable:
        blocking.append(sections_record.decision_id)

    sections: list[dict] = []
    gates_closed = 0
    defective: list[str] = []
    try:
        from sitewise.project1 import a10_gates

        # A readiness read must reflect the record in force now, not whatever
        # was cached at first use, so the section view is rebuilt here.
        a10_gates.reload_sections()
        for section in a10_gates.sections():
            if section.reportable_with_valid_evidence:
                sections.append({'section': section.section,
                                 'availability_state': section.availability_state,
                                 'render_status': section.adopted_report_status})
        gates_closed = int(a10_gates.counts().get('gates_closed') or 0)
        defective = [d['gate_id'] for d in a10_gates.admission_defects()]
    except Exception:  # noqa: BLE001 - a readiness read must not raise
        sections = []

    if not sections:
        # D-03: no section has been declared reportable, so there is nowhere for
        # an admitted measurement to go even with a perfect claim register.
        blocking.append('D-03')
    if gates_closed == 0:
        blocking.append('D-05..D-22')

    return {
        'contract_version': ADOPTION_CONTRACT_VERSION,
        'claim_register': claims.as_dict(),
        'suppression_policy': policy.as_dict(),
        'reportable_sections_record': sections_record.as_dict(),
        'reportable_sections': sections,
        'gates_closed': gates_closed,
        # Ids referenced as gates that the contract never defines. Not blocking
        # decisions: they are contract defects, and an owner act cannot close
        # them. Reported separately so they cannot look like a pending approval.
        'incorrect_gate_references': defective,
        # Named decisions, de-duplicated, in the order the contract evaluates
        # them (C2, C6, C4, C5).
        'blocking_decisions': list(dict.fromkeys(blocking)),
        'can_admit': bool(claims.usable and policy.usable and sections_record.usable
                          and sections and gates_closed > 0 and not defective),
        'defects': [o.as_dict() for o in (claims, policy, sections_record)
                    if o.is_defect],
    }


def production_evaluator(
    *, claim_path: str | None = None, policy_path: str | None = None,
    claim_sha256: str | None = None, policy_sha256: str | None = None,
    sections_path: str | None = None, sections_sha256: str | None = None,
) -> tuple[AdmissionEvaluator | None, dict]:
    """A ``PRODUCTION`` evaluator built from the loaded records, plus readiness.

    Returns ``(None, readiness)`` when any record is not adopted. That is the
    point: a caller cannot obtain a production evaluator that quietly runs on
    the module defaults and reports "held" as though the owner had never
    decided, when in fact the decision exists and is unreadable.
    """
    readiness = admission_readiness(
        claim_path=claim_path, policy_path=policy_path,
        claim_sha256=claim_sha256, policy_sha256=policy_sha256,
        sections_path=sections_path, sections_sha256=sections_sha256)
    claims = load_adopted_claim_register(claim_path, expected_sha256=claim_sha256)
    policy = load_admission_policy(policy_path, expected_sha256=policy_sha256)
    sections = load_adopted_reportable_sections(
        sections_path, expected_sha256=sections_sha256)
    if not (claims.usable and policy.usable and sections.usable):
        return None, readiness
    evaluator = AdmissionEvaluator(
        claims=claims.payload, policy=policy.payload, environment='PRODUCTION')
    return evaluator, readiness


__all__ = [
    'ADOPTED', 'ADOPTION_CONTRACT_VERSION', 'CLAIM_RECORD_VERSION',
    'CLAIM_REGISTER_DECISION', 'HASH_MISMATCH', 'MINIMUM_FLOOR',
    'NOT_ADOPTED', 'NOT_CONFIGURED', 'NO_RECORD', 'POLICY_RECORD_VERSION',
    'RECORD_INVALID', 'REPORTABLE_SECTIONS_DECISION',
    'REPORTABLE_SECTIONS_RECORD_VERSION', 'SOURCE_UNREADABLE',
    'SUPPRESSION_POLICY_DECISION',
    'AdoptionOutcome', 'admission_readiness', 'claim_register_source',
    'load_admission_policy', 'load_adopted_claim_register',
    'load_adopted_reportable_sections', 'production_evaluator',
    'reportable_sections_source', 'suppression_policy_source',
]
