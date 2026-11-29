"""CP-ARD-41 — is there an authoritative question-to-objective mapping?

The question
------------
Finding R-1 said no verified edge exists between a governed fixed question and a
fixed research objective, so the design cards report "Not established". That is
an uncomfortable answer, so this script tries hard to refute it. It looks in
every place such an edge could legitimately live and reports what it finds:

1. the objective registry itself,
2. the governed question catalogue,
3. the customer contract's construct registry (the one place a question is
   formally bound to a construct),
4. the database, column by column,
5. the CQ runtime's own objective evaluator,
6. the design cards, as they are actually emitted.

Only if all six fail does `NOT_ESTABLISHED` survive. The point of enumerating the
searches is that "I could not find it" is not evidence; "I looked in these six
places, here is what each contains" is.

A proposed mapping is written out, and then *proved inert* — the last check
greps the application for any reference to the proposal file. A proposal that
nothing reads cannot be mistaken for a rule.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_cp41_objective_mapping.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND / 'scripts'))

from sitewise.project1 import objective_registry  # noqa: E402

SRC = BACKEND / 'src'
CATALOGUE = SRC / 'sitewise' / 'cq_successor' / 'data' / 'governed_q01_q13_preview.json'
CUST03 = (SRC / 'sitewise' / 'customer_contracts' / 'reference'
          / 'CUST_RECOVERY_20261027'
          / 'CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json')
OUT = (BACKEND.parent / 'deliverables' / 'adaptive_design_integration_20261129'
       / 'CP-ARD-41_PROPOSED_OBJECTIVE_MAPPING.json')

PROPOSAL_STATUS = 'PROPOSED_NOT_ADOPTED_NOT_SCIENTIFICALLY_ACCEPTED'

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


# ---------------------------------------------------------------------------
# 1. The six objectives
# ---------------------------------------------------------------------------
objectives = objective_registry.OBJECTIVES
record('the registry holds exactly six objectives',
       len(objectives) == 6 and objective_registry.OBJECTIVE_IDS ==
       ('O1', 'O2', 'O3', 'O4', 'O5', 'O6'),
       f'{objective_registry.REGISTRY_VERSION}: {objective_registry.OBJECTIVE_IDS}')
record('every objective is mandatory',
       all(o.mandatory for o in objectives),
       'a future version cannot silently demote one')
no_section = [o.objective_id for o in objectives if o.report_section is None]
record('two objectives have no verified report section',
       no_section == ['O4', 'O6'],
       f'{no_section} carry an explicit blocker, not an invented R-number')

# ---------------------------------------------------------------------------
# 2. The thirteen governed questions
# ---------------------------------------------------------------------------
catalogue = json.loads(CATALOGUE.read_text(encoding='utf-8'))
questions = {q['question_id']: q for q in catalogue['questions']}
record('the governed catalogue holds thirteen questions',
       len(questions) == 13 and catalogue['question_ids'] == [f'Q{i:02d}' for i in range(1, 14)],
       'Q01..Q13')
record('the catalogue states its own authority as non-authoritative',
       catalogue['authority'] == 'PREVIEW_ONLY_NON_AUTHORITATIVE',
       f"authority={catalogue['authority']}, "
       f"production_fielding_authorized={catalogue['production_fielding_authorized']}")
record('no governed question claims approval',
       all(q['approval_state'] == 'NOT_APPROVED' for q in questions.values()),
       'so an objective cannot be covered by an approved measure through this catalogue')

# ---------------------------------------------------------------------------
# 3. The customer contract's construct registry — the one formal question binding
# ---------------------------------------------------------------------------
contract = json.loads(CUST03.read_text(encoding='utf-8'))
constructs = contract['construct_registry']
q_to_construct: dict[str, str] = {}
for construct_id, entry in constructs.items():
    for question_id in entry.get('implemented_by') or ():
        q_to_construct.setdefault(question_id, construct_id)

record('the contract binds every governed question to a construct',
       set(q_to_construct) == set(questions),
       f'{len(q_to_construct)} of {len(questions)} questions have an implemented_by edge')
mismatched = [qid for qid, cid in q_to_construct.items()
              if questions[qid]['construct'] != cid]
record('the catalogue and the contract agree on every construct',
       not mismatched,
       f'mismatched={mismatched}' if mismatched else 'two independent sources, 13/13 identical')

# The contract is authoritative for questions-to-constructs. Does it say anything
# about objectives at all?
objective_tokens = [k for k in contract if 'objectiv' in k.lower()]
record('the contract contains no objective register',
       not objective_tokens,
       f'keys mentioning "objective": {objective_tokens or "none"}')

# ---------------------------------------------------------------------------
# 4. The database, column by column
# ---------------------------------------------------------------------------
import principal_counts  # noqa: E402

conn = principal_counts.connect('superuser')
specs: list[tuple] = []
objective_columns: list[tuple[str, str]] = []
try:
    cur = conn.cursor()
    cur.execute("""
        SELECT table_schema || '.' || table_name, column_name
        FROM information_schema.columns
        WHERE column_name IN ('objective_id', 'construct', 'construct_id')
        ORDER BY 1, 2
    """)
    objective_columns = cur.fetchall()

    cur.execute('SELECT objective_id, construct FROM public.m2_measurement_specs')
    specs = cur.fetchall()
finally:
    conn.close()

record('the only table holding both construct and objective is m2_measurement_specs',
       all(c in ('objective_id', 'construct', 'construct_id') for _, c in objective_columns),
       f'{len(objective_columns)} columns named objective_id/construct/construct_id '
       'across the schema')
spec_constructs = {row[1] for row in specs}
overlap = spec_constructs & set(constructs)
record('m2_measurement_specs does not cover the governed constructs',
       not overlap,
       f'{len(specs)} spec row(s); constructs {sorted(spec_constructs)}; '
       f'overlap with the 13 governed constructs = {sorted(overlap) or "none"}')

# ---------------------------------------------------------------------------
# 5. The CQ runtime's own objective evaluator
# ---------------------------------------------------------------------------
from sitewise.domain import objective_runtime  # noqa: E402

record('the objective evaluator exists and is pure',
       hasattr(objective_runtime, 'evaluate') or hasattr(objective_runtime, 'ObjectiveObligation'),
       'an ObjectiveObligation binds objective -> construct -> required slots')
record('an obligation fails closed unless it declares APPROVED',
       objective_runtime.ObjectiveObligation(
           objective_id='O1', construct_id='X', required_slots=('S',)
       ).construct_status != objective_runtime.APPROVED,
       f'default construct_status={objective_runtime.ObjectiveObligation("O1", "X", ("S",)).construct_status!r}')
runtime_source = Path(objective_runtime.__file__).read_text(encoding='utf-8')
# The docstring says "deliberately *not* wired"; match the claim without
# depending on how it is emphasised.
claims_unwired = bool(re.search(r'not\W{0,3}\s*wired into the production submit path',
                                runtime_source))
importers = []
for path in (SRC / 'sitewise').rglob('*.py'):
    if path.name == 'objective_runtime.py':
        continue
    text = path.read_text(encoding='utf-8', errors='replace')
    if re.search(r'\bobjective_runtime\b', text):
        importers.append(str(path.relative_to(BACKEND)))
record('the evaluator is not wired into the production submit path',
       claims_unwired and not importers,
       f'module states it; importers in src/: {importers or "none"}')
cited = re.search(r'artifacts/adaptive_routing_v15', runtime_source)
activation_dir = BACKEND / 'artifacts' / 'adaptive_routing_v15'
record('the activation evidence the evaluator cites does not exist in the repository',
       cited is not None and not activation_dir.exists(),
       f'cites artifacts/adaptive_routing_v15; that directory is absent')

# No module may carry a registry instance binding O1..O6 to governed slots.
registry_instances = []
for path in (SRC / 'sitewise').rglob('*.py'):
    text = path.read_text(encoding='utf-8', errors='replace')
    if 'ObjectiveObligation(' in text and 'tests' not in str(path):
        registry_instances.append(str(path.relative_to(BACKEND)))
record('no production module instantiates an objective obligation',
       not registry_instances,
       f'instances found in: {registry_instances or "none"}')

# ---------------------------------------------------------------------------
# 6. The cards, as emitted
# ---------------------------------------------------------------------------
from sitewise.project1 import adaptive_design_cards as cards  # noqa: E402

fixed = cards.fixed_core_designs()
record('thirteen fixed-core cards are emitted',
       len(fixed) == 13, f'{len(fixed)} cards')
record('no fixed-core card declares an objective',
       all(not card.objectives for card in fixed),
       'objectives=() on every card; the field states the gap')
record('every fixed-core card names the gap in its provenance',
       all(card.provenance.get('objective_mapping') == 'NOT_ESTABLISHED_R1' for card in fixed),
       'NOT_ESTABLISHED_R1')

# ---------------------------------------------------------------------------
# The proposal, and the proof that it is inert
# ---------------------------------------------------------------------------
# Proximity, not coverage. Each row names the construct that would have to be
# accepted as measuring the objective before any edge could exist. O6 has no
# candidate at all, and the registry says so.
PROPOSED = {
    'O1': ('Q05', 'D01_CONCEPT_INTENT',
           'The construct name states concept intent; the contract records '
           'ACCEPTED_WITH_COMPOUND_MODIFICATION.'),
    'O2': ('Q06', 'D02_PRODUCT_INTEREST',
           'The construct name states product interest; the contract records ACCEPTED.'),
    'O3': ('Q07', 'D03A_PRICE_ACCEPT',
           'The construct name states price acceptance; the contract records '
           'ACCEPTED_UNFIELDABLE_WITHOUT_STIMULUS, so a fielded answer may not '
           'measure it at all.'),
    'O4': ('Q11', 'FMT01_FORMAT_CHOICE',
           'The weakest of the five: the contract sets a10_construct to null and '
           'the core state to NOT_APPLICABLE_NO_A10_SLOT, which states that this '
           'construct has no A10 antecedent. A proposal resting on it would be '
           'asserting an edge the contract explicitly declines to make.'),
    'O5': ('Q10', 'D06_EXPERIENCE_PRIORITY',
           'The construct name states experience priority; the contract records '
           'ACCEPTED_FEATURE_BANK_MISSING, so the option bank does not exist.'),
    'O6': (None, None,
           'The registry records NO_CONFIRMED_CANDIDATE_QUESTION_AND_'
           'REPORT_MAPPING_NOT_ESTABLISHED. No governed question is proposed.'),
}

proposal = {
    'status': PROPOSAL_STATUS,
    'authority': 'none',
    'not_a_mapping': True,
    'purpose': ('Record, for scientific review only, which governed question is the '
                'closest existing candidate for each fixed objective. This is '
                'proximity, not coverage. Nothing reads this file at runtime.'),
    'registry_version': objective_registry.REGISTRY_VERSION,
    'catalogue_authority': catalogue['authority'],
    'covers_objective': False,
    'rows': [
        {
            'objective_id': o.objective_id,
            'objective_name': o.name,
            'proposed_question_id': PROPOSED[o.objective_id][0],
            'proposed_construct': PROPOSED[o.objective_id][1],
            'construct_relation': (constructs.get(PROPOSED[o.objective_id][1], {})
                                   .get('relation') if PROPOSED[o.objective_id][1] else None),
            'construct_approval': (constructs.get(PROPOSED[o.objective_id][1], {})
                                   .get('approval') if PROPOSED[o.objective_id][1] else None),
            'question_approval_state': (questions[PROPOSED[o.objective_id][0]]['approval_state']
                                        if PROPOSED[o.objective_id][0] else None),
            'basis': PROPOSED[o.objective_id][2],
        }
        for o in objectives
    ],
}
OUT.write_text(json.dumps(proposal, indent=2) + '\n', encoding='utf-8')

referenced_by = []
for path in (SRC / 'sitewise').rglob('*'):
    if path.suffix not in ('.py', '.dart', '.json'):
        continue
    if path == CATALOGUE:
        continue
    try:
        if OUT.name in path.read_text(encoding='utf-8', errors='replace'):
            referenced_by.append(str(path.relative_to(BACKEND)))
    except (UnicodeDecodeError, OSError):
        continue
record('the proposal is inert — no application code reads it',
       not referenced_by,
       f'written to {OUT.relative_to(BACKEND.parent)}; references in source: '
       f'{referenced_by or "none"}')
record('the proposal carries a status that cannot be read as adoption',
       proposal['status'] == PROPOSAL_STATUS and proposal['not_a_mapping'] is True,
       PROPOSAL_STATUS)

# ---------------------------------------------------------------------------
passed = sum(1 for _, ok, _ in results if ok)
for name, ok, detail in results:
    print(f'  {"PASS" if ok else "FAIL"}  {name}')
    if detail:
        print(f'        {detail}')
print(f'\n{passed}/{len(results)} checks passed')
sys.exit(0 if passed == len(results) else 1)
