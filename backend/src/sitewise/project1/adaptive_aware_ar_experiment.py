"""Isolated adaptive-aware whole-pool AR prompt prototypes.

The production AR prompt (``AR-LT-PROMPT-4-POOL-2``) is unchanged. This module
builds separately versioned bodies from the same governed context and the same
executable subset: ALL / IS_TRUE / one ADMIT target. The derived variant admits
only server-owned Boolean applicability facts from the experiment packet; it
never lets the model invent, collapse or approve a fact.
"""
from __future__ import annotations

import copy
import json

from sitewise.project1.contracts import digest
from sitewise.project1.routing_design_prompt import (
    POOL_PROMPT_VERSION, POOL_ROLE, build_prompt as _build_prompt, pool_instruction,
)

PROMPT_VERSION = 'AR-LT-PROMPT-4-POOL-2-ADAPTIVE-AWARE-1'
DERIVED_PROMPT_VERSION = 'AR-LT-PROMPT-4-POOL-2-DERIVED-BOOLEAN-2'
MAX_ABSTENTION_REASON = 240

AMENDMENT = (
    '\nADAPTIVE-AWARE MEASUREMENT CONTEXT: Each confirmed question may carry '
    'measurement_specification with its construct, population, purpose, obligation and '
    'legacy measurement rules. Use that supplied metadata, together with exact option '
    'codes, only to recognise a genuine applicability prerequisite: a follow-up whose '
    'declared population is a narrower answer state of a supplied primary question. '
    'Use the primary question option code fact as the condition and ADMIT the follow-up. '
    'A broad, all-eligible primary measure remains independent. Do not gate a different '
    'objective, do not treat refusal or cannot judge as a negative answer, and do not '
    'infer eligibility, termination or evidence sufficiency. This packet still permits '
    'only ALL / IS_TRUE / one ADMIT target on exact option facts.'
)

DERIVED_AMENDMENT = (
    '\nGOVERNED DERIVED APPLICABILITY CONTEXT: This packet may include a derived_facts '
    'section. Each entry is a server-owned Boolean projection of an unchanged answer '
    'scale, carries an approval reference and resolves to TRUE, FALSE or UNRESOLVED. '
    'In this packet raw option-code facts are intentionally NOT executable, even though '
    'option codes remain visible under questions. Only a supplied derived fact listed '
    'in derived_facts and condition_fact_ids may be used. Use it with IS_TRUE, values '
    '[], and source_ref GOVERNED:<that exact fact id>. Do not collapse a multi-code '
    'scale yourself, do not treat UNRESOLVED as FALSE, and do not create a derived fact. '
    'Return at most ONE proposal, and only for the declared conditional follow-up. '
    'Every substantive respondent question must still be named by that proposal or by '
    'an abstention. An independent question must use INDEPENDENT_QUESTION. Keep '
    'abstention_reason at or below 200 characters with no reasoning trace.'
)


def narrow_abstention_reason(schema: dict, limit: int = MAX_ABSTENTION_REASON) -> dict:
    """Tighten the provider-visible reason length without changing the contract."""
    out = copy.deepcopy(schema)
    for definition in out.get('$defs', {}).values():
        props = definition.get('properties') or {}
        if 'abstention_reason' in props:
            props['abstention_reason']['maxLength'] = limit
    return out


def build_experimental_prompt(context, *, derived: bool = False) -> dict:
    """Return a complete AR prompt body with a new version and fingerprint."""
    body = dict(_build_prompt(context))
    version = DERIVED_PROMPT_VERSION if derived else PROMPT_VERSION
    amendment = DERIVED_AMENDMENT if derived else AMENDMENT
    instruction = pool_instruction(POOL_PROMPT_VERSION) + amendment
    updated = {
        'prompt_version': version,
        'contract_version': body['contract_version'],
        'role': POOL_ROLE,
        'instruction': instruction,
        'context': body['context'],
        'response_schema': narrow_abstention_reason(body['response_schema']),
    }
    body.update(updated)
    body['prompt_sha256'] = digest(updated)
    body['messages'] = [
        {'role': 'system', 'content': updated['role']},
        {'role': 'user', 'content': instruction + '\n\nCONFIGURATION\n'
         + json.dumps(updated['context'], indent=1, ensure_ascii=False)},
    ]
    return body


__all__ = [
    'AMENDMENT', 'DERIVED_AMENDMENT', 'DERIVED_PROMPT_VERSION',
    'MAX_ABSTENTION_REASON', 'PROMPT_VERSION', 'build_experimental_prompt',
    'narrow_abstention_reason',
]
