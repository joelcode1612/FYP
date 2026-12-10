"""Reuse exact owner-bound single-use consent for individual legacy requests.

Existing registry consent tables and guards remain unchanged. Each request
has its own input/intent binding, authorization and one-way consumption.

Bounded recovery and what it changes here
-----------------------------------------
A campaign that recovers from a shortfall dispatches *more* provider calls than
the first round planned. Consent may not be created at generation time — that
would let the generator widen its own authority — so the envelope has to be
disclosed and granted up front.

``prepare`` therefore enumerates every slot the campaign could ever consume:
the initial round plus ``MAX_RECOVERY_ROUNDS`` recovery rounds, one slot per
planned request per round. ``grant`` writes **one consent row per slot**, each
single-use, each bound to its own slot descriptor. A recovery dispatch consumes
the row that was already granted for its slot; it never reuses a consumed one
and never mints a new one.

The slot descriptor replaces the old "digest of the whole source payload" as the
consent key. The payload contains ``prior_question_measurements`` and the
request's ordinal, which necessarily change between rounds — binding to them
made a pre-granted recovery slot impossible to describe in advance. The
descriptor still binds everything the owner is actually consenting to: owner,
assessment, confirmation, revision, context, BCB fingerprint, objective,
purpose, prompt version and hash, endpoint and model. What it no longer binds is
the duplicate-avoidance reference list, which is not part of the disclosure.
"""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4, uuid5, UUID

from sqlalchemy import text

from sitewise.project1 import ai_processing_consent, provider, qg_authorization
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.prompts import PROMPTS
from sitewise.project1.qg_v7 import PERMANENT
from sitewise.services.qg_recovery import MAX_RECOVERY_ROUNDS
# Same adopted prompt as the active legacy generator after the bounded A/B/C
# comparison. B is the immediate rollback; A remains the historical rollback.
# A new fingerprint means every execution-consent slot must be freshly prepared
# and granted; old slots cannot be reused.
PROMPT_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1'
ROLLBACK_PROMPT_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_1'
HISTORICAL_ROLLBACK_PROMPT_KEY = 'QG_FIXED_OPTION_COMPACT'

TABLE = 'public.m2_qg_v7_execution_consents'
CONTRACT = 'qg-v7-execution-consent/2'
DATA_SHARED = ['objective_relevant_confirmed_bcb_projection', 'research_objective_definitions',
               'legacy_candidate_measurement_contract', 'individual_measurement_intent',
               'source_refs_and_binding_metadata', 'measurement_applicable_uncertainties']


def _bind(conn, actor_id):
    from sitewise.services.qg_v7_generation import _bind as bind
    bind(conn, actor_id)


def adopted(conn):
    return bool(conn.execute(text('SELECT to_regclass(:t) IS NOT NULL'), {'t': TABLE}).scalar())


def _require_schema(conn):
    if not adopted(conn):
        raise WorkflowHeld('QG_V7_REGISTRY_EXECUTION_SCHEMA_NOT_ADOPTED')


def execution_contract_blockers(conn):
    """Read deployed consent shape before describing a slot as executable.

    Table existence and objective membership are insufficient when a backend
    emits v2 slots against v1-only CHECKs or an older authority trigger.
    No schema is changed by this guard.
    """
    if not adopted(conn):
        return ['QG_V7_REGISTRY_EXECUTION_SCHEMA_NOT_ADOPTED']
    checks = {r['conname']:str(r['definition']) for r in conn.execute(text('''
        SELECT conname,pg_get_constraintdef(oid) AS definition FROM pg_constraint
        WHERE conrelid=to_regclass(:table) AND contype='c'
    '''), {'table':TABLE}).mappings()}
    out=[]
    if CONTRACT not in checks.get('m2_qg_v7_execution_consents_consent_block_check1',''):
        out.append('QG_EXECUTION_CONSENT_VERSION_UNSUPPORTED')
    shape=checks.get('m2_qg_v7_execution_consents_check4','')
    if any("'"+key+"'" not in shape for key in ('round','purpose','ordinal')):
        out.append('QG_EXECUTION_SLOT_BINDING_SCHEMA_UNSUPPORTED')
    guard=conn.execute(text("SELECT pg_get_functiondef(to_regprocedure('public.m2_qg_v7_authority_guard()'))")).scalar()
    if not guard or CONTRACT not in guard or 'consent_block' not in guard:
        out.append('QG_EXECUTION_AUTHORITY_VERSION_UNSUPPORTED')
    return out


def objective_execution_blockers(conn, objective_id):
    """Report deployed consent/authority limitations separately from relevance."""
    common=execution_contract_blockers(conn)
    if objective_id in PERMANENT:
        return common
    if 'QG_V7_REGISTRY_EXECUTION_SCHEMA_NOT_ADOPTED' in common:
        return common
    definitions=conn.execute(text("""
        SELECT conname,pg_get_constraintdef(oid) AS definition FROM pg_constraint
        WHERE conrelid IN ('public.m2_qg_v7_execution_consents'::regclass,
                          'public.m2_qg_authorizations'::regclass) AND contype='c'
    """)).mappings().all()
    consent=next((str(r['definition']) for r in definitions
        if r['conname']=='m2_qg_v7_execution_consents_objective_id_check'),'')
    authority=next((str(r['definition']) for r in definitions
        if r['conname']=='m2_qg_authorizations_authority_present'),'')
    nullable=conn.execute(text("""SELECT is_nullable FROM information_schema.columns
        WHERE table_schema='public' AND table_name='m2_qg_v7_execution_consents'
          AND column_name='registry_authority_id'""")).scalar()
    blockers=list(common)
    if not ("'"+objective_id+"'") in consent and 'AO0[1-7]' not in consent:
        blockers.append('QG_ADDITIONAL_EXECUTION_CONSENT_SCHEMA_UNSUPPORTED')
    if 'ADDITIONAL_ASSESSMENT_OBJECTIVE' not in authority or nullable!='YES':
        blockers.append('QG_ADDITIONAL_EXECUTION_AUTHORITY_SCHEMA_UNSUPPORTED')
    return blockers


def execution_limits(output_token_limit=4000):
    from sitewise.core import config
    if type(output_token_limit) is not int or output_token_limit not in (4000,8000):
        raise WorkflowHeld('LEGACY_QG_OUTPUT_LIMIT_NOT_SUPPORTED')
    return {'maximum_output_tokens':output_token_limit,
            'maximum_input_bytes':provider.MAX_INPUT_BYTES,
            # The QG-specific budget, not the deployment-wide default. This dict
            # is disclosed in the manifest, sealed into the consent block and
            # then read back by the adapter, so whatever is returned here is the
            # timeout the provider call actually runs under.
            'timeout_seconds':config.qg_provider_timeout_seconds(),
            'maximum_concurrency':10,
            'maximum_recovery_rounds':MAX_RECOVERY_ROUNDS,
            'automatic_retries':False}


def envelope_limits(*, initial_calls, output_token_limit=4000, backup_calls=0):
    """The ceilings one campaign may consume, derived from its own plan.

    Every number is a hard limit the generator checks before dispatching, not a
    description: ``maximum_provider_calls`` is the number of slot rows that were
    granted, and ``maximum_total_tokens`` is what those calls can emit at the
    adopted output ceiling. Cost is deliberately absent — this deployment has no
    price table, so a cost ceiling would be a number nobody enforces.

    ``backup_calls`` is the number of *paired* slots bound to the disclosed
    alternate model. They are consented slots exactly like the primary ones, so
    they are part of the ceiling: a rescue is a real provider call that spends
    real allowance, and leaving it out would disclose a ceiling the campaign is
    allowed to exceed by up to a factor of two. The default of ``0`` is the
    no-alternate case, where this function returns byte-for-byte what it always
    did — so a deployment that has not authorized an alternate cannot have its
    recorded ceilings disturbed by this parameter existing.
    """
    limits = execution_limits(output_token_limit)
    rounds = 1 + MAX_RECOVERY_ROUNDS
    calls = int(initial_calls) * rounds
    # Negative or non-integer input is not a plan, so it cannot widen a ceiling.
    backups = max(0, int(backup_calls))
    total = calls + backups
    return {**limits,
            'initial_provider_calls': int(initial_calls),
            'maximum_recovery_rounds': MAX_RECOVERY_ROUNDS,
            'maximum_primary_calls': calls,
            'maximum_backup_calls': backups,
            'maximum_provider_calls': total,
            'maximum_total_tokens': total * int(output_token_limit),
            # One question per call is the adopted ceiling, so the most this
            # campaign can ever save is its initial slot count. Recovery rounds
            # re-spend calls against that same ceiling; they do not raise it.
            'maximum_questions': int(initial_calls),
            'budget_basis': 'PROVIDER_CALLS_AND_OUTPUT_TOKENS',
            'spending_limit_enforced': True}


def default_qg_model() -> str:
    """The one model default used by both consent disclosure and dispatch.

    ``prepare`` mints the slot descriptors and ``generate`` matches them before
    issuing an authorization. If the two resolve different defaults, every
    granted slot is unmatchable and the campaign aborts with
    ``QG_V7_EXECUTION_CONSENT_REQUIRED`` before any provider call. The configured
    model is authoritative; ``provider.MODEL`` remains only as the sealed
    fallback for deployments that have not selected one.
    """
    from sitewise.core import config
    return config.settings.qg_model or provider.MODEL


def qg_backup_model() -> str | None:
    """The authorized alternate QG model, or ``None`` when QG fallback is off.

    Returns a model only when the deployment has deliberately turned the QG
    fallback on *and* the named alternate is one this deployment is allowed to
    dispatch. It is deliberately not derived from
    ``tokenharbor_fallback_enabled``: that switch governs the BDJ and
    explanation paths, and a QG dispatch is a separate permission because the
    QG consent binds one model identity and is single-use.

    Returning ``None`` is the normal case. It means no backup slot is disclosed,
    no backup consent is minted and the dispatch path is byte-for-byte what it
    was — so switching the QG fallback off can never leave a half-built rescue
    that the disclosure would refuse one gate later.
    """
    from sitewise.core import config
    from sitewise.services.qg_v7_generation import ALLOWED_MODELS
    if not config.settings.tokenharbor_qg_fallback_enabled:
        return None
    backup = (config.settings.tokenharbor_fallback_model or '').strip()
    if not backup or backup == default_qg_model() or backup not in ALLOWED_MODELS:
        return None
    return backup


def call_binding(source, provenance, authority, model, objective_id=None, *,
                 round_index=0, purpose=None, ordinal=0):
    """The descriptor one granted slot authorizes.

    ``round_index``/``purpose``/``ordinal`` are part of the descriptor, not
    metadata: they are what makes each pre-granted recovery slot distinct, so a
    dispatch can only consume the row that was granted for exactly that slot.
    """
    from sitewise.services.legacy_qg_generation import active_prompt_key
    prompt = PROMPTS[active_prompt_key()]
    call = {'assessment_id':source.binding.assessment_id,
            'confirmation_id':source.binding.confirmation_id,
            'revision':source.binding.revision, 'context_id':provenance['context_id'],
            'bcb_fingerprint':source.binding.bcb_fingerprint,
            'objective_id':objective_id or source.policy.selected_objective_ids[0],
            'registry_authority_id':authority['registry_authority_id'],
            'prompt_version':prompt.version, 'prompt_sha256':prompt.fingerprint,
            'endpoint':provider.ENDPOINT,'model':model,
            # One question per provider call is the architecture this envelope
            # was granted for, so the slot quantity is 1 rather than the batch.
            'quantity':1,
            'round':int(round_index),
            'purpose':purpose,
            'ordinal':int(ordinal)}
    call['input_sha256'] = digest({'call_descriptor': call})
    if call['objective_id'] not in PERMANENT:
        call['restored_decision_id'] = authority['decision_id']
        call['measurement_intent_id'] = source.payload['individual_request']['measurement_intent_id']
    else:
        # A permanent objective can still carry a declared measurement intent
        # (for example an owner-approved conditional follow-up). The descriptor
        # has to disclose it, because the persisted question records it and
        # persistence re-verifies that this exact consent covered that exact
        # measurement. Leaving it out of the descriptor made every such question
        # unauthorizable.
        intent_id = (source.payload.get('individual_request') or {}).get('measurement_intent_id')
        if intent_id:
            call['measurement_intent_id'] = intent_id
            call['input_sha256'] = digest({'call_descriptor': call})
    return call


def prepare(engine, *, actor_id, assessment_id, objective_ids, quantity=5, model=None, question_counts=None, request_purposes=None, output_token_limit=4000, recovery_acknowledgement=None, recovery_of_campaign_id=None):
    """Read-only manifest. Missing stimulus holds only its own objective."""
    from sitewise.services.qg_v7_generation import _authority, ALLOWED_MODELS
    model = model or default_qg_model()
    if model not in ALLOWED_MODELS or not 1 <= quantity <= 20:
        raise WorkflowHeld('QG_V7_INVALID_EXECUTION_REQUEST')
    # Permanent objectives come from the registry; an approved additional
    # objective is eligible only when the current source says so (relevance,
    # owner approval, applicability and measurement readiness). Refusing every
    # non-permanent id made a selectable additional objective impossible to
    # generate for; accepting an ineligible one would dispatch a measurement the
    # declaration does not support. The source is the one authority for both.
    if not objective_ids:
        raise WorkflowHeld('QG_V7_REGISTRY_OBJECTIVE_REQUIRED')
    from sitewise.project1.qg_v7_input import build_input as _build_input
    _source, _provenance = _build_input(engine, actor_id=actor_id,
                                        assessment_id=assessment_id, bank='customer')
    _eligible = {o.objective_id for o in _source.objectives if o.eligible()}
    _unknown = [oid for oid in objective_ids if oid not in _eligible]
    if _unknown:
        raise WorkflowHeld('QG_V7_REGISTRY_OBJECTIVE_REQUIRED')
    from sitewise.services.legacy_qg_generation import prepare_requests
    # The cumulative scope is read before the plan is addressed because a retry
    # has to be planned *in the scope's ordinal space*: the slot descriptors the
    # owner is about to grant must be the ones the scope already owns. Addressing
    # them afterwards is what made a retry for the tenth question of a
    # ten-question scope present ordinal 0 and get refused as
    # QG_RECOVERY_SCOPE_MISMATCH.
    from sitewise.services.qg_generation_status import read as status_read
    current=status_read(engine,actor_id=actor_id,assessment_id=assessment_id,
        confirmation_id=_provenance['confirmation_id'],context_id=_provenance['context_id'])
    requests,held=prepare_requests(engine,actor_id=actor_id,assessment_id=assessment_id,
        objective_ids=objective_ids,quantity=quantity,question_counts=question_counts,request_purposes=request_purposes)
    if recovery_of_campaign_id:
        from sitewise.services.qg_generation_scope import (
            rebind_requests, slot_ordinals_from_scope)
        requests=rebind_requests(requests,
            slot_ordinals_from_scope(current.get('generation_scope')))
    inherited_acknowledgement=False
    prior=None
    expected_unknown=[]
    blocking_unknown=list(current.get('blocking_unknown_authorization_ids') or [])
    in_flight=list(current.get('pending_authorization_ids') or [])
    # CP11: an attempt interrupted between ``issue()`` and ``qg_attempt.reserve()``
    # leaves an authorization with no run and no consumption. It is recoverable,
    # not blocking — the provider client is constructed only after ``reserve()``
    # succeeds, so no paid call can have happened, and a retry reuses the same
    # authorization. It is reported below so the owner is told what will be
    # reused; it is never added to ``in_flight``.
    interrupted=list(current.get('interrupted_authorization_ids') or [])
    if recovery_acknowledgement is None:
        # Inherit the previous decision only while it still has capacity. Once a
        # recovery envelope is fully spent, inheriting it would truncate a later
        # campaign's slot list to zero and present it as "nothing executable" —
        # the same dead end this repair exists to remove, reached by a different
        # route. A later campaign is a new authorization; the spent decision
        # stays on the record and keeps counting in the dispatch accounting.
        candidate=current.get('active_recovery_acknowledgement')
        if candidate is not None:
            spent=int(current['dispatch_accounting']['reserved_dispatches'])
            limit=candidate.get('cumulative_dispatch_ceiling')
            if isinstance(limit,int) and not isinstance(limit,bool) and limit-spent>0:
                recovery_acknowledgement=candidate
                inherited_acknowledgement=True
    # A dispatch that is still in flight cannot be abandoned: it may yet land, and
    # authorizing a second one for the same slot is the double payment this guard
    # exists to prevent. Only a *terminal* unknown outcome may be acknowledged, so
    # the hold stays unconditional while anything is pending.
    #
    # An inherited acknowledgement may not release a hold either. It was a
    # decision about an earlier set of dispatches, so letting it answer a new
    # unknown outcome would turn one decision into a standing permission.
    if in_flight or (current['unresolved']
                     and (recovery_acknowledgement is None
                          or inherited_acknowledgement)):
        raise WorkflowHeld('QG_EXECUTION_UNRESOLVED_CHECK_STATUS')
    if recovery_acknowledgement is not None:
        prior=current
        expected_unknown=blocking_unknown
        ack=dict(recovery_acknowledgement)
        if not inherited_acknowledgement:
            # The owner supplies the decision and its scope; the server supplies
            # the entities the decision binds to. A caller that names a different
            # assessment/confirmation/context is refused rather than silently
            # corrected, so an acknowledgement can never be re-pointed at another
            # workflow.
            for key,expected in (('owner_user_id',str(actor_id)),
                                 ('assessment_id',str(assessment_id)),
                                 ('confirmation_id',str(_provenance['confirmation_id'])),
                                 ('context_id',str(_provenance['context_id'])),
                                 ('revision',_provenance['revision'])):
                if ack.get(key) is not None and ack.get(key)!=expected:
                    raise WorkflowHeld('QG_RECOVERY_ACK_BINDING_MISMATCH',
                                       detail={'field':key,'expected':expected,
                                               'supplied':str(ack.get(key))})
                ack[key]=expected
            if ack.get('decision')!='ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY':
                raise WorkflowHeld('QG_RECOVERY_ACK_DECISION_INVALID',
                                   detail={'supplied':str(ack.get('decision')),
                                           'expected':('ABANDON_UNAVAILABLE_OUTPUTS'
                                                       '_KEEP_CONSUMED_AUTHORITY')})
            if not expected_unknown:
                # Nothing terminal and unknown is outstanding, so there is nothing
                # this decision could release. Refusing keeps the acknowledgement
                # a description of a real condition rather than a reusable token.
                raise WorkflowHeld('QG_RECOVERY_ACKNOWLEDGEMENT_NOT_APPLICABLE',
                                   detail={'expected_unknown':0})
            # The decision is "these unavailable outputs are abandoned". It is one
            # decision about the campaign, not a per-slot menu, so it must name
            # exactly the dispatches still blocking: naming more would claim
            # authority over dispatches this workflow does not own, naming fewer
            # would leave the workflow held after a supposedly complete ack.
            ids=sorted({str(i) for i in (ack.get('authorization_ids') or [])})
            if ids!=expected_unknown:
                # Named separately from the binding check because the two have
                # different remedies: a binding mismatch means the decision was
                # aimed at another workflow, a scope mismatch means it was aimed
                # at the right workflow but a stale set of dispatches. Reporting
                # both as BINDING_MISMATCH sent the owner hunting the wrong fault.
                raise WorkflowHeld('QG_RECOVERY_ACK_SCOPE_MISMATCH', detail={
                    'expected_count':len(expected_unknown),
                    'supplied_count':len(ids),
                    'missing':[i for i in expected_unknown if i not in ids],
                    'unexpected':[i for i in ids if i not in expected_unknown]})
            ack['authorization_ids']=expected_unknown
        recovery_acknowledgement=ack
        remaining=None
    else:
        remaining=None
    calls=[];request_details=[];backup_calls=[]
    # Ordinal within (objective, purpose): the third part of a slot descriptor,
    # and the reason two requests for the same purpose in the same round are
    # still separately authorized. It is taken from the planner rather than
    # re-enumerated here, because a retry's ordinals come from the parent scope
    # and renumbering them would describe slots that were never granted.
    planned=[(source,p,info,int(info.get('ordinal') or 0)) for source,p,info in requests]
    # The alternate model, when this deployment has authorized one. ``None``
    # (the default) leaves the manifest, the consent rows and the dispatch path
    # exactly as they were.
    backup_model=qg_backup_model()
    with engine.connect() as conn:
        _bind(conn,actor_id)
        schema=adopted(conn)
        for source,p,info,ordinal in planned:
            blockers=objective_execution_blockers(conn,info['objective_id'])
            if blockers:
                held.append({**info,'scope':'EXECUTION_SCHEMA','reason':blockers[0],
                    'blockers':blockers})
                continue
            source.execution_limits={**execution_limits(output_token_limit),'maximum_concurrency':max(1,min(10,len(requests)))}
            authority=_authority(conn,assessment_id=assessment_id,confirmation_id=p['confirmation_id'],
                                 revision=p['revision'],objective_id=info['objective_id'],
                                 restored_decisions=p.get('restored_decisions'))
            # One slot per round the envelope authorizes. Round 0 is the request
            # the owner pressed for; rounds 1..N are the recovery capacity, each
            # granted now and consumed only if a shortfall actually needs it.
            for round_index in range(0, 1 + MAX_RECOVERY_ROUNDS):
                calls.append(call_binding(source,p,authority,model,
                    round_index=round_index,purpose=info['purpose'],ordinal=ordinal))
                if backup_model:
                    # A paired slot bound to the *alternate* model, disclosed and
                    # consented beside the primary one. It is granted here but
                    # authorized only when the primary ends in a conclusive
                    # provider refusal, so an unused backup slot never appears as
                    # an outstanding dispatch. Counting it in ``calls`` would
                    # widen the dispatch ceiling and invalidate every recorded
                    # acknowledgement, so it travels in its own list.
                    backup_calls.append(call_binding(source,p,authority,backup_model,
                        round_index=round_index,purpose=info['purpose'],ordinal=ordinal))
            request_details.append(info)
    if recovery_of_campaign_id:
        # Validate the executable slots, not merely the requested objectives:
        # a slot the current declaration holds cannot be granted here.
        from sitewise.services.qg_generation_scope import assert_plan_matches_scope
        assert_plan_matches_scope(current.get('generation_scope'),
            request_details, recovery_of_campaign_id)
    if recovery_acknowledgement is not None:
        reserved=int(prior['dispatch_accounting']['reserved_dispatches'])
        # Two legitimate scopes exist: a continuation of the same campaign names
        # the full original envelope; a targeted follow-up names the prior
        # cumulative history plus its new targeted envelope. Both are derived
        # from this plan, never from a free number supplied by the caller.
        same_campaign_envelope=len(calls)
        targeted_envelope=reserved+len(calls)
        ceiling=recovery_acknowledgement.get('cumulative_dispatch_ceiling')
        if inherited_acknowledgement:
            # An inherited decision was made about an earlier plan, so its ceiling
            # is that plan's envelope and can never equal one derived here. The
            # two rules then contradict each other and every later campaign on the
            # assessment died with QG_RECOVERY_ACK_CEILING_MISMATCH — measured on
            # fa3f8b7b-92df-45bb-9a38-e58e0764e40b, where the first recovery
            # succeeded and the next campaign could not be prepared at all.
            # The ceiling exists to stop a *caller-supplied* number over-reaching;
            # an inherited one is server-derived, so it is re-derived for this plan
            # instead of being validated against it. Capacity was already checked
            # before inheriting, and the granted slot count is still exactly the
            # rows ``grant`` inserts, so this widens bookkeeping, not authority.
            ceiling=targeted_envelope
            recovery_acknowledgement=dict(recovery_acknowledgement,
                                          cumulative_dispatch_ceiling=ceiling)
        if ceiling is None:
            # A preview cannot know the plan length before the plan is computed,
            # so requiring the ceiling as an input made the recovery path
            # unreachable: the only way to learn the number was the call that
            # refused without it. It is therefore derived here and disclosed in
            # the manifest the owner then grants. Prior dispatches are already
            # spent and are not refunded, so the new envelope sits on top of
            # them — that is what "keep consumed authority" means. The granted
            # slot count is still exactly the rows ``grant`` inserts, so this
            # widens bookkeeping, not authority.
            ceiling=targeted_envelope
            recovery_acknowledgement=dict(recovery_acknowledgement,
                                          cumulative_dispatch_ceiling=ceiling)
        # ``quantity`` is a count of *questions*; ``request_details`` is one entry
        # per (objective, purpose) *request*. Comparing them was a unit error, and
        # it refused every recovery whose question count exceeded its objective
        # count — the ordinary case, because a plan asks several questions per
        # objective. A six-objective recovery for ten questions therefore failed
        # with BINDING_MISMATCH while carrying a perfectly correct acknowledgement.
        # The ceiling alone bounds this plan, and it is derived from the plan, so
        # no over-reach is possible without it.
        if (not isinstance(ceiling,int) or isinstance(ceiling,bool)
                or ceiling not in (same_campaign_envelope,targeted_envelope)):
            raise WorkflowHeld('QG_RECOVERY_ACK_CEILING_MISMATCH', detail={
                'supplied':str(ceiling),
                'allowed':[same_campaign_envelope,targeted_envelope]})
        remaining=max(0,ceiling-reserved)
        calls=sorted(calls,key=lambda call:call['round'])[:remaining]
        if backup_calls:
            # The backup list is built in lockstep with ``calls``, so it has to be
            # cut to the same surviving slots. A backup kept for a dropped primary
            # slot could never be authorized (its partner never dispatches under
            # that plan), but it would still be disclosed and counted in the
            # ceiling, which overstates the plan the owner approved.
            kept={(c['round'],c['ordinal'],c['objective_id'],c['purpose'])
                  for c in calls}
            backup_calls=[b for b in backup_calls
                          if (b['round'],b['ordinal'],b['objective_id'],b['purpose']) in kept]
    eligible=list(dict.fromkeys(info['objective_id'] for _,_,info in requests))
    concurrency=max(1,min(10,len(request_details)))
    limits={**envelope_limits(initial_calls=len(request_details),
                              output_token_limit=output_token_limit,
                              backup_calls=len(backup_calls)),
            'maximum_concurrency':concurrency}
    if remaining is not None:
        limits.update(maximum_provider_calls=len(calls)+len(backup_calls),
                      maximum_primary_calls=len(calls),
                      maximum_backup_calls=len(backup_calls),
                      maximum_total_tokens=(len(calls)+len(backup_calls))*output_token_limit)
    rounds=[{'round':0,'label':'Initial','provider_calls':len(request_details),
             'questions_requested':quantity,
             'question_capacity':'UP_TO_ONE_PER_CALL'}]
    for round_index in range(1, 1 + MAX_RECOVERY_ROUNDS):
        rounds.append({'round':round_index,'label':f'Recovery {round_index}',
                       'provider_calls':len(request_details),
                       'questions_requested':'UP_TO_REMAINING',
                       'question_capacity':'UP_TO_ONE_PER_CALL'})
    manifest = {'contract_version':CONTRACT,'owner_user_id':str(actor_id),
        'assessment_id':str(assessment_id),'calls':calls,'held':held,
        'data_shared':DATA_SHARED,'entire_context_packet':False,
        'execution_limits':limits,
        # Named so the disclosure cannot be read as "this pass only".
        'maximum_recovery_rounds':MAX_RECOVERY_ROUNDS,
        'rounds':rounds,
        'automatic_recovery':True,
        'recovery_policy':('A shortfall is recovered automatically for a bounded number of '
                           'rounds. Each recovery dispatch consumes one of the slots granted '
                           'below; no further consent is created at generation time.'),
        'spending_limit_enforced':True,
        'budget_basis':limits['budget_basis'],
        'maximum_cost':None,
        'cost_basis':'NO_PRICE_TABLE_DEPLOYMENT_BUDGET_IS_CALLS_AND_TOKENS',
        'authorization_bindings_are_per_objective':True,
        # ``max_calls`` is the dispatch ceiling across the initial round and every
        # granted recovery round, plus any paired alternate-model slots the owner
        # authorized: a rescue is a real dispatch, so a ceiling that ignored it
        # would be exceeded on the first rescued slot. ``maximum_questions`` is
        # not that number: the
        # campaign may never persist more questions than the owner asked for, so
        # recovery rounds re-spend calls on the same shortfall, they do not buy
        # extra questions. Disclosing len(calls) here would overstate the result.
        'max_calls':len(calls)+len(backup_calls),'requests':request_details,'execution_mode':'CONCURRENT_INDIVIDUAL','maximum_concurrency':concurrency,'selected_objective_ids':eligible,'maximum_questions':limits['maximum_questions'],'requested_question_count':quantity,'maximum_questions_per_call':1,'max_attempts_per_call':1,'automatic_retries':False,
        'fielding_authorized':False,'question_approval':False,
        # The exact model identities this grant covers. When one model is
        # authorized this is a single-element list and nothing downstream
        # changes; when the owner has authorized an alternate, it is named here
        # so the disclosure the owner agrees to and the identities the dispatch
        # may use are the same set rather than an implied one.
        'authorized_models':[model]+([backup_model] if backup_model else []),
        'backup_calls':backup_calls,'maximum_backup_calls':len(backup_calls)}
    if recovery_acknowledgement is not None:
        manifest['recovery_acknowledgement']=recovery_acknowledgement
        manifest['cumulative_dispatch_ceiling']=recovery_acknowledgement['cumulative_dispatch_ceiling']
        manifest['prior_reserved_dispatches']=recovery_acknowledgement['cumulative_dispatch_ceiling']-remaining
    # CP20 (owner-approved 2026-12-09): report how many of the planned calls are
    # already covered by a valid, unused, exactly-bound consent slot. This is a
    # read-only count using the SAME predicate ``issue()`` resolves with, so the
    # flag can never name a slot the dispatch itself would refuse: single-use,
    # unexpired, unrevoked, owner-bound, exact input/prompt/model/quantity/hash.
    # When every call is covered, the client may dispatch without a redundant
    # consent prompt; nothing here creates consent or widens scope.
    covered = 0
    if calls:
        with engine.connect() as conn:
            _bind(conn, actor_id)
            for call in calls:
                n = conn.execute(text(f"""SELECT count(*) FROM {TABLE}
                    WHERE owner_user_id=:u AND assessment_id=:a AND confirmation_id=:c
                      AND objective_id=:o AND input_sha256=:input AND prompt_sha256=:prompt
                      AND model=:model AND endpoint=:endpoint AND quantity=:q
                      AND context_packet_hash=:hash AND consumed_at IS NULL
                      AND revoked_at IS NULL AND expires_at>now()"""),
                    {'u': str(actor_id), 'a': str(assessment_id), 'c': call['confirmation_id'],
                     'o': call['objective_id'], 'input': call['input_sha256'],
                     'prompt': call['prompt_sha256'], 'model': call['model'],
                     'endpoint': call['endpoint'], 'q': call['quantity'],
                     'hash': call['bcb_fingerprint']}).scalar_one()
                if n:
                    covered += 1
    manifest['covered_by_existing_consent'] = covered
    # Deliberately outside the digested manifest: this is a reconciliation
    # notice, not a term of the consent. Putting it inside would change
    # ``manifest_sha256`` whenever the recovery state moved, and ``grant()``
    # would then refuse a disclosure the owner had just read.
    return {'manifest':manifest,'manifest_sha256':digest(manifest),
            'schema_adopted':schema,'ready_for_consent':schema and bool(calls),
            'ready_for_covered_dispatch':schema and bool(calls) and covered == len(calls),
            'interrupted_before_dispatch':(
                {'authorization_ids':interrupted,
                 'recovery':'REUSE_EXISTING_AUTHORIZATION',
                 'provider_call_occurred':False,
                 'budget_spent':False,
                 'note':('An earlier attempt stopped after the authorization was '
                         'issued and before the attempt was reserved. No provider '
                         'call was made and no budget was spent. Retrying reuses '
                         'the same authorization on this assessment; no new '
                         'assessment is required.')}
                if interrupted else None)}


def grant(engine, *, actor_id, assessment_id, objective_ids, quantity, model,
          manifest_sha256, granted, request_id, question_counts=None, request_purposes=None, output_token_limit=4000, recovery_acknowledgement=None, recovery_of_campaign_id=None):
    """Persist only an explicit consent to the exact current manifest."""
    if granted is not True:
        return {'granted':False,'consent_ids':[]}
    preview = prepare(engine,actor_id=actor_id,assessment_id=assessment_id,
                      objective_ids=objective_ids,quantity=quantity,model=model,question_counts=question_counts,request_purposes=request_purposes,output_token_limit=output_token_limit,recovery_acknowledgement=recovery_acknowledgement,recovery_of_campaign_id=recovery_of_campaign_id)
    recovery_acknowledgement=preview['manifest'].get('recovery_acknowledgement')
    if preview['manifest_sha256'] != manifest_sha256:
        raise WorkflowHeld('QG_V7_CONSENT_MANIFEST_CHANGED')
    if not preview['manifest']['calls']:
        raise WorkflowHeld('QG_V7_NO_READY_OBJECTIVE')
    now = datetime.now(timezone.utc)
    # Every slot the manifest discloses is granted, primary and alternate
    # alike. A granted-but-unused slot is only a permission: it becomes a
    # dispatch, and therefore an outstanding reservation, only when an
    # authorization is issued against it.
    primary_calls=list(preview['manifest']['calls'])
    backup_calls=list(preview['manifest'].get('backup_calls') or [])
    granted_calls=primary_calls+backup_calls
    consent_ids=[]
    with engine.begin() as conn:
        _bind(conn,actor_id)
        _require_schema(conn)
        for index,call in enumerate(granted_calls):
            consent_id=str(uuid4())
            block={'contract_version':CONTRACT,'granted':True,
                   'granted_by':str(actor_id),'manifest_sha256':manifest_sha256,
                   'data_shared':DATA_SHARED,'entire_context_packet':False,
                   'max_attempts':1,'automatic_retries':False,
                   # A granted slot is one dispatch: round 0 is the pass the
                   # owner asked for, rounds 1..N are recovery capacity. The
                   # disclosure names which one, so a later dispatch cannot be
                   # mistaken for part of the initial pass.
                   'round':call['round'],
                   'recovery_round':call['round'] > 0,
                   'maximum_recovery_rounds':MAX_RECOVERY_ROUNDS,
                   'call':call}
            if recovery_acknowledgement is not None:
                block['recovery_acknowledgement']=recovery_acknowledgement
            block['consent_digest']=ai_processing_consent.consent_digest(block)
            restored_column = ',restored_decision_id' if call.get('restored_decision_id') else ''
            restored_value = ',:restored' if restored_column else ''
            conn.execute(text(f"""INSERT INTO {TABLE}
                (consent_id,owner_user_id,assessment_id,confirmation_id,assessment_revision,
                 context_id,context_packet_hash,objective_id,registry_authority_id{restored_column},input_sha256,
                 prompt_version,prompt_sha256,model,endpoint,quantity,manifest_sha256,
                 consent_digest,consent_block,request_id,expires_at)
                VALUES (:id,:u,:a,:c,:r,:ctx,:h,:o,:reg{restored_value},:input,:pv,:ph,:model,:endpoint,:q,
                        :manifest,:digest,CAST(:block AS jsonb),:request,:expires)"""),
                {'id':consent_id,'u':str(actor_id),'a':str(assessment_id),
                 'c':call['confirmation_id'],'r':call['revision'],'ctx':call['context_id'],
                 'h':call['bcb_fingerprint'],'o':call['objective_id'],'reg':call['registry_authority_id'],
                 'restored':call.get('restored_decision_id'),'input':call['input_sha256'],'pv':call['prompt_version'],'ph':call['prompt_sha256'],
                 'model':call['model'],'endpoint':call['endpoint'],'q':call['quantity'],
                 'manifest':manifest_sha256,'digest':block['consent_digest'],
                 'block':json.dumps(block),'request':str(uuid5(UUID(str(request_id)),str(index))),'expires':now+timedelta(hours=1)})
            consent_ids.append({'objective_id':call['objective_id'],
                                'round':call['round'],
                                'purpose':call.get('purpose'),
                                'ordinal':call.get('ordinal'),
                                'model':call['model'],
                                'backup':index >= len(primary_calls),
                                'consent_id':consent_id})
    return {'granted':True,'consent_ids':consent_ids,'manifest_sha256':manifest_sha256,
            'maximum_provider_calls':preview['manifest']['execution_limits']['maximum_provider_calls'],
            'maximum_recovery_rounds':MAX_RECOVERY_ROUNDS,
            'dispatched':False,'fielding_authorized':False}


def issue(engine, *, actor_id, source, provenance, authority, model, consent_id, objective_id=None,
          round_index=0, purpose=None, ordinal=0):
    """Issue through the existing ledger only after exact slot-consent verification."""
    call=call_binding(source,provenance,authority,model,objective_id=objective_id,
                      round_index=round_index,purpose=purpose,ordinal=ordinal)
    with engine.begin() as conn:
        _bind(conn,actor_id)
        _require_schema(conn)
        blockers=objective_execution_blockers(conn,call['objective_id'])
        if blockers:
            raise WorkflowHeld(blockers[0])
        if consent_id is None:
            # The existing Stage 4 client does not carry grant ids. Resolve
            # only a previously granted, exact input/prompt/model permission;
            # this never creates consent or borrows a V6 proposal grant.
            consent_id = conn.execute(text(f"""SELECT consent_id FROM {TABLE}
                WHERE owner_user_id=:u AND assessment_id=:a AND confirmation_id=:c
                  AND objective_id=:o AND input_sha256=:input AND prompt_sha256=:prompt
                  AND model=:model AND endpoint=:endpoint AND quantity=:q
                  AND context_packet_hash=:hash AND consumed_at IS NULL
                  AND revoked_at IS NULL AND expires_at>now()
                ORDER BY granted_at DESC LIMIT 1"""),
                {'u':str(actor_id),'a':call['assessment_id'],'c':call['confirmation_id'],
                 'o':call['objective_id'],'input':call['input_sha256'],'prompt':call['prompt_sha256'],
                 'model':model,'endpoint':call['endpoint'],'q':call['quantity'],'hash':call['bcb_fingerprint']}).scalar()
            if consent_id is None:
                raise WorkflowHeld('QG_V7_EXECUTION_CONSENT_REQUIRED')
        row=conn.execute(text(f"SELECT * FROM {TABLE} WHERE consent_id=:id AND owner_user_id=:u FOR UPDATE"),
                         {'id':str(consent_id),'u':str(actor_id)}).mappings().one_or_none()
        if not row or row['revoked_at'] or row['expires_at'] <= datetime.now(timezone.utc):
            raise WorkflowHeld('QG_V7_EXECUTION_CONSENT_NOT_VALID')
        if row['consumed_at']:
            raise WorkflowHeld('QG_CONSENT_ALREADY_CONSUMED')
        block=row['consent_block']
        if (block.get('contract_version') != CONTRACT or block.get('granted') is not True
                or block.get('granted_by') != str(actor_id) or block.get('call') != call
                or block.get('max_attempts') != 1 or block.get('automatic_retries') is not False
                or block.get('data_shared') != DATA_SHARED
                or block.get('consent_digest') != ai_processing_consent.consent_digest(block)
                or block['consent_digest'] != row['consent_digest']):
            raise WorkflowHeld('QG_V7_EXECUTION_CONSENT_BINDING_MISMATCH')
        existing=conn.execute(text('SELECT authorization_id,consumed_at FROM public.m2_qg_authorizations WHERE v7_consent_id=:id'),
                              {'id':str(consent_id)}).mappings().one_or_none()
        if existing:
            if existing['consumed_at']:
                raise WorkflowHeld('QG_AUTHORIZATION_CONSUMED')
            return {'authorization_id':str(existing['authorization_id']),'v7_consent_id':str(consent_id),'restored_decision_id':call.get('restored_decision_id')}
        aid=str(uuid4())
        objective=next(o for o in source.objectives if o.objective_id==call['objective_id'])
        spec=objective.approved_measurement or {}
        restored_column = ',restored_decision_id' if call.get('restored_decision_id') else ''
        restored_value = ',:restored' if restored_column else ''
        conn.execute(text(f"""INSERT INTO public.m2_qg_authorizations
            (authorization_id,assessment_id,confirmation_id,assessment_revision,source_fingerprint,
             context_id,context_packet_hash,objective_id,objective_kind,measurement_basis,
             measurement_id,measurement_version,prompt_version,prompt_sha256,issued_by,expires_at,
             request_id,purpose,scope,consent_version,consent_digest,v7_consent_id{restored_column})
             VALUES (:id,:a,:c,:r,:source,:ctx,:h,:o,:kind,:basis,:mid,:mv,:pv,:ph,:u,:expires,
                     :request,:purpose,:scope,:cv,:digest,:consent{restored_value})"""),
             {'id':aid,'a':call['assessment_id'],'c':call['confirmation_id'],'r':call['revision'],
              'source':authority['source_fingerprint'],'ctx':call['context_id'],'h':call['bcb_fingerprint'],
              'o':call['objective_id'],'kind':authority['objective_kind'],'basis':objective.measurement_basis,
              'mid':spec.get('measurement_id'),'mv':spec.get('measurement_version'),
              'pv':call['prompt_version'],'ph':call['prompt_sha256'],'u':str(actor_id),
              'expires':row['expires_at'],'request':str(uuid4()),'purpose':qg_authorization.QG_PURPOSE,
              'scope':qg_authorization.QG_SCOPE,'cv':CONTRACT,'digest':row['consent_digest'],
              'consent':str(consent_id),'restored':call.get('restored_decision_id')})
    return {'authorization_id':aid,'v7_consent_id':str(consent_id),'restored_decision_id':call.get('restored_decision_id')}
