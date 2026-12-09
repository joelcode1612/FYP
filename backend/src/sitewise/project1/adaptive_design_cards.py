"""Compose the individual Adaptive Questionnaire Design cards for the report.

What a card is
--------------
One card per design, carrying exactly six fields:

1. the design title,
2. the research objectives it serves,
3. the questionnaire questions it governs,
4. its adaptive rule,
5. its research contribution,
6. its research limitation.

Where the six fields come from
------------------------------
Two governed sources, never a literal in this file:

``FIXED_CORE``
    The frozen Q01–Q13 routing. Title is the governed question wording, the rule
    is rendered from the *policy's own predicate clauses* for that item's show
    gate, contribution is the item's ``permitted_claim`` and limitation is its
    ``coverage_limitation``. Objectives are joined through the governed
    ``report_sections`` link: a fixed objective declares a report section and an
    item declares the sections it feeds, so the join is a lookup rather than a
    similarity score.

``ADDITIONAL``
    A persisted routing-design record. Title, contribution, limitation, the
    related objectives and the related questions are read from the stored
    candidate payload — the contract makes all five required and non-empty — and
    the rule is rendered from the stored conditions and effect.

Why the rule is rendered from clauses instead of a lookup table
---------------------------------------------------------------
A hand-written ``{gate: sentence}`` table drifts the moment a gate changes, and
nothing fails when it does. Rendering from the predicate clauses cannot drift,
and an unknown fact, operator or value **raises** rather than printing a code.
That fail-closed behaviour is the point: the alternative is a card that silently
shows ``Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO`` to an entrepreneur.

What is deliberately absent
---------------------------
No routing graph, no coverage matrix, no decision table, no raw model output, no
gate token and no receipt. The card states what a reader needs in order to judge
the design, not the machinery that produced it.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import text

from sitewise.project1 import objective_registry

_REFERENCE = (Path(__file__).resolve().parents[1] / 'customer_contracts' / 'reference'
              / 'CUST_RECOVERY_20261027'
              / 'CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json')
_POLICY = (Path(__file__).resolve().parents[1] / 'customer_contracts'
           / 'candidate_c0c1_v1.json')

FIXED_CORE = 'FIXED_CORE'
ADDITIONAL = 'ADDITIONAL'

#: Evidence classes. ``test_only`` alone conflated two different questions — "is
#: this a fixture" and "is this a real design" — so the report could not say what
#: R4-03 was. These three are exhaustive over the values a persisted record can
#: carry, and anything unrecognised falls back to the weakest claim rather than
#: the strongest.
EVIDENCE_CONTRACT = 'CONTRACT_GOVERNED'
EVIDENCE_CLOUD_PRETEST = 'CLOUD_PRETEST_EVIDENCE'
EVIDENCE_SYNTHETIC = 'SYNTHETIC_FIXTURE'
EVIDENCE_UNCLASSIFIED = 'UNCLASSIFIED_SOURCE'

_EVIDENCE_BY_SOURCE = {
    'CLOUD_PROVIDER': EVIDENCE_CLOUD_PRETEST,
    'TEST_ONLY_FIXTURE': EVIDENCE_SYNTHETIC,
}


def evidence_class(source: str | None, *, test_only: bool) -> str:
    """What kind of evidence a persisted record rests on.

    An unrecognised source is reported as unclassified rather than assumed to be
    governed: the failure mode of guessing here is a fixture presented as a
    design.
    """
    if test_only:
        return EVIDENCE_SYNTHETIC
    return _EVIDENCE_BY_SOURCE.get(str(source or ''), EVIDENCE_UNCLASSIFIED)

#: Human phrasing for every routing fact the governed predicates use. The map is
#: required to be *total*: :func:`_label` raises for an unlisted fact, and a test
#: asserts every fact in the policy is covered. A missing entry therefore fails
#: loudly instead of leaking a code into the report.
FACT_LABELS = {
    'Q01_SCREEN': 'the area screen result',
    'Q01_COMPLETED': 'the area screen has been answered',
    'Q02_VISIBLE': 'the presence-frequency question is shown',
    'Q04_ANSWER': 'the existing-use answer',
    'CONCEPT_READY': 'the concept stimulus is ready',
    'MENU_READY': 'the approved menu is ready',
    'OCCASION_READY': 'the occasion stimulus is ready',
    'FEATURE_BANK_READY': 'the approved feature list is ready',
    'APPROVED_EXACT_OFFER_STIMULUS': 'an approved exact priced offer exists',
    'OPTIONAL_CONTEXT_ENABLED': 'optional context questions are enabled',
}

#: Values a predicate may compare a fact against.
VALUE_LABELS = {
    'ELIGIBLE': 'eligible',
    'SUBSTANTIVE_NONZERO': 'substantive and non-zero',
}


class CardRefused(ValueError):
    """A governed source could not be rendered without inventing something."""

    def __init__(self, code: str, detail: str = ''):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class DesignCard:
    design_id: str
    kind: str
    applied: bool
    title: str
    objectives: tuple[dict[str, str], ...]
    questions: tuple[str, ...]
    rule: str
    contribution: str
    limitation: str
    #: ``TEST ONLY`` fixtures are labelled, never hidden: a reader must be able to
    #: tell an engine exercise from a scientific adoption.
    test_only: bool = False
    #: Why this design is not applied, when it is not. Empty when it is.
    not_applied_reason: str = ''
    #: What kind of evidence the design rests on. ``test_only`` is a boolean and
    #: cannot say this: "not a test fixture" is not the same as "real evidence",
    #: and a pretest candidate read as an entrepreneur's design is exactly the
    #: misreading this field exists to prevent.
    evidence_class: str = EVIDENCE_CONTRACT
    provenance: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            'design_id': self.design_id,
            'kind': self.kind,
            'applied': self.applied,
            'title': self.title,
            'objectives': list(self.objectives),
            'questions': list(self.questions),
            'rule': self.rule,
            'contribution': self.contribution,
            'limitation': self.limitation,
            'test_only': self.test_only,
            'evidence_class': self.evidence_class,
            'not_applied_reason': self.not_applied_reason,
            'provenance': self.provenance,
        }


# ---------------------------------------------------------------------------
# Governed sources
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _contract() -> dict:
    if not _REFERENCE.exists():
        raise CardRefused('ADAPTIVE_DESIGN_CONTRACT_MISSING')
    return json.loads(_REFERENCE.read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def _policy() -> dict:
    if not _POLICY.exists():
        raise CardRefused('ADAPTIVE_DESIGN_POLICY_MISSING')
    return json.loads(_POLICY.read_text(encoding='utf-8'))


def _derived_label(fact: str, derived_facts) -> str | None:
    """Wording for a governed derived applicability fact, or ``None``.

    A derived fact has no entry in :data:`FACT_LABELS` because it is not a
    legacy fixed fact: it is a projection of one source question's codebook.
    Its own definition supplies the wording, so the sentence states exactly what
    the runtime tests — the prerequisite question and the answer codes that make
    the fact true — instead of a phrase nobody reviewed. Returning ``None``
    keeps the caller's refusal for a fact the catalogue does not know.
    """
    spec = (derived_facts or {}).get(fact)
    if not isinstance(spec, dict):
        return None
    question = str(spec.get('question_id') or '')
    codes = [str(code) for code in (spec.get('codes') or [])]
    if not question or not codes:
        return None
    if len(codes) == 1:
        return f'the answer to {question} is {codes[0]}'
    return f"the answer to {question} is one of {', '.join(codes)}"


def _label(fact: str) -> str:
    try:
        return FACT_LABELS[fact]
    except KeyError:
        raise CardRefused('ADAPTIVE_DESIGN_FACT_UNLABELLED', fact) from None


def _value(value: str) -> str:
    try:
        return VALUE_LABELS[value]
    except KeyError:
        raise CardRefused('ADAPTIVE_DESIGN_VALUE_UNLABELLED', value) from None


def render_clause(clause: dict) -> str:
    """One predicate clause as a sentence fragment. Never a code."""
    op = clause.get('op')
    if op == 'const':
        return 'always' if clause.get('value') else 'never'
    if op == 'is_true':
        return _label(str(clause.get('lhs')))
    if op == 'eq':
        return f"{_label(str(clause.get('lhs')))} is {_value(str(clause.get('rhs')))}"
    raise CardRefused('ADAPTIVE_DESIGN_OP_UNRENDERABLE', str(op))


def render_gate(token: str, policy: dict | None = None) -> str:
    """The show gate as prose, or an explicit statement that it is undecided."""
    policy = policy or _policy()
    body = (policy.get('gate') or {}).get('token_predicates', {}).get(token)
    if body is None:
        raise CardRefused('ADAPTIVE_DESIGN_GATE_UNKNOWN', token)
    if body.get('undecided'):
        # Q09/Q10. The contract says the routing is not decided; a card that
        # printed a rule here would be inventing one.
        return ('Not decided. The routing for this question has no agreed '
                'predicate yet, so it is not shown on the strength of a rule.')
    clauses = [render_clause(c) for c in body.get('clauses') or []]
    if not clauses:
        raise CardRefused('ADAPTIVE_DESIGN_GATE_EMPTY', token)
    if len(clauses) == 1:
        if clauses[0] == 'always':
            return 'Shown to every respondent.'
        if clauses[0] == 'never':
            return 'Never shown.'
        return f'Shown when {clauses[0]}.'
    return 'Shown when ' + ', and '.join(clauses[:-1]) + f', and {clauses[-1]}.'


def _limitation(item: dict) -> str:
    """``coverage_limitation``, plus what may not be inferred from the answer.

    Both are governed text. They are joined with an explicit label rather than
    blended into one sentence, so a reader can tell which claim came from which.
    """
    coverage = (item.get('coverage_limitation') or '').strip()
    forbidden = (item.get('forbidden_inference') or '').strip()
    if coverage and forbidden:
        return f'{coverage} Not to be inferred: {forbidden}'
    return coverage or forbidden


def _open_routing() -> set[str]:
    """Items whose show gate the contract of record declares NOT decided.

    This is read from CUST03, not from the executable policy, because the two
    disagree for Q09 and Q10: the contract lists them under
    ``items_with_open_show_gate`` and its ``routing_model.status`` is
    ``AUTHOR_ROUTING_PROPOSAL_REQUIRES_SCIENTIFIC_APPROVAL``, while the policy
    file supplies concrete predicates (``FUTURE_OCCASION``, ``FEATURES``) under
    the status ``PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED``.

    Trusting the policy here would let a proposal appear in the report as a
    settled rule. The card therefore states the routing is undecided and says
    that a proposal exists, without presenting the proposal as the rule.
    """
    model = _contract().get('routing_model') or {}
    return {str(q) for q in model.get('items_with_open_show_gate') or []}


def fixed_core_designs() -> list[DesignCard]:
    """One card per governed fixed-core question, in contract order."""
    contract = _contract()
    policy = _policy()
    gates = policy.get('item_show_gate') or {}
    open_routing = _open_routing()
    cards: list[DesignCard] = []
    for item in contract['items']:
        question_id = item['id']
        token = gates.get(question_id)
        if token is None:
            # No gate declared is not "always shown": it is a missing design.
            raise CardRefused('ADAPTIVE_DESIGN_ITEM_UNROUTED', question_id)
        if question_id in open_routing:
            rule = ('Not decided. The routing contract lists this question as an '
                    'open decision awaiting scientific approval, so no agreed '
                    'rule governs whether it is shown. A proposed predicate '
                    'exists in the executable policy, but a proposal is not a '
                    'rule and is not applied here.')
        else:
            rule = render_gate(token, policy)
        cards.append(DesignCard(
            design_id=f'fixed-core:{question_id}',
            kind=FIXED_CORE,
            applied=True,
            title=(item.get('stem') or '').strip(),
            # Deliberately empty. Finding R-1
            # (deliverables/adaptive_llm_design_20261129/PHASE1_RECONCILIATION.md)
            # records that no verified question-to-objective mapping exists, and
            # that the context asserts no fixed-question objective edge. The
            # tempting shortcut — join on the shared report section — is exactly
            # what R-1 refuses: it is complete for four objectives and invented
            # for O4 and O6, which have no report section at all. A card that
            # printed O1 for Q05 would be asserting an edge the repository has
            # decided it cannot assert. The card states the gap instead.
            objectives=(),
            questions=(question_id,),
            rule=rule,
            contribution=(item.get('permitted_claim') or '').strip(),
            limitation=_limitation(item),
            provenance={'source': 'CUST03 governed fixed core',
                        'question_class': item.get('class'),
                        'routing_open': question_id in open_routing,
                        'objective_mapping': 'NOT_ESTABLISHED_R1'},
        ))
    return cards


# ---------------------------------------------------------------------------
# Additional designs, from persisted records
# ---------------------------------------------------------------------------

_ACTIVE_RULES = text("""
SELECT r.id, r.question_id, r.objective_id, r.question_version, r.conditions,
       r.logical_operator, r.effect, r.measurement_implications,
       r.is_test_only, r.assessment_revision, r.binding_fingerprint,
       r.stimulus_versions, r.adopted_by, r.adopted_at,
       c.payload, c.semantic_state, c.status AS candidate_status,
       c.call_id, c.source AS evidence_source
  FROM project1.routing_design_rules r
  JOIN project1.routing_design_candidates c ON c.id = r.candidate_id
 WHERE r.assessment_id = CAST(:assessment_id AS uuid)
   AND r.status = 'ACTIVE'
 ORDER BY r.question_id
""")

_REVIEW_CANDIDATES = text("""
SELECT id, question_id, objective_id, payload, semantic_state, status, call_id,
       source AS evidence_source, pretest_evidence, assessment_revision
  FROM project1.routing_design_candidates
 WHERE assessment_id = CAST(:assessment_id AS uuid)
   AND status IN ('CANDIDATE', 'UNDER_REVIEW')
   -- Pinned to the confirmed pool the rules were adopted against. Revision
   -- alone is not enough: a superseded pool is re-proposed at the same
   -- revision, so an unpinned read renders the previous pool's independent
   -- candidates as current designs and inflates every count that reads them.
   -- NULL keeps the historical behaviour for callers that do not supply one.
   AND (:context_digest IS NULL OR context_digest = :context_digest)
 ORDER BY created_at
""")


def _payload_text(payload) -> dict:
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, str):
        try:
            return json.loads(payload)
        except ValueError:
            return {}
    return {}


def _objectives_for_design(payload: dict, objective_id: str | None) -> tuple[dict[str, str], ...]:
    """The design's own declared objectives, named through the registry.

    The payload's ``related_objectives`` is authoritative for the design. An id
    that is not a fixed objective is reported with its id and no name rather than
    being silently dropped or given an invented label.
    """
    ids = [str(o) for o in (payload.get('related_objectives') or [])]
    if not ids and objective_id:
        ids = [str(objective_id)]
    out = []
    for oid in ids:
        try:
            objective = objective_registry.get(oid)
        except KeyError:
            # Not a fixed research objective. Said in words rather than left
            # blank: an empty name is indistinguishable from a lookup that failed,
            # and a reader cannot tell "unknown" from "nothing to say".
            out.append({'objective_id': oid,
                        'name': 'Additional objective, not one of the six fixed '
                                'research objectives',
                        'construct': '', 'fixed_objective': False})
        else:
            out.append({'objective_id': oid, 'name': objective.name,
                        'construct': objective.construct, 'fixed_objective': True})
    return tuple(out)


def render_conditions(conditions, operator: str, derived_facts=None) -> str:
    """The stored conditions as a sentence, or a refusal."""
    clauses = []
    for raw in conditions or []:
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raise CardRefused('ADAPTIVE_DESIGN_CONDITION_UNREADABLE') from None
        if not isinstance(raw, dict):
            raise CardRefused('ADAPTIVE_DESIGN_CONDITION_UNREADABLE')
        fact = raw.get('fact')
        if not fact:
            raise CardRefused('ADAPTIVE_DESIGN_CONDITION_UNREADABLE')
        op = str(raw.get('operator') or '').upper()
        values = raw.get('values') or []
        derived = _derived_label(str(fact), derived_facts)
        if op == 'IS_TRUE':
            clauses.append(derived or _label(str(fact)))
        elif op in ('EQUALS', 'EQ') and values:
            clauses.append(f'{derived or _label(str(fact))} is {_value(str(values[0]))}')
        else:
            raise CardRefused('ADAPTIVE_DESIGN_CONDITION_OP_UNRENDERABLE', op)
    if not clauses:
        raise CardRefused('ADAPTIVE_DESIGN_CONDITION_EMPTY')
    joiner = ' and ' if str(operator or 'ALL').upper() == 'ALL' else ' or '
    return joiner.join(clauses)


def _effect_sentence(effect: str, question_id: str) -> str:
    if effect == 'ADMIT':
        return f'When {{{{conditions}}}}, question {question_id} is shown.'
    if effect == 'WITHHOLD':
        return f'When {{{{conditions}}}}, question {question_id} is not shown.'
    raise CardRefused('ADAPTIVE_DESIGN_EFFECT_UNRENDERABLE', str(effect))


def _rule_sentence(conditions, operator: str, effect: str, question_id: str,
                   derived_facts=None) -> str:
    body = render_conditions(conditions, operator, derived_facts)
    return _effect_sentence(effect, question_id).replace('{{conditions}}', body)


def derived_fact_index() -> dict[str, dict]:
    """Every governed derived Boolean fact, keyed by its own fact id.

    A derived applicability fact is not an answer option: it is a server-owned
    projection of one source question's codebook
    (:class:`sitewise.project1.derived_applicability_facts.DerivedBooleanFact`).
    Its ``source_question_id`` plus ``true_codes`` *are* its answer-condition
    semantics, so a condition that names the fact can still be attributed to the
    prerequisite question it actually tests.

    The index is built from the governed plan registry, so nothing here names a
    particular assessment, instrument or question id. A fact id that no plan
    declares stays unregistered and is reported as ``OTHER_FACT`` — the
    catalogue is the authority, not a pattern in the string.
    """
    from sitewise.project1.questionnaire_measurement_plan import PLANS

    index: dict[str, dict] = {}
    for plan in PLANS.values():
        for fact in plan.derived_facts:
            index.setdefault(fact.fact_id, {
                'fact_id': fact.fact_id,
                'version': fact.version,
                'question_id': fact.source_question_id,
                'codes': list(fact.true_codes),
                'resolution_codes': list(fact.resolution_codes),
                'approval_ref': fact.approval_ref,
            })
    return index


def derived_fact_index_from_design(design) -> dict[str, dict]:
    """The derived facts of one *compiled* design, keyed by fact id.

    ``derived_fact_index()`` reads the measurement-plan catalogue, which knows
    only the facts a plan declares. A released or adopted design mints its own
    facts with a content-addressed id
    (``DERIVED_APPLICATION_<digest of pool + follow-up>``, see
    ``adaptive_full_pool_ar.derive_application_derived_facts``), so a rule
    adopted against such a design references an id the plan catalogue has never
    seen. Resolving those to ``OTHER_FACT`` is exactly DEF-01: the rule arrives
    with no prerequisite question, and no pattern classifier can read the
    follow-up as conditionally reachable.

    The compiled design is the authority here because it is the object the
    rules were bound against. The ids are pool-fingerprint scoped, so a design
    compiled against a different pool produces different ids rather than
    conflicting ones — which is why this index must come from *this*
    assessment's design and not from a global sweep.

    ``design`` is the compiled transition design (a mapping, as stored in the
    confirmed-pool bundle) or ``None``. Anything unreadable yields no entries
    rather than a guess: an unattributable fact stays ``OTHER_FACT``.
    """
    if not isinstance(design, dict):
        return {}
    index: dict[str, dict] = {}
    for raw in design.get('derived_facts') or []:
        if not isinstance(raw, dict):
            continue
        fact_id = str(raw.get('fact_id') or '')
        source = str(raw.get('source_question_id') or '')
        if not fact_id or not source:
            continue
        index[fact_id] = {
            'fact_id': fact_id,
            'version': str(raw.get('version') or ''),
            'question_id': source,
            'codes': [str(code) for code in (raw.get('true_codes') or [])],
            'resolution_codes': [str(code) for code in (raw.get('resolution_codes') or [])],
            'approval_ref': str(raw.get('approval_ref') or ''),
        }
    return index


def resolve_condition_evidence(conditions, fact_codes,
                               derived_facts: dict | None = None) -> list[dict]:
    """Resolve stored condition facts into structured, code-level evidence.

    ``fact_codes`` maps a question token to ``{'question_id', 'codes'}``. The
    token and index semantics come from
    :func:`sitewise.project1.routing_design_context.question_fact_token` /
    :func:`...parse_option_fact`, the same functions that minted the fact ids —
    so an ``ANSWER_OPTION`` entry carries the exact code the runtime compares.

    ``derived_facts`` optionally maps a governed derived fact id to its
    projection spec (see :func:`derived_fact_index`). A registered derived fact
    resolves to the prerequisite question it projects and the answer codes that
    make it TRUE, so a rule gated by a derived applicability fact is still
    attributable to an answer condition on a real question.

    Kinds are exhaustive and honest:
    - ``ANSWER_OPTION`` — resolved to (question, option index, code).
    - ``DERIVED_FACT`` — a registered governed Boolean projection; carries the
      source question, the TRUE codes and the operator it was tested with.
    - ``ANSWER_OPTION_UNRESOLVED`` — answer-option shaped but the codebook for
      its question was not supplied; the fact id is retained verbatim.
    - ``OTHER_FACT`` — not an answer-option fact and not a registered derived
      fact (legacy fixed fact); never guessed into an answer.
    """
    derived_facts = derived_facts or {}
    out = []
    for raw in conditions or []:
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = {'fact': raw}
        if not isinstance(raw, dict) or not raw.get('fact'):
            continue
        fact = str(raw['fact'])
        operator = str(raw.get('operator') or '').upper()
        from sitewise.project1.routing_design_context import parse_option_fact
        parsed = parse_option_fact(fact)
        spec = fact_codes.get(parsed[0]) if parsed else None
        if parsed and spec and 0 <= parsed[1] < len(spec['codes']):
            out.append({'fact': fact,
                        'kind': 'ANSWER_OPTION',
                        'question_id': spec['question_id'],
                        'option_index': parsed[1],
                        'code': spec['codes'][parsed[1]],
                        'operator': operator})
        elif fact in derived_facts:
            # The projection keeps its own identity *and* the prerequisite it
            # reads, so a consumer never has to infer one from the other.
            #
            # Checked before the unresolved-option branch on purpose: the
            # catalogue is authoritative, whereas ``parse_option_fact`` only
            # reads the shape of the id. A governed fact whose id happens to
            # contain ``_C`` must still resolve as a projection rather than be
            # downgraded to an unattributable option.
            projection = derived_facts[fact]
            out.append({'fact': fact,
                        'kind': 'DERIVED_FACT',
                        'derived_fact_id': projection['fact_id'],
                        'question_id': projection['question_id'],
                        'codes': list(projection['codes']),
                        'resolution_codes': list(projection['resolution_codes']),
                        'operator': operator})
        elif parsed:
            out.append({'fact': fact, 'kind': 'ANSWER_OPTION_UNRESOLVED',
                        'operator': operator})
        else:
            out.append({'fact': fact, 'kind': 'OTHER_FACT',
                        'operator': operator})
    return out


def _candidate_reason(source: str | None) -> str:
    """Why a candidate card is not applied, in terms of what it actually is.

    "Proposed, not adopted" was true of every candidate and said nothing about
    where it came from, so a cloud pretest candidate and an owner's own proposal
    read identically. R4-03 is pretest evidence: it was produced to test the
    pipeline, on a synthetic business, and it must not appear as a design proposed
    for the entrepreneur reading the report.
    """
    kind = evidence_class(source, test_only=False)
    if kind == EVIDENCE_CLOUD_PRETEST:
        return ('Pretest evidence from a cloud run — not a design adopted for this '
                'assessment, and not a recommendation')
    if kind == EVIDENCE_SYNTHETIC:
        return ('Synthetic fixture — exercises the engine, not a scientific '
                'adoption')
    if kind == EVIDENCE_UNCLASSIFIED:
        return ('Proposed, not adopted; the record does not say where it came '
                'from')
    return 'Proposed, not adopted'


def additional_designs(session, *, assessment_id: str, revision: int,
                       context_id: str | None, is_current,
                       fact_codes: dict | None = None,
                       derived_facts: dict | None = None,
                       context_digest: str | None = None) -> list[DesignCard]:
    """Cards for the additional designs recorded against this assessment.

    ``is_current`` is passed in rather than recomputed: the API already has the
    binding and the fingerprint, and a second implementation of currentness here
    would be a second answer to the same question.

    ``fact_codes`` optionally supplies the confirmed-pool codebook so each
    card's provenance carries the structured transition evidence the pattern
    status reads: the rule's effects and each condition resolved to the exact
    answer-option code it tests (or an honest unresolved marker). It is
    read-only evidence — it never changes whether a card is applied.

    ``derived_facts`` optionally supplies the governed derived-fact index so a
    condition naming a derived applicability fact is attributed to the
    prerequisite question and TRUE codes it projects, rather than being lumped
    into an unattributable ``OTHER_FACT``.
    """
    fact_codes = fact_codes or {}
    derived_facts = derived_facts or {}
    cards: list[DesignCard] = []
    rows = session.execute(_ACTIVE_RULES,
                           {'assessment_id': assessment_id}).mappings().all()
    for row in rows:
        payload = _payload_text(row['payload'])
        applied = bool(is_current(row)) and not row['is_test_only']
        cards.append(DesignCard(
            design_id=f'additional:{row["id"]}',
            kind=ADDITIONAL,
            applied=applied,
            title=(payload.get('design_title') or '').strip(),
            objectives=_objectives_for_design(payload, row['objective_id']),
            questions=tuple(payload.get('related_questions') or [row['question_id']]),
            rule=_rule_sentence(row['conditions'], row['logical_operator'],
                                row['effect'], row['question_id'], derived_facts),
            contribution=(payload.get('research_contribution') or '').strip(),
            limitation=(payload.get('research_limitation') or '').strip(),
            test_only=bool(row['is_test_only']),
            evidence_class=evidence_class(row['evidence_source'],
                                          test_only=bool(row['is_test_only'])),
            not_applied_reason='' if applied else (
                'TEST ONLY — exercises the engine, not a scientific adoption'
                if row['is_test_only'] else
                'The assessment has changed since adoption, so this design is no '
                'longer current and is not applied'),
            provenance={'source': 'persisted routing-design record',
                        'evidence_source': row['evidence_source'],
                        'candidate_status': row['candidate_status'],
                        'semantic_state': row['semantic_state'],
                        'adopted_at': (row['adopted_at'].isoformat()
                                       if row['adopted_at'] else None),
                        'routing_effects': [{'question_id': row['question_id'],
                                             'effect': row['effect']}],
                        'logical_operator': row['logical_operator'],
                        'conditions': resolve_condition_evidence(
                            row['conditions'], fact_codes, derived_facts)},
        ))

    for row in session.execute(_REVIEW_CANDIDATES,
                               {'assessment_id': assessment_id,
                                'context_digest': context_digest}).mappings().all():
        payload = _payload_text(row['payload'])
        independent=payload.get('abstention_code')=='INDEPENDENT_QUESTION'
        if row['assessment_revision']!=revision:continue
        confirmed=False
        if independent:
            confirmed=bool(session.execute(text("SELECT 1 FROM project1.routing_design_events WHERE candidate_id=:id AND detail->>'independent_question_confirmed'='true' LIMIT 1"),{'id':row['id']}).scalar())
        cards.append(DesignCard(
            design_id=f'candidate:{row["id"]}',
            kind='INDEPENDENT_QUESTION' if independent else ADDITIONAL,
            applied=confirmed,
            title=('Independent question' if independent else payload.get('design_title') or '').strip(),
            objectives=_objectives_for_design(payload, row['objective_id']),
            # A proposed candidate may not have declared related questions in its
            # payload; the question it routes is still the governed fact, so it is
            # used rather than leaving the field empty.
            questions=tuple(payload.get('related_questions')
                            or ([row['question_id']] if row['question_id'] else [])),
            rule=('Ask independently; no answer-based condition or skip.' if independent else _rule_sentence(payload.get('cause_conditions'),
                                payload.get('logical_operator') or 'ALL',
                                (payload.get('routing_effects') or [{}])[0].get('effect', ''),
                                row['question_id'] or '', derived_facts)),
            contribution=(payload.get('abstention_reason') if independent else payload.get('research_contribution') or '').strip(),
            limitation=('Sampling eligibility remains separate; independence does not establish student membership or fielding authority.' if independent else payload.get('research_limitation') or '').strip(),
            evidence_class=evidence_class(row['evidence_source'], test_only=False),
            not_applied_reason=('' if confirmed else 'LIVE routing proposal awaiting owner confirmation of independence.' if independent else _candidate_reason(row['evidence_source'])),
            provenance={'source': 'persisted routing-design record',
                        'evidence_source': row['evidence_source'],
                        'candidate_status': row['status'],
                        'semantic_state': row['semantic_state'],
                        'candidate_id':str(row['id']),
                        'transition_design':(row['pretest_evidence'] or {}).get('transition_design'),
                        'routing_effects': [] if independent else list(
                            payload.get('routing_effects') or []),
                        'logical_operator': None if independent else (payload.get('logical_operator') or 'ALL'),
                        'conditions': [] if independent else resolve_condition_evidence(
                            payload.get('cause_conditions'), fact_codes,
                            derived_facts)},
        ))
    return cards


def compose(session, *, assessment_id: str, revision: int,
            context_id: str | None, is_current,
            fact_codes: dict | None = None,
            derived_facts: dict | None = None,
            context_digest: str | None = None) -> dict:
    """The whole section: fixed core first, then additional designs."""
    fixed = fixed_core_designs()
    additional = additional_designs(session, assessment_id=assessment_id,
                                    revision=revision, context_id=context_id,
                                    is_current=is_current,
                                    fact_codes=fact_codes,
                                    derived_facts=derived_facts,
                                    context_digest=context_digest)
    return {
        'assessment_id': assessment_id,
        'assessment_revision': revision,
        'designs': [c.as_dict() for c in [*fixed, *additional]],
        'counts': {
            'fixed_core': len(fixed),
            'additional': len(additional),
            'applied_additional': sum(1 for c in additional if c.applied),
            'test_only': sum(1 for c in additional if c.test_only),
        },
    }
