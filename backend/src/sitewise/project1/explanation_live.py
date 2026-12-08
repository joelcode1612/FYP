"""Governed live dispatch for the EE-01 explanation stage.

Why this module exists
----------------------
`explanation_execution` can dispatch to a provider, but nothing in the
application ever supplied it a dispatch or an execution authorisation: the route
built `Ee01ExplanationService` with neither, so the ladder always stopped at
`DETERMINISTIC_ONLY`. The only objects that could authorise a call —
`SyntheticExplanationAuthorization` and `SyntheticExplanationDisclosure` — were
constructed exclusively by tests, which is why every `AI_VALIDATED` row in the
deployment carries a mock model identity.

This module composes the missing link out of parts that already exist and are
already governed:

* ``explanation_prompt`` — the registered prompt and its request contract;
* ``provider.ModelRunner`` — the ledger-first dispatch every other stage uses;
* ``ledger.PostgresAttemptLedger`` — the attempt budget and receipt;
* ``disclosure.SyntheticExplanationDisclosure`` — the stage-bound check.

It adds no second engine, no second prompt and no second store. It does not
decide admission: a returned candidate is still `CANDIDATE_UNVERIFIED` and still
not reportable, exactly as the deterministic path is.

What it does **not** do
-----------------------
It does not decide *whether* a dispatch is authorised. It requires an
`operator_receipt` and a `run_id` that already exist, and it fails closed if the
prompt version does not match the one the authorization names. Who grants that
receipt is a governance decision outside this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sitewise.project1 import explanation_prompt
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.disclosure import (
    SyntheticExplanationAuthorization, SyntheticExplanationDisclosure)
from sitewise.project1.explanation_contracts import ExplanationOutput
from sitewise.project1.ledger import PostgresAttemptLedger
from sitewise.project1.provider import ModelRunner

#: The ledger stage this dispatch runs under. Registered since GATE 3.5.
STAGE = 'EXPLANATION'


def _as_mapping(entry):
    """The registry entry as a mapping.

    ``build_request`` and ``system_prompt`` index the entry; the registry hands
    out a frozen dataclass. Converting here keeps both callers honest instead of
    asking either of them to know the other's shape.
    """
    if entry is None or isinstance(entry, dict):
        return entry
    from dataclasses import asdict, is_dataclass
    if is_dataclass(entry):
        return asdict(entry)
    return entry


class ExplanationPromptBinding:
    """A ``Prompt``-shaped view of ``explanation_prompt`` for one registry entry.

    ``ModelRunner`` asks its prompt map for two things: a ``fingerprint`` and
    ``messages(source, schema)``. The explanation prompt is a pair of module
    functions rather than a ``Prompt`` dataclass, and its user turn is the
    *request* built from the evidence packet, not the packet itself. This adapter
    is the whole of the difference — the prompt text is not restated here, so it
    cannot drift from the registered one.
    """

    def __init__(self, entry, *, prompt_version: str | None = None):
        self.entry = _as_mapping(entry)
        self.version = prompt_version or explanation_prompt.PROMPT_VERSION

    @property
    def fingerprint(self) -> str:
        return explanation_prompt.prompt_fingerprint(self.entry,prompt_version=self.version)

    def messages(self, source: dict, schema: dict) -> list[dict]:
        """Render the registered messages for one evidence packet.

        ``schema`` is accepted and unused: the explanation output contract is
        carried inside the request (``output_schema``), which is where
        ``build_request`` puts it. Ignoring the argument rather than silently
        substituting a second schema keeps one source of truth.
        """
        if not isinstance(source, dict) or not source.get('context_id'):
            raise WorkflowHeld('EXPLANATION_REQUEST_PACKET_INVALID')
        request = explanation_prompt.build_request(
            self.entry, source, prompt_version=self.version)
        return explanation_prompt.messages(request, self.entry)


@dataclass
class ExplanationDispatch:
    """The callable ``Ee01ExplanationService`` expects, over a governed runner.

    The service calls ``dispatch(packet)`` and reads ``last_execution`` for the
    ledger facts it stores. ``ModelRunner`` takes ``(stage, packet, output_type)``
    and exposes the same property, so the adapter is one call wide.
    """

    runner: object
    calls: int = 0
    #: Ledger slot for this dispatch. The ledger treats a duplicate as a
    #: ``(stage, slot)`` pair, so a later slot is a new, history-preserving
    #: attempt rather than a silent overwrite -- the same mechanism the QG path
    #: uses for a retry.
    attempt_slot: int = 1

    def __call__(self, packet: dict) -> ExplanationOutput:
        self.calls += 1
        from sitewise.project1.explanation_technical import output_type,SUPPORTED_PROMPTS
        type_=(output_type(packet) if getattr(getattr(self.runner,'prompts',{}).get(STAGE),'version',None) in SUPPORTED_PROMPTS else ExplanationOutput)
        return self.runner(STAGE, packet, type_, prompt_key=STAGE,
                           attempt_slot=self.attempt_slot)

    @property
    def last_execution(self) -> dict | None:
        return getattr(self.runner, 'last_execution', None)


def prepare_dispatch(*, engine, actor_id: UUID, run_id: UUID,
                     operator_receipt: str, source_fingerprint: str,
                     entry: dict | None, provider,
                     prompt_version: str | None = None,
                     attempt_slot: int = 1) -> ExplanationDispatch:
    """Compose one authorised dispatch. Nothing is sent here.

    Every argument is a fact the caller must already hold. In particular
    ``run_id`` must name a reserved ledger attempt and ``operator_receipt`` must
    be the receipt that authorised it — this function cannot mint either, and a
    missing one is refused by the disclosure adapter at dispatch time rather than
    papered over here.
    """
    if not operator_receipt or not str(operator_receipt).strip():
        raise WorkflowHeld('EXPLANATION_OPERATOR_RECEIPT_ABSENT')
    version = prompt_version or explanation_prompt.PROMPT_VERSION
    from sitewise.project1.explanation_technical import (CONTEXT_PROMPT_VERSION,
                                                         ENTREPRENEUR_VERSIONS)
    if (version in (CONTEXT_PROMPT_VERSION, *ENTREPRENEUR_VERSIONS)
            and getattr(provider, 'mode', None) != 'json_schema'):
        raise WorkflowHeld('EXPLANATION_CONTEXT_STRUCTURED_MODE_REQUIRED')
    authorization = SyntheticExplanationAuthorization(
        run_id=str(run_id),
        source_fingerprint=source_fingerprint,
        operator_receipt=operator_receipt,
        prompt_version=version)
    disclosure = SyntheticExplanationDisclosure(authorization)
    ledger = PostgresAttemptLedger(engine, actor_id, run_id)
    runner = ModelRunner(provider, ledger,
                         {STAGE: ExplanationPromptBinding(entry, prompt_version=version)},
                         disclosure=disclosure)
    return ExplanationDispatch(runner, attempt_slot=attempt_slot)


__all__ = ['ExplanationDispatch', 'ExplanationPromptBinding', 'STAGE',
           'prepare_dispatch']
