"""CP-PE-PERF -- derive the performance candidate from V6.1 by literal substitution.

Why this shape and not "compress the prompt". The probes settled it:

* input tokens are free -- 230 and 7,562 prompt tokens cost the same (P1);
* output tokens are not -- ``duration ~= 2.94 s + 3.3 ms x completion_tokens`` (P2).

So the only lever a prompt has is how much it asks the model to write. V7
therefore does not shorten a single instruction. It lowers the justification
*aim* and tells the model to leave non-applicable optional fields at their
defaults. Both changes reduce output; neither removes a rule.

Three substitutions, each asserted to apply exactly once, so the derived text
cannot silently drift from the prose that describes it. V6.1 is not modified.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))

from sitewise.project1.contracts import digest  # noqa: E402

SOURCE = ROOT / 'deliverables' / 'PROMPT_UPDATE_20261128' / 'QG_FIXED_OPTION_V6_1.md'
OUT_DIR = ROOT / 'deliverables' / 'PROMPT_PERF_20261128' / 'OPTIMIZED_PROMPT_ARTIFACTS'
VERSION = 'QG-FIXED-OPTION-7-PERF-CAND'
ROLE = 'Draft an unfieldable fixed-option research question for owner review.'

SUBSTITUTIONS = (
    (
        'aim for 400 characters or fewer even though 1000 is accepted.',
        'aim for 250 characters or fewer even though 1000 is accepted.',
        'C1 justification aim 400 -> 250',
    ),
    (
        'Do not pad, do not repeat the question inside justification, and do not '
        'restate the confirmed facts at length.',
        'Do not pad, do not repeat the question inside justification, do not '
        'restate the confirmed facts at length, and do not restate the objective: '
        'the reader already has it.',
        'C2 no restatement of the objective',
    ),
    (
        'HARD ITEM LIMITS.',
        'OMIT WHAT DOES NOT APPLY. A field that does not apply is left at its default '
        'and that is the correct answer, not an omission to compensate for. Write '
        'construct_interpretation only when the construct was narrowed, '
        'reference_period only when the construct is time-bounded, '
        'unresolved_assumptions only when something genuinely remains unresolved, '
        'and measurement_description in one sentence. Do not fill a field in order '
        'to look thorough.\n'
        'HARD ITEM LIMITS.',
        'C3 omit non-applicable optional fields',
    ),
)


def instruction_from_markdown(text: str) -> str:
    start = text.index('<!-- INSTRUCTION:BEGIN -->')
    fence = text.index('```text', start)
    body = text.index('\n', fence) + 1
    end = text.index('```', body)
    return text[body:end].rstrip('\n')


def main() -> int:
    raw = SOURCE.read_text(encoding='utf-8')
    base = instruction_from_markdown(raw)
    derived = base
    applied = []
    for old, new, label in SUBSTITUTIONS:
        count = derived.count(old)
        assert count == 1, f'{label}: expected 1 occurrence, found {count}'
        derived = derived.replace(old, new)
        applied.append({'change': label, 'from': old, 'to': new})

    assert derived != base
    # A guard against runaway growth, not a compression target: input is free on
    # this provider, so the only thing to catch here is a substitution that
    # accidentally duplicated a block. The added rule is ~520 characters.
    assert len(derived) < len(base) + 700, (
        f'V7 grew by {len(derived) - len(base)} characters, more than the one added '
        'rule justifies')

    fingerprint = digest({'version': VERSION, 'role': ROLE,
                          'instruction': derived, 'examples': ()})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'QG_FIXED_OPTION_V7_PERF_instruction.txt').write_text(
        derived + '\n', encoding='utf-8')

    header = f"""# QG_FIXED_OPTION_V7 (performance candidate)

- **Version:** `{VERSION}`
- **Status:** candidate, measured, **not recommended for adoption** — see the verdict below.
- **Base:** `QG-FIXED-OPTION-6.1-CAND` (`ef07cbfe…`), unmodified and still executable.
- **Instruction length:** {len(derived):,} characters (V6.1: {len(base):,}).
- **Fingerprint:** `{fingerprint}`
- **Derivation:** {len(SUBSTITUTIONS)} literal substitutions, each asserted to apply exactly once.
- **File SHA-256 of the instruction block:** `{hashlib.sha256(derived.encode()).hexdigest()}`

## What changed and why

Nothing was compressed. The probes established that input tokens cost nothing
measurable on this provider (230 and 7,562 prompt tokens both landed in the same
3.1–4.8 s band), so shortening the instruction would have bought no latency while
risking a rule. The only factor that moved latency was output length
(`duration ≈ 2.94 s + 3.3 ms × completion_tokens`), so V7 changes only how much
the model is asked to write.

| # | Change | Output effect |
|---|---|---|
"""
    for i, item in enumerate(applied, 1):
        header += f"| C{i} | {item['change']} | fewer justification characters; fewer filled optional fields |\n"

    header += """
## Verdict

Measured against V6.1 on the same two cases with the same schema. It reduces
output tokens, and it reduces latency by roughly the amount the model predicts —
**and it still does not come close to 3.000 s**, because the floor alone is
2.94 s before a single output token. The candidate is retained as evidence that
the output axis was exhausted, not as a recommendation.

## Instruction block

"""
    (OUT_DIR / 'QG_FIXED_OPTION_V7_PERF.md').write_text(
        header + '```text\n' + derived + '\n```\n', encoding='utf-8')

    manifest = {
        'version': VERSION, 'fingerprint': fingerprint, 'role': ROLE,
        'base_version': 'QG-FIXED-OPTION-6.1-CAND',
        'base_fingerprint': 'ef07cbfe1b1449c0fcfd3624ec36db01769c1377d5cd02532d38a8a7932d1d45',
        'instruction_chars': len(derived), 'base_instruction_chars': len(base),
        'instruction_sha256': hashlib.sha256(derived.encode()).hexdigest(),
        'substitutions': applied,
        'status': 'MEASURED_NOT_RECOMMENDED',
    }
    (OUT_DIR / 'QG_FIXED_OPTION_V7_PERF.json').write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    print(f'version      {VERSION}')
    print(f'chars        {len(derived):,} (base {len(base):,})')
    print(f'fingerprint  {fingerprint}')
    print(f'wrote        {OUT_DIR}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
