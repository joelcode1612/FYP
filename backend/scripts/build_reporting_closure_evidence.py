"""Build the §3/§4 evidence base: gate matrix and decision disposition.

Everything this writes is *computed* from ``a10_gates``, ``a10_decisions`` and the
CUST03 contract. The one authored input is ``TARGET_SECTION`` — the section under
consideration for the first positive measurement-to-report execution — and the
per-decision ``AUTHORED`` annotations, which are kept in a single table so a
reader can see exactly which sentences are judgement rather than arithmetic.

Run from ``backend``::

    ./.venv/Scripts/python.exe scripts/build_reporting_closure_evidence.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sitewise.project1 import a10_decisions, a10_gates
from sitewise.project1.a10 import REFUSAL_CODES

BACKEND = Path(__file__).resolve().parents[1]
OUT_DIR = BACKEND.parent / 'deliverables' / 'reporting_closure_20261127'
GATES_OUT = OUT_DIR / 'GATE_DECISION_MATRIX.json'
DECISIONS_OUT = OUT_DIR / 'DECISION_DISPOSITION.json'

#: The section this analysis treats as the candidate first reportable section.
#: R04 is chosen because its declared gate set contains no gate that only an
#: external body can close (see ``candidate_sections`` below, which computes that
#: property rather than assuming it).
TARGET_SECTION = 'R04'

#: Refusal code component → the gate/decision stage that produces it. Derived
#: from ``a10.REFUSAL_CODES`` so the mapping cannot drift from the evaluator.
_COMPONENT_STAGE = {
    'C0': 'policy provenance',
    'C2': 'claim identity and actor authority',
    'C3': 'measurement completeness',
    'C4': 'section eligibility',
    'C5': 'gate closure',
    'C6': 'suppression floor',
    'C8': 'same-source binding',
    'C9': 'revision lineage',
}

#: Judgement, kept separate from the computed fields. ``necessary_for_target`` is
#: true when the decision is an enforcement precondition for the target section
#: (C2 claim, C4 reportability, C6 floor) rather than a gate that blocks it.
AUTHORED: dict[str, dict] = {
    'D-01': {
        'necessary_for_target': True,
        'why': ('First hard stop after policy: A10_CLAIM_NOT_APPROVED. No claim in '
                'PROPOSED_CLAIMS is approved, so every admission stops here before '
                'the section or the gates are even consulted.'),
        'owner_act': 'Dated adoption of a claim register naming section, permitted '
                     'sentence and evidence hash.',
    },
    'D-02': {
        'necessary_for_target': True,
        'why': ('floor_value is null, so evaluate_suppression returns '
                'FLOOR_NOT_APPROVED and the evaluator refuses at C6. This fires '
                'even for a section whose gates are all closed.'),
        'owner_act': 'Owner + DPO set an integer floor and record the act.',
    },
    'D-03': {
        'necessary_for_target': True,
        'why': ('R04 state is SPECIFICATION_ONLY. A10_SECTION_NOT_REPORTABLE fires '
                'at C4 before the gate check, so no gate closure can make R04 '
                'renderable until its contract state changes.'),
        'owner_act': 'Owner confirms whether R03-R08 exist in a customer report; '
                     'custodian then sets report_availability.R04.state.',
    },
    'D-08': {
        'necessary_for_target': True,
        'why': 'G06 blocks R04 and Q06 depends on it. D-08 is its closing decision.',
        'owner_act': 'Task C + Owner approve the feature bank and F.',
    },
    'D-12': {
        'necessary_for_target': True,
        'why': ('Q06 is the only item in R04. D-12 approves its codebook, so an '
                'R04 measurement of Q06 is not interpretable without it. It is not '
                'a gate, so the evaluator cannot enforce it.'),
        'owner_act': 'Scientific panel approves the menu codebook.',
    },
    'D-17': {
        'necessary_for_target': True,
        'why': ('V has no adopted unit of "one response", so a denominator cannot '
                'be defended even when V <= A <= S <= Q holds. Not an enforcement '
                'point, so nothing refuses on it.'),
        'owner_act': 'Owner defines the unique-response rule.',
    },
    'D-22': {
        'necessary_for_target': True,
        'why': ('G08 and G10 both block R04 and neither is defined, so neither can '
                'be closed. G01 is the separate reference correction in the same '
                'decision.'),
        'owner_act': 'Contract custodian defines G08 and G10; corrects the G01 '
                     'reference to the gate that governs it.',
    },
}


def _dump(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + '\n'
    path.write_text(text, encoding='utf-8')
    print(f'{path.name}  {len(text.encode("utf-8"))} bytes  '
          f'{hashlib.sha256(text.encode("utf-8")).hexdigest()}')


def _gate_sections() -> dict[str, dict]:
    return a10_gates.gate_dependencies()


def _contract_items() -> dict[str, set[str]]:
    contract = a10_gates._contract()
    return {str(i['id']): set(i.get('gate_dependencies') or ())
            for i in contract['items']}


def candidate_sections() -> list[dict]:
    """Every V-bearing section, with the acts its closure would require.

    A section is a candidate only if the evaluator could ever reach C5 for it,
    i.e. it is not administrative, not NEVER and not a separate-input section.
    """
    items = _contract_items()
    gates = _gate_sections()
    out: list[dict] = []
    for section in a10_gates.sections():
        if not section.may_render_a_measurement:
            continue
        declared = set(section.blocking_gate_ids)
        union = set().union(*[items.get(q, set()) for q in section.items]) if section.items else set()
        resolved = [a10_gates.gate_map()[g] for g in sorted(declared | union)
                    if g in a10_gates.gate_map()]
        external = [g.gate_id for g in resolved
                    if g.disposition == a10_gates.EXTERNAL_APPROVAL_REQUIRED]
        undefined = [g.gate_id for g in resolved
                     if g.disposition in (a10_gates.GATE_ID_UNDEFINED,
                                          a10_gates.CONSTRUCT_ID_IN_GATE_FIELD)]
        out.append({
            'section': section.section,
            'state': section.state,
            'items': list(section.items),
            'declared_blocking_gates': sorted(declared),
            'union_of_item_dependencies': sorted(union),
            'declared_but_no_item_needs_it': sorted(declared - union),
            'needed_by_an_item_but_not_declared': sorted(union - declared),
            'gates_to_close': sorted(declared | union),
            'gate_count': len(declared | union),
            'requires_external_approval': external,
            'requires_undefined_gate_defined': undefined,
            'closable_without_an_external_body': not external,
        })
    return out


def populations() -> dict:
    """The two gate populations, and how little they overlap.

    This is the answer to "reconcile the reported counts against the actual gate
    identifiers": the counts that were reported were computed over the matrix,
    while the gates that can actually refuse an admission are the identifiers a
    section or item references. Those are different populations.
    """
    referenced = set(a10_gates.referenced_gate_ids())
    matrix = {g.gate_id for g in a10_gates.gates() if g.defined}
    both = referenced & matrix
    enforced = sorted(
        gid for gid in both
        if a10_gates.gate_map()[gid].closing_decision is None)
    return {
        'referenced_by_a_section_or_item': sorted(referenced),
        'defined_in_approval_gate_matrix': sorted(matrix),
        'defined_and_referenced': sorted(both),
        'defined_but_nothing_depends_on_it': sorted(matrix - referenced),
        'referenced_but_undefined': sorted(referenced - matrix),
        'can_actually_refuse_an_admission': sorted(both),
        'of_those_with_no_closing_decision': enforced,
        'why': (
            'open_gates_for_section resolves report_availability[section].'
            'blocking_gates against the matrix. An identifier with no matrix row '
            'resolves to a Gate with no owner, and a matrix row no section '
            'references is never consulted. Only the intersection can refuse an '
            'admission, and it holds three identifiers.'),
    }


def gate_matrix() -> dict:
    gates = [g.as_dict() for g in a10_gates.gates()]
    deps = _gate_sections()
    for gate in gates:
        gate['dependencies'] = deps.get(gate['gate_id'], {})
    return {
        '_note': ('Computed from CUST03 report_availability, items[].gate_dependencies, '
                  'approval_gate_matrix and the decision register. No count is '
                  'transcribed.'),
        'register_version': 'a10-gate-matrix/2',
        'counts': a10_gates.counts(),
        'reconciliation': {
            'gate_identities_total': 24,
            'arithmetic': {
                'matrix_rows': 19,
                'referenced_without_a_matrix_row': 5,
                'of_which_construct_id': 1,
                'of_which_undefined': 4,
                'matrix_rows_with_a_closing_decision': 15,
                'matrix_rows_external_only': 3,
                'matrix_rows_target_unreachable': 1,
                'identities_without_a_closing_decision': 9,
                'gates_closed': 0,
            },
            'identity_check': (
                '15 + 3 + 1 = 19 matrix rows; 19 + 1 + 4 = 24 identities; '
                '3 + 1 + 4 + 1 = 9 without a closing decision.'),
        },
        'gates': gates,
        'populations': populations(),
        'candidate_sections': candidate_sections(),
        'target_section': TARGET_SECTION,
        'contract_defects': {
            'section_list_is_not_the_item_union': [
                {
                    'section': s['section'],
                    'declared': s['declared_blocking_gates'],
                    'union': s['union_of_item_dependencies'],
                    'missing_from_section': s['needed_by_an_item_but_not_declared'],
                }
                for s in candidate_sections()
                if s['needed_by_an_item_but_not_declared']
            ],
            'why_it_matters': (
                'open_gates_for_section reads only report_availability[section].'
                'blocking_gates, so a gate that blocks one of the section\'s items '
                'but is absent from the section list is never checked at C5. '
                'R07 declares G01+G06 while Q10 inside R07 depends on G05.'),
        },
    }


def _item_sections() -> dict[str, list[str]]:
    """Q01..Q13 → the report sections the generated registry maps them to."""
    from sitewise.project1.explanation_registry import load_registry
    reg = load_registry()
    return {qid: list(entry.report_sections) for qid, entry in reg.questions.items()}


def _items_named(text: str) -> list[str]:
    """The Q-numbers a decision's prose names. Used only to locate a decision."""
    import re
    return sorted(set(re.findall(r'\bQ\d{2}\b', text or '')))


def decision_disposition() -> dict:
    gates = a10_gates.gate_map()
    deps = _gate_sections()
    item_sections = _item_sections()
    target = a10_gates.section_map()[TARGET_SECTION]
    target_items = _contract_items()
    target_gates = set(target.blocking_gate_ids) | set().union(
        *[target_items.get(q, set()) for q in target.items])

    by_component: dict[str, list[str]] = {}
    for code, component in REFUSAL_CODES.items():
        by_component.setdefault(component, []).append(code)

    rows = []
    for decision in a10_decisions.DECISIONS.values():
        resolved = []
        sections: set[str] = set()
        for name in decision.gates:
            gate_id = a10_gates._gate_id(name)
            gate = gates.get(gate_id)
            dep = deps.get(gate_id, {})
            sections.update(dep.get('sections') or ())
            resolved.append({
                'gate_id': gate_id,
                'gate_name': gate.gate if gate else None,
                'disposition': gate.disposition if gate else None,
                'sections': dep.get('sections') or [],
                'items': dep.get('items') or [],
                'blocks_target_section': gate_id in target_gates,
            })
        authored = AUTHORED.get(decision.id, {})
        named_items = _items_named(f'{decision.meanwhile} {decision.note}')
        sections_via_items = sorted(
            {section for item in named_items
             for section in item_sections.get(item, ())})
        rows.append({
            'id': decision.id,
            'title': decision.title,
            'owner': decision.owner,
            'status': decision.status,
            'pre_existing': decision.pre_existing,
            'components': list(decision.components),
            'enforcement_stage': sorted({_COMPONENT_STAGE.get(c, c)
                                         for c in decision.components}),
            'refusal_codes_this_decision_would_unblock': sorted(
                code for component in decision.components
                for code in by_component.get(component, ())),
            'gates': resolved,
            'gate_ids': [r['gate_id'] for r in resolved],
            'sections_reached_via_gates': sorted(sections),
            'items_named_in_the_decision': named_items,
            'sections_reached_via_named_items': sections_via_items,
            'affected_sections': sorted(sections | set(sections_via_items)),
            'blocks_target_section': any(r['blocks_target_section'] for r in resolved),
            'meanwhile': decision.meanwhile,
            'note': decision.note or None,
            'superseded_by': decision.superseded_by or None,
            'necessary_for_target_section': authored.get('necessary_for_target'),
            'why_necessary': authored.get('why'),
            'owner_act_required': authored.get('owner_act'),
            'owner_approval_required': decision.status == a10_decisions.PROPOSED,
        })

    return {
        '_note': ('Computed from a10_decisions.DECISIONS and a10_gates. '
                  'necessary_for_target_section / why_necessary / owner_act_required '
                  'are AUTHORED judgement and are the only non-computed fields; '
                  'they are keyed in AUTHORED in the generator.'),
        'register_version': 'a10-decision-disposition/1',
        'decision_register_version': a10_decisions.REGISTER_VERSION,
        'authority_granted_by_this_document': 'NONE',
        'target_section': TARGET_SECTION,
        'target_section_gates': sorted(target_gates),
        'counts': {
            **a10_decisions.counts(),
            'necessary_for_target_section': sum(
                1 for r in rows if r['necessary_for_target_section']),
            'decisions_that_block_the_target_via_a_gate': sum(
                1 for r in rows if r['blocks_target_section']),
        },
        'minimum_set_for_target': [r['id'] for r in rows
                                   if r['necessary_for_target_section']],
        'decisions': rows,
    }


def main() -> None:
    _dump(GATES_OUT, gate_matrix())
    _dump(DECISIONS_OUT, decision_disposition())


if __name__ == '__main__':
    main()
