"""Resolve the 21 committed conflict markers left by commit f116c027.

Decision table is explicit per block, in file order. 'O' = keep the
"Updated upstream" side, 'T' = keep the "Stashed changes" side.

Evidence for the O-side choices (all behavioural):
  * tests/project1/test_objective_proposal_route.py::test_no_operational_budget_is_adopted_by_default
    runs 5 passes and asserts len(ledger_state.runs) == 2 ("3 + 2, still one
    epoch ahead"), which requires pass_epoch = prior // ATTEMPT_SLOTS_PER_RUN.
    The T side pins pass_epoch = 0 and refuses the 4th pass.
  * BDJ_OBJECTIVE_ATTEMPT_SLOTS_EXHAUSTED is still reachable from the budget
    path (proposals:1190) and the binding-race path (proposals:1376), both
    outside the conflicted regions, so the 409 test still passes.
  * migrations/project1_ai/20261130_01_bdj_objective_dispositions.sql is where
    the migration actually lives, so the O docstring path is the true one
    (the T docstring points at migrations/deferred/, which does not exist).
  * latest_for_assessment() is called at proposals:1477 and is defined only in
    the O side of objective_disposition block 6.

T-side choices are prose additions only (O is empty, or T is a strict superset).
"""
import re
import sys

DECISIONS = {
    "backend/src/sitewise/project1/provider.py": "TT",
    "backend/src/sitewise/project1/ledger.py": "TT",
    "backend/src/sitewise/project1/objective_duplicates.py": "OO",
    "backend/src/sitewise/project1/objective_disposition.py": "OTTTTO",
    "backend/src/sitewise/api/v1/project1_objective_proposals.py": "OTOOOTOOO",
}

PAT = re.compile(
    r"^<<<<<<< ([^\n]*)\n(.*?)^=======\n(.*?)^>>>>>>> ([^\n]*)\n",
    re.S | re.M,
)

apply = "--apply" in sys.argv
total = 0

for path, picks in DECISIONS.items():
    raw = open(path, "rb").read().decode("utf-8")
    crlf = raw.count("\r\n")
    lf = raw.count("\n") - crlf
    assert lf == 0, f"{path}: mixed line endings, refusing to touch"
    text = raw.replace("\r\n", "\n")

    blocks = list(PAT.finditer(text))
    print(f"\n{path}: {len(blocks)} blocks, decisions {picks!r}")
    assert len(blocks) == len(picks), (
        f"{path}: {len(blocks)} blocks but {len(picks)} decisions"
    )

    out, cursor = [], 0
    for i, (m, pick) in enumerate(zip(blocks, picks), 1):
        line = text[:m.start()].count("\n") + 1
        side = m.group(2) if pick == "O" else m.group(3)
        first = next((l.strip() for l in side.splitlines() if l.strip()), "<empty>")
        print(f"  block {i:>2} @{line:<5} keep {pick} -> {first[:72]}")
        out.append(text[cursor:m.start()])
        out.append(side)
        cursor = m.end()
    out.append(text[cursor:])
    resolved = "".join(out)

    left = resolved.count("<<<<<<< ") + resolved.count(">>>>>>> ")
    print(f"  markers left: {left}")
    total += len(blocks)

    if apply:
        open(path, "wb").write(resolved.replace("\n", "\r\n").encode("utf-8"))
        print("  written (CRLF preserved)")

print(f"\nblocks handled: {total}  applied={apply}")
