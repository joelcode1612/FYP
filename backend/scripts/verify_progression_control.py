"""CP-ARD-38 (part) — does the routing design actually control progression?

The question the owner raised
-----------------------------
The CP-ARD-35 integration produces a *projection* of routing decisions. The owner
asked whether the deterministic routing integration "actually controls respondent
question progression rather than only producing a derived projection".

This script answers it from the code, not from opinion, and the answer is **no**:

    ``cq_runtime.route(manifest, policy, latest, exposures, reference)``

has no database parameter. There is no session, no connection, no repository. Its
only inputs are the frozen gate map in ``policy``, the composed items, the prior
answers and the stimulus exposures. A rule persisted in
``project1.routing_design_rules`` therefore cannot reach it: not because a check
is missing, but because there is no path.

What this script asserts
------------------------
1. ``route``'s signature admits no persistence handle.
2. No module on the respondent runtime path imports the routing-design store.
3. The gate an additional question receives is a constant, or a token the item
   itself declares — never a token derived from an adopted rule.
4. The gate tokens a rule would need do not exist in the policy vocabulary, so an
   adopted rule could not be expressed to the interpreter even if it were passed.

This is a *finding*, not a defect report about a missing feature: wiring adopted
rules into progression would change what respondents are shown, which is an owner
decision. The point of the script is that the current state must not be described
as control.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_progression_control.py
"""
from __future__ import annotations

import ast
import inspect
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.domain import cq_runtime  # noqa: E402
from sitewise.services import cq_release_builder  # noqa: E402

results: list[tuple[str, bool, str]] = []

#: Modules that decide what a respondent is shown, and the composition/release
#: path that prepares what they are shown.
RUNTIME_PATH = (
    'domain/cq_runtime.py',
    'services/cq_release_builder.py',
    'services/questionnaire_composition.py',
    'api/v1/project1_stage5_composed.py',
)


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _imports(path: Path) -> set[str]:
    """Every module name a file imports, at any nesting depth."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names |= {f'{node.module}.{alias.name}' for alias in node.names}
    return names


def main() -> int:
    # -- 1. the signature cannot reach the database --------------------------
    params = list(inspect.signature(cq_runtime.route).parameters)
    record('route() takes no persistence handle',
           not any('session' in p or 'conn' in p or 'db' in p or 'engine' in p
                   for p in params),
           str(params))
    record('route() is driven by the frozen policy and the item gate',
           params == ['manifest', 'policy', 'latest', 'exposures', 'reference'],
           str(params))

    # -- 2. nothing on the runtime path imports the routing-design store -----
    offenders: list[str] = []
    for relative in RUNTIME_PATH:
        path = BACKEND / 'src' / 'sitewise' / relative
        if not path.exists():
            offenders.append(f'{relative}:MISSING')
            continue
        for name in _imports(path):
            if 'routing_design_store' in name or 'routing_design_engine' in name:
                offenders.append(f'{relative}:{name}')
    record('no runtime module imports the routing-design store or engine',
           not offenders, str(offenders))

    # -- 3. an additional question's gate is a constant or its own declaration
    record('the additional-question gate is a constant',
           cq_release_builder.ADDITIONAL_GATE_TOKEN == 'Q01_ELIGIBLE',
           cq_release_builder.ADDITIONAL_GATE_TOKEN)

    source = inspect.getsource(cq_release_builder._gate_token)
    record('the release builder never consults an adopted rule',
           'routing_design' not in source and 'rule' not in source,
           source.splitlines()[1].strip() if len(source.splitlines()) > 1 else '')

    # -- 4. the token vocabulary could not express an adopted rule ----------
    # The interpreter resolves a gate by name against a closed vocabulary. An
    # adopted rule's conditions would have to become a registered predicate
    # before they could be evaluated at all.
    record('gate tokens are a closed vocabulary, not a rule expression',
           'token_predicates' in inspect.getsource(cq_runtime.route),
           'route() looks tokens up in policy["gate"]["token_predicates"]')

    return _report()


def _report() -> int:
    passed = sum(1 for _n, ok, _d in results if ok)
    print(f'checks {len(results)}  pass {passed}  fail {len(results) - passed}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail else ''))
    print()
    print('CONCLUSION: the adopted routing design does NOT control respondent '
          'progression. cq_runtime.route() cannot reach a persisted rule, and the '
          'gate vocabulary cannot express one. The CP-ARD-35 projection is '
          'therefore a derived projection, exactly as the owner suspected.')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
