"""Generate the registered QG prompt modules from the evaluated artifacts.

Why a generator rather than a hand-typed literal
------------------------------------------------
The V6.2.2 instruction is 16,448 characters and its identity is the canonical
digest of ``Prompt(version, role, instruction, examples)``. Re-typing it into
``prompts.py`` would introduce a silent divergence that only shows up as a
fingerprint mismatch, so the text is copied programmatically from the artifact
that was actually evaluated and the digest is asserted here before anything is
written.

Two modules are produced:

``qg_prompt_v622.py``
    the evaluated candidate, byte-identical, no amendment. Registering it is the
    point of CP-QG-R01: the evaluation evidence belongs to *this* text.

``qg_prompt_v623.py``
    the contract-alignment derivative. It is the same instruction with one
    appended section naming the validator's literal prohibited vocabulary. The
    parent version, the exact appended text and both digests are recorded in the
    module so the difference is auditable rather than described.

Run:  python backend/scripts/build_qg_prompt_modules.py
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))

from sitewise.project1.contracts import digest  # noqa: E402


def fingerprint(version: str, role: str, instruction: str) -> str:
    """Mirror of ``Prompt.fingerprint`` for the bootstrap case.

    The generator cannot import ``prompts``: that module asserts the digests of
    the files this script writes, so importing it here would deadlock the first
    run and every run after a legitimate regeneration. The authoritative check
    is therefore the import-time assertion in ``prompts`` plus
    ``test_qg_prompt_registration``; this mirror only has to be faithful enough
    to reject a bad extraction, and the shape below is copied from
    ``Prompt.fingerprint`` deliberately rather than inferred.
    """
    return digest({'version': version, 'role': role,
                   'instruction': instruction, 'examples': ()})

FENCE = '`' * 3
SOURCE = ROOT / 'deliverables' / 'QG_V621_20261128' / 'QG_FIXED_OPTION_V6_2_2.md'
OUT_DIR = ROOT / 'backend' / 'src' / 'sitewise' / 'project1'

V622_VERSION = 'QG-FIXED-OPTION-6.2.2-CAND'
V622_FINGERPRINT = ('8d39f3a901ccad4e4c32bc12a28279fad0a40fcfc1ed3672aebdda490b075c91')
ROLE = 'Draft an unfieldable fixed-option research question for owner review.'

V623_VERSION = 'QG-FIXED-OPTION-6.2.3-PROD'

#: One newline, named rather than escaped, so the value computed here and the
#: value written into the module cannot diverge.
NL = chr(10)

#: Appended verbatim. Every sentence is a statement about the validator as it is
#: implemented (``qg_contract.PROHIBITED_CLAIM_PATTERNS`` matched against
#: construct_interpretation + question + denominator_specification), not about
#: what a reviewer might wish the validator did.
AMENDMENT = (
    'CONTRACT ALIGNMENT, PROHIBITED VOCABULARY. The server refuses the entire '
    'answer after it has been returned if construct_interpretation, question or '
    'denominator_specification contains any of these words, in any form and any '
    'capitalisation: demand; market share; forecast; viable; viability; '
    'profitable; profitability; optimum price; optimal price; will purchase; '
    'willingness to pay. The check is a literal word match. It does not read the '
    'sentence around the word, so a denial fails exactly like an assertion: '
    '"this item cannot establish demand" is refused by the same rule as "this '
    'item establishes demand". Never write one of those words in those three '
    'fields, not even in order to deny it. measurement_description and '
    'limitations are not scanned, so every statement about what the item cannot '
    'establish belongs in limitations, which already must say what this item '
    'cannot establish. '
    'DO NOT SUBSTITUTE A DIFFERENT CONSTRUCT TO AVOID A WORD. If the objective '
    'concerns demand, measure the respondent\'s own stated intention or '
    'preference, name that construct precisely in construct_interpretation, and '
    'record in limitations that realised demand is outside what this item can '
    'establish. Do not relabel the objective as an unrelated construct, and do '
    'not drop a construct merely because its name is on the list above.'
)


def read_instruction(path: pathlib.Path) -> str:
    text = path.read_text(encoding='utf-8')
    block = text.split('<!-- INSTRUCTION:BEGIN -->')[1]
    block = block.split('<!-- INSTRUCTION:END -->')[0]
    return block.split(FENCE + 'text\n', 1)[1].split(FENCE)[0].rstrip('\n')


def literal(text: str) -> str:
    """A Python string literal that round-trips byte-exactly."""
    return json.dumps(text, ensure_ascii=False)


def write_module(path: pathlib.Path, body: str) -> None:
    path.write_text(body, encoding='utf-8', newline='\n')


def main() -> int:
    instruction = read_instruction(SOURCE)

    parent_fp = fingerprint(V622_VERSION, ROLE, instruction)
    if parent_fp != V622_FINGERPRINT:
        raise SystemExit(
            f'{V622_VERSION}: digest {parent_fp} does not match the '
            f'published {V622_FINGERPRINT} — refusing to generate a module for '
            'a text the evaluation did not run against')

    write_module(OUT_DIR / 'qg_prompt_v622.py', f'''"""The evaluated QG prompt {V622_VERSION}, verbatim.

Generated by ``backend/scripts/build_qg_prompt_modules.py`` from
``deliverables/QG_V621_20261128/QG_FIXED_OPTION_V6_2_2.md``. Do not edit by
hand: the instruction is the object the evaluation measured, so a single changed
character invalidates every published result for this version.

Registered as ``QG_FIXED_OPTION_V6_2_2`` in ``prompts.PROMPTS``. Registering it
does not make it the runtime prompt; ``prompts.QG_PRODUCTION_PROMPT_KEY`` does
that, and it names the derivative, not this text.
"""
from __future__ import annotations

#: The evaluated version identifier. It is a ``-CAND`` suffix because the
#: evaluation produced a candidate; it has never been adopted as a default.
VERSION = {literal(V622_VERSION)}

#: The canonical digest of ``Prompt(VERSION, ROLE, INSTRUCTION, ())``. Asserted
#: at import by ``prompts`` so a corrupted constant cannot be dispatched.
FINGERPRINT = {literal(V622_FINGERPRINT)}

ROLE = {literal(ROLE)}

INSTRUCTION = {literal(instruction)}

__all__ = ['FINGERPRINT', 'INSTRUCTION', 'ROLE', 'VERSION']
''')

    # chr(10) rather than an escape sequence: this script writes a Python module
    # whose literal must be byte-identical to the one computed here, and a
    # double-escaped newline silently produced 17,762 characters in the check
    # while the generated module held 17,763. The digest caught it, which is the
    # only reason it was not dispatched.
    amended = instruction + NL + AMENDMENT
    child_fp = fingerprint(V623_VERSION, ROLE, amended)
    write_module(OUT_DIR / 'qg_prompt_v623.py', f'''"""The contract-alignment derivative of {V622_VERSION}.

Why a derivative exists
-----------------------
{V622_VERSION} was evaluated against the QG contract as a reader would
understand it. It was not evaluated against the validator as it is implemented.
``qg_contract.PROHIBITED_CLAIM_PATTERNS`` is a literal word match over
``construct_interpretation``, ``question`` and ``denominator_specification``, and
neither the V4 text nor {V622_VERSION} names a single one of those words. A
model therefore writes a natural construct interpretation, the provider answers
HTTP 200, and the answer is discarded — the failure recorded as
``PROHIBITED_DEMAND_CLAIM`` with ``http_status=200`` in
``backend/var/_chk/live.log``.

What this module is not
-----------------------
It is not a new prompt. ``INSTRUCTION`` is the parent text with one appended
section and nothing else changed, so a reader can diff the two constants and see
the entire difference. It does **not** inherit the parent's measured results:
every number published for {V622_VERSION} describes the parent text, and this
derivative has its own, smaller verification record.

Generated by ``backend/scripts/build_qg_prompt_modules.py``. Do not edit by hand.
"""
from __future__ import annotations

from sitewise.project1.qg_prompt_v622 import INSTRUCTION as PARENT_INSTRUCTION

VERSION = {literal(V623_VERSION)}

#: The version this text was derived from. Recorded so a reader can always walk
#: back to the evaluated artifact rather than trusting a changelog.
PARENT_VERSION = {literal(V622_VERSION)}
PARENT_FINGERPRINT = {literal(V622_FINGERPRINT)}

ROLE = {literal(ROLE)}

#: The complete textual difference. Appended, never substituted: the parent
#: instruction is a prefix of this one, character for character.
AMENDMENT = {literal(AMENDMENT)}

INSTRUCTION = PARENT_INSTRUCTION + '\\n' + AMENDMENT

#: Digest of ``Prompt(VERSION, ROLE, INSTRUCTION, ())``.
FINGERPRINT = {literal(child_fp)}

__all__ = ['AMENDMENT', 'FINGERPRINT', 'INSTRUCTION', 'PARENT_FINGERPRINT',
           'PARENT_VERSION', 'ROLE', 'VERSION']
''')

    print(f'{V622_VERSION}: {len(instruction)} chars  {parent_fp}')
    print(f'{V623_VERSION}: {len(amended)} chars  {child_fp}')
    print(f'amendment: {len(AMENDMENT)} chars appended')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
