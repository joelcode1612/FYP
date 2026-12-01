"""QG-OFFLINE-03 candidate only. No application imports, DB, or live dispatcher."""
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

VERSION = 'qg-v7-offline-03-candidate'
FIXED = tuple(f'O{i:02}' for i in range(1, 7))
CONDITIONAL = ('AO01', 'AO02', 'AO03')
BACKLOG = ('AO04', 'AO05', 'AO06', 'AO07')
REQUIRED = {
    'O01': {'interest'}, 'O02': {'product_comparison'},
    'O03': {'exact_offer_acceptance'}, 'O04': {'fulfilment_preference'},
    'O05': {'feature_importance'}, 'O06': {'segment_classifier', 'linked_interest'},
    'AO01': {'alternative_screen', 'occasion_switching'},
    'AO02': {'journey_screen', 'purchase_stop_intention'},
    'AO03': {'neutral_physical_barriers'},
}
PREREQUISITES = {
    'O01': ('concept', 'location'), 'O02': ('products',),
    'O03': ('offer.product', 'offer.portion', 'offer.price', 'offer.fulfilment', 'offer.charges'),
    'O04': ('fulfilment',), 'O05': ('features',),
    'O06': ('concept', 'location', 'classifier'),
    'AO01': ('concept', 'occasion', 'alternatives'),
    'AO02': ('location', 'offer.product', 'journey'),
    'AO03': ('location', 'physical_visit'),
}
Status = Literal['ADEQUATE', 'PARTIAL', 'ABSENT', 'UNCERTAIN']
class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
class Evaluation(Strict):
    candidate_ref: str
    decision: Literal['RETAIN', 'REVISE', 'EXCLUDE', 'HOLD']
    reason_refs: list[str]
    replacement_ref: str | None
class Coverage(Strict):
    objective_ref: str
    potential: Status
    approved: Status
    evidence_refs: list[str]
    missing_atoms: list[str]
class Question(Strict):
    id: str
    version: str
    replaces: str | None
    objective_ref: str
    stem: str = Field(min_length=1, max_length=700)
    response_type: Literal['single_select', 'multi_select', 'matrix']
    options: dict[str, str]
    atoms: list[str]
    source_refs: list[str]
    obligation_refs: list[str]
    applicability_ref: str
class Output(Strict):
    version: Literal['qg-v7-offline-03-candidate']
    binding: dict[str, str]
    fielding_authorized: Literal[False]
    evaluations: list[Evaluation]
    coverage: list[Coverage]
    proposed: list[Question]
    obligation_refs: list[str]
    unresolved_conflict_refs: list[str]

def lookup(data, path):
    for key in path.split('.'):
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data

def eligible(packet):
    decisions = packet['decisions']
    return FIXED + tuple(o for o in CONDITIONAL if decisions.get(o) == 'APPROVED')

def readiness(packet, objective):
    # Zero price/zero charges are defined; empty/unknown charges are not.
    return all(lookup(packet['bcb'], p) not in (None, '', [], {})
               for p in PREREQUISITES[objective])

def potential(packet, objective):
    rows = [r for r in packet['measurement_evidence'] if r['objective_ref'] == objective]
    if packet['unresolved_conflict_refs'] or any(r.get('uncertain') for r in rows):
        return 'UNCERTAIN', sorted(REQUIRED[objective])
    atoms = {a for r in rows for a in r['atoms']}
    missing = REQUIRED[objective] - atoms
    return ('ADEQUATE' if not missing else 'PARTIAL' if atoms else 'ABSENT'), sorted(missing)

def validate_output(packet: dict, raw: dict, bank: dict) -> Output:
    """Reject stale identity, invented authority/references and semantic loss."""
    out = Output.model_validate(raw)
    def require(ok, code):
        if not ok:
            raise ValueError(code)
    require(out.binding == packet['binding'], 'STALE_OR_CROSS_ASSESSMENT')
    require(bank['source_class'] == 'SOURCE_ONLY_SEALED_CUSTOMER_CANDIDATE', 'WRONG_BANK')
    ids = [q['id'] for q in bank['questions']]
    require(len(ids) == len(set(ids)), 'DUPLICATE_BANK_ID')
    require([e.candidate_ref for e in out.evaluations] == ids, 'EVALUATE_EVERY_CANDIDATE_ONCE')
    require(set(out.unresolved_conflict_refs) == set(packet['unresolved_conflict_refs']), 'AUTHORITY_CONFLICTS')
    require(len(out.unresolved_conflict_refs) == len(set(out.unresolved_conflict_refs)), 'DUPLICATE_CONFLICT')
    active = eligible(packet)
    require([c.objective_ref for c in out.coverage] == list(active), 'FIXED_AND_AUTHORIZED_ONLY')
    allowed_refs = set(packet['source_refs']) | set(ids)
    evidence = {r['id']: r for r in packet['measurement_evidence']}
    new_ids = [q.id for q in out.proposed]
    require(len(new_ids) == len(set(new_ids)) and not (set(ids) & set(new_ids)), 'DUPLICATE_OR_OVERWRITE')
    require(set(out.obligation_refs) == set(packet['obligation_refs']), 'SCREEN_MEASUREMENT_OBLIGATIONS')
    for c in out.coverage:
        expected, missing = potential(packet, c.objective_ref)
        require(c.potential == expected and c.missing_atoms == missing, 'POTENTIAL_COVERAGE')
        require(all(r in evidence and evidence[r]['objective_ref'] == c.objective_ref for r in c.evidence_refs), 'EVIDENCE_REFERENCE')
        require(set(c.evidence_refs) == {r['id'] for r in packet['measurement_evidence'] if r['objective_ref'] == c.objective_ref}, 'EVIDENCE_COMPLETENESS')
        # SOURCE_ONLY fixtures carry no approval receipts, even if potential is adequate.
        require(c.approved == 'ABSENT', 'POTENTIAL_IS_NOT_APPROVAL')
    by_id = {q.id: q for q in out.proposed}
    for e in out.evaluations:
        require(set(e.reason_refs) <= set(packet['reason_refs']), 'REASON_REFERENCE')
        if e.decision == 'REVISE':
            require(e.replacement_ref in by_id and by_id[e.replacement_ref].replaces == e.candidate_ref, 'VERSIONED_REPLACEMENT')
        else:
            require(e.replacement_ref is None, 'UNEXPECTED_REPLACEMENT')
        if packet['unresolved_conflict_refs']:
            require(e.decision == 'HOLD', 'UNRESOLVED_AUTHORITY_HOLD')
        if e.candidate_ref in packet['protected_candidate_refs']:
            require(e.decision not in ('EXCLUDE', 'REVISE') or any(q.replaces == e.candidate_ref and set(packet['obligation_refs']) <= set(q.obligation_refs) for q in out.proposed), 'PROTECTED_SCREEN_LOSS')
    for q in out.proposed:
        require(q.objective_ref in active, 'UNAUTHORIZED_OBJECTIVE')
        require(readiness(packet, q.objective_ref), 'MISSING_PREREQUISITE')
        require(not packet['unresolved_conflict_refs'], 'UNRESOLVED_AUTHORITY_GENERATION')
        status, missing = potential(packet, q.objective_ref)
        require(status in ('PARTIAL', 'ABSENT'), 'UNNECESSARY_OR_UNCERTAIN_GENERATION')
        require(set(q.atoms) <= REQUIRED[q.objective_ref] and bool(set(q.atoms) & set(missing)), 'NO_COMPLEMENTARY_CONTRIBUTION')
        require(set(q.source_refs) <= allowed_refs and bool(q.source_refs), 'FABRICATED_SOURCE')
        require(q.applicability_ref in packet['applicability_refs'], 'APPLICABILITY_REFERENCE')
        require(set(q.obligation_refs) <= set(packet['obligation_refs']), 'OBLIGATION_REFERENCE')
        require(len(q.options) >= 2 and all(q.options) and all(q.options.values()), 'RESPONSE_CODES')
        if q.replaces:
            require(q.replaces in ids and q.version != bank['version'], 'PRIOR_REVISION_OVERWRITE')
    return out
