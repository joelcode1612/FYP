"""Narrowly scoped synthetic-only disclosure adapter for BDJ, QG, EE-01 and QG Explanation attempts.

This is a trusted server-side adapter. It authorizes ONE synthetic, non-human
packet to be sent to the approved provider — a BDJ attempt, a research-only QG
evaluation, an EE-01 explanation, or a QG Explanation diagnostic — and refuses
everything else:

  * real personal data (data_class must be SYNTHETIC_NONHUMAN),
  * any stage other than the one the authorization was issued for,
  * any endpoint/model other than the adopted provider/model,
  * any packet whose source fingerprint does not match the authorization,
  * any packet whose schema is not the authorized schema for that stage,
  * any budget outside the authorized attempt counts,
  * a missing operator receipt.

The stages cannot stand in for one another: the purpose and schema checks in
``validate_synthetic`` are bound per stage, so a BDJ authorization never
authorizes a QG packet, a QG grant never authorizes a QG Explanation packet, and
an EE-01 grant never authorizes either. ``validate_synthetic`` is the single pure
predicate the ``require_current`` ports and preflight delegate to.

The QG Explanation stage adds ``validate_qg_explanation_diagnostic`` on top of
that predicate: a ten-point source-eligibility policy, because its packet
describes a *proposal* rather than an admitted measurement and therefore has to
prove more about its source before it may leave the server.

It mirrors the style of the existing ``SyntheticPreviewAuthorization`` capability
(frozen dataclass bound to a run) but is stage-specific because neither the BDJ
M2 projection nor the QG confirmed-facts packet carries a CQ synthetic-import
marker. No raw source text or provider payload is stored or logged here.
"""
from dataclasses import dataclass

from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.provider import ENDPOINT, MODEL

#: research-only purpose for a live QG evaluation. Distinct from the BDJ
#: diagnostic purpose so the two authorizations can never stand in for one
#: another — the purpose check in `validate_synthetic` enforces the separation.
QG_PURPOSE = 'SYNTHETIC_QG_RESEARCH_EVALUATION'
#: Schema a QG packet must carry so a BDJ M2 projection cannot be relabelled as
#: QG input. The schema check in `validate_synthetic` binds this value.
QG_SCHEMA_VERSION = 'project1-qg-confirmed-facts/2-candidate'

#: Research-only purpose for a synthetic Explanation evaluation. Distinct from
#: both the BDJ diagnostic and the QG research purposes, so no authorization for
#: one stage can be presented as authority for another. This matters more here
#: than elsewhere: the Explanation stage sends a *narrative request* rather than
#: a measurement packet, so an inherited BDJ grant would disclose a different
#: class of input entirely.
EXPLANATION_PURPOSE = 'SYNTHETIC_EXPLANATION_DIAGNOSTIC'
#: The schema an Explanation packet must carry. It is the request contract the
#: prompt module builds, so a BDJ projection or a QG facts packet cannot be
#: relabelled into the Explanation stage.
EXPLANATION_SCHEMA_VERSION = 'ee01-explanation-request/1'
#: The prompt version an Explanation authorization may cover. Kept as a literal
#: rather than imported from ``explanation_prompt`` so this module stays free of
#: that dependency; ``test_disclosure_explanation_stage.py`` asserts it equals
#: ``explanation_prompt.PROMPT_VERSION``, so the two cannot drift silently.
EXPLANATION_PROMPT_VERSION = 'EE01-EXPLANATION-2-CAND'

#: Research-only purpose for a synthetic routing-design evaluation. Distinct from
#: BDJ, QG and EXPLANATION so no authorization for one stage can be presented as
#: authority for another. Note that ``ai_processing_consent.RD_PURPOSE`` is the
#: *sentence* the owner is shown; this is the *code* the packet carries. The two
#: are deliberately separate names, matching the existing QG pair.
RD_PURPOSE = 'SYNTHETIC_ROUTING_DESIGN_EVALUATION'
#: The schema a routing-design packet must carry, so a QG facts packet or a BDJ
#: projection cannot be relabelled into this stage. The ``-candidate`` suffix
#: matches the repository's convention for a non-authoritative packet.
#:
#: 2 adds ``citable_source_refs``: the exact ``GOVERNED:<FACT_ID>`` citations the
#: packet can verify. A v1 packet has no such list, so a citation in it could
#: only be shape-checked, which is defect D-12. The version moves with the packet
#: so a stored packet is always readable against the shape it was built for.
RD_SCHEMA_VERSION = 'project1-routing-design-context/2-citable'
#: The prompt version an authorization may cover. Literal, not imported, so this
#: module stays free of a prompt dependency; ``test_routing_design_cloud.py``
#: asserts it equals ``routing_design_prompt.PROMPT_VERSION``.
RD_PROMPT_VERSION = 'AR-LT-PROMPT-4'

#: Research-only purpose for a synthetic **QG Explanation** diagnostic.
#:
#: Deliberately not any of the three existing purposes. A QG Explanation packet
#: carries a *proposal* — a candidate no respondent has answered — while EE-01's
#: ``SYNTHETIC_EXPLANATION_DIAGNOSTIC`` carries an admitted measurement snapshot.
#: The two inputs differ in what they can disclose, so one grant must never be
#: presentable as authority for the other; the purpose check enforces that, and
#: ``test_disclosure_qg_explanation.py`` proves each cross-stage pairing is
#: refused.
QG_EXPLANATION_PURPOSE = 'SYNTHETIC_QG_EXPLANATION_DIAGNOSTIC'
#: The governing stage. Distinct from ``QG`` (question generation) and from
#: ``EXPLANATION`` (EE-01): this stage explains a QG candidate, so it belongs to
#: neither of those authorisations.
QG_EXPLANATION_STAGE = 'QG_EXPLANATION'
#: The request contract, exactly as ``qg_explanation_prompt.build_request``
#: emits it. Literal rather than imported so this module stays free of the
#: prompt dependency; ``test_disclosure_qg_explanation.py`` asserts it equals
#: ``qg_explanation_prompt.REQUEST_SCHEMA_VERSION``.
QG_EXPLANATION_SCHEMA_VERSION = 'qg-explanation-request/1'
#: The output contract the model is asked to satisfy. Recorded on the
#: authorisation so a grant cannot silently cover a different output shape.
QG_EXPLANATION_OUTPUT_SCHEMA = 'qg-explanation/1'
#: The only prompt version an authorisation may cover.
QG_EXPLANATION_PROMPT_VERSION = 'QG-EXPLANATION-1-CAND'
#: The measurement basis this stage may describe. A confirmed measurement is
#: EE-01's subject; a QG candidate is a proposal by construction, so anything
#: else means the wrong record reached this stage.
QG_EXPLANATION_MEASUREMENT_BASIS = 'PROPOSED_NOT_CONFIRMED'
#: Source classes that may serve as a diagnostic source.
#:
#: ``SYNTHETIC_FIXTURE`` is an existing classification in this repository (both
#: live revisions carry it) and is accepted *as itself* — it is mapped to
#: synthetic, never relabelled as ``SYNTHETIC_NONHUMAN``. Anything else,
#: including a real respondent class, is refused rather than assumed.
SYNTHETIC_SOURCE_CLASSES = frozenset({'SYNTHETIC_NONHUMAN', 'SYNTHETIC_FIXTURE'})
#: Keys that would carry respondent free text or contact information. Matched
#: against packet *keys*, not values, so legitimate question wording such as
#: "How far would you travel…" is not mistaken for a disclosure of answers.
RESPONDENT_DATA_KEYS = frozenset({
    'respondent_id', 'respondent_ids', 'respondent_answer', 'respondent_answers',
    'answer_text', 'answers', 'free_text', 'verbatim', 'response_text',
    'email', 'phone', 'mobile', 'contact_number', 'respondent_email',
    'respondent_phone', 'contact',
})
#: Keys that would carry unsupported granular location. A candidate may discuss
#: a named area in its wording; it may not carry a coordinate or a street.
GRANULAR_LOCATION_KEYS = frozenset({
    'latitude', 'longitude', 'lat', 'lng', 'lon', 'gps', 'coordinates',
    'postcode', 'postal_code', 'street', 'street_address', 'address_line',
    'address_line_1', 'house_number',
})


@dataclass(frozen=True)
class SyntheticBdjAuthorization:
    """Explicit operator authorization for exactly one synthetic BDJ attempt."""

    run_id: str
    source_fingerprint: str
    operator_receipt: str
    purpose: str = 'SYNTHETIC_BDJ_DIAGNOSTIC'
    data_class: str = 'SYNTHETIC_NONHUMAN'
    stage: str = 'BDJ'
    endpoint: str = ENDPOINT
    model: str = MODEL
    max_attempts: int = 1
    # Real-data authorisation matched by real_data_authorization.load(). None
    # keeps the synthetic path's fail-closed behaviour unchanged.
    real_authorization: object | None = None
    #: Projection schema this run must present, resolved from the instrument by
    #: ``m2v2_projection.expected_projection_schema``. ``None`` keeps the
    #: historical M2V1 default so every pre-existing caller is unchanged; the BDJ
    #: path always sets it, which is what lets an M2V2 packet pass preflight and
    #: still be re-checked against the same value at dispatch (DD-009).
    expected_schema: str | None = None


@dataclass(frozen=True)
class SyntheticQgAuthorization:
    """Explicit research-only authorization for a synthetic QG evaluation.

    Separately identified from ``SyntheticBdjAuthorization``: a different
    purpose, a different packet schema and its own ``QG`` stage. The extra
    ``contract_version`` field records which QG contract the authorization was
    issued against; it is carried on the authorization, not used as a disclosure
    decision, so ``validate_synthetic`` stays a pure predicate over the same
    fields for both stages.
    """

    run_id: str
    source_fingerprint: str
    operator_receipt: str
    purpose: str = QG_PURPOSE
    data_class: str = 'SYNTHETIC_NONHUMAN'
    stage: str = 'QG'
    endpoint: str = ENDPOINT
    model: str = MODEL
    max_attempts: int = 1
    contract_version: str = 'P1-QG-CONTRACT-2.0'
    # Real-data authorisation, when the caller has matched one against this exact
    # source fingerprint / ruleset hash / prompt hash. None keeps the synthetic
    # path's fail-closed behaviour unchanged.
    real_authorization: object | None = None


class SyntheticBdjDisclosure:
    """Implements the ModelRunner disclosure port: require_current(stage, packet, endpoint, model)."""

    def __init__(self, authorization: SyntheticBdjAuthorization, *, revalidate=None):
        self.authorization = authorization
        #: Optional callable returning the authorization as it is *now*
        #: (``real_data_authorization.load`` partially applied). DD-005 §1.6:
        #: ownership, expiry, source binding and spend state are re-checked
        #: immediately before the reservation, not only at composition time.
        #: ``None`` keeps every synthetic caller unchanged.
        self.revalidate = revalidate

    def spendable_authorization(self):
        """The matched real-data authorization this attempt must spend, if any.

        Returning ``None`` for a synthetic packet is what keeps the historical
        no-consumption path byte for byte identical.
        """
        from sitewise.project1.real_data_authorization import RealDataAuthorization
        bound = getattr(self.authorization, 'real_authorization', None)
        return bound if isinstance(bound, RealDataAuthorization) else None

    def _require_still_current(self):
        """Refuse a stale authorization before the atomic reservation."""
        bound = getattr(self.authorization, 'real_authorization', None)
        if self.revalidate is None or bound is None:
            return
        fresh = self.revalidate()
        # ``None`` means load() no longer matches: the row was spent by a
        # concurrent attempt, expired, or its binding changed. An id mismatch
        # means a different row answered, which is never acceptable here.
        if fresh is None or str(getattr(fresh, 'id', '')) != str(bound.id):
            raise WorkflowHeld('BDJ_AUTHORIZATION_NOT_CURRENT')

    def require_current(self, stage, packet, endpoint, model):
        a = self.authorization
        if not isinstance(a, SyntheticBdjAuthorization):
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        if not a.run_id:
            # Dispatch requires a bound run. The pre-provisioning preflight calls
            # validate_synthetic() directly and never needs one, so an unbound
            # authorization reaching dispatch is a composition error, not a
            # disclosure decision.
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        # Re-check against the SAME schema the preflight used. Omitting this
        # would silently fall back to the M2V1 default at dispatch, so an M2V2
        # packet that passed preflight would still be refused here (or, worse,
        # an M2V1 packet would be accepted under a looser value).
        schema_kwargs = ({'expected_schema': a.expected_schema}
                         if a.expected_schema else {})
        validate_synthetic(
            data_class=a.data_class, purpose=a.purpose, stage=a.stage,
            endpoint=a.endpoint, model=a.model, max_attempts=a.max_attempts,
            operator_receipt=a.operator_receipt,
            source_fingerprint=a.source_fingerprint, packet=packet,
            expected_stage=stage, expected_endpoint=endpoint, expected_model=model,
            real_authorization=getattr(a, 'real_authorization', None),
            **schema_kwargs)
        self._require_still_current()


class RegisteredSyntheticBdjDisclosure:
    """Additional source-bound gate for an isolated BDJ trial.

    `registry` and `current_source` are trusted server-side dependencies; do
    not supply either from HTTP input. The registry must be independently
    protected from writes by the execution principal. A DB row or callback by
    itself is not proof that its owner decision was legitimately recorded.
    The existing disclosure predicate remains mandatory.
    """

    def __init__(self, authorization, *, registry, current_source, owner_id,
                 assessment_id, revision, confirmation_id, rules_sha256,
                 prompt_fingerprint, request_sha256, revalidate=None):
        self.authorization = authorization
        self.registry = registry
        self.current_source = current_source
        #: Forwarded to the inner BDJ port so the DD-005 §1.6 re-check also runs
        #: on the registered path. A wrapper that silently dropped it would be
        #: the one path where a stale authorization could still reach dispatch.
        self.revalidate = revalidate
        self.expected = {
            'run_id': authorization.run_id, 'owner_id': str(owner_id),
            'assessment_id': str(assessment_id), 'revision': revision,
            'confirmation_id': str(confirmation_id),
            'source_fingerprint': authorization.source_fingerprint,
            'endpoint': authorization.endpoint, 'model': authorization.model,
            'rules_sha256': rules_sha256, 'prompt_fingerprint': prompt_fingerprint,
            'request_sha256': request_sha256, 'approval_receipt': authorization.operator_receipt,
            'data_class': 'SYNTHETIC_NONHUMAN', 'decision': 'APPROVED',
            'max_attempts': 1,
        }

    def spendable_authorization(self):
        return SyntheticBdjDisclosure(self.authorization).spendable_authorization()

    def require_current(self, stage, packet, endpoint, model):
        SyntheticBdjDisclosure(self.authorization,
                               revalidate=self.revalidate).require_current(
                                   stage, packet, endpoint, model)
        record = self.registry.get_server_authorization(self.authorization.run_id)
        if not isinstance(record, dict) or any(record.get(k) != v for k, v in self.expected.items()):
            raise WorkflowHeld('DISCLOSURE_REGISTERED_AUTHORIZATION_REQUIRED')
        if (str(packet.get('assessment_id')) != self.expected['assessment_id'] or
                packet.get('assessment_revision') != self.expected['revision'] or
                packet.get('confirmation', {}).get('confirmation_id') != self.expected['confirmation_id']):
            raise WorkflowHeld('DISCLOSURE_ASSESSMENT_BINDING_MISMATCH')
        current = self.current_source()
        if not isinstance(current, dict) or any(current.get(k) != self.expected[k] for k in (
                'owner_id', 'assessment_id', 'revision', 'confirmation_id', 'source_fingerprint')):
            raise WorkflowHeld('DISCLOSURE_CURRENT_SOURCE_REQUIRED')

    def require_request(self, provider, prompt, messages, output_type):
        import hashlib
        import httpx
        if prompt.fingerprint != self.expected['prompt_fingerprint']:
            raise WorkflowHeld('DISCLOSURE_PROMPT_MISMATCH')
        body = httpx.Request('POST', self.expected['endpoint'],
                             json=provider.prepare_payload(messages, output_type)).content
        if hashlib.sha256(body).hexdigest() != self.expected['request_sha256']:
            raise WorkflowHeld('DISCLOSURE_REQUEST_MISMATCH')


@dataclass(frozen=True)
class SyntheticExplanationAuthorization:
    """Explicit research-only authorization for a synthetic Explanation call.

    Separately identified from BDJ and QG by purpose, schema and stage. The
    ``prompt_version`` field records which candidate prompt the authorization was
    issued against, so an approval for one prompt version cannot silently cover
    the next. It is carried on the authorization rather than consulted by
    ``validate_synthetic``, which stays a pure predicate.
    """

    run_id: str
    source_fingerprint: str
    operator_receipt: str
    prompt_version: str
    purpose: str = EXPLANATION_PURPOSE
    data_class: str = 'SYNTHETIC_NONHUMAN'
    stage: str = 'EXPLANATION'
    endpoint: str = ENDPOINT
    model: str = MODEL
    max_attempts: int = 1
    real_authorization: object | None = None


class SyntheticExplanationDisclosure:
    """Explanation-side disclosure port.

    Every disclosure decision is delegated to ``validate_synthetic`` with the
    Explanation stage's own purpose, schema and attempt budget, so preflight and
    dispatch cannot drift apart. A BDJ or QG authorization reaching this port is
    refused on three independent checks (type, stage, purpose), not one.
    """

    def __init__(self, authorization: SyntheticExplanationAuthorization):
        self.authorization = authorization

    def require_current(self, stage, packet, endpoint, model):
        a = self.authorization
        if not isinstance(a, SyntheticExplanationAuthorization):
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        if not a.run_id:
            # Same composition-error rule as the BDJ and QG ports.
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        if stage != 'EXPLANATION' or a.stage != stage:
            raise WorkflowHeld('DISCLOSURE_STAGE_NOT_AUTHORIZED')
        from sitewise.project1.explanation_technical import enabled,SUPPORTED_PROMPTS
        expected=a.prompt_version if enabled(packet) and a.prompt_version in SUPPORTED_PROMPTS else EXPLANATION_PROMPT_VERSION
        from sitewise.project1.objective_explanation import enabled as objective_enabled,PROMPT_VERSION as OBJECTIVE_PROMPT
        if objective_enabled(packet) and a.prompt_version==OBJECTIVE_PROMPT:expected=OBJECTIVE_PROMPT
        if a.prompt_version != expected:
            # An authorization for an older prompt cannot authorize a call that
            # would send a different system message.
            raise WorkflowHeld('DISCLOSURE_PROMPT_VERSION_NOT_AUTHORIZED')
        validate_synthetic(
            data_class=a.data_class, purpose=a.purpose, stage=a.stage,
            endpoint=a.endpoint, model=a.model, max_attempts=a.max_attempts,
            operator_receipt=a.operator_receipt,
            source_fingerprint=a.source_fingerprint, packet=packet,
            expected_stage='EXPLANATION', expected_endpoint=endpoint,
            expected_model=model,
            expected_purpose=EXPLANATION_PURPOSE,
            expected_schema=EXPLANATION_SCHEMA_VERSION,
            allowed_max_attempts=(1,))


@dataclass(frozen=True)
class SyntheticQgExplanationAuthorization:
    """Explicit diagnostic-only authorization for one QG Explanation call.

    Bound to more than a stage: the candidate, the assessment, the candidate's
    ``output_sha256`` and the exact request fingerprint are all carried, because
    a QG Explanation packet has no measurement snapshot to identify it. Its
    identity *is* the candidate hash plus the reproducible request.

    ``request_fingerprint`` is what makes the packet unforgeable after the grant
    was issued: the port recomputes it from the dispatched packet, so a grant
    issued for one request cannot authorise a different one.
    """

    run_id: str
    candidate_id: str
    assessment_id: str
    output_sha256: str
    request_fingerprint: str
    operator_receipt: str
    prompt_version: str = QG_EXPLANATION_PROMPT_VERSION
    output_schema: str = QG_EXPLANATION_OUTPUT_SCHEMA
    purpose: str = QG_EXPLANATION_PURPOSE
    data_class: str = 'SYNTHETIC_NONHUMAN'
    stage: str = QG_EXPLANATION_STAGE
    endpoint: str = ENDPOINT
    model: str = MODEL
    max_attempts: int = 1
    real_authorization: object | None = None


class SyntheticQgExplanationDisclosure:
    """QG Explanation disclosure port.

    Three independent identity checks happen here (authorisation type, stage and
    prompt version), then the shared ``validate_synthetic`` predicate decides
    everything that is a disclosure question, then the request fingerprint is
    recomputed. A BDJ, QG or EE-01 authorisation reaching this port is refused
    on the type check first and on the purpose check second — never accepted.

    The ten-point source-eligibility policy lives in
    ``validate_qg_explanation_diagnostic`` and is called by preflight. The
    fingerprint half of it is *also* enforced here, so a dispatch that skipped
    preflight still cannot send an unauthorised packet.
    """

    def __init__(self, authorization: SyntheticQgExplanationAuthorization):
        self.authorization = authorization

    def require_current(self, stage, packet, endpoint, model):
        a = self.authorization
        if not isinstance(a, SyntheticQgExplanationAuthorization):
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        if not a.run_id:
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        if stage != QG_EXPLANATION_STAGE or a.stage != stage:
            raise WorkflowHeld('DISCLOSURE_STAGE_NOT_AUTHORIZED')
        if a.prompt_version != QG_EXPLANATION_PROMPT_VERSION:
            raise WorkflowHeld('DISCLOSURE_PROMPT_VERSION_NOT_AUTHORIZED')
        if a.output_schema != QG_EXPLANATION_OUTPUT_SCHEMA:
            raise WorkflowHeld('DISCLOSURE_SCHEMA_NOT_AUTHORIZED')
        validate_synthetic(
            data_class=a.data_class, purpose=a.purpose, stage=a.stage,
            endpoint=a.endpoint, model=a.model, max_attempts=a.max_attempts,
            operator_receipt=a.operator_receipt,
            # The packet's identity field is the candidate's output hash: this
            # request contract carries no measurement snapshot fingerprint.
            source_fingerprint=a.output_sha256, packet=packet,
            expected_stage=QG_EXPLANATION_STAGE, expected_endpoint=endpoint,
            expected_model=model,
            expected_purpose=QG_EXPLANATION_PURPOSE,
            expected_schema=QG_EXPLANATION_SCHEMA_VERSION,
            allowed_max_attempts=(1,),
            source_fingerprint_field='output_sha256')
        if not a.request_fingerprint:
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        if request_fingerprint(packet) != a.request_fingerprint:
            raise WorkflowHeld('QG_EXPLANATION_REQUEST_FINGERPRINT_MISMATCH')


class SyntheticQgDisclosure:
    """QG-side ModelRunner disclosure port.

    The governing stage is ``QG`` — separately identified from BDJ, never a
    relabelled BDJ attempt. Only the authorization type and its run binding are
    checked here; *every* disclosure decision is delegated to the same
    ``validate_synthetic`` predicate the BDJ path uses, so preflight and dispatch
    cannot drift apart for either stage.
    """

    def __init__(self, authorization: SyntheticQgAuthorization):
        self.authorization = authorization

    def require_current(self, stage, packet, endpoint, model):
        a = self.authorization
        if not isinstance(a, SyntheticQgAuthorization):
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        if not a.run_id:
            # Same composition-error rule as the BDJ port: an unbound
            # authorization reaching dispatch is a wiring mistake, not a
            # disclosure decision. Preflight calls validate_synthetic directly.
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        # Both ends are authoritative: the caller cannot dispatch QG through a
        # BDJ-labelled authorization, nor BDJ through a QG-labelled one. The
        # authorization's stage field must not be decorative.
        if stage != 'QG' or a.stage != stage:
            raise WorkflowHeld('DISCLOSURE_STAGE_NOT_AUTHORIZED')
        validate_synthetic(
            data_class=a.data_class, purpose=a.purpose, stage=a.stage,
            endpoint=a.endpoint, model=a.model, max_attempts=a.max_attempts,
            operator_receipt=a.operator_receipt,
            source_fingerprint=a.source_fingerprint, packet=packet,
            expected_stage='QG', expected_endpoint=endpoint, expected_model=model,
            expected_purpose=QG_PURPOSE, expected_schema=QG_SCHEMA_VERSION,
            allowed_max_attempts=(1, 3))


def validate_synthetic(*, data_class, purpose, stage, endpoint, model, max_attempts,
                       operator_receipt, source_fingerprint, packet,
                       expected_stage='BDJ', expected_endpoint=ENDPOINT,
                       expected_model=MODEL,
                       expected_purpose='SYNTHETIC_BDJ_DIAGNOSTIC',
                       expected_schema='project1-m2-projection/1-candidate',
                       allowed_max_attempts=(1,), real_authorization=None,
                       source_fingerprint_field='source_fingerprint'):
    """Every refusal condition, as a pure predicate over fields and the packet.

    Deliberately does **not** consult a run id. All ten conditions are decidable
    from the authorization fields and the packet, so a caller can run this
    *before* provisioning a `project1_ai.runs` row. That ordering is the whole
    point: `runs` is append-only (`deny_mutation()` refuses DELETE), so a refusal
    that happens after provisioning leaves an orphan row no later code can remove.

    `require_current()` delegates here, so dispatch and preflight cannot drift
    apart. Raises `WorkflowHeld` with the same code it always has.

    The three stage-specific values (``expected_purpose``, ``expected_schema``,
    ``allowed_max_attempts``) are optional keyword-only parameters whose defaults
    are exactly the BDJ values, so a BDJ caller that omits them behaves byte for
    byte as before. The QG disclosure supplies its own values. The stage check is
    symmetric — ``stage != expected_stage`` — and the dispatch site passes its
    own stage, so either side moving away from the expected stage is refused.
    """
    if data_class != 'SYNTHETIC_NONHUMAN':
        # Real-data path. Default (real_authorization=None) keeps the historical
        # fail-closed behaviour byte for byte. A caller may only proceed by
        # supplying an authorisation that has already been matched against this
        # exact source fingerprint, ruleset hash and prompt hash.
        if real_authorization is None:
            raise WorkflowHeld('DISCLOSURE_REAL_DATA_NOT_AUTHORIZED')
        # Strict: a bare object must not open the gate. Only a matched row loaded
        # by real_data_authorization.load() is accepted.
        from sitewise.project1.real_data_authorization import RealDataAuthorization
        if not isinstance(real_authorization, RealDataAuthorization):
            raise WorkflowHeld('DISCLOSURE_REAL_DATA_NOT_AUTHORIZED')
    if purpose != expected_purpose:
        raise WorkflowHeld('DISCLOSURE_PURPOSE_MISMATCH')
    if stage != expected_stage:
        raise WorkflowHeld('DISCLOSURE_STAGE_NOT_AUTHORIZED')
    if endpoint != expected_endpoint:
        raise WorkflowHeld('DISCLOSURE_ENDPOINT_MISMATCH')
    if model != expected_model:
        raise WorkflowHeld('DISCLOSURE_MODEL_MISMATCH')
    if max_attempts not in allowed_max_attempts:
        raise WorkflowHeld('DISCLOSURE_BUDGET_INVALID')
    if not operator_receipt or len(operator_receipt) < 8:
        raise WorkflowHeld('DISCLOSURE_RECEIPT_REQUIRED')
    if packet.get('schema_version') != expected_schema:
        raise WorkflowHeld('DISCLOSURE_SOURCE_CLASS_INVALID')
    if source_fingerprint != packet.get(source_fingerprint_field):
        raise WorkflowHeld('DISCLOSURE_SOURCE_MISMATCH')


def request_fingerprint(packet) -> str:
    """Canonical digest of a QG Explanation request packet.

    Uses the repository's one canonical JSON form, so the value is stable across
    key order and cannot drift from the fingerprint the evaluation harness
    records for the same packet.
    """
    return digest(packet)


def _keys_in(packet, forbidden) -> set:
    """Every key in [packet] that appears in [forbidden], at any depth.

    Scans keys only. A candidate's question wording may legitimately mention a
    place or a respondent ("How often do you visit…"); what it may not carry is
    a *field* holding an answer, a contact detail or a coordinate.
    """
    found = set()
    stack = [packet]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(key, str) and key.lower() in forbidden:
                    found.add(key.lower())
                stack.append(value)
        elif isinstance(node, (list, tuple)):
            stack.extend(node)
    return found


def validate_qg_explanation_diagnostic(*, authorization, input_, packet,
                                       actor_id, source, endpoint=ENDPOINT,
                                       model=MODEL):
    """The ten eligibility conditions for a synthetic QG Explanation packet.

    Pure: every condition is decidable from the persisted source record, the
    reconstructed input and the packet. Nothing is written, and nothing is
    dispatched — this runs *before* a run row or a budget reservation exists, so
    a refusal leaves no orphan state.

    ``source`` is the persisted record's classification, supplied by the caller
    that loaded it:

    ``data_class``      the record's data class; must be ``SYNTHETIC_NONHUMAN``
    ``source_class``    its source class; must be in [SYNTHETIC_SOURCE_CLASSES]
    ``owner_user_id``   the owner the record belongs to
    ``persisted``       ``True`` only for a row that exists in the database

    Raises [WorkflowHeld] with a fixed code. The conditions are ordered so the
    cheapest and most fundamental refusal wins: classification, then existence,
    then ownership, then identity, then content, then reproducibility, then the
    authorisation's own stage/purpose/schema binding.
    """
    # 1. Verified synthetic classification. Both halves are checked: the data
    #    class the disclosure depends on, and the source class the record was
    #    actually imported under.
    if source.get('data_class') != 'SYNTHETIC_NONHUMAN':
        raise WorkflowHeld('QG_EXPLANATION_SOURCE_CLASS_INVALID')
    if source.get('source_class') not in SYNTHETIC_SOURCE_CLASSES:
        raise WorkflowHeld('QG_EXPLANATION_SOURCE_CLASS_INVALID')

    # 2. A persisted candidate. An unsaved candidate has no durable identity to
    #    bind, so an explanation of it could not be reproduced or audited.
    if source.get('persisted') is not True or not input_.candidate_id:
        raise WorkflowHeld('QG_EXPLANATION_CANDIDATE_NOT_PERSISTED')

    # 3. Ownership. The actor must own the assessment the candidate belongs to;
    #    an operator role is not a substitute.
    if not actor_id or source.get('owner_user_id') != actor_id:
        raise WorkflowHeld('QG_EXPLANATION_OWNER_MISMATCH')

    # 4. Candidate identity and its output hash, both directions.
    if packet.get('candidate_id') != input_.candidate_id:
        raise WorkflowHeld('QG_EXPLANATION_CANDIDATE_MISMATCH')
    if not input_.output_sha256:
        raise WorkflowHeld('QG_EXPLANATION_OUTPUT_HASH_MISMATCH')
    if packet.get('output_sha256') != input_.output_sha256:
        raise WorkflowHeld('QG_EXPLANATION_OUTPUT_HASH_MISMATCH')

    # 5. Measurement basis. This stage explains a proposal; a confirmed
    #    measurement belongs to EE-01 and must not be explained here.
    if input_.measurement_basis != QG_EXPLANATION_MEASUREMENT_BASIS:
        raise WorkflowHeld('QG_EXPLANATION_MEASUREMENT_BASIS_INVALID')

    # 6. No respondent free text or contact information.
    if _keys_in(packet, RESPONDENT_DATA_KEYS):
        raise WorkflowHeld('QG_EXPLANATION_RESPONDENT_DATA_PRESENT')

    # 7. No unsupported granular location.
    if _keys_in(packet, GRANULAR_LOCATION_KEYS):
        raise WorkflowHeld('QG_EXPLANATION_GRANULAR_LOCATION_PRESENT')

    # 8. Deterministic reconstruction. The packet must be exactly what
    #    build_request() produces from the persisted input, so a hand-assembled
    #    or edited packet cannot reach a provider.
    from sitewise.project1.qg_explanation_prompt import build_request
    if build_request(input_) != packet:
        raise WorkflowHeld('QG_EXPLANATION_REQUEST_NOT_REPRODUCIBLE')

    # 9. Matching request fingerprint.
    if authorization.request_fingerprint != request_fingerprint(packet):
        raise WorkflowHeld('QG_EXPLANATION_REQUEST_FINGERPRINT_MISMATCH')

    # 10. Explicit stage, purpose, schema and prompt identity — delegated to the
    #     shared predicate so this stage cannot drift from the others.
    if authorization.prompt_version != QG_EXPLANATION_PROMPT_VERSION:
        raise WorkflowHeld('DISCLOSURE_PROMPT_VERSION_NOT_AUTHORIZED')
    if authorization.output_schema != QG_EXPLANATION_OUTPUT_SCHEMA:
        raise WorkflowHeld('DISCLOSURE_SCHEMA_NOT_AUTHORIZED')
    if authorization.candidate_id != input_.candidate_id:
        raise WorkflowHeld('QG_EXPLANATION_CANDIDATE_MISMATCH')
    if authorization.assessment_id != input_.assessment_id:
        raise WorkflowHeld('QG_EXPLANATION_ASSESSMENT_MISMATCH')
    if authorization.output_sha256 != input_.output_sha256:
        raise WorkflowHeld('QG_EXPLANATION_OUTPUT_HASH_MISMATCH')
    validate_synthetic(
        data_class=authorization.data_class, purpose=authorization.purpose,
        stage=authorization.stage, endpoint=authorization.endpoint,
        model=authorization.model, max_attempts=authorization.max_attempts,
        operator_receipt=authorization.operator_receipt,
        source_fingerprint=authorization.output_sha256, packet=packet,
        expected_stage=QG_EXPLANATION_STAGE, expected_endpoint=endpoint,
        expected_model=model, expected_purpose=QG_EXPLANATION_PURPOSE,
        expected_schema=QG_EXPLANATION_SCHEMA_VERSION,
        allowed_max_attempts=(1,),
        source_fingerprint_field='output_sha256')


class RegisteredObjectiveDisclosure:
    """Assessment-bound cloud-disclosure gate for the BDJ **objective** route.

    ``ObjectiveSimulationDisclosure`` binds model, endpoint, schema version,
    source fingerprint and context packet hash. That is a *source-binding*
    check. It does not prove that an owner decision authorised **this** source
    to leave the boundary, and a source-binding check alone must never be
    treated as permission to disclose entrepreneur data externally.

    This gate adds exactly that proof and nothing else. It reads an
    operator-provisioned record from the same read-only registry the findings
    trial uses and refuses unless every term of the execution matches it.

    It binds only terms that genuinely exist for the objective contract. The
    findings gate additionally binds ``rules_sha256`` and ``request_sha256``
    because that path loads a rules artefact and hashes the outgoing body; the
    objective route runs ``rules=None`` by design and builds its body from a
    prompt plus packet, so requiring those hashes here would mean inventing a
    binding. ``require_request`` therefore binds the prompt, which is the real
    artefact this route sends.
    """

    STAGE = 'BDJ_OBJECTIVE'

    def __init__(self, *, registry, current_source, owner_id, assessment_id,
                 revision, confirmation_id, source_fingerprint,
                 context_packet_hash, prompt, endpoint, model, data_class,
                 consent=None):
        # ``data_class`` is required, with no default. It used to be the class
        # constant ``'SYNTHETIC_NONHUMAN'``, so a production assessment was
        # described to the registry as synthetic data. See
        # ``sitewise.project1.data_classification`` for where it now comes from.
        from sitewise.project1.data_classification import require_declared

        self.registry = registry
        self.current_source = current_source
        #: Optional derived authorization. When present it is the authority for
        #: the terms, and any operator record must agree with it exactly. It
        #: never removes this gate: the consent is still verified, still bound
        #: to the same source, and still refuses without a grant.
        self.consent = consent
        self.expected = {
            'stage': self.STAGE,
            'data_class': require_declared(data_class),
            'decision': 'APPROVED',
            'max_attempts': 1,
            'owner_id': str(owner_id),
            'assessment_id': str(assessment_id),
            'revision': revision,
            'confirmation_id': str(confirmation_id),
            'source_fingerprint': source_fingerprint,
            'context_packet_hash': context_packet_hash,
            'prompt_version': prompt.version,
            'prompt_fingerprint': prompt.fingerprint,
            'endpoint': endpoint,
            'model': model,
        }
        self._binding = (str(assessment_id), revision, str(confirmation_id))

    def require_current(self, stage, packet, endpoint, model):
        if stage != 'BDJ':
            raise WorkflowHeld('DISCLOSURE_STAGE_NOT_AUTHORIZED')
        if self.consent is not None:
            # Owner-recorded permission is the authority. Every term is still
            # checked against this execution, so a grant for a different
            # assessment, revision, source, context, prompt or model is useless.
            derived = self.consent.derive()
            for key, value in self.expected.items():
                if derived.get(key) != value:
                    raise WorkflowHeld('DISCLOSURE_REGISTERED_AUTHORIZATION_REQUIRED')
            self._require_binding(packet, endpoint, model)
            # An operator record is still honoured, but only as a *mirror*: if
            # one exists and disagrees with the owner's recorded grant, the
            # disagreement is a refusal rather than a silent override.
            record = None
            try:
                record = self.registry.get_server_authorization(
                    assessment_id=self.expected['assessment_id'],
                    revision=self.expected['revision'],
                    fingerprint=self.expected['source_fingerprint'])
            except WorkflowHeld:
                record = None
            if isinstance(record, dict):
                for key, value in derived.items():
                    if key in record and record[key] != value:
                        raise WorkflowHeld('DISCLOSURE_CONSENT_REGISTRY_CONFLICT')
            current = self.current_source()
            if not isinstance(current, dict) or any(
                    current.get(k) != self.expected[k] for k in
                    ('owner_id', 'assessment_id', 'revision', 'confirmation_id',
                     'source_fingerprint')):
                raise WorkflowHeld('DISCLOSURE_CURRENT_SOURCE_REQUIRED')
            return
        record = self.registry.get_server_authorization(
            assessment_id=self.expected['assessment_id'],
            revision=self.expected['revision'],
            fingerprint=self.expected['source_fingerprint'])
        if not isinstance(record, dict):
            raise WorkflowHeld('DISCLOSURE_REGISTERED_AUTHORIZATION_REQUIRED')
        # Every term must match. A partial match is a different authorisation.
        for key, value in self.expected.items():
            if record.get(key) != value:
                raise WorkflowHeld('DISCLOSURE_REGISTERED_AUTHORIZATION_REQUIRED')
        receipt = record.get('operator_receipt')
        if not isinstance(receipt, str) or len(receipt) < 8:
            raise WorkflowHeld('DISCLOSURE_RECEIPT_REQUIRED')
        self._require_binding(packet, endpoint, model)
        current = self.current_source()
        if not isinstance(current, dict) or any(
                current.get(k) != self.expected[k] for k in
                ('owner_id', 'assessment_id', 'revision', 'confirmation_id',
                 'source_fingerprint')):
            raise WorkflowHeld('DISCLOSURE_CURRENT_SOURCE_REQUIRED')

    def _require_binding(self, packet, endpoint, model):
        """The packet/endpoint/model terms every authorization path must satisfy."""
        if (str(packet.get('assessment_id')),
                packet.get('assessment_revision'),
                str(packet.get('confirmation', {}).get('confirmation_id'))) != self._binding:
            raise WorkflowHeld('DISCLOSURE_ASSESSMENT_BINDING_MISMATCH')
        if endpoint != self.expected['endpoint']:
            raise WorkflowHeld('DISCLOSURE_ENDPOINT_MISMATCH')
        if model != self.expected['model']:
            raise WorkflowHeld('DISCLOSURE_MODEL_MISMATCH')

    def require_request(self, provider, prompt, messages, output_type):
        if prompt.fingerprint != self.expected['prompt_fingerprint']:
            raise WorkflowHeld('DISCLOSURE_PROMPT_MISMATCH')


@dataclass(frozen=True)
class SyntheticRoutingDesignAuthorization:
    """Explicit research-only authorization for one routing-design evaluation call.

    Separate from both ``SyntheticBdjAuthorization`` and ``SyntheticQgAuthorization``
    because it is a third act: the model proposes *how* questions should be asked,
    not what to ask and not what a declaration means.

    ``source_fingerprint`` is bound to the packet's ``context_digest`` rather than
    to a file hash. That is the tighter binding: the digest covers every fact
    domain, every question, every governed dependency and every constant flag, so
    an authorization cannot survive a change to the context it approved.
    """

    run_id: str
    source_fingerprint: str
    operator_receipt: str
    purpose: str = RD_PURPOSE
    data_class: str = 'SYNTHETIC_NONHUMAN'
    stage: str = 'ROUTING_DESIGN'
    endpoint: str = ENDPOINT
    model: str = MODEL
    max_attempts: int = 1
    #: The contract this authorization was issued against. Moved with
    #: ``routing_design_contract.CONTRACT_VERSION`` so a stored authorization
    #: records which candidate shape it approved: 1.2 split the envelope into
    #: ``proposals`` and ``abstentions`` and made the three report fields
    #: required, so a 1.1 authorization describes a different response contract.
    contract_version: str = 'p1-routing-design/1.2'
    prompt_version: str = RD_PROMPT_VERSION
    real_authorization: object | None = None


class SyntheticRoutingDesignDisclosure:
    """The disclosure port for the routing-design stage.

    ``require_current`` delegates to :func:`validate_synthetic` with this stage's
    own purpose, schema and attempt bound, so dispatch and preflight cannot drift
    apart — the same guarantee the QG class relies on.
    """

    STAGE = 'ROUTING_DESIGN'

    def __init__(self, authorization: SyntheticRoutingDesignAuthorization):
        self.authorization = authorization

    def spendable_authorization(self):
        """Always ``None``: a synthetic packet spends no real-data authorization.

        Returning ``None`` keeps the historical no-consumption path identical. If
        this ever returns a row, the packet has changed data class and the run
        should stop rather than proceed.
        """
        return None

    def require_current(self, stage, packet, endpoint, model):
        a = self.authorization
        if not isinstance(a, SyntheticRoutingDesignAuthorization):
            raise WorkflowHeld('DISCLOSURE_AUTHORIZATION_INVALID')
        if not a.run_id:
            raise WorkflowHeld('DISCLOSURE_RUN_REQUIRED')
        if stage != self.STAGE:
            raise WorkflowHeld('DISCLOSURE_STAGE_NOT_AUTHORIZED')
        validate_synthetic(
            data_class=a.data_class, purpose=a.purpose, stage=stage,
            endpoint=endpoint, model=model, max_attempts=a.max_attempts,
            operator_receipt=a.operator_receipt,
            source_fingerprint=a.source_fingerprint, packet=packet,
            expected_stage=self.STAGE,
            expected_purpose=RD_PURPOSE,
            expected_schema=RD_SCHEMA_VERSION,
            allowed_max_attempts=(1,),
            real_authorization=a.real_authorization)

    def require_request(self, provider, prompt, messages, output_type):
        """Refuse a dispatch whose prompt is not the one this stage authorises.

        The authorization binds a prompt *version*, not a fingerprint, because the
        fingerprint is computed per prompt object and the registry is the authority
        for it. A version mismatch is enough to catch "authorised v1, dispatched
        v2", which is the failure this check exists for.
        """
        if prompt.version != self.authorization.prompt_version:
            raise WorkflowHeld('DISCLOSURE_PROMPT_MISMATCH')
