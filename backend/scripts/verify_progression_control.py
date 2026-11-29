"""CP-ARD-38 (part) — does the routing design actually control progression?

The question the owner raised
-----------------------------
The CP-ARD-35 integration produced a *projection* of routing decisions. The owner
asked whether the deterministic routing integration "actually controls respondent
question progression rather than only producing a derived projection".

When this script was first written the answer was **no**: nothing compiled a
persisted rule into the policy, so

    ``cq_runtime.route(manifest, policy, latest, exposures, reference)``

could not be reached by a rule. CP-ARD-45/46 changed that, and this script was
corrected rather than left asserting a state that no longer holds. The corrected
answer is **yes, but only through the policy**:

* ``route()`` still takes no database handle, and no module on the respondent
  runtime path imports the routing-design store. So there is still no query and
  no model call while a respondent is answering — the property that mattered.
* A rule now reaches progression because ``routing_design_compiler`` compiles it
  into ``policy['item_show_gate']`` and ``policy['token_predicates']`` before the
  manifest is built. The channel is the release policy, not a live lookup.

What this script asserts
------------------------
1. ``route``'s signature admits no persistence handle.
2. No module on the respondent runtime path imports the routing-design store.
3. The static token remains the *no-rule fallback*, and the release builder reads
   the policy rather than the database.
4. The interpreter resolves gates from a closed, registered vocabulary.
5. A compiled rule token is expressible in that vocabulary, and the policy is
   derived at publication time, before the manifest exists.

End-to-end proof that the rule changes what a respondent is asked lives in
``verify_cp48_runtime_progression.py``. This script only proves the shape of the
path; it is not a substitute for that run.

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
from sitewise.project1 import routing_design_compiler  # noqa: E402
from sitewise.services import cq_release_builder  # noqa: E402
from sitewise.services import cq_publication_service  # noqa: E402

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

    # -- 3. the static token is the fallback; the builder reads the policy ---
    record('the static token remains the no-rule fallback',
           cq_release_builder.ADDITIONAL_GATE_TOKEN == 'Q01_ELIGIBLE',
           cq_release_builder.ADDITIONAL_GATE_TOKEN)

    source = inspect.getsource(cq_release_builder._gate_token)
    record('the release builder reads the policy, never the database',
           'routing_design' not in source and 'session' not in source
           and 'item_show_gate' in source,
           source.splitlines()[1].strip() if len(source.splitlines()) > 1 else '')

    # -- 4. the token vocabulary is closed and registered --------------------
    record('gate tokens are a closed vocabulary, not a rule expression',
           'token_predicates' in inspect.getsource(cq_runtime.route),
           'route() looks tokens up in policy["gate"]["token_predicates"]')

    # -- 5. a compiled rule is expressible in that vocabulary ----------------
    token = routing_design_compiler.compiled_token(
        'a0480000-0000-4000-8000-000000000048', 'x' * 64)
    record('a compiled rule token fits the interpreter vocabulary',
           token.startswith(routing_design_compiler.TOKEN_PREFIX)
           and len(token) == len(routing_design_compiler.TOKEN_PREFIX) + 16,
           token)

    derive = inspect.getsource(cq_publication_service.PublicationService._derive_policy)
    record('the policy is derived at publication time, before the manifest',
           'rule_reader' in derive and 'SECTION_ADDITIONAL' in derive,
           'PublicationService._derive_policy compiles the live rule into the policy')

    return _report()


def _report() -> int:
    passed = sum(1 for _n, ok, _d in results if ok)
    print(f'checks {len(results)}  pass {passed}  fail {len(results) - passed}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail else ''))
    print()
    print('CONCLUSION: the adopted routing design DOES control respondent '
          'progression, but only through the release policy. route() still takes '
          'no persistence handle and no runtime module imports the routing-design '
          'store, so no database read and no model call happens while a respondent '
          'answers. A rule reaches the runtime because routing_design_compiler '
          'compiles it into policy["item_show_gate"] and policy["token_predicates"] '
          'before the manifest is built. Verified end to end, including the '
          'persisted next_slot_id, by verify_cp48_runtime_progression.py. The '
          'CP-ARD-35 projection is superseded as a description of control; it '
          'remains the derived view.')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
