"""Read-only integration of the authoritative pool with AR and chart metadata."""
from sitewise.project1.contracts import WorkflowHeld
from sitewise.db.m2_session import m2_session_for,get_m2_engine
from sitewise.project1.qg_v7_input import load_confirmed_context
from sitewise.services import confirmed_question_pool
from sitewise.project1.routing_design_context import build_confirmed_pool_context
from sitewise.project1.routing_design_prompt import build_prompt
from sitewise.project1.chart_question_source import source_from_confirmed_question


def _adaptive_application_enabled() -> bool:
    """Whether the maintained adaptive full-pool AR path is active.

    The same switch activates adaptive-aware QG, so a deployment cannot run a
    half-adaptive workflow.
    """
    from sitewise.core.config import settings
    return bool(getattr(settings, 'adaptive_qg_enabled', False))


def prepare(engine, *, actor_id,assessment_id,expected_revision=None):
    binding=load_confirmed_context(engine,actor_id=actor_id,assessment_id=assessment_id)
    if expected_revision is not None and int(expected_revision)!=int(binding['revision']):
        raise WorkflowHeld('RD_CURRENT_REVISION_REQUIRED')
    with m2_session_for(actor_id) as session:
        pool=confirmed_question_pool.build(session=session,actor_id=actor_id,assessment_id=assessment_id,
            revision=binding['revision'],confirmation_id=binding['confirmation_id'])
    questions=pool['questions'];blocked=[]
    prompt=None;context=None;charts=[]
    adaptive_packet=None
    adaptive=_adaptive_application_enabled()
    if questions:
        if adaptive:
            from sitewise.services.adaptive_full_pool_ar import (
                build_application_context, build_application_full_pool_prompt,
            )
            context,_=build_application_context(pool)
            adaptive_packet=build_application_full_pool_prompt(
                pool, strict_dependencies=True)
            prompt=adaptive_packet['prompt_body']
        else:
            context=build_confirmed_pool_context(pool)
            prompt=build_prompt(context)
        for q in questions:
            source=source_from_confirmed_question(q)
            charts.append({'question_id':source.question_id,'question_version':source.question['version'],
                'objective_id':q['objective_id'],'title':source.question['stem'],
                'construct_id':source.question['construct'],'research_objective':q['objective_id'],
                'report_sections':[],'instrument_gate':source.gate,
                'permitted_claim':source.question['measurement_specification'].get('interpretation',''),
                'prohibited_inference':'No demand, viability or prediction claim. Draft measurement authority is not reporting authority.',
                'coverage_limitation':'Question-version evidence only; no objective-level aggregation is inferred.',
                'denominator':None,'explanation':None,
                'response_kind':source.question['type'],'response_format':source.question['response_format'],
                'question_purpose':source.question['question_purpose'],'chart_supported':source.supported,
                'state':'NOT_MEASURED','snapshot':None,'spec':None,
                'admission':{'status':'HELD','real_reportable':False},
                'reason_code':'EE01_AUTHORIZED_QUESTION_VERSION_SNAPSHOT_REQUIRED'})
    from sitewise.project1.routing_design_prompt import is_registered,POOL_PROMPT_KEY,POOL_PROMPT_VERSION
    from sitewise.services.confirmed_question_pool import (
        CONFIRMED_POOL_QUANTITY_POLICY, MAX_CONFIRMED_QUESTIONS,
    )
    if adaptive:
        from sitewise.project1.prompts import PROMPTS
        from sitewise.services.adaptive_full_pool_ar import INDEPENDENT_PROMPT_VERSION
        # One version string never covers two prompt bodies, so the no-fact
        # contract is registered and selected separately.
        registration_key=('ADAPTIVE_APPLICATION_POOL_INDEPENDENT'
                          if prompt and prompt.get('prompt_version')==INDEPENDENT_PROMPT_VERSION
                          else 'ADAPTIVE_APPLICATION_POOL')
        registered=(registration_key in PROMPTS and bool(prompt)
                    and PROMPTS[registration_key].version==prompt['prompt_version'])
    else:
        registration_key=POOL_PROMPT_KEY
        registered=is_registered(POOL_PROMPT_KEY)
    if not registered: blocked.append('RD_CONFIRMED_POOL_PROMPT_NOT_REGISTERED_FOR_DISPATCH')
    if not questions: blocked.append('RD_CONFIRMED_POOL_EMPTY')
    blocked.append('RD_FRESH_EXECUTION_CONSENT_REQUIRED')
    return {'contract_version':'routing-pool-integration/1','assessment_id':str(assessment_id),
        'revision':binding['revision'],'confirmation_id':binding['confirmation_id'],
        'context_packet_hash':binding['context_packet_hash'],'confirmed_question_count':len(questions),
        'configuration_targets':{str(n):{
            'ready':len(questions)>=n and len(questions)<=MAX_CONFIRMED_QUESTIONS,
            'available':len(questions),
            'target_kind':'SELECTION_TARGET_NOT_A_MAXIMUM',
            'pool_policy':'ENTIRE_POOL_NO_SILENT_TRUNCATION',
            'owner_maximum':MAX_CONFIRMED_QUESTIONS} for n in (10,15,20)},
        'quantity_control':{
            'maximum_confirmed_questions':MAX_CONFIRMED_QUESTIONS,
            'policy':CONFIRMED_POOL_QUANTITY_POLICY,
            'enforced_before_adaptive_processing':True,
            'respondent_time_budget':False},
        'context':context.as_dict() if context else None,'prompt':prompt,
        'prompt_registration':{
            'key':registration_key,
            'version':prompt['prompt_version'] if prompt else
                      (POOL_PROMPT_VERSION if not adaptive else None),
            'registered':registered},
        'adaptive_application':adaptive,
        'adaptive_prompt_sha256':adaptive_packet['prompt_sha256'] if adaptive_packet else None,
        # The adaptive packet keeps its provider messages beside the body so the
        # preview can serialise the exact request. The legacy prompt already
        # carries them inside the prompt dict.
        'prompt_messages':(adaptive_packet['messages'] if adaptive_packet else
                           (prompt.get('messages') if isinstance(prompt,dict) else None)),
        'adaptive_context_digest':(adaptive_packet['canonical_context_digest']
                                   if adaptive_packet else None),
        'derived_fact_count':len(adaptive_packet['derived_facts']) if adaptive_packet else 0,
        'dynamic_question_charts':charts,
        'measurement_linkages':segment_interest_linkage(questions),
        'excluded_question_count':len(pool.get('excluded',[]))+len(pool.get('v7_excluded',[])),
        'blockers':blocked,'ready_for_cloud_dispatch':False,'adoption_is_automatic':False,
        'fielding_authorized':False}


def segment_interest_linkage(questions):
    """Question-version linkage only; never infer verified segment membership."""
    o6=[q for q in questions if q.get('objective_id')=='O06']
    # Roles are the reviewed purposes of exact confirmed versions, not a
    # historical fixture's OFFICE_WORKER/VISITOR code vocabulary.
    support=[q for q in o6 if q.get('question_purpose')=='EXPLORATION']
    interest=[q for q in o6 if q.get('question_purpose')=='VALIDATION']
    if len(support)!=1 or len(interest)!=1:
        return {'O06':{'state':'QUESTION_LINKAGE_PENDING','support_question_count':len(support),
            'interest_question_count':len(interest),'verified_segment_claim_authorized':False}}
    from sitewise.project1.contracts import digest
    from sitewise.core.config import settings
    return {'O06':{'state':'QUESTION_VERSIONS_LINKED_EVIDENCE_PENDING',
        'identification_question':{'id':support[0]['candidate_id'],'version':digest(support[0]['v7_question'])},
        'interest_question':{'id':interest[0]['candidate_id'],'version':digest(interest[0]['v7_question'])},
        'join_scope':'SAME_PINNED_RESPONDENT_SESSION','membership_basis':'SELF_REPORTED',
        'nonresponse_code':next(iter((support[0]['v7_question'].get('measurement_rules') or {}).get('non_substantive_codes',[])),None),
        'overlap_code':('BOTH' if any(o['code']=='BOTH' for o in support[0]['v7_question'].get('options',[])) else None),
        'overlap_policy':'Use the exact reviewed membership codebook; no external membership inference.',
        'verified_segment_claim_authorized':False,'measurements_authorized':False}}


class ConfirmedPoolDisclosure:
    """Real-data counterpart of the existing synthetic RD disclosure port.

    Re-reads the owner-bound authority on dispatch; caller-provided question JSON
    and historical synthetic consent cannot establish a confirmed questionnaire.
    """
    def __init__(self,authorization,owner_id,context_digest):
        self.authorization,self.owner_id,self.context_digest=authorization,str(owner_id),context_digest

    def require_current(self,stage,packet,endpoint,model):
        from sitewise.project1.ai_processing_consent import verify_rd_pool_consent
        from sitewise.project1.contracts import digest
        from datetime import datetime,timezone
        auth=self.authorization
        verify_rd_pool_consent(auth.get('consent'),endpoint=endpoint,model=model,owner_id=self.owner_id)
        if stage!='ROUTING_DESIGN' or str(auth.get('actor_id'))!=self.owner_id:
            raise WorkflowHeld('RD_POOL_OWNER_MISMATCH')
        try: expiry=datetime.fromisoformat(auth['expires_at'])
        except (KeyError,TypeError,ValueError): raise WorkflowHeld('RD_POOL_EXPIRY_REQUIRED') from None
        if expiry.tzinfo is None or expiry<=datetime.now(timezone.utc):
            raise WorkflowHeld('RD_POOL_AUTHORIZATION_EXPIRED')
        current=prepare(get_m2_engine(),actor_id=self.owner_id,
            assessment_id=auth['assessment_id'],expected_revision=auth['assessment_revision'])
        if not current['confirmed_question_count'] or not current['prompt']:
            raise WorkflowHeld('RD_CONFIRMED_POOL_EMPTY')
        if (packet!=current['prompt']['context'] or packet.get('source_fingerprint')!=self.context_digest
            or current['prompt']['prompt_sha256']!=auth.get('request_prompt_sha256')):
            raise WorkflowHeld('RD_POOL_CURRENT_BINDING_MISMATCH')
        if digest(packet)!=auth.get('packet_sha256'):
            raise WorkflowHeld('RD_POOL_PACKET_MISMATCH')


def execution_preview(engine, *, actor_id,assessment_id,expected_revision):
    """Prepare one bounded call; no consent or attempt is created here."""
    from sitewise.project1 import ai_processing_consent as consent,provider,budget
    from sitewise.core.config import settings
    from sitewise.project1.contracts import digest
    result=prepare(engine,actor_id=actor_id,assessment_id=assessment_id,expected_revision=expected_revision)
    prompt=result['prompt'];terms=consent.rd_pool_disclosure(endpoint=provider.ENDPOINT,model=provider.MODEL)
    context_digest=(prompt['context'].get('source_fingerprint')
                    if prompt and isinstance(prompt.get('context'),dict) else None)
    context_digest=context_digest or result.get('adaptive_context_digest')
    manifest={'owner_user_id':str(actor_id),'assessment_id':str(assessment_id),
        'assessment_revision':result['revision'],'confirmation_id':result['confirmation_id'],
        'context_digest':context_digest,
        'prompt_version':prompt['prompt_version'] if prompt else None,
        'request_prompt_sha256':prompt['prompt_sha256'] if prompt else None,
        'adaptive_application':bool(result.get('adaptive_application')),
        'packet_sha256':digest(prompt['context']) if prompt else None,
        'provider':terms['provider'],'endpoint':provider.ENDPOINT,'model':provider.MODEL,
        'maximum_calls':1,'maximum_input_bytes':settings.ar_max_input_bytes,
        'maximum_output_tokens':(10000 if result.get('adaptive_application') else 8000),
        'timeout_seconds':(120 if result.get('adaptive_application') else 90),
        'automatic_retries':False,
        'entire_confirmed_pool':True,'question_count':result['confirmed_question_count'],
        'confirmed_pool_maximum':result['quantity_control']['maximum_confirmed_questions'],
        'disclosure':terms,'disclosure_digest':consent.consent_digest(terms),
        'cost_estimate':None,'spending_limit_enforced':False}
    blocked=[b for b in result['blockers'] if b!='RD_FRESH_EXECUTION_CONSENT_REQUIRED']
    import json
    request_bytes=None
    if prompt:
        # Same serialization and structured response wrapper as TokenHarbor.
        messages=(prompt.get('messages') if isinstance(prompt,dict) else None) \
                 or result.get('prompt_messages')
        payload={'model':provider.MODEL,'messages':messages,'temperature':0,
            'max_tokens':manifest['maximum_output_tokens'],'stream':False,
            'response_format':{'type':'json_schema',
            'json_schema':{'name':'RoutingDesignResponse','strict':True,'schema':prompt['response_schema']}}}
        request_bytes=len(json.dumps(payload).encode())
        if request_bytes>settings.ar_max_input_bytes:blocked.append('PROVIDER_INPUT_TOO_LARGE')
    if budget.status()['remaining']<=0: blocked.append('BUDGET_EXHAUSTED')
    return {'manifest':manifest,'manifest_sha256':digest(manifest),'blockers':blocked,
        'serialized_request_bytes':request_bytes,
        'ready_for_consent':not blocked,'execution_consent_required':True}


def _authorization_path(authorization_id):
    from pathlib import Path
    from uuid import UUID
    return (Path(__file__).resolve().parents[3]/'var'/'llm_campaign'/'confirmed_pool'/
            (str(UUID(str(authorization_id)))+'.json'))


def grant_execution(engine, *, actor_id,assessment_id,expected_revision,manifest_sha256,
                    granted,request_id):
    from sitewise.project1.budget import _exclusive
    from uuid import UUID,uuid5
    ident=uuid5(UUID(str(assessment_id)),str(actor_id)+':'+str(request_id))
    with _exclusive(_authorization_path(ident)):
        return _grant_execution(engine,actor_id=actor_id,assessment_id=assessment_id,
            expected_revision=expected_revision,manifest_sha256=manifest_sha256,
            granted=granted,request_id=request_id)


def _grant_execution(engine, *, actor_id,assessment_id,expected_revision,manifest_sha256,
                     granted,request_id):
    """Existing file-artifact mechanism, bound to a fresh owner consent manifest."""
    from datetime import datetime,timedelta,timezone
    from uuid import UUID,uuid5
    from sitewise.project1 import ai_processing_consent as consent,routing_design_cloud as cloud
    from sitewise.project1.prompts import PROMPTS
    from sitewise.project1.contracts import digest
    preview=execution_preview(engine,actor_id=actor_id,assessment_id=assessment_id,expected_revision=expected_revision)
    if granted is not True: raise WorkflowHeld('AI_PROCESSING_RD_POOL_CONSENT_REQUIRED')
    if not preview['ready_for_consent']: raise WorkflowHeld('RD_POOL_NOT_READY_FOR_CONSENT')
    if preview['manifest_sha256']!=manifest_sha256: raise WorkflowHeld('RD_POOL_CONSENT_MANIFEST_CHANGED')
    m=preview['manifest'];ident=uuid5(UUID(str(assessment_id)),str(actor_id)+':'+str(request_id))
    path=_authorization_path(ident)
    if path.exists():
        existing=cloud.load_authorization(path)
        if existing.get('manifest_sha256')!=manifest_sha256: raise WorkflowHeld('RD_POOL_CONSENT_IDEMPOTENCY_CONFLICT')
        return {'authorization_id':str(ident),'already_recorded':True}
    prompt_key=('ADAPTIVE_APPLICATION_POOL' if m.get('adaptive_application')
                else 'ROUTING_DESIGN_POOL')
    prompt=PROMPTS[prompt_key];now=datetime.now(timezone.utc)
    block=consent.build_rd_pool_consent(granted=granted,endpoint=m['endpoint'],model=m['model'],
        owner_id=actor_id,disclosure_digest=m['disclosure_digest'])
    auth={'purpose':consent.RD_POOL_PURPOSE,'authorized_by':str(actor_id),'actor_id':str(actor_id),
        'adaptive_application':bool(m.get('adaptive_application')),
        'consent_owner_id':str(actor_id),'operator_receipt':'Owner explicit confirmed-pool consent '+str(request_id),
        'issued_at':now.isoformat(),'expires_at':(now+timedelta(hours=1)).isoformat(),
        'max_attempts':1,'prompt_version':prompt.version,'prompt_fingerprint':prompt.fingerprint,
        'model':m['model'],'endpoint':m['endpoint'],'consent':block,
        'calls':{str(ident):{'context_digest':m['context_digest'],'consumed':False}},
        'assessment_id':str(assessment_id),'assessment_revision':expected_revision,
        'request_prompt_sha256':m['request_prompt_sha256'],'packet_sha256':m['packet_sha256'],
        'max_tokens':m['maximum_output_tokens'],'timeout_seconds':m['timeout_seconds'],
        'maximum_input_bytes':m['maximum_input_bytes'],
        'manifest_sha256':manifest_sha256}
    # The budget reservation is durable and single-use even across dispatchers.
    cloud.save_authorization(auth,path)
    return {'authorization_id':str(ident),'already_recorded':False,'expires_at':auth['expires_at']}


def execute(engine, *, actor_id,assessment_id,authorization_id):
    from sitewise.project1.budget import _exclusive
    # Serialize the current-consent read, spend and dispatch for this one grant.
    # The shared budget reservation is idempotent, not a socket replay guard.
    with _exclusive(_authorization_path(authorization_id)):
        return _execute(engine,actor_id=actor_id,assessment_id=assessment_id,
            authorization_id=authorization_id)


def _execute(engine, *, actor_id,assessment_id,authorization_id):
    from sitewise.project1 import routing_design_cloud as cloud
    from sitewise.project1.routing_design_context import build_confirmed_pool_context
    path=_authorization_path(authorization_id);auth=cloud.load_authorization(path)
    if auth.get('actor_id')!=str(actor_id) or auth.get('assessment_id')!=str(assessment_id):
        raise WorkflowHeld('RD_POOL_AUTHORIZATION_NOT_FOUND')
    # Build from authoritative records again, never from the HTTP body.
    binding=load_confirmed_context(engine,actor_id=actor_id,assessment_id=assessment_id)
    with m2_session_for(actor_id) as session:
        pool=confirmed_question_pool.build(session=session,actor_id=actor_id,assessment_id=assessment_id,
            revision=binding['revision'],confirmation_id=binding['confirmation_id'])
    adaptive=_adaptive_application_enabled()
    if bool(auth.get('adaptive_application')) != adaptive:
        raise WorkflowHeld('RD_POOL_ADAPTIVE_MODE_MISMATCH')
    adaptive_packet=None
    if adaptive:
        from sitewise.services.adaptive_full_pool_ar import (
            build_application_context, build_application_full_pool_prompt,
        )
        context,_=build_application_context(pool)
        adaptive_packet=build_application_full_pool_prompt(pool, strict_dependencies=True)
        prompt=adaptive_packet['prompt_body']
    else:
        context=build_confirmed_pool_context(pool);prompt=build_prompt(context)
    dispatcher=cloud.RoutingDesignDispatcher(authorization=auth,owner_id=str(actor_id),authorization_path=path,
        evidence_path=path.with_suffix('.evidence.jsonl'))
    record=dispatcher.dispatch(str(authorization_id),context=context,prompt_body=prompt,
        prompt_body_matches=((lambda body: body==prompt) if adaptive else None))
    from sitewise.project1.routing_design_contract import validate_design_candidate
    from sitewise.project1.routing_design_engine import compile_confirmed_pool_design,transition_digest,TransitionRefused
    from dataclasses import asdict
    accepted={v['candidate_id'] for v in record.get('structural_validation',[]) if v['outcome']=='ACCEPTED'}
    candidates=[]
    for kind,key in [('PROPOSE','proposals'),('ABSTAIN_NEEDS_REVIEW','abstentions')]:
        for raw in (record.get('parsed_response') or {}).get(key,[]):
            if raw.get('candidate_id') in accepted:
                candidates.append(validate_design_candidate(raw,context,kind))
    try:
        design=compile_confirmed_pool_design(context,candidates,revision=binding['revision'])
        record['transition_design']={'validation':'VALID','design':asdict(design),
            'design_digest':transition_digest(design),'adopted':False}
    except TransitionRefused as exc:
        record['transition_design']={'validation':'HELD','reason_code':str(exc),'adopted':False}
    versions={q.question_id:{'question_version':q.question_version,'objective_id':q.objective_ids[0]}
              for q in context.questions}
    result={**record,'assessment_id':str(assessment_id),'assessment_revision':binding['revision'],
        'business_context_id':binding['context_id'],'question_bindings':versions,
        'policy_adopted':False,'fielding_authorized':False,
        'adaptive_application':adaptive}
    if adaptive_packet is not None:
        from sitewise.services.adaptive_full_pool_ar import evaluate_application_full_pool_ar
        result.update({
            'application_prompt_version':adaptive_packet['prompt_version'],
            'application_prompt_sha256':adaptive_packet['prompt_sha256'],
            'derived_fact_count':len(adaptive_packet['derived_facts']),
            'adaptive_evaluation':evaluate_application_full_pool_ar(adaptive_packet,record),
        })
    import json
    path.with_suffix('.result.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    return result


def execution_readback(*,actor_id,assessment_id,authorization_id):
    """Recovery/readback never dispatches a provider request."""
    import json
    from sitewise.project1.routing_design_cloud import load_authorization
    path=_authorization_path(authorization_id);auth=load_authorization(path)
    if auth.get('actor_id')!=str(actor_id) or auth.get('assessment_id')!=str(assessment_id):
        raise WorkflowHeld('RD_POOL_AUTHORIZATION_NOT_FOUND')
    result_path=path.with_suffix('.result.json')
    if not result_path.exists(): raise WorkflowHeld('RD_POOL_EXECUTION_RESULT_NOT_AVAILABLE')
    result=json.loads(result_path.read_text(encoding='utf-8'))
    if (result.get('assessment_id')!=str(assessment_id) or result.get('authorized_by')!=str(actor_id)
        or result.get('prompt_sha256')!=auth.get('request_prompt_sha256')):
        raise WorkflowHeld('RD_POOL_RESULT_BINDING_MISMATCH')
    return result
