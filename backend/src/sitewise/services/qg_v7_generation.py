"""QG V7 generation over HTTP: one objective, many questions, one attempt.

Why this module exists
----------------------
Two generation pathways already exist and they answer different questions:

* ``api/v1/qg_candidate_live.py`` — the legacy batch. It walks *objectives* and
  makes one governed attempt per objective, so ``selected[:quantity]`` bounds
  the number of objectives attempted, and one objective can never yield more
  than one question. Its own docstring says so.
* ``project1/qg_v7.py`` — the V7 contract. One attempt covers every selected
  objective and returns a *list* of questions per objective, bounded by
  ``policy.requested_count``.

This module exposes the second one. It does not re-implement either: it composes
``qg_v7_input.build_input`` (source binding), ``qg_v7.validate_output``
(integrity), ``qg_authorization`` + ``qg_attempt`` (spend accounting),
``provider.TokenHarbor`` (dispatch) and ``qg_v7_store`` (persistence).

The quantity question
---------------------
``quantity`` here means *new questions*, never *objectives*. One selected
objective with ``quantity=10`` is one authorization, one attempt, one dispatch,
and up to ten persisted questions. A shortfall is reported with the reasons the
model gave, never padded.
"""
from __future__ import annotations

import json
import uuid
from time import perf_counter

from sqlalchemy import text

from sitewise.core import config as core_config
from sitewise.project1 import provider as provider_module
from sitewise.project1 import qg_attempt, qg_authorization, qg_v7_store
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.prompts import PROMPTS
from sitewise.project1.qg_v7 import (
    PROMPT_KEY, PERMANENT, CandidateService, Input, Output, validate_output,
)
from sitewise.project1.qg_v7_input import build_input

SERVICE_VERSION = 'QG-V7-HTTP/1.1'

#: The only model identities this deployment may dispatch. A request naming
#: anything else is refused rather than silently mapped onto one of these.
ALLOWED_MODELS = (
    'deepseek-v4.1-flash-1017',
    'deepseek-v4.1-flash-1017-fast',
    'mimo-v2.6-flash:free',
)


class QgV7Refused(WorkflowHeld):
    """A named refusal with the HTTP status the route should return."""

    def __init__(self, code: str, status: int = 409, detail: dict | None = None):
        super().__init__(code)
        self.code = code
        self.status = status
        self.detail = detail or {}


def _bind(conn, actor_id) -> None:
    from sitewise.repositories.m2_context_bindings import bind_restricted_principal
    from sitewise.services.business_context_v1 import ContextRefused
    try:
        bind_restricted_principal(conn, actor_id)
    except ContextRefused as exc:
        raise QgV7Refused(exc.code, 403) from None


def _authority(conn, *, assessment_id, confirmation_id, revision, objective_id,
               restored_decisions=None):
    """Resolve registry scope against the current BCB, never a V6 proposal link.

    This is objective identity/applicability, not execution consent or approval
    of a generated question. Additional objectives retain persisted authority.
    """
    if objective_id in PERMANENT:
        from sitewise.project1 import objective_registry
        fixed = objective_registry.get('O' + str(int(objective_id[1:])))
        row = conn.execute(text("""
            SELECT c.context_id, c.packet_hash, c.snapshot_digest
              FROM public.m2_assessments a
              JOIN public.m2_confirmation_snapshots s ON s.assessment_id=a.id
              JOIN public.m2_business_context_builds b ON b.assessment_id=a.id AND b.confirmation_id=s.id
              JOIN public.m2_business_contexts c ON c.context_id=b.context_id AND c.confirmation_id=s.id AND c.assessment_id=a.id
             WHERE a.id=:a AND s.id=:c AND a.revision=:r AND a.confirmed_revision=:r
               AND s.assessment_revision=:r AND c.assessment_revision=:r
               AND b.assessment_revision=:r AND b.status='PERSISTED'
               AND c.lifecycle_status='PERSISTED' AND c.snapshot_digest=s.snapshot_digest
        """), {'a':str(assessment_id),'c':str(confirmation_id),'r':int(revision)}).mappings().one_or_none()
        if row is None:
            raise QgV7Refused('QG_V7_CURRENT_CONTEXT_REQUIRED')
        registry_id = digest({'registry':objective_registry.REGISTRY_VERSION,
                              'objective_id':objective_id,'name':fixed.name,'construct':fixed.construct})
        return {'authority_basis':'PERMANENT_REGISTRY', 'registry_authority_id':registry_id,
                'admission_id':None,'decision_id':None,
                'objective_kind':qg_authorization.KIND_MANDATORY,
                'measurement_basis':qg_authorization.BASIS_PROPOSED,
                'source_fingerprint':str(row['snapshot_digest']),
                'context_id':str(row['context_id']),
                'context_packet_hash':str(row['packet_hash'])}
    from sitewise.project1.objective_identity import ADDITIONAL_IDS
    if objective_id not in ADDITIONAL_IDS:
        raise QgV7Refused('OBJECTIVE_CATALOGUE_MAPPING_REQUIRED',409)
    # Additional objectives keep their own persisted approval requirements.
    # A historical link to O01 is never authority for permanent Concept Interest.
    #
    # Restored V3 records that approval in its own immutable justification
    # decisions; no BDJ proposal, decision or admission exists for a
    # deterministic assessment, so requiring one would make every approved
    # additional objective ungeneratable. The decision is authority only for the
    # confirmation, revision and context it was taken against.
    context_row = conn.execute(text("""
        SELECT c.context_id, c.packet_hash, c.snapshot_digest
          FROM public.m2_assessments a
          JOIN public.m2_confirmation_snapshots s ON s.assessment_id=a.id
          JOIN public.m2_business_context_builds b ON b.assessment_id=a.id AND b.confirmation_id=s.id
          JOIN public.m2_business_contexts c ON c.context_id=b.context_id AND c.confirmation_id=s.id AND c.assessment_id=a.id
         WHERE a.id=:a AND s.id=:c AND a.revision=:r AND a.confirmed_revision=:r
           AND s.assessment_revision=:r AND c.assessment_revision=:r
           AND b.assessment_revision=:r AND b.status='PERSISTED'
           AND c.lifecycle_status='PERSISTED' AND c.snapshot_digest=s.snapshot_digest
    """), {'a':str(assessment_id),'c':str(confirmation_id),'r':int(revision)}).mappings().one_or_none()
    if context_row is None:
        raise QgV7Refused('QG_V7_CURRENT_CONTEXT_REQUIRED')
    carried = (restored_decisions or {}).get(str(objective_id))
    if carried:
        # The input assembly revalidated this approval against the current
        # packet (rules source, catalogue version and justification hash), so
        # the decision stands for this confirmation without a second approval.
        return {'authority_basis':'RESTORED_V3_JUSTIFICATION',
                'registry_authority_id':None,'admission_id':None,
                'decision_id':str(carried),
                'objective_kind':qg_authorization.KIND_ADDITIONAL,
                'measurement_basis':qg_authorization.BASIS_PROPOSED,
                'source_fingerprint':str(context_row['snapshot_digest']),
                'context_id':str(context_row['context_id']),
                'context_packet_hash':str(context_row['packet_hash'])}
    justification = conn.execute(text("""
        SELECT decision_id, objective_id, decision, context_packet_hash,
               assessment_revision, objective_catalogue_version
          FROM public.m2_restored_v3_justification_decisions
         WHERE assessment_id=:a AND confirmation_id=:c AND assessment_revision=:r
           AND objective_id=:o
         ORDER BY decided_at DESC LIMIT 1
    """), {'a':str(assessment_id),'c':str(confirmation_id),
             'r':int(revision),'o':str(objective_id)}).mappings().one_or_none()
    if justification is not None and str(justification['decision']) == 'APPROVED':
        if str(justification['context_packet_hash']) != str(context_row['packet_hash']):
            raise QgV7Refused(f'QG_V7_OBJECTIVE_AUTHORITY_STALE_{objective_id}', 409)
        return {'authority_basis':'RESTORED_V3_JUSTIFICATION',
                'registry_authority_id':None,'admission_id':None,
                'decision_id':str(justification['decision_id']),
                'objective_kind':qg_authorization.KIND_ADDITIONAL,
                'measurement_basis':qg_authorization.BASIS_PROPOSED,
                'source_fingerprint':str(context_row['snapshot_digest']),
                'context_id':str(context_row['context_id']),
                'context_packet_hash':str(context_row['packet_hash'])}
    # The registry uses O01..O06; the admission table stores the legacy O1..O6.
    # Strip the zero padding rather than the first character, or O03 looks up
    # '03' and never matches.
    legacy = ('O' + str(int(objective_id[1:]))) if objective_id.startswith('O') and objective_id[1:].isdigit() else objective_id
    row = conn.execute(text("""
        SELECT a.admission_id, a.proposal_id, a.objective_id,
               a.confirmation_id, a.confirmation_revision,
               a.decision as admission_decision, a.policy_disposition,
               d.decision_id, d.decision, d.source_fingerprint,
               d.context_packet_hash
          FROM public.m2_bdj_objective_admissions a
          LEFT JOIN LATERAL (
                SELECT decision_id, decision, source_fingerprint,
                       context_packet_hash
                  FROM public.m2_bdj_objective_decisions
                 WHERE proposal_id = a.proposal_id
                 ORDER BY decided_at DESC LIMIT 1) d ON TRUE
         WHERE a.assessment_id = :a
           AND a.objective_id = :o
         ORDER BY a.created_at DESC
         LIMIT 1
    """), {'a': str(assessment_id), 'o': legacy}).mappings().one_or_none()
    if row is None:
        raise QgV7Refused(f'QG_V7_OBJECTIVE_NOT_AUTHORIZED_{objective_id}', 409)
    if (str(row['confirmation_id']) != str(confirmation_id)
            or int(row['confirmation_revision']) != int(revision)):
        raise QgV7Refused(f'QG_V7_OBJECTIVE_AUTHORITY_STALE_{objective_id}', 409)
    if not row['decision_id'] or str(row['decision']) != 'APPROVED':
        raise QgV7Refused(f'QG_V7_OBJECTIVE_NOT_APPROVED_{objective_id}', 409)
    from sitewise.services.objective_resolution import _QUESTIONNAIRE_DISPOSITIONS
    if (row['admission_decision'] != 'WORTH_RESEARCHING'
            or row['policy_disposition'] not in _QUESTIONNAIRE_DISPOSITIONS):
        raise QgV7Refused(f'QG_V7_OBJECTIVE_NOT_AUTHORIZED_{objective_id}',409)
    if str(row['context_packet_hash']) != str(context_row['packet_hash']):
        raise QgV7Refused(f'QG_V7_OBJECTIVE_AUTHORITY_STALE_{objective_id}',409)
    return {'authority_basis':'APPROVED_CATALOGUE_ADMISSION',
            'registry_authority_id':None,
            'admission_id': str(row['admission_id']),
            'decision_id': str(row['decision_id']),
            'objective_kind': qg_authorization.KIND_ADDITIONAL,
            'measurement_basis': qg_authorization.BASIS_PROPOSED,
            # The authorization must bind the fingerprint and context hash the
            # *approval* was recorded against, which is what the decision row
            # carries. The BCB packet hash stays the run's source identity; the
            # two are different records and must not be conflated.
            'source_fingerprint': str(row['source_fingerprint']),
            'context_packet_hash': str(row['context_packet_hash'])}


def generate(engine, *, actor_id, assessment_id, confirmation_id, context_id,
             objective_ids, quantity, model=None, generate_fn=None, consent_id=None) -> dict:
    """Run one governed V7 attempt. Returns the persisted envelope.

    ``generate_fn`` exists so offline verification can supply a deterministic
    answer through the *same* gate sequence. The route never passes it; only
    tests and rehearsal tools do.
    """
    raise QgV7Refused('QG_V7_GENERATION_DEACTIVATED_USE_LEGACY', 409)
    if not objective_ids:
        raise QgV7Refused('QG_V7_NO_OBJECTIVE_SELECTED', 422)
    if not isinstance(quantity, int) or isinstance(quantity, bool) or not 1 <= quantity <= 20:
        raise QgV7Refused('QG_V7_QUANTITY_OUT_OF_RANGE', 422)

    chosen_model = model or provider_module.MODEL
    if chosen_model not in ALLOWED_MODELS:
        raise QgV7Refused('QG_V7_MODEL_NOT_AUTHORIZED', 422,
                          {'model': chosen_model, 'allowed': list(ALLOWED_MODELS)})

    source, provenance = build_input(
        engine, actor_id=actor_id, assessment_id=assessment_id, bank='customer',
        candidate_pool_cap=max(20, quantity), requested_count=quantity,
        objective_ids=list(objective_ids))
    if str(provenance['confirmation_id']) != str(confirmation_id):
        raise QgV7Refused('QG_V7_CONFIRMATION_MISMATCH', 409)
    if str(provenance['context_id']) != str(context_id):
        raise QgV7Refused('QG_V7_CONTEXT_MISMATCH', 409)

    eligible = {o.objective_id: o for o in source.objectives if o.eligible()}
    missing = [o for o in objective_ids if o not in eligible]
    if missing:
        raise QgV7Refused('QG_V7_OBJECTIVE_NOT_ELIGIBLE', 409,
                          {'objectives': missing,
                           'eligible': sorted(eligible)})
    not_ready = [oid for oid in objective_ids if not eligible[oid].measurement_ready]
    if not_ready:
        raise QgV7Refused('QG_V7_MISSING_STIMULUS', 409,
                         {'objectives':not_ready,'missing_offer_terms':source.offer.missing()})
    if generate_fn is None and not core_config.tokenharbor_available():
        raise QgV7Refused('PROVIDER_NOT_CONFIGURED', 503)

    prompt = PROMPTS[PROMPT_KEY]
    with engine.connect() as conn:
        _bind(conn, actor_id)
        authorities = {
            oid: _authority(conn, assessment_id=assessment_id,
                            confirmation_id=confirmation_id,
                            revision=provenance['revision'], objective_id=oid,
                            restored_decisions=provenance.get('restored_decisions'))
            for oid in dict.fromkeys(objective_ids)
        }
        authority = authorities[objective_ids[0]]
        # The existing authorization and attempt schemas bind exactly one
        # objective decision. Do not spend that authority on other objectives.
        if len(authorities) != 1:
            raise QgV7Refused('QG_V7_MULTI_OBJECTIVE_AUTHORIZATION_REQUIRED', 409,
                              {'objectives': list(authorities)})

    if authority.get('authority_basis') in ('PERMANENT_REGISTRY',
                                            'RESTORED_V3_JUSTIFICATION'):
        from sitewise.services import qg_v7_execution
        objective = next(o for o in source.objectives if o.objective_id == objective_ids[0])
        if authority['context_packet_hash'] != source.binding.bcb_fingerprint:
            raise QgV7Refused('QG_V7_CONTEXT_MISMATCH')
        authority['measurement_basis'] = objective.measurement_basis
        authorization = qg_v7_execution.issue(
            engine, actor_id=actor_id, source=source, provenance=provenance,
            authority=authority, model=chosen_model, consent_id=consent_id)
    else:
        # V7 cannot borrow legacy proposal grants or skip exact consent binding.
        raise QgV7Refused('QG_V7_ADDITIONAL_EXECUTION_AUTHORITY_REQUIRED')
    reservation = qg_attempt.reserve(
        engine, actor_id=actor_id,
        authorization_id=authorization['authorization_id'],
        assessment_id=assessment_id, confirmation_id=confirmation_id,
        assessment_revision=provenance['revision'],
        objective_decision_id=authority['decision_id'],
        v7_consent_id=authorization['v7_consent_id'])

    messages = prompt.messages(source.model_dump(mode='json', by_alias=True),
                               Output.model_json_schema())
    execution = {'execution_mode': 'LIVE', 'model_provider': 'tokenharbor',
                 'model_requested': chosen_model, 'model_returned': None}
    receipt = {'authority': {'admission_id': authority['admission_id'],
                            'objective_decision_id': authority['decision_id'],
                            'measurement_basis': authority['measurement_basis']},
               'context_id': context_id,
               'context_packet_hash': provenance['bcb_fingerprint'],
               'prompt_version': prompt.version,
               'prompt_sha256': prompt.fingerprint,
               'input_adapter': provenance['input_version'],
               'registry_authority_id': authority.get('registry_authority_id'),
               'consent_id': authorization['v7_consent_id'],
               'requested_count': quantity,
               'selected_objective_ids': list(objective_ids),
               'model_requested': chosen_model,
               'service_version': SERVICE_VERSION,
               'authorization_id': str(authorization['authorization_id'])}

    if generate_fn is not None:
        raw = generate_fn(messages, Output)
        execution['execution_mode'] = 'DETERMINISTIC'
        execution['model_provider'] = 'deterministic-fixture'
        execution['model_requested'] = 'deterministic-fixture'
    else:
        if not core_config.tokenharbor_available():
            raise QgV7Refused('PROVIDER_NOT_CONFIGURED', 503)
        adapter = provider_module.TokenHarbor(
            core_config.settings.tokenharbor_api_key, enabled=True,
            structured_mode=core_config.settings.tokenharbor_structured_mode,
            timeout=core_config.provider_timeout_seconds(),
            identity_exception=core_config.settings.tokenharbor_model_identity_exception,
            model=chosen_model, max_tokens=core_config.provider_max_tokens())
        dispatch_started = perf_counter()
        raw = adapter.complete(messages, Output)
        execution.update(adapter.last_execution or {})
        execution['duration_seconds'] = round(perf_counter() - dispatch_started, 3)
        execution['execution_mode'] = 'LIVE'
        execution['model_provider'] = 'tokenharbor'
        execution['model_requested'] = chosen_model
        execution['model_returned'] = (adapter.last_execution or {}).get('model_returned')

    output = raw if isinstance(raw, Output) else Output.model_validate(
        raw.model_dump(mode='json') if hasattr(raw, 'model_dump') else raw)
    try:
        validate_output(source, output)
    except WorkflowHeld as exc:
        # Return every draft for owner inspection, but never persist invalid
        # output as a validated/selectable question or silently retry the call.
        from pathlib import Path
        review_dir = Path(__file__).resolve().parents[3] / 'var' / 'qg_v7_review'
        review_dir.mkdir(parents=True, exist_ok=True)
        (review_dir / (str(authorization['authorization_id']) + '.json')).write_text(
            json.dumps({'owner_user_id':str(actor_id),'assessment_id':str(assessment_id),
                        'receipt':receipt,'execution':execution,'validation_code':str(exc),
                        'output':output.model_dump(mode='json'),'persisted_as_validated':False},
                       ensure_ascii=False, indent=2), encoding='utf-8')
        raise QgV7Refused(str(exc), 409, {
            'questions':[q.model_dump(mode='json') for q in output.generated_questions],
            'validation':{'status':'WITHHELD','code':str(exc),'semantic_review_required':True},
            'execution':execution,'persisted':False,'fielding_authorized':False}) from None
    validated = CandidateService().evaluate(
        source=source, expected_binding=source.binding,
        raw_output=output.model_dump(mode='json'))
    receipt['validation'] = validated['output_fingerprint']
    receipt['tokens'] = (execution.get('usage') or {})
    receipt['finish_reason'] = execution.get('finish_reason')
    receipt['execution'] = {key:execution.get(key) for key in (
        'execution_mode','model_provider','model_requested','model_returned','http_status',
        'usage','finish_reason','duration_seconds','provider_reported_cost','cost_currency')}

    written = qg_v7_store.persist(
        engine, actor_id=actor_id, source=source, output=output, receipt=receipt,
        authorization_id=authorization['authorization_id'], execution=execution)

    return {
        'contract_version': 'qg-v7-draft-02',
        'service_version': SERVICE_VERSION,
        'run_id': written['run_id'],
        'assessment_id': assessment_id,
        'confirmation_id': confirmation_id,
        'context_id': context_id,
        'revision': provenance['revision'],
        'objective_ids': list(objective_ids),
        'requested_count': quantity,
        'generated_count': len(output.generated_questions),
        'persisted_question_ids': written['questions_created'],
        'already_existed': written['questions_already_existed'],
        'shortfall': max(0, quantity - len(output.generated_questions)),
        'unresolved_requirements': [u.model_dump() for u in output.unresolved_requirements],
        'objective_coverage': [c.model_dump() for c in output.objective_coverage],
        'execution': {k: execution.get(k) for k in
                      ('execution_mode', 'model_provider', 'model_requested',
                       'model_returned', 'http_status', 'finish_reason', 'usage',
                       'duration_seconds','provider_reported_cost','cost_currency')},
        'authorization': {'authorization_id': str(authorization['authorization_id']),
                          'consumed': bool(reservation.get('reserved'))},
        'input_sha256': written['input_sha256'],
        'output_sha256': written['output_sha256'],
        'questions': [q.model_dump(mode='json') for q in output.generated_questions],
        'question_validation': [
            {'temp_key':q.temp_key,'objective_id':q.objective_id,'question_purpose':q.question_purpose,
             'structural_status':'VALIDATED','grounding_status':'VALIDATED',
             'duplicate_detection':'NO_NORMALIZED_STEM_OR_OBJECTIVE_PURPOSE_DUPLICATE',
             'semantic_status':'OWNER_REVIEW_REQUIRED','approved':False,'selected':False}
            for q in output.generated_questions],
        'fielding_authorized': False,
        'scientific_acceptance': False,
    }


__all__ = ['ALLOWED_MODELS', 'QgV7Refused', 'SERVICE_VERSION', 'generate']
