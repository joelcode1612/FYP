"""Which BDJ evaluation policy is active, and what it may emit.

Three policies exist and they are not interchangeable:

``RULES_V1``
    The historical information-gap mechanism. A deterministic ruleset fires on
    literal uncertainty tokens and the model may only cite a rule the detector
    already fired. For an assessment whose declarations are all decided, its
    applicable catalogue is legitimately empty and a zero-finding result is the
    correct outcome -- that is not a defect, it is the mechanism working.

``APPROACH_B``
    The evidence-supported mechanism. The model interprets the confirmed
    declarations and may identify five categories of uncertainty, each of which
    must be grounded in an exact declared value and carry a disposition. There
    is no rule catalogue to copy from, so the model labels its own findings.

``EXPANDED_A``
    The owner-directed replacement for ``APPROACH_B``. Same five categories and
    the same grounding and disposition obligations, but the finding is derived
    from the instrument's own option semantics by a deterministic evaluator, so
    it needs no provider dispatch and cannot hallucinate a declaration. It is
    *not* a reactivation of ``RULES_V1``: that mechanism fires on literal
    uncertainty tokens and is blind to which option codes mean what.

Why a policy switch rather than a replacement
---------------------------------------------
A stored result identifies its policy through the provenance that is actually
written, not through a policy column -- there is none. The identifying pair is
``prompt_version`` (the prompt that really ran) together with ``execution_mode``
(``DETERMINISTIC_RULE_EVALUATION`` admits only ``EXPANDED_A``; a dispatched mode
resolves through ``PROMPT_KEY_BY_POLICY``), and the run's ``policy_fingerprint``
corroborates it because that hash is taken over the same prompt version.

Two corrections to what this paragraph used to claim. ``result_schema_version``
does *not* discriminate the policy: it is identical for every model-assisted
result. And the payload does *not* carry the policy either --
``result_contracts.classify()`` builds it as ``{'findings': ...}`` and drops
every other key of the engine verdict. Replacing ``RULES_V1`` outright would
still make a historical zero-finding result indistinguishable from an Approach B
abstention, which is exactly the silent reinterpretation the owner forbade, so
the switch remains explicit and defaulted to the historical behaviour.

Approach B is defined for the M2 V2 instrument only. The M2 V1 contract has its
own item semantics and no adopted Approach B prompt, so it is refused rather
than quietly evaluated under a policy nobody adopted for it. ``EXPANDED_A`` is
likewise M2 V2 only: its rules cite specific M2V2 item keys and option codes,
which have no meaning in the M2 V1 contract.
"""
from __future__ import annotations

from sitewise.core import config as core_config
from sitewise.project1.contracts import (
    FINDING_KINDS_APPROACH_B, POLICY_APPROACH_B, POLICY_EXPANDED_A,
    POLICY_RULES_V1, WorkflowHeld,
)

#: The prompt key registered for Approach B on the M2 V2 source family.
APPROACH_B_PROMPT_KEY = 'BDJ_M2V2_APPROACH_B'

#: Policies this build can actually run.
POLICIES = (POLICY_RULES_V1, POLICY_APPROACH_B, POLICY_EXPANDED_A)

#: Families each policy is adopted for. Anything else is refused, not defaulted.
POLICY_FAMILIES = {
    POLICY_RULES_V1: ('M2V1', 'M2V2'),
    POLICY_APPROACH_B: ('M2V2',),
    POLICY_EXPANDED_A: ('M2V2',),
}

UNKNOWN_POLICY = 'BDJ_EVALUATION_POLICY_UNKNOWN'
NOT_ADOPTED_FOR_FAMILY = 'BDJ_EVALUATION_POLICY_NOT_ADOPTED_FOR_INSTRUMENT'


def family(instrument_version) -> str:
    """The instrument family a policy decision is made per."""
    head = str(instrument_version or '').split('-')[0]
    return head or 'UNKNOWN'


#: Every accepted spelling, normalised to upper case, mapped to its constant.
#:
#: Keyed by the *upper-cased* form because ``active()`` normalises before
#: lookup. The canonical constants are already upper case, so they appear here
#: verbatim; that is deliberate -- a reader comparing this table against
#: ``contracts.py`` should be able to see the constant, not a re-spelling of it.
_SPELLINGS = {
    '': POLICY_RULES_V1,
    'RULES_V1': POLICY_RULES_V1,
    'RULES-V1': POLICY_RULES_V1,
    POLICY_RULES_V1: POLICY_RULES_V1,
    'APPROACH_B': POLICY_APPROACH_B,
    'APPROACH-B': POLICY_APPROACH_B,
    POLICY_APPROACH_B: POLICY_APPROACH_B,
    'EXPANDED_A': POLICY_EXPANDED_A,
    'EXPANDED-A': POLICY_EXPANDED_A,
    'EXPANDED_A_2': POLICY_EXPANDED_A,
    'EXPANDED-A-2': POLICY_EXPANDED_A,
    POLICY_EXPANDED_A: POLICY_EXPANDED_A,
}


def active() -> str:
    """The configured policy, or a refusal.

    Defaults to the historical policy so an unchanged deployment behaves exactly
    as it did; an unrecognised value is refused rather than coerced.

    ``EXPANDED_A`` is spelled out rather than matched loosely: a value like
    ``A`` or ``EXPANDED`` is ambiguous enough that guessing it could silently
    change which mechanism produced a stored finding.

    Two spellings are accepted for each policy, and both are needed. The
    *canonical* constants in :mod:`sitewise.project1.contracts` are the names
    that reach the database, the run identity and the audit trail
    (``BDJ-POLICY-RULES-V1``); the short tokens (``RULES_V1``) are what an
    operator types into an environment file. Accepting only the short tokens is
    what made this function unsatisfiable: an unset setting fell back to the
    canonical constant, which the parser did not recognise, so it raised
    ``BDJ_EVALUATION_POLICY_UNKNOWN`` on *every* call and no BDJ evaluation --
    findings or objective -- could run. A resolver that cannot resolve its own
    default is a resolver that has never been exercised on the default path.

    The mapping is total over ``POLICIES``: a policy constant that is added to
    that tuple without being added here would fail
    ``test_every_policy_constant_resolves``, which is the check that keeps this
    function from silently going unsatisfiable again.
    """
    configured = str(getattr(core_config.settings, 'project1_bdj_policy',
                             POLICY_RULES_V1) or '').strip().upper()
    resolved = _SPELLINGS.get(configured)
    if resolved is None:
        raise WorkflowHeld(UNKNOWN_POLICY)
    return resolved


#: Families this build knows how to evaluate. A packet whose label is outside
#: this set is a historical one: it must keep re-reading under the mechanism it
#: was written for, and it must never be silently promoted to Approach B.
KNOWN_FAMILIES = frozenset().union(*POLICY_FAMILIES.values())


def require_adopted(policy: str, instrument_version) -> str:
    """Refuse a policy that was never adopted for this instrument family.

    A legacy packet (an instrument label outside ``KNOWN_FAMILIES``) keeps the
    historical mechanism. That is not a fallback: it is the only policy such a
    packet was ever evaluated under, and re-reading it under a new one would
    reinterpret it. Approach B on such a packet is refused, because no adoption
    exists for it; ``EXPANDED_A`` is refused for the same reason and one more --
    its rules name M2V2 item keys that the M2 V1 contract does not have.
    """
    if policy not in POLICIES:
        raise WorkflowHeld(UNKNOWN_POLICY)
    fam = family(instrument_version)
    if fam not in KNOWN_FAMILIES:
        if policy == POLICY_RULES_V1:
            return policy
        raise WorkflowHeld(NOT_ADOPTED_FOR_FAMILY)
    if fam not in POLICY_FAMILIES[policy]:
        raise WorkflowHeld(NOT_ADOPTED_FOR_FAMILY)
    return policy


def is_approach_b(policy: str) -> bool:
    return policy == POLICY_APPROACH_B


def is_expanded_a(policy: str) -> bool:
    return policy == POLICY_EXPANDED_A


def is_deterministic(policy: str) -> bool:
    """Whether the policy decides its own findings without a provider.

    Only ``EXPANDED_A`` does. ``RULES_V1`` has a deterministic *catalogue*, but
    the run around it is model-assisted: the model is dispatched and may cite a
    rule the detector fired, so a RULES_V1 run does have a provider receipt and
    a model identity. ``APPROACH_B`` is model-decided by definition. Callers use
    this to decide whether a receipt, token count or model identity may
    legitimately be recorded -- for a deterministic run the answer is no, and
    fabricating them is forbidden.
    """
    return policy == POLICY_EXPANDED_A


def emits_categories(policy: str) -> bool:
    """Whether the policy labels findings with the five-category vocabulary."""
    return policy in (POLICY_APPROACH_B, POLICY_EXPANDED_A)


def categories(policy: str) -> tuple[str, ...]:
    """The finding categories a policy may emit."""
    return FINDING_KINDS_APPROACH_B if emits_categories(policy) else ()


#: The ``execution_mode`` value that admits exactly one policy (``EXPANDED_A``).
#: Mirrors ``bdj_results.ck_bdj_execution_mode`` and ``result_store.EXECUTION_MODES``.
DETERMINISTIC_EXECUTION_MODE = 'DETERMINISTIC_RULE_EVALUATION'


def prompt_key_for(policy: str, instrument_version) -> str | None:
    """The source prompt a policy dispatches, or ``None`` when it dispatches none.

    This is the **only** place the policy-to-prompt coupling is written down.
    The dispatchers (``model_assisted.run_model_assisted`` and
    ``bdj.BDJEngine``) call it rather than repeating the conditional, because a
    second copy of this mapping is a second thing that can drift -- and it did:
    ``bdj.py`` used to take the instrument's prompt key regardless of policy, so
    an ``APPROACH_B`` run dispatched the ``RULES_V1`` prompt. That defect is why
    ``prompt_version`` alone cannot be trusted to identify the policy for
    historical rows.

    ``EXPANDED_A`` returns ``None``. It derives its findings from the
    instrument's own option semantics and never dispatches, so naming a prompt
    for it would put a prompt version into the run identity of a run that sent
    no prompt -- a fabricated provenance statement in the column the audit trail
    reads.
    """
    if policy not in POLICIES:
        raise WorkflowHeld(UNKNOWN_POLICY)
    if policy == POLICY_EXPANDED_A:
        return None
    if policy == POLICY_APPROACH_B:
        return APPROACH_B_PROMPT_KEY
    # RULES_V1 is the instrument's own historical source prompt. Imported here
    # rather than at module scope: ``prompts`` is a large registry and
    # ``bdj_policy`` is imported by modules that must stay cheap to import.
    from sitewise.project1.prompts import source_prompt_key
    return source_prompt_key(instrument_version)


def identify(prompt_version, execution_mode=None) -> str | None:
    """Which policy produced a stored result, or ``None`` when it cannot be told.

    There is no policy column on ``project1_ai.bdj_results``, so the policy is
    recovered from provenance that *is* persisted: ``execution_mode`` on the
    result, and ``prompt_version`` on the result and its attempt. The run's
    ``policy_fingerprint`` is a hash over that same prompt version
    (``runs.effective_policy_fingerprint``), so it corroborates the answer by
    construction rather than by coincidence -- but it adds no discrimination,
    because it is a function of ``prompt_version``.

    Returns ``None`` rather than a best guess when the inputs do not name
    exactly one policy. A caller that needs a definite answer must treat ``None``
    as unknown: if two policies ever shared a prompt version, every stored
    result of that version would be genuinely ambiguous, and silently picking
    one would be the reinterpretation the policy switch exists to prevent.

    This is the function that makes the DD-183 fix safe. Removing the
    ``evaluation_policy`` keyword from the persistence call did not lose the
    policy, because the policy was never being stored by it in the first place
    -- the call raised before the INSERT. The policy is recoverable here.
    """
    if execution_mode == DETERMINISTIC_EXECUTION_MODE:
        # No other policy evaluates without dispatching a provider.
        return POLICY_EXPANDED_A
    if not isinstance(prompt_version, str) or not prompt_version:
        return None
    from sitewise.project1.prompts import PROMPTS
    matches = set()
    for policy in POLICIES:
        for fam in POLICY_FAMILIES[policy]:
            key = prompt_key_for(policy, f'{fam}-0')
            if key is not None and PROMPTS[key].version == prompt_version:
                matches.add(policy)
    return matches.pop() if len(matches) == 1 else None


def describe() -> dict:
    try:
        current = active()
    except WorkflowHeld as held:
        current = f'REFUSED:{held}'
    return {
        'active': current,
        'policies': list(POLICIES),
        'approach_b_categories': list(FINDING_KINDS_APPROACH_B),
        'approach_b_families': list(POLICY_FAMILIES[POLICY_APPROACH_B]),
        'expanded_a_families': list(POLICY_FAMILIES[POLICY_EXPANDED_A]),
        'rules_v1_families': list(POLICY_FAMILIES[POLICY_RULES_V1]),
        'note': ('RULES_V1 is the historical information-gap mechanism and '
                 'stays the default. APPROACH_B is opt-in, versioned and '
                 'recorded on every result it produces. EXPANDED_A is the '
                 'owner-directed deterministic replacement for APPROACH_B and '
                 'never dispatches to a provider.'),
    }


__all__ = ['APPROACH_B_PROMPT_KEY', 'DETERMINISTIC_EXECUTION_MODE', 'KNOWN_FAMILIES',
           'NOT_ADOPTED_FOR_FAMILY', 'POLICIES', 'POLICY_FAMILIES', 'UNKNOWN_POLICY',
           'active', 'categories', 'describe', 'emits_categories', 'family', 'identify',
           'is_approach_b', 'is_deterministic', 'is_expanded_a', 'prompt_key_for',
           'require_adopted']
