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


def _authorization_root():
    from pathlib import Path
    return Path(__file__).resolve().parents[3]/'var'/'llm_campaign'/'confirmed_pool'


def pool_binding(pool: dict, binding: dict) -> dict:
    """The exact pool an AR execution speaks about.

    Revision, context packet and every question version, digested. A stored
    result is current only for the binding it was produced from, which is what
    lets an unchanged pool reuse its results and a changed one mark them
    outdated without guessing.
    """
    from sitewise.project1.contracts import digest
    versions = {str(q['candidate_id']): digest(q['v7_question']) for q in pool['questions']}
    return {'assessment_revision': binding['revision'],
            'context_digest': binding['context_packet_hash'],
            'question_count': len(versions),
            'question_versions': versions,
            'binding_digest': digest({'revision': binding['revision'],
                                      'context': binding['context_packet_hash'],
                                      'questions': sorted(versions.items())})}


def _read_evidence_rows(path):
    """The dispatcher's own attempt records, or an empty list.

    A corrupt line is skipped rather than raised: this read informs a *status*,
    and a status that cannot be produced is worse than one that omits a line the
    dispatcher would never have written.
    """
    import json
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return []
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def adaptive_execution_state(assessment_id, *, question_versions: dict,
                             context_digest, generation_scope_id=None,
                             request_prompt_sha256=None, assessment_revision=None,
                             now=None, root=None) -> dict:
    """Every authorization for this assessment, classified against one pool.

    This used to answer a single question — "is there a file?" — and gave the
    answer two meanings, so a granted consent and a running call were both
    ``in_flight``. That made recording consent report
    ``RD_ADAPTIVE_EXECUTION_IN_PROGRESS`` immediately, and only the one-hour
    expiry cleared it: the consent appeared to withdraw itself.

    Classification is delegated to
    :mod:`sitewise.services.routing_pool_authorization`, which reads the
    dispatcher's own evidence (``consumed``, the evidence row, the result
    artifact) rather than the artifact's existence. ``in_flight`` here therefore
    means only "an attempt was spent and has not been accounted for".
    """
    import json
    from datetime import datetime, timezone

    from sitewise.services import routing_pool_authorization as auth_state

    root = root if root is not None else _authorization_root()
    now = now or datetime.now(timezone.utc)
    if not root.is_dir():
        return auth_state.pool_execution_state([], assessment_id=assessment_id)

    records = []
    for path in sorted(root.glob('*.json')):
        name = path.name
        # ``.result.json`` and ``.evidence.provider.json`` are sidecars of an
        # authorization, not authorizations. Reading them as grants would invent
        # an owner decision that was never made.
        if name.endswith(('.result.json', '.lock')) or '.evidence' in name:
            continue
        try:
            authorization = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(authorization, dict):
            continue
        if str(authorization.get('assessment_id')) != str(assessment_id):
            continue
        stem = name.removesuffix('.json')
        result = None
        result_path = root / (stem + '.result.json')
        if result_path.exists():
            try:
                loaded = json.loads(result_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                loaded = None
            result = loaded if isinstance(loaded, dict) else None
        records.append(auth_state.classify_authorization(
            authorization_id=stem, authorization=authorization, result=result,
            evidence=_read_evidence_rows(root / (stem + '.evidence.jsonl')),
            now=now, question_versions=question_versions,
            context_digest=context_digest,
            request_prompt_sha256=request_prompt_sha256,
            assessment_revision=assessment_revision,
            generation_scope_id=generation_scope_id))
    # A stored result is evidence of an execution whether or not its grant
    # artifact survived. Retention, a cleaned directory or an older layout can
    # leave the ``.result.json`` on its own, and ignoring it made a completed
    # design report as "nothing has been executed" — the interface then offered
    # a fresh generation over work that already existed. The result is
    # classified with an empty grant, so no owner decision is invented: only the
    # result branch can match, and it reads its own scope and bindings.
    known = {record['authorization_id'] for record in records}
    for path in sorted(root.glob('*.result.json')):
        stem = path.name.removesuffix('.result.json')
        if not stem or stem in known:
            continue
        try:
            orphan = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(orphan, dict):
            continue
        if str(orphan.get('assessment_id')) != str(assessment_id):
            continue
        records.append(auth_state.classify_authorization(
            authorization_id=stem, authorization={}, result=orphan,
            evidence=(), now=now, question_versions=question_versions,
            context_digest=context_digest,
            request_prompt_sha256=request_prompt_sha256,
            assessment_revision=assessment_revision,
            generation_scope_id=generation_scope_id))
    return auth_state.pool_execution_state(records, assessment_id=assessment_id)


def generation_scope_id_for(engine, *, actor_id, assessment_id):
    """The active QG generation scope this adaptive work belongs to.

    Read from the same authoritative campaign history every question query uses,
    so an artifact and the pool it describes cannot disagree about which
    generation is current. ``None`` means no campaign history is recorded, and
    nothing is stamped or compared.
    """
    from sitewise.services.qg_generation_scope import active_generation
    from sitewise.services.qg_v7_generation import _bind
    with engine.connect() as conn:
        _bind(conn, actor_id)
        scope = active_generation(conn, actor_id=actor_id, assessment_id=assessment_id)
    return scope['scope_id'] if scope else None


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
    # ``RD_FRESH_EXECUTION_CONSENT_REQUIRED`` is appended below, once the
    # execution state is known. Appending it here made it unconditional, which
    # contradicted that state: an assessment whose Adaptive Design had already
    # completed still reported "fresh execution consent required", so the consent
    # form kept asking for a decision that could no longer change anything. The
    # owner saw a consent that appeared to withdraw itself — it was never
    # consumed, because it was never needed.
    # Existing executions are classified against this exact pool. A current
    # result means the pool already has valid routing dispositions; a spent
    # attempt means one call is unaccounted for. Both are reported, never guessed.
    #
    # The state codes are *not* appended here. This surface answers "is the pool
    # ready to be prepared", and an execution-scope fact stated here was being
    # read as a preparation blocker. ``execution_preview`` states them, where
    # the operation they actually gate is described.
    pool_binding_info=pool_binding(pool,binding)
    generation_scope=generation_scope_id_for(engine,actor_id=actor_id,
                                             assessment_id=assessment_id)
    # A stored result is bound to the AR packet it was produced from, so currency
    # is judged against that packet's fingerprint. The business-context hash in the
    # binding identifies the BCB, which is a different digest: comparing it
    # reported every valid result as outdated.
    execution_state=adaptive_execution_state(str(assessment_id),
        question_versions=pool_binding_info['question_versions'],
        context_digest=(adaptive_packet['canonical_context_digest'] if adaptive_packet
                        else pool_binding_info['context_digest']),
        generation_scope_id=generation_scope,
        request_prompt_sha256=(prompt.get('prompt_sha256') if prompt else None),
        assessment_revision=binding['revision'])
    # Now that the state is known, state the *next action* it implies. A fresh
    # consent is worth asking for only when recording one could actually lead to
    # a dispatch. ``can_dispatch`` is the classifier's answer to that question
    # and it is False for a completed, running or unaccounted execution — the
    # three cases where the owner has already decided, or where deciding again
    # would be unsafe. Stating the code unconditionally made a finished design
    # report "fresh execution consent required" forever, so the consent form
    # kept offering a decision that could no longer change anything.
    if execution_state.get('can_dispatch') and not execution_state.get('in_flight'):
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
        'pool_binding':pool_binding_info,
        'adaptive_execution_state':execution_state,
        # True only when this exact pool already has valid routing results. The
        # client uses it to keep existing review and adoption controls instead of
        # offering another generation.
        'reuse_existing_results':bool(execution_state['current']),
        'outdated_result_count':len(execution_state['outdated']),
        # Results from an earlier full regeneration are history, not stale
        # current work: a new generation has not started its Adaptive Design.
        'superseded_result_count':len(execution_state['superseded']),
        'generation_scope_id':generation_scope,
        # Recovery is offered only from a stored failure or unresolved outcome, and
        # names the path the evaluator already chose. It never dispatches.
        'recovery_required':any(row.get('recovery_required')
                                for row in execution_state['outdated']),
        'recovery_path':next((row.get('recovery_path') for row in execution_state['outdated']
                              if row.get('recovery_required')),None),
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
    prompt=result['prompt'];terms=consent.rd_pool_disclosure(endpoint=provider.ENDPOINT,model=provider.dispatch_model())
    context_digest=(prompt['context'].get('source_fingerprint')
                    if prompt and isinstance(prompt.get('context'),dict) else None)
    context_digest=context_digest or result.get('adaptive_context_digest')
    manifest={'owner_user_id':str(actor_id),'assessment_id':str(assessment_id),
        'assessment_revision':result['revision'],'confirmation_id':result['confirmation_id'],
        'context_digest':context_digest,
        # The exact pool this call speaks about, so a granted consent can never
        # be replayed for a different pool and a stored result can be judged
        # current or outdated without inference.
        'pool_binding_digest':(result.get('pool_binding') or {}).get('binding_digest'),
        'prompt_version':prompt['prompt_version'] if prompt else None,
        'request_prompt_sha256':prompt['prompt_sha256'] if prompt else None,
        'adaptive_application':bool(result.get('adaptive_application')),
        'packet_sha256':digest(prompt['context']) if prompt else None,
        'provider':terms['provider'],'endpoint':provider.ENDPOINT,'model':provider.dispatch_model(),
        'maximum_calls':1,'maximum_input_bytes':settings.ar_max_input_bytes,
        'maximum_output_tokens':(10000 if result.get('adaptive_application') else 8000),
        'timeout_seconds':(120 if result.get('adaptive_application') else 90),
        'automatic_retries':False,
        'entire_confirmed_pool':True,'question_count':result['confirmed_question_count'],
        'confirmed_pool_maximum':result['quantity_control']['maximum_confirmed_questions'],
        'disclosure':terms,'disclosure_digest':consent.consent_digest(terms),
        'cost_estimate':None,'spending_limit_enforced':False}
    from sitewise.services import routing_pool_authorization as auth_state
    blocked=[b for b in result['blockers'] if b!='RD_FRESH_EXECUTION_CONSENT_REQUIRED']
    execution_state=result.get('adaptive_execution_state') or {}
    consent_state=str(execution_state.get('consent_state')
                      or auth_state.CONSENT_REQUIRED)
    # The state, not the artifact, decides whether a *new* grant may be
    # recorded. ``RD_ADAPTIVE_RESULTS_ALREADY_CURRENT`` used to be appended from
    # ``reuse_existing_results`` while the rest of the state was ignored, so a
    # live consent and a running call both fell through to "ready".
    blocked.extend(auth_state.blocking_codes(execution_state))
    import json
    request_bytes=None
    if prompt:
        # Same serialization and structured response wrapper as TokenHarbor.
        messages=(prompt.get('messages') if isinstance(prompt,dict) else None) \
                 or result.get('prompt_messages')
        payload={'model':provider.dispatch_model(),'messages':messages,'temperature':0,
            'max_tokens':manifest['maximum_output_tokens'],'stream':False,
            'response_format':{'type':'json_schema',
            'json_schema':{'name':'RoutingDesignResponse','strict':True,'schema':prompt['response_schema']}}}
        request_bytes=len(json.dumps(payload).encode())
        if request_bytes>settings.ar_max_input_bytes:blocked.append('PROVIDER_INPUT_TOO_LARGE')
    if budget.status()['remaining']<=0: blocked.append('BUDGET_EXHAUSTED')
    # A new consent is the correct next action only when nothing is running and
    # nothing current already answers this pool. A recorded-but-unexecuted grant
    # is *not* "ready for consent" — it is ready to execute, which is a different
    # control and is reported by ``authorization`` below.
    ready_for_consent=bool(execution_state.get('can_dispatch')) and not blocked
    return {'manifest':manifest,'manifest_sha256':digest(manifest),'blockers':blocked,
        'serialized_request_bytes':request_bytes,
        'ready_for_consent':ready_for_consent,'execution_consent_required':True,
        # The pool verdict, stated in full so the interface can name the state it
        # is in rather than inferring one from a disabled control.
        'consent_state':consent_state,
        'execution_state':execution_state,
        'authorization':execution_state.get('authorization'),
        'renewal_required':bool(execution_state.get('renewal_required')),
        'renewal_reason':execution_state.get('renewal_reason'),
        'pool_binding':result.get('pool_binding')}


def _authorization_path(authorization_id):
    from pathlib import Path
    from uuid import UUID
    return (Path(__file__).resolve().parents[3]/'var'/'llm_campaign'/'confirmed_pool'/
            (str(UUID(str(authorization_id)))+'.json'))


def grant_execution(engine, *, actor_id,assessment_id,expected_revision,manifest_sha256,
                    granted,request_id):
    from sitewise.project1.budget import _exclusive
    # One lock for the whole consent decision of this assessment. The previous
    # lock was per request id, which serialised a retry of the *same* request
    # and nothing else: two concurrent grants with different request ids each
    # passed the single-active check and wrote a live authorization, so one
    # dispatch could end up holding two single-use permissions.
    with _exclusive(_authorization_root()/f'{assessment_id}.consent'):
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
    m=preview['manifest']
    # A repeated consent for a grant that is still live is the *same* decision,
    # not a second one. Returning the existing authorization keeps the
    # single-use rule intact — the owner ends up with exactly one grant either
    # way — and it is what makes a double submit, a second tab or a retried POST
    # safe. Without this the second request would be refused as "not ready",
    # which reads to the owner as their consent having been withdrawn.
    live=(preview.get('execution_state') or {}).get('authorization')
    if live and live.get('manifest_sha256')==manifest_sha256:
        return {'authorization_id':str(live['authorization_id']),
                'already_recorded':True,'recovered':True,
                'expires_at':live.get('expires_at'),
                'expires_in_seconds':live.get('seconds_remaining')}
    if not preview['ready_for_consent']: raise WorkflowHeld('RD_POOL_NOT_READY_FOR_CONSENT')
    if preview['manifest_sha256']!=manifest_sha256: raise WorkflowHeld('RD_POOL_CONSENT_MANIFEST_CHANGED')
    ident=uuid5(UUID(str(assessment_id)),str(actor_id)+':'+str(request_id))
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
    # The packet is built before the duplicate check on purpose: the currency of a
    # stored result is judged against the identity the call is bound to, which is
    # the AR packet's own source fingerprint, not the business-context hash. Those
    # are different digests, and comparing the wrong one reported every valid
    # result as outdated and offered a redundant second cloud call.
    adaptive_packet=None
    if adaptive:
        from sitewise.services.adaptive_full_pool_ar import (
            build_application_context, build_application_full_pool_prompt,
        )
        context,_=build_application_context(pool)
        adaptive_packet=build_application_full_pool_prompt(pool, strict_dependencies=True)
        # The adaptive packet keeps its provider messages beside the body, but the
        # dispatcher's contract is one prompt body that carries them: the request
        # digest is taken over the exact messages sent, so a body without them is
        # not dispatchable. Composing them here keeps the packet's own digest
        # (which covers the semantic body only) unchanged.
        prompt={**adaptive_packet['prompt_body'],'messages':adaptive_packet['messages']}
    else:
        context=build_confirmed_pool_context(pool);prompt=build_prompt(context)
    # Backend duplicate-dispatch protection. A client can retry a request, a
    # browser can reopen a tab, and a queue can redeliver; none of those may
    # become a second cloud call for a pool that already has valid results, or a
    # second concurrent call for the same pool.
    binding_info=pool_binding(pool,binding)
    generation_scope=generation_scope_id_for(engine,actor_id=actor_id,
                                             assessment_id=assessment_id)
    state=adaptive_execution_state(str(assessment_id),
        question_versions=binding_info['question_versions'],
        context_digest=(adaptive_packet['canonical_context_digest'] if adaptive_packet
                        else binding_info['context_digest']),
        generation_scope_id=generation_scope,
        request_prompt_sha256=prompt.get('prompt_sha256'),
        assessment_revision=binding['revision'])
    current_id=state['current_authorization_id']
    if current_id and current_id != str(authorization_id):
        raise WorkflowHeld('RD_ADAPTIVE_RESULTS_ALREADY_CURRENT')
    if any(row['authorization_id'] != str(authorization_id) for row in state['in_flight']):
        raise WorkflowHeld('RD_ADAPTIVE_EXECUTION_IN_PROGRESS')
    # Name the refusal this grant has actually earned before reaching the
    # dispatcher, which would report the same thing as a lower-level mismatch.
    # The distinction matters to the owner: "expired" invites a renewal, while
    # "outcome unknown" forbids one until the earlier call is reconciled.
    from sitewise.services import routing_pool_authorization as auth_state
    record=next((r for r in (state.get('authorizations') or [])
                 if str(r.get('authorization_id'))==str(authorization_id)),None)
    if record is None:
        raise WorkflowHeld('RD_POOL_AUTHORIZATION_NOT_FOUND')
    if record['state'] in (auth_state.PROCESSING,auth_state.UNKNOWN_OUTCOME):
        raise WorkflowHeld('RD_ADAPTIVE_EXECUTION_IN_PROGRESS')
    if record['state'] in (auth_state.EXPIRED,auth_state.OUTDATED,auth_state.REVOKED):
        raise WorkflowHeld(record.get('reason') or 'RD_POOL_AUTHORIZATION_EXPIRED')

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
        'pool_binding_digest':binding_info['binding_digest'],
        # Which QG generation this result belongs to. A later full regeneration
        # opens a new scope, so this result becomes history rather than a stale
        # current artifact.
        'generation_scope_id':generation_scope,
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


def authorization_recovery(engine, *, actor_id, assessment_id, expected_revision=None):
    """The grant this owner may still execute, or the reason there is none.

    Read-only and provider-free. It rebuilds the pool so the answer is bound to
    the pool the owner is looking at: a grant that no longer describes the
    current questions, prompt or context is reported OUTDATED rather than handed
    back as executable.

    This is what makes a recorded consent survive a page reload, a stage change,
    a notifier re-initialisation and a backend restart. The browser is not the
    record — the artifact and the dispatcher's own evidence are — so a client
    that lost its in-memory handle can ask again and be given the same grant.
    """
    from sitewise.services import routing_pool_authorization as auth_state
    result=prepare(engine,actor_id=actor_id,assessment_id=assessment_id,
                   expected_revision=expected_revision)
    state=result.get('adaptive_execution_state') or {}
    return auth_state.recovery_payload(state,assessment_id=assessment_id,
        assessment_revision=result.get('revision'))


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
