"""Resolve reviewed routing dispositions into an immutable release policy bundle.

Independent-question confirmation is a distinct owner event, never adoption of
an unresolved abstention or a fabricated conditional rule.
"""
import json
from dataclasses import asdict
from sqlalchemy import text
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1 import routing_design_store as store
from sitewise.project1.routing_design_context import build_confirmed_pool_context
from sitewise.project1.routing_design_contract import validate_design_candidate
from sitewise.project1.routing_design_engine import compile_confirmed_pool_design,transition_digest,TransitionRefused


def _pool(engine,actor_id,assessment_id,expected_revision,*,allow_empty=False):
    from sitewise.project1.qg_v7_input import load_confirmed_context
    from sitewise.db.m2_session import m2_session_for
    from sitewise.services.confirmed_question_pool import build
    binding=load_confirmed_context(engine,actor_id=actor_id,assessment_id=assessment_id)
    if binding['revision']!=expected_revision:raise WorkflowHeld('RD_CURRENT_REVISION_REQUIRED')
    with m2_session_for(actor_id) as session:
        pool=build(session=session,actor_id=actor_id,assessment_id=assessment_id,
            revision=expected_revision,confirmation_id=binding['confirmation_id'])
    if allow_empty and not pool['questions']:return None,pool
    # The context must be the one the dispatch was bound to. In adaptive mode that
    # is the context the packet is built from, whose fact map is the derived facts
    # rather than the raw option-code facts; the legacy context has a different
    # digest, so every candidate recorded by an adaptive run compared as stale and
    # no disposition could be recorded at all.
    from sitewise.services.routing_pool_integration import _adaptive_application_enabled
    if _adaptive_application_enabled():
        from sitewise.services.adaptive_full_pool_ar import application_pool_context
        context,_facts=application_pool_context(pool)
        return context,pool
    return build_confirmed_pool_context(pool),pool


def confirm_independent(session,engine,*,actor_id,assessment_id,candidate_id,expected_revision,receipt):
    if not isinstance(receipt,str) or not 8<=len(receipt.strip())<=200:
        raise WorkflowHeld('RD_ADOPTION_RECEIPT_REQUIRED')
    context,_=_pool(engine,actor_id,assessment_id,expected_revision)
    row=session.execute(text('SELECT * FROM project1.routing_design_candidates WHERE id=:id AND assessment_id=:a FOR UPDATE'),
        {'id':str(candidate_id),'a':str(assessment_id)}).mappings().one_or_none()
    if not row:raise WorkflowHeld('RD_CANDIDATE_NOT_FOUND')
    payload=row['payload']
    if (row['status']!='UNDER_REVIEW' or row['decision']!='ABSTAIN_NEEDS_REVIEW'
        or payload.get('abstention_code')!='INDEPENDENT_QUESTION'
        or row['context_digest']!=context.digest()):
        raise WorkflowHeld('RD_INDEPENDENCE_CONFIRMATION_NOT_ELIGIBLE')
    q=next((q for q in context.questions if q.question_id==row['question_id']),None)
    if not q or row['question_version']!=q.question_version:
        raise WorkflowHeld('RD_BINDING_CONFIRMED_POOL_STALE')
    validate_design_candidate(payload,context,'ABSTAIN_NEEDS_REVIEW')
    detail={'independent_question_confirmed':True,'context_digest':context.digest(),
        'question_id':q.question_id,'question_version':q.question_version,
        'authority_scope':'QUESTION_APPLIES_WITHOUT_RESPONSE_DEPENDENCY','fielding_authorized':False}
    ident=session.execute(text('INSERT INTO project1.routing_design_events(candidate_id,from_status,to_status,actor,receipt,detail) VALUES(:id,\'UNDER_REVIEW\',\'UNDER_REVIEW\',:actor,:receipt,CAST(:detail AS jsonb)) RETURNING id'),
        {'id':str(candidate_id),'actor':'user:'+str(actor_id),'receipt':receipt.strip(),'detail':json.dumps(detail)}).scalar_one()
    return {'confirmation_event_id':str(ident),'question_id':q.question_id,'independent_confirmed':True,
        'candidate_status':'UNDER_REVIEW','conditional_rule_created':False,'fielding_authorized':False}


def assemble(session,engine,*,actor_id,assessment_id,expected_revision,include_execution_policy=True):
    context,pool=_pool(engine,actor_id,assessment_id,expected_revision,allow_empty=True)
    if context is None:
        # An empty confirmed pool is an expected intermediate state on the way to
        # a policy, not a conflicting operation, so it is reported the same way
        # every other "not yet" answer is: ``ready: false`` with a named
        # requirement. HTTP 409 stays reserved for a revision or a binding that
        # is genuinely wrong (``RD_CURRENT_REVISION_REQUIRED`` above).
        #
        # Before this, the empty pool was not handled here at all. It travelled
        # into the AR prompt-context builder, whose ``_assert_pool`` raised
        # ``AR_APPLICATION_CONFIRMED_POOL_EMPTY`` -- so a read-only status poll
        # of an assessment that had simply not confirmed its questions yet
        # answered 409 on every refresh. The frontend already has copy for
        # ``RD_CONFIRMED_POOL_EMPTY`` ("No confirmed question pool" → confirm a
        # selection in Section 1), which is the status the owner needed.
        return {'ready':False,
                'blockers':[{'question_id':None,'reason':'RD_CONFIRMED_POOL_EMPTY',
                             'available':0}],
                'bundle':None}
    rows=session.execute(text('SELECT * FROM project1.routing_design_candidates WHERE assessment_id=:a AND context_digest=:ctx ORDER BY created_at,id'),
        {'a':str(assessment_id),'ctx':context.digest()}).mappings().all()
    selected={};authority_ids=[];blockers=[]
    for q in context.questions:
        eligible=[]
        for row in rows:
            if row['question_id']!=q.question_id or row['question_version']!=q.question_version:continue
            if row['decision']=='PROPOSE' and row['status']=='ADOPTED':
                rules=session.execute(text('SELECT * FROM project1.routing_design_rules WHERE candidate_id=:c AND status=\'ACTIVE\' AND is_test_only=false'),{'c':row['id']}).mappings().all()
                if len(rules)!=1:continue
                rule=rules[0]
                binding={k:(str(rule[k]) if k=='assessment_id' else rule[k]) for k in
                    ('assessment_id','assessment_revision','business_context_id','objective_id','question_id','question_version')}
                expected=store.binding_fingerprint(conditions=rule['conditions'],operator=rule['logical_operator'],
                    effects=row['payload'].get('routing_effects') or [],binding=binding,
                    stimulus_versions=rule.get('stimulus_versions') or {})
                if expected!=rule['binding_fingerprint'] or rule['assessment_revision']!=expected_revision:continue
                eligible.append((row,str(rule['id'])))
            elif row['decision']=='ABSTAIN_NEEDS_REVIEW' and row['status']=='UNDER_REVIEW' and row['payload'].get('abstention_code')=='INDEPENDENT_QUESTION':
                event=session.execute(text('SELECT id,detail FROM project1.routing_design_events WHERE candidate_id=:c AND actor=:actor AND detail->>\'independent_question_confirmed\'=\'true\' ORDER BY id DESC LIMIT 1'),
                    {'c':row['id'],'actor':'user:'+str(actor_id)}).mappings().one_or_none()
                if event and event['detail'].get('context_digest')==context.digest() and event['detail'].get('question_version')==q.question_version:
                    eligible.append((row,str(event['id'])))
        if len(eligible)!=1:
            blockers.append({'question_id':q.question_id,'reason':'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED','available':len(eligible)})
        else:
            row,authority=eligible[0];selected[q.question_id]=validate_design_candidate(row['payload'],context,row['decision']);authority_ids.append(authority)
    if blockers:return {'ready':False,'blockers':blockers,'bundle':None}
    adopted=(_adopted_execution_policy(session,context,actor_id,assessment_id,expected_revision,
        engine=engine,routing_adoption_ids=authority_ids) if include_execution_policy else None)
    try:design=compile_confirmed_pool_design(context,list(selected.values()),revision=expected_revision,
        ready_set_policy=adopted['policy'] if adopted else None,
        terminal_policies=adopted['compiled_terminal_policies'] if adopted else ())
    except TransitionRefused as exc:raise WorkflowHeld(str(exc)) from None
    return {'ready':True,'blockers':[],'bundle':{'design':asdict(design),'design_digest':transition_digest(design),
        'context_digest':context.digest(),'question_versions':{q.question_id:q.question_version for q in context.questions},
        'adoption_ids':authority_ids,'pool_confirmation_id':pool['confirmation_id'],
        'fielding_authorized':False,
        **({'execution_policy_adoption_id':adopted['event_id'],
            'evidence_catalogue_adoption_ids':adopted['catalogue_ids'],
            'terminal_policies':adopted['terminal_policies']} if adopted else {})}}


def derive_default_execution_policy(session, engine, *, actor_id, assessment_id, expected_revision):
    """Derive the exact EGD-CS review manifest for the current confirmed pool.

    This is deliberately read-only. It reuses the same confirmed pool and the
    same whole-pool readiness check as publication, so an assessment missing an
    owner routing disposition cannot obtain a policy draft that it could not
    adopt. Every confirmed question is an ASK_WHEN_APPLICABLE mandatory evidence
    mapping; equivalence is declared only where several questions measure the
    same objective. The owner must still review and adopt the returned manifest
    through the explicit preparation/adoption endpoints.
    """
    from dataclasses import replace
    from sitewise.project1 import objective_identity
    from sitewise.project1.routing_design_engine import (
        AuthorizedTerminalPolicy, EvidenceMapping, EvidenceRequirement,
        ReadyQuestionRule, ReadySetPolicy, evidence_catalogue_digest,
    )

    context,_=_pool(engine,actor_id,assessment_id,expected_revision)
    base=assemble(session,engine=engine,actor_id=actor_id,assessment_id=assessment_id,
                  expected_revision=expected_revision,include_execution_policy=False)
    if not base['ready']:
        raise WorkflowHeld('CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED')
    definitions=dict(objective_identity.permanent_definitions())
    for objective in context.additional_objectives:
        definitions[objective.objective_id]={'definition':objective.construct}
    questions=list(context.questions)
    if not questions:
        raise WorkflowHeld('RD_CONFIRMED_POOL_EMPTY')
    objective_ids=sorted({str(oid) for q in questions for oid in q.objective_ids})
    if not objective_ids:
        raise WorkflowHeld('RD_CONFIRMED_POOL_OBJECTIVE_REQUIRED')

    # The EGD-CS catalogue must use the exact same codebook partition that the
    # compiler uses when it binds the ready-set policy. Reading a non-existent
    # top-level measurement key produced an empty mapping and made an otherwise
    # valid adopted whole-pool design fail closed.
    canonical={}
    for q in questions:
        rules_spec=(q.measurement_specification or {}).get('rules') or {}
        substantive=tuple(str(c) for c in (rules_spec.get('denominator_codes') or []))
        non_substantive=tuple(str(c) for c in (rules_spec.get('non_substantive_codes') or []))
        if (not substantive or set(substantive)&set(non_substantive)
            or set(substantive)|set(non_substantive)!=set(q.codes)):
            raise WorkflowHeld('AR_EGD_MEASUREMENT_BINDING_REQUIRED')
        canonical[q.question_id]=substantive

    receipt=f'Owner review of exact EGD-CS evidence catalogue for revision {expected_revision}'
    requirements=[]
    for oid in objective_ids:
        source=next((q for q in questions if oid in q.objective_ids),None)
        source_rules=((source.measurement_specification or {}).get('rules') or {}) if source else {}
        requirements.append(EvidenceRequirement(
            requirement_id='EV_'+oid,
            construct=source_rules.get('construct') or (definitions.get(oid) or {}).get('definition') or oid,
            population=source_rules.get('population') or 'Respondents eligible under the adopted whole-pool design.',
            mandatory=True,
        ))
    requirements=tuple(requirements)
    mappings=[]
    rules=[]
    for q in questions:
        for oid in q.objective_ids:
            mappings.append(EvidenceMapping(
                question_id=q.question_id,
                requirement_id='EV_'+str(oid),
                substantive_codes=canonical[q.question_id],
                approval_ref=receipt,
            ))
        rules.append(ReadyQuestionRule(
            question_id=q.question_id,
            item_obligation='ASK_WHEN_APPLICABLE',
            priority=None,
        ))
    # Server-owned derived nodes are computed from the primary answer rather than
    # asked, but they are still part of the ready set: the engine's derived-node
    # contract gives each a non-mandatory requirement, an evidence mapping, an
    # EVIDENCE_ONLY rule, and a hard dependency on the question it is derived from.
    # Omitting them made every policy over an adaptive pool unsupportable at bind
    # time, so such a pool could never reach EGD-CS.
    from sitewise.project1.routing_design_engine import (
        DERIVED_INTERNAL_PREFIX, DERIVED_TRUE_STATE, DERIVED_FALSE_STATE,
    )
    design=(base.get('bundle') or {}).get('design') or {}
    asked={q.question_id for q in questions}
    derived=[(DERIVED_INTERNAL_PREFIX+str(record['fact_id']), str(record['source_question_id']),
              str(record['fact_id']))
             for record in (design.get('derived_facts') or [])
             if DERIVED_INTERNAL_PREFIX+str(record.get('fact_id')) not in asked]
    fact_requirements=[]
    for node_id, source_question_id, fact_id in derived:
        requirement_id='EV_FACT_'+fact_id
        fact_requirements.append(EvidenceRequirement(
            requirement_id=requirement_id,
            construct=('Server-owned routing fact '+fact_id+' derived from '
                       +source_question_id+'; observed either way.'),
            population='Respondents who answer the question this fact is derived from.',
            mandatory=False,
        ))
        mappings.append(EvidenceMapping(
            question_id=node_id, requirement_id=requirement_id,
            substantive_codes=(DERIVED_TRUE_STATE, DERIVED_FALSE_STATE),
            approval_ref=receipt,
        ))
        rules.append(ReadyQuestionRule(question_id=node_id,
                                       item_obligation='EVIDENCE_ONLY', priority=None))
    hard_dependencies=tuple((source_question_id, node_id)
                            for node_id, source_question_id, _fact_id in derived)
    requirements=requirements+tuple(fact_requirements)
    policy=ReadySetPolicy(
        version='egd-cs-policy/1',
        selection_policy_id='CONFIRMED_POOL_ORDER/1',
        stopping_policy_id='ALL_APPLICABLE_RESOLVED/1',
        catalogue_id='CONFIRMED-POOL-EVIDENCE-CATALOGUE',
        catalogue_version='1',
        catalogue_digest='pending',
        catalogue_approval_ref=receipt,
        requirements=requirements,
        mappings=tuple(mappings),
        question_rules=tuple(rules),
        hard_dependencies=hard_dependencies,
        priority_mode='DISABLED',
        equivalence_approval_refs=tuple(
            ('EV_'+oid, 'Owner confirmed each listed question measures the same requirement.')
            for oid in objective_ids
            if sum(1 for q in questions if oid in q.objective_ids)>1
        ),
    )
    policy=replace(policy,catalogue_digest=evidence_catalogue_digest(policy))
    # The compiled whole-pool design already has one terminal node; adding a
    # second unreachable terminal policy is refused.
    from sitewise.project1.contracts import digest
    policy_dict=asdict(policy)
    manifest={'contract_version':'egd-adopted-execution-policy/1',
              'assessment_id':str(assessment_id),'revision':expected_revision,
              'context_digest':context.digest(),'policy':policy_dict,
              'terminal_policies':[]}
    return {'contract_version':'egd-execution-policy-draft/1',
            'policy':policy_dict,'terminal_policies':[],
            'manifest_digest':digest(manifest),
            'question_count':len(questions),'requirement_count':len(requirements),
            'review_required':True,'adopted':False,'publication_authorized':False}


def _generation_scope_id(engine, *, actor_id, assessment_id):
    """The active QG generation scope, from the same authority the pool uses.

    Read through the M2 engine, never through ``session``. The routing session is
    deliberately restricted to ``project1.routing_design_*``; asking it about QG
    campaign history raises ``permission denied for table m2_qg_authorizations``
    and surfaces as a 503 storage error. Scope is an M2 fact, so it is read with
    M2 credentials, exactly as ``routing_pool_integration.generation_scope_id_for``
    already does.
    """
    from sitewise.services.qg_generation_scope import active_generation
    from sitewise.services.qg_v7_generation import _bind
    with engine.connect() as conn:
        _bind(conn, actor_id)
        scope=active_generation(conn,actor_id=actor_id,assessment_id=assessment_id)
    return scope['scope_id'] if scope else None


def _adopted_execution_policy(session,context,actor_id,assessment_id,revision,*,engine,
                              routing_adoption_ids=None,strict=True):
    """Read an explicitly adopted future policy from the existing event ledger.

    No event is manufactured here. Absence preserves legacy mode; malformed or
    stale EGD authority refuses new compilation rather than silently downgrading.
    Scientific catalogue approval is separate from R1–R7 engineering approval.

    ``strict=False`` is for the *adoption* path only. There, a policy adopted
    against a superseded confirmed pool is not an error to report -- it is the
    predecessor the new adoption replaces. Raising there made replacement
    impossible: adopting a policy for the current pool first had to find a prior
    policy already valid for that same pool, which cannot exist until the
    replacement is adopted. Compilation keeps the strict read.
    """
    row=session.execute(text("SELECT e.id,e.actor,e.receipt,e.detail FROM project1.routing_design_events e "
        "JOIN project1.routing_design_candidates c ON c.id=e.candidate_id WHERE c.assessment_id=:a "
        "AND e.actor=:actor AND e.detail->>'event_kind'='EGD_EXECUTION_POLICY_ADOPTED' "
        "ORDER BY e.created_at DESC,e.id DESC LIMIT 1"),
        {'a':str(assessment_id),'actor':'user:'+str(actor_id)}).mappings().one_or_none()
    if not row:return None
    detail=row['detail']
    # An adoption recorded for an earlier QG generation is not authority here.
    # It is also not "outdated": a new generation has not started its EGD-CS
    # preparation yet. Scope-mismatched authority therefore reads as absent,
    # while authority adopted inside *this* generation keeps the strict binding
    # checks below, so genuine incompatibility is still refused.
    current_scope=_generation_scope_id(engine,actor_id=actor_id,assessment_id=assessment_id)
    stored_scope=detail.get('generation_scope_id')
    if current_scope and stored_scope and str(stored_scope)!=str(current_scope):return None
    versions={q.question_id:q.question_version for q in context.questions}
    stored_versions=detail.get('question_versions') or {}
    if stored_versions and versions and not (set(stored_versions)&set(versions)):
        # Unstamped adoption from an earlier generation: it names no question in
        # the current pool, so it is history, not stale authority for this one.
        return None
    if (row['receipt'].startswith(store.TEST_ONLY_RECEIPT_PREFIX)
        or detail.get('contract_version')!='egd-adopted-execution-policy/1'
        or detail.get('context_digest')!=context.digest() or detail.get('revision')!=revision
        or detail.get('question_versions')!=versions or not detail.get('evidence_catalogue_adoption_ids')):
        if not strict:return None
        raise WorkflowHeld('AR_EGD_ADOPTED_POLICY_BINDING_INVALID')
    if routing_adoption_ids is not None and detail.get('routing_adoption_ids')!=routing_adoption_ids:
        if not strict:return None
        raise WorkflowHeld('AR_EGD_ADOPTED_POLICY_BINDING_INVALID')
    from sitewise.project1.routing_design_engine import ready_set_policy_from_dict,AuthorizedTerminalPolicy,AnswerCondition
    try:p=ready_set_policy_from_dict(detail['policy'])
    except (KeyError,TransitionRefused):raise WorkflowHeld('AR_EGD_POLICY_INCOMPLETE_OR_UNSUPPORTED') from None
    ids=detail['evidence_catalogue_adoption_ids']
    if not isinstance(ids,list) or len(set(ids))!=len(ids):raise WorkflowHeld('AR_EGD_CATALOGUE_AUTHORITY_REQUIRED')
    for ident in ids:
        source=session.execute(text("SELECT e.detail,e.receipt FROM project1.routing_design_events e "
            "JOIN project1.routing_design_candidates c ON c.id=e.candidate_id WHERE e.id::text=:id "
            "AND c.assessment_id=:a AND e.actor=:actor AND e.detail->>'event_kind'='EVIDENCE_CATALOGUE_ADOPTED'"),
            {'id':str(ident),'a':str(assessment_id),'actor':'user:'+str(actor_id)}).mappings().one_or_none()
        if (not source or source['receipt'].startswith(store.TEST_ONLY_RECEIPT_PREFIX)
            or source['detail'].get('catalogue_digest')!=p.catalogue_digest
            or source['detail'].get('context_digest')!=context.digest()
            or source['detail'].get('approval_ref')!=p.catalogue_approval_ref):
            raise WorkflowHeld('AR_EGD_CATALOGUE_AUTHORITY_REQUIRED')
    try:
        terminal_policies=tuple(AuthorizedTerminalPolicy(v['policy_id'],v['kind'],tuple(AnswerCondition(**c)
            for c in v['conditions'])) for v in detail.get('terminal_policies',[]))
    except (KeyError,TypeError):raise WorkflowHeld('AR_POLICY_INVALID') from None
    return {'policy':p,'event_id':str(row['id']),'catalogue_ids':ids,'manifest_sha256':detail.get('manifest_sha256'),
        'compiled_terminal_policies':terminal_policies,'terminal_policies':detail.get('terminal_policies',[])}


def execution_contract_readiness(session,engine,*,actor_id,assessment_id,expected_revision):
    """Owner-scoped Stage 5 status; never adopts, publishes or calls a model."""
    context,pool=_pool(engine,actor_id,assessment_id,expected_revision,allow_empty=True)
    adopted=_adopted_execution_policy(session,context,actor_id,assessment_id,expected_revision,
        engine=engine) if context else None
    questions=context.questions if context else ()
    routing_blockers=[]
    if adopted:
        checked=assemble(session,engine,actor_id=actor_id,assessment_id=assessment_id,expected_revision=expected_revision)
        routing_blockers=[b['reason'] for b in checked.get('blockers',[])]
    draft=_execution_policy_draft(session,context,actor_id,assessment_id) if context else None
    from sitewise.services.confirmed_question_pool import (
        CONFIRMED_POOL_QUANTITY_POLICY, MAX_CONFIRMED_QUESTIONS,
    )
    return {'contract_version':'egd-execution-readiness/1','assessment_id':str(assessment_id),
        'revision':expected_revision,'confirmed_question_count':len(questions),
        'maximum_confirmed_questions':MAX_CONFIRMED_QUESTIONS,
        'quantity_policy':CONFIRMED_POOL_QUANTITY_POLICY,
        'context_digest':context.digest() if context else None,'pool_confirmation_id':pool['confirmation_id'],
        'supported_modes':['LEGACY_TRAVERSAL/1','EGD_CS_READY_SET/1'],
        'future_compilation_mode':'EGD_CS_READY_SET/1' if adopted else 'LEGACY_TRAVERSAL/1',
        'ready_set_policy_adopted':bool(adopted),
        # Authoritative pattern-status evidence, read from the adoption ledger
        # (routing_design_events), never from a prepared-but-unadopted manifest.
        # NORMAL_COMPLETE is compiled into every confirmed-pool design; the extra
        # kinds exist only when an owner adopted a terminal policy of that kind.
        'adopted_terminal_policy_kinds':(
            ['NORMAL_COMPLETE']+
            sorted({t.kind for t in (adopted['compiled_terminal_policies'] or ())})
            if adopted else []),
        'adopted_stopping_policy_id':(adopted['policy'].stopping_policy_id if adopted else None),
        'adopted_manifest_sha256':(adopted.get('manifest_sha256') if adopted else None),
        'historical_releases_changed':False,
        'blockers':routing_blockers if adopted else (['RD_CONFIRMED_POOL_EMPTY'] if not questions else [])+
            ['AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED','AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED'],
        'groups_enabled':False,'burden_budget_enabled':False,
        'question_bindings':[{'question_id':q.question_id,'version':q.question_version,'question_text':q.stem,
            'objective_ids':list(q.objective_ids),'measurement_specification':q.measurement_specification,
            'evidence_mapping_status':'ADOPTED' if adopted else 'PENDING_SCIENTIFIC_REVIEW'} for q in questions],
        'prepared_policy':draft if not adopted or (draft and draft['manifest_sha256']!=adopted.get('manifest_sha256')) else None,
        'cloud_execution_required':False,'publication_authorized':False}


def _execution_policy_draft(session,context,actor_id,assessment_id):
    row=session.execute(text("SELECT e.id,e.detail FROM project1.routing_design_events e "
        "JOIN project1.routing_design_candidates c ON c.id=e.candidate_id WHERE c.assessment_id=:a "
        "AND e.actor=:actor AND e.detail->>'event_kind'='EGD_EXECUTION_POLICY_PREPARED' "
        "AND e.detail->>'context_digest'=:ctx ORDER BY e.created_at DESC,e.id DESC LIMIT 1"),
        {'a':str(assessment_id),'actor':'user:'+str(actor_id),'ctx':context.digest()}).mappings().one_or_none()
    if not row:return None
    detail=row['detail'];manifest=detail.get('manifest') or {}
    from sitewise.project1.contracts import digest
    if (detail.get('manifest_sha256')!=digest(manifest)
        or manifest.get('context_digest')!=context.digest()
        or manifest.get('question_versions')!={q.question_id:q.question_version for q in context.questions}):
        raise WorkflowHeld('AR_EGD_POLICY_DRAFT_BINDING_INVALID')
    return {'draft_event_id':str(row['id']),'manifest_sha256':detail['manifest_sha256'],'manifest':manifest}


def _policy_event(session,*,assessment_id,actor_id,detail,receipt):
    """Append to the existing review ledger; no candidate status is changed."""
    from uuid import uuid4
    if not isinstance(receipt,str) or not 8<=len(receipt.strip())<=200:raise WorkflowHeld('RD_ADOPTION_RECEIPT_REQUIRED')
    anchor=session.execute(text('SELECT id,status FROM project1.routing_design_candidates WHERE assessment_id=:a '
        "AND context_digest=:ctx AND status IN ('UNDER_REVIEW','ADOPTED') ORDER BY created_at,id LIMIT 1"),
        {'a':str(assessment_id),'ctx':detail['context_digest']}).mappings().one_or_none()
    if not anchor:raise WorkflowHeld('RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED')
    ident=uuid4()
    session.execute(text('INSERT INTO project1.routing_design_events(id,candidate_id,from_status,to_status,actor,receipt,detail) '
        'VALUES(:id,:candidate,:status,:status,:actor,:receipt,CAST(:detail AS jsonb))'),
        {'id':ident,'candidate':anchor['id'],'status':anchor['status'],'actor':'user:'+str(actor_id),
         'receipt':receipt,'detail':json.dumps(detail)})
    return str(ident)


def prepare_execution_policy(session,engine,*,actor_id,assessment_id,expected_revision,policy,terminal_policies,receipt,
                             record_preparation=True):
    """Normal owner workflow: prepare an exact review manifest, never approve it."""
    from sitewise.project1.contracts import digest
    from sitewise.project1.routing_design_engine import (ready_set_policy_from_dict,transition_design_from_dict,
        bind_ready_set_policy,AuthorizedTerminalPolicy,AnswerCondition)
    context,_=_pool(engine,actor_id,assessment_id,expected_revision)
    base=assemble(session,engine,actor_id=actor_id,assessment_id=assessment_id,expected_revision=expected_revision,
        include_execution_policy=False)
    if not base['ready']:raise WorkflowHeld('CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED')
    try:
        p=ready_set_policy_from_dict(policy)
        terminals=tuple(AuthorizedTerminalPolicy(v['policy_id'],v['kind'],tuple(AnswerCondition(**c)
            for c in v['conditions'])) for v in terminal_policies)
        design=bind_ready_set_policy(transition_design_from_dict(base['bundle']['design']),context,p,terminals)
    except (TransitionRefused,KeyError,TypeError) as exc:raise WorkflowHeld(str(exc)) from None
    manifest={'contract_version':'egd-adopted-execution-policy/1','assessment_id':str(assessment_id),
        'owner_user_id':str(actor_id),'revision':expected_revision,'context_digest':context.digest(),
        'question_versions':{q.question_id:q.question_version for q in context.questions},
        'routing_adoption_ids':base['bundle']['adoption_ids'],
        'policy':asdict(p),'terminal_policies':terminal_policies,'compiled_design_digest':transition_digest(design)}
    detail={'event_kind':'EGD_EXECUTION_POLICY_PREPARED','context_digest':context.digest(),
        'manifest':manifest,'manifest_sha256':digest(manifest),'scientific_approval_granted':False}
    ident=_policy_event(session,assessment_id=assessment_id,actor_id=actor_id,detail=detail,receipt=receipt) if record_preparation else None
    return {'draft_event_id':ident,'manifest_sha256':detail['manifest_sha256'],'manifest':manifest,
        'adopted':False,'publication_authorized':False}


def adopt_execution_policy(session,engine,*,actor_id,assessment_id,expected_revision,manifest_sha256,
                           approve_evidence_catalogue,receipt):
    """Explicit owner scientific review AND execution-policy adoption.

    This is never called by generation, preparation, publication or page loading.
    The API requires a separate named acknowledgement and the exact review hash.
    """
    if approve_evidence_catalogue is not True:raise WorkflowHeld('AR_EGD_EXPLICIT_CATALOGUE_APPROVAL_REQUIRED')
    if not isinstance(receipt,str) or not 8<=len(receipt.strip())<=200 or receipt.startswith(store.TEST_ONLY_RECEIPT_PREFIX):
        raise WorkflowHeld('RD_ADOPTION_RECEIPT_REQUIRED')
    context,_=_pool(engine,actor_id,assessment_id,expected_revision)
    draft=_execution_policy_draft(session,context,actor_id,assessment_id)
    if not draft or draft['manifest_sha256']!=manifest_sha256:raise WorkflowHeld('AR_EGD_POLICY_DRAFT_BINDING_INVALID')
    manifest=draft['manifest']
    # Recompile against the current owner-confirmed pool immediately before adoption.
    refreshed=prepare_execution_policy(session,engine,actor_id=actor_id,assessment_id=assessment_id,
        expected_revision=expected_revision,policy=manifest['policy'],terminal_policies=manifest['terminal_policies'],receipt=receipt,
        record_preparation=False)
    if refreshed['manifest_sha256']!=manifest_sha256:raise WorkflowHeld('AR_EGD_POLICY_DRAFT_BINDING_INVALID')
    prior=_adopted_execution_policy(session,context,actor_id,assessment_id,expected_revision,
        engine=engine,strict=False)
    if prior and prior.get('manifest_sha256')==manifest_sha256:
        return {'adopted':True,'already_adopted':True,'event_id':prior['event_id'],'publication_authorized':False}
    catalogue_id=_policy_event(session,assessment_id=assessment_id,actor_id=actor_id,receipt=receipt,
        detail={'event_kind':'EVIDENCE_CATALOGUE_ADOPTED','context_digest':context.digest(),
            'catalogue_digest':manifest['policy']['catalogue_digest'],
            'approval_ref':manifest['policy']['catalogue_approval_ref'],'review_manifest_sha256':manifest_sha256,
            'approval_scope':'OWNER_EXPLICIT_SCIENTIFIC_MAPPING_REVIEW','production_fielding_authorized':False})
    ident=_policy_event(session,assessment_id=assessment_id,actor_id=actor_id,receipt=receipt,
        detail={**manifest,'event_kind':'EGD_EXECUTION_POLICY_ADOPTED',
            'manifest_sha256':manifest_sha256,'evidence_catalogue_adoption_ids':[catalogue_id],
            # Sibling of the manifest, so the stored manifest digest is unchanged.
            # Provenance only: when no M2 engine is supplied the adoption is
            # recorded unstamped, which the reader already treats as a legacy
            # artifact rather than as authority for the current generation.
            'generation_scope_id':(_generation_scope_id(engine,actor_id=actor_id,
                assessment_id=assessment_id) if engine is not None else None)})
    return {'adopted':True,'event_id':ident,'evidence_catalogue_adoption_id':catalogue_id,
        'manifest_sha256':manifest_sha256,'historical_releases_changed':False,'publication_authorized':False}
