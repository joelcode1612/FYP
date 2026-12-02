"""Restore the demonstrated fixed-option generator behind current Stage 4.

Uses the existing fixed-option input builder, schema, validator and provider.
Only the persistence projection is adapted to the current question-pool store.
No V7 Output/coverage validator is invoked and no fallback bank is sent to AI.
"""
import json
import re
from types import SimpleNamespace
from time import perf_counter
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.prompts import PROMPTS
from sitewise.project1.qg_candidate_adapter import facts_from_objective
from sitewise.project1.qg_live_candidate import build_qg_input
from sitewise.project1.qg_fixed_options import FixedOptionCandidate, CompactFixedOptionCandidate, validate_fixed_candidate
from sitewise.project1.qg_v7_input import load_confirmed_context, offer_from_packet, confirmed_facts, data_conflicts
from sitewise.project1.qg_v7 import Binding, GeneratedQuestion
from sitewise.project1 import qg_attempt, qg_v7_store, provider
from sitewise.core import config

PROMPT_KEY='QG_FIXED_OPTION_COMPACT'  # Minimal registry/purpose amendment of the proven QG_FIXED_OPTION.
SERVICE_VERSION='LEGACY-QG-INDIVIDUAL-COMPACT/3'
MAX_CONCURRENCY=10
from threading import BoundedSemaphore
_PROVIDER_SLOTS=BoundedSemaphore(MAX_CONCURRENCY)

class LegacySource:
    def __init__(self, binding, policy, objectives, payload, facts):
        self.binding,self.policy,self.objectives=binding,policy,objectives
        self.payload,self.facts=payload,facts
    def model_dump(self, **kwargs): return self.payload


def build_input(engine, *, actor_id, assessment_id, objective_ids, requested_count=1, **unused):
    from sitewise.services.qg_v7_generation import _authority, _bind
    objective_ids=list(dict.fromkeys(objective_ids))
    if len(objective_ids)!=1 or requested_count!=1:
        raise WorkflowHeld('LEGACY_QG_INDIVIDUAL_REQUEST_REQUIRED')
    oid=objective_ids[0]
    context=load_confirmed_context(engine,actor_id=actor_id,assessment_id=assessment_id)
    with engine.connect() as conn:
        _bind(conn,actor_id)
        authority=_authority(conn,assessment_id=assessment_id,confirmation_id=context['confirmation_id'],
                             revision=context['revision'],objective_id=oid)
    from sitewise.project1.objective_registry import get
    if oid not in ('O01','O02','O03','O04','O05','O06'):
        raise WorkflowHeld('LEGACY_QG_ADDITIONAL_OBJECTIVE_COMPATIBILITY_NOT_ESTABLISHED')
    definition=get('O'+str(int(oid[1:])))
    packet=dict(context['packet']);packet['packet_hash']=context['context_packet_hash']
    facts=facts_from_objective(packet,objective_id=oid,objective_text=definition.construct,
                              authority_ref='registry:'+authority['registry_authority_id'])
    offer,refs,_=offer_from_packet(packet)
    projection=confirmed_facts(packet,offer_refs=refs)
    from sitewise.project1.qg_contract import _numbers,_currency
    factual_text='\n'.join(f.value for f in projection)
    facts=facts.model_copy(update={
        'confirmed_offers':list(dict.fromkeys(facts.confirmed_offers+[f.value for f in projection]))[:32],
        'confirmed_numbers':sorted(set(facts.confirmed_numbers)|set(_numbers(factual_text))),
        'confirmed_currency':sorted(set(facts.confirmed_currency)|set(_currency(factual_text))),
        'source_refs':list(dict.fromkeys(facts.source_refs+[f.source_ref for f in projection]))[:64]})
    payload=build_qg_input(facts,policy_version=SERVICE_VERSION)
    # The historical Section A coverage projection is not an authorized pool.
    from sitewise.project1 import research_coverage
    payload.pop(research_coverage.COVERAGE_FIELD,None)
    # The backend retains the full verified facts for validation and provenance.
    # Only a relevant, non-repeated projection is sent to the model.
    payload['confirmed_bcb_projection']=[f.model_dump() for f in projection]
    payload['business_conflicts']=data_conflicts(packet,offer)
    payload['business_uncertainties']={'confirmed_uncertainty':packet.get('confirmed_uncertainty')}
    ready=True  # Measurement holds are resolved per question purpose below.
    objective=SimpleNamespace(objective_id=oid,measurement_basis='PROPOSED_NOT_CONFIRMED',
        approved_measurement=None,measurement_ready=ready,exact_offer_required=oid=='O03',eligible=lambda:True)
    binding=Binding(assessment_id=str(assessment_id),confirmation_id=context['confirmation_id'],
        revision=context['revision'],bcb_fingerprint=context['context_packet_hash'],
        instrument_id=str(context['instrument']['id']),instrument_version=str(context['instrument']['version_tag']),
        bank_fingerprint=digest([]))
    source=LegacySource(binding,SimpleNamespace(selected_objective_ids=[oid],requested_count=requested_count),[objective],payload,facts)
    payload.update(maximum_questions=1,selected_objective_ids=[oid])
    source.facts_by_objective={oid:facts}
    source.offer=offer
    return source,{'confirmation_id':context['confirmation_id'],'context_id':context['context_id'],
        'revision':context['revision'],'assessment_id':str(assessment_id),'bcb_fingerprint':context['context_packet_hash'],
        'input_version':SERVICE_VERSION}



# Server-owned request intents distinguish repeated requests for one objective.
# They are draft measurement aims, never additions to the confirmed BCB.
INTENTS={
 'O01': [('VALIDATION','Interest in the confirmed concept; do not resolve contradictory service declarations.'),
         ('EXPLORATION','Hypothetical occasion when the concept could be useful; offer closed alternatives and a none option.')],
 'O02': [('VALIDATION','Preference among confirmed products, including neither/no preference where appropriate.'),
         ('EXPLORATION','Hypothetical additional product preferences relevant to the concept; clearly identify them as suggestions, not offerings.')],
 'O04': [('VALIDATION','Preference among confirmed allowed service modes; withhold if the service-mode contradiction remains.'),
         ('EXPLORATION','Stated preference among explicitly hypothetical service modes relevant to the concept, including neither/no preference. Dine-in, takeaway or other alternatives are research suggestions, never confirmed offerings; do not measure satisfaction with an existing service.')],
 'O05': [('VALIDATION','Importance of the confirmed convenience emphasis.'),
         ('EXPLORATION','Hypothetical experience improvement preferences relevant to this concept; clearly distinguish suggested features.')],
 'O06': [('VALIDATION','Self-reported interest within the intended customer groups; intended groups are not verified respondent segments.'),
         ('EXPLORATION','Segment-identification support item: ask the respondent to self-identify their relationship to the study area (office worker, visitor, both, neither, or prefer not to say). Use mutually exclusive readable options. This supplies self-reported membership for later linkage to an independently answered interest item; it does not itself measure interest, verify external membership, or establish a segment finding. Disclose this support role and the need for same-session linkage.')],
 'O03': [('VALIDATION','Exact-offer price acceptability; withhold if mandatory terms are missing.'),
         ('EXPLORATION','Explore price-decision information preferences: which price or mandatory-charge information customers need before judging value. No invented amounts, no exact-offer acceptability, no willingness-to-pay or optimal-price inference.')]
}


def scope_request_input(source, objective_id, purpose):
    """Project current BCB facts once; scope uncertainty to this measurement."""
    full=source.payload
    facts=full['confirmed_bcb_projection']
    keys={
      'O01':('bcb:concept','M2V2-13','M2V2-01','M2V2-04','M2V2-06','M2V2-07'),
      'O02':('bcb:concept','M2V2-13','M2V2-01','M2V2-04'),
      'O03':('bcb:concept','M2V2-13','M2V2-14','M2V2-01'),
      'O04':('bcb:concept','M2V2-02','M2V2-15','M2V2-04','M2V2-07'),
      'O05':('bcb:concept','M2V2-13','M2V2-06','M2V2-04','M2V2-01'),
      'O06':('bcb:concept','M2V2-13','M2V2-04','M2V2-07','M2V2-01')
    }[objective_id]
    projected=[];seen=set()
    for fact in facts:
        ref=fact['source_ref']
        if not any(k in ref for k in keys) or ref in seen: continue
        item=dict(fact)
        if ref=='bcb:concept':
            # Exact confirmed concept anchor; the long narrative repeated the
            # individual product/group/format/emphasis facts below it.
            item['value']=item['value'].split(' with a ',1)[0]
        projected.append(item);seen.add(ref)
    uncertainties=[]
    for conflict in full['business_conflicts']:
        if objective_id not in conflict.get('affected_objective_ids',[]): continue
        dependency=('exact priced-offer evaluation only' if conflict['code']=='CHARGES_NOT_DECLARED'
                    else 'an item that asserts one settled service format')
        uncertainties.append({'code':conflict['code'],'detail':conflict['detail'].split(';')[0],
            'source_refs':conflict['source_refs'],'measurement_dependency':dependency,
            'handling':'Preserve the uncertainty. Do not assert the missing fact; draft an otherwise meaningful item when it does not depend on this fact.'})
    from sitewise.project1.qg_contract import _numbers,_currency
    values='\n'.join(f['value'] for f in projected)
    source.payload={
      'contract_version':full['contract_version'],'schema_version':full['schema_version'],
      'policy_version':SERVICE_VERSION,
      'confirmed_facts':{'objective_id':objective_id,'objective_text':source.facts.objective_text,
          'context_hash':source.binding.bcb_fingerprint,'facts':projected,
          'confirmed_numbers':sorted(_numbers(values)),'confirmed_currency':sorted(_currency(values))},
      'applicable_uncertainties':uncertainties}
    # Rebuild the input fingerprint for the actual transmitted projection.
    source.payload['source_fingerprint']=digest(source.payload['confirmed_facts'])
    source.payload['response_schema_sha256']=digest(CompactFixedOptionCandidate.model_json_schema())


def request_hold(source, objective_id, purpose):
    """Block only the measurement that requires unresolved confirmed stimulus."""
    conflicts=source.payload.get('business_conflicts',[])
    if purpose=='VALIDATION' and objective_id=='O04' and any(c['code']=='SERVICE_MODEL_NOT_OFFERED' for c in conflicts):
        return 'SERVICE_MODEL_CONFLICT'
    if purpose=='VALIDATION' and objective_id=='O03' and source.offer.missing():
        return 'MISSING_EXACT_OFFER_TERMS'
    return None


def prepare_requests(engine, *, actor_id,assessment_id,objective_ids,quantity,question_counts=None,request_purposes=None):
    ids=list(dict.fromkeys(objective_ids))
    if not ids or type(quantity) is not int or not 1<=quantity<=20 or any(o not in INTENTS for o in ids):
        raise WorkflowHeld('LEGACY_QG_INVALID_REQUEST_PLAN')
    counts=question_counts or {o:quantity//len(ids)+(i<quantity%len(ids)) for i,o in enumerate(ids)}
    if set(counts)-set(ids) or sum(counts.values())!=quantity or any(type(n) is not int or n<0 for n in counts.values()):
        raise WorkflowHeld('LEGACY_QG_INVALID_REQUEST_PLAN')
    if request_purposes is not None:
        if set(request_purposes)!=set(ids) or sum(map(len,request_purposes.values()))!=quantity:
            raise WorkflowHeld('LEGACY_QG_INVALID_REQUEST_PLAN')
        if any(len(v)!=len(set(v)) or any(p not in ('VALIDATION','EXPLORATION') for p in v) for v in request_purposes.values()):
            raise WorkflowHeld('LEGACY_QG_INVALID_REQUEST_PLAN')
    requests,held=[],[]
    number=0
    for oid in ids:
        ordinals=([i for i,(purpose,_) in enumerate(INTENTS[oid]) if purpose in request_purposes[oid]]
                  if request_purposes is not None else range(counts.get(oid,0)))
        for ordinal in ordinals:
            number+=1
            if ordinal>=len(INTENTS[oid]):
                held.append({'request_number':number,'objective_id':oid,'reason':'DISTINCT_MEASUREMENT_INTENT_NOT_DEFINED'})
                continue
            source,p=build_input(engine,actor_id=actor_id,assessment_id=assessment_id,objective_ids=[oid])
            purpose,intent=INTENTS[oid][ordinal]
            reason=request_hold(source,oid,purpose)
            if reason:
                held.append({'request_number':number,'objective_id':oid,'purpose':purpose,
                             'scope':'QUESTION_PURPOSE','reason':reason})
                continue
            scope_request_input(source,oid,purpose)
            from sitewise.project1.qg_contract import ABSTENTION_CODES,MISSING_FACT_CODES
            source.payload['individual_request']={'request_number':number,'objective_request_number':ordinal+1,
                'maximum_questions':1,'question_purpose':purpose,'measurement_intent':intent,
                'instructions':(
                    'Return one legacy candidate. Generate DRAFT with fixed_measurement whenever a grounded, answerable measurement within this objective and purpose remains possible. '
                    'Unknown customer preferences are research targets, not missing business prerequisites. EXPLORATION may use relevant explicitly hypothetical products, services, features and occasions; never assert they are confirmed offerings. '
                    'A business conflict blocks only a measurement that genuinely depends on the unresolved fact. Reference periods are needed only for constructs that require a time window. '
                    'Keep the intended construct. If legitimate narrowing or a segment-identification support item is necessary, disclose it in construct_interpretation and limitations; do not claim the support item measures segment interest. '
                    'Registry authority is server-bound; verification of respondent membership is a later sampling/interpretation requirement, not proof required before proposing an item.'),
                'accepted_abstention_codes':list(ABSTENTION_CODES),'accepted_missing_fact_codes':list(MISSING_FACT_CODES),
                'abstention_instruction':'Abstain only if no scientifically meaningful, source-grounded and answerable measurement remains within this authorized objective and purpose. State the specific dependency and use an accepted code; uncertainty alone is not a reason to abstain.'}
            source.question_purpose=purpose
            requests.append((source,p,{'request_number':number,'objective_id':oid,'purpose':purpose,'measurement_intent':intent}))
    return requests,held


def project_candidate(candidate,source,*,key):
    """Lossless legacy-to-existing-pool representation, not content validation."""
    m=candidate.fixed_measurement
    denominator=candidate.denominator_specification
    separate=[]
    for code in candidate.response_codes:
        if re.search(r'\b'+re.escape(code)+r'\b\s+(?:(?:is|are|responses?|respondents?)\s+)*(?:reported separately|excluded|not included)',denominator,re.I):
            separate.append(code)
    included=[code for code in candidate.response_codes if code not in separate and re.search(r'\b'+re.escape(code)+r'\b',denominator)]
    if not included or len(included)+len(separate)!=len(candidate.response_codes):
        raise WorkflowHeld('LEGACY_POOL_DENOMINATOR_MAPPING_REQUIRED')
    fmt=m.response_format
    # Binary and numeric-band answers use the same fixed single-selection UI.
    # Original formats, bounds and units remain intact in legacy_candidate.
    storage_format='SINGLE_CHOICE' if fmt in ('BINARY_CHOICE','NUMERIC_RANGE_OPTIONS') else fmt
    return GeneratedQuestion.model_validate({'temp_key':key,'objective_id':source.policy.selected_objective_ids[0],
        'stem':candidate.question,'options':[{'code':o.code,'label':o.label,'exclusive':o.code in m.exclusive_codes} for o in m.options],
        'min_selections':m.min_selections,'max_selections':m.max_selections,'applicability':[],
        'measurement_requirements':[],'source_refs':source.facts.source_refs,
        'measurement_purpose':m.construct_name,'rationale':candidate.justification,'obligation':'OPTIONAL',
        'limitations':[candidate.limitations],'response_format':storage_format,
        'measurement_rules':{'construct':m.construct_name,'population':m.population,
            'reference_period':candidate.reference_period,'denominator_codes':included,
            'non_substantive_codes':separate,'interpretation':m.interpretation},
        'legacy_candidate':candidate.model_dump(mode='json',by_alias=True),'question_purpose':source.question_purpose})


class _TransactionEngine:
    def __init__(self,conn): self.conn=conn
    def begin(self):
        from contextlib import contextmanager
        @contextmanager
        def bound():
            with self.conn.begin_nested(): yield self.conn
        return bound()


def generate(engine, *, actor_id,assessment_id,confirmation_id,context_id,objective_ids,quantity,model=None,consent_id=None,question_counts=None,request_purposes=None,output_token_limit=4000):
    """Execute separately consented individual requests with bounded concurrency."""
    campaign_start=perf_counter()
    from datetime import datetime,timezone
    from pathlib import Path
    from uuid import uuid4
    from sitewise.services.qg_v7_generation import _authority,_bind,ALLOWED_MODELS
    from sitewise.services import qg_v7_execution as permissions
    requests,held=prepare_requests(engine,actor_id=actor_id,assessment_id=assessment_id,
                                  objective_ids=objective_ids,quantity=quantity,question_counts=question_counts,request_purposes=request_purposes)
    if not requests: raise WorkflowHeld('LEGACY_QG_NO_EXECUTABLE_REQUESTS')
    model=model or provider.MODEL
    if model not in ALLOWED_MODELS: raise WorkflowHeld('LEGACY_QG_MODEL_NOT_AUTHORIZED')
    if not config.tokenharbor_available(): raise WorkflowHeld('PROVIDER_NOT_CONFIGURED')
    prompt=PROMPTS[PROMPT_KEY]
    prepared=[]
    # Verify every intended request and its exact consent before the first POST.
    with engine.begin() as conn:
        _bind(conn,actor_id)
        for source,p,info in requests:
            source.execution_limits={**permissions.execution_limits(output_token_limit),'maximum_concurrency':min(10,len(requests))}
            if str(confirmation_id)!=p['confirmation_id'] or str(context_id)!=p['context_id']:
                raise WorkflowHeld('LEGACY_QG_CONTEXT_MISMATCH')
            adapter=provider.TokenHarbor(config.settings.tokenharbor_api_key,enabled=True,model=model,
                structured_mode=config.settings.tokenharbor_structured_mode,timeout=source.execution_limits['timeout_seconds'],
                max_tokens=source.execution_limits['maximum_output_tokens'])
            messages=prompt.messages(source.payload,CompactFixedOptionCandidate.model_json_schema())
            payload=adapter.prepare_payload(messages,CompactFixedOptionCandidate)
            authority=_authority(conn,assessment_id=assessment_id,confirmation_id=confirmation_id,
                                 revision=p['revision'],objective_id=info['objective_id'])
            auth=permissions.issue(_TransactionEngine(conn),actor_id=actor_id,source=source,provenance=p,
                authority=authority,model=model,consent_id=consent_id if len(requests)==1 else None,
                objective_id=info['objective_id'])
            prepared.append((source,p,info,adapter,messages,payload,auth))
    campaign_id=str(uuid4())
    root=Path(__file__).resolve().parents[3]/'var'/'legacy_qg_individual'/str(assessment_id)/campaign_id
    root.mkdir(parents=True,exist_ok=False)
    def save(path,value):
        path.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    results=[];all_questions=[];persisted=[]
    def execute_one(item):
        source,p,info,adapter,messages,payload,auth=item
        start=perf_counter();stamp=datetime.now(timezone.utc).isoformat()
        record={**info,'prompt_version':prompt.version,'prompt_sha256':prompt.fingerprint,
            'bcb_revision':p['revision'],'bcb_fingerprint':p['bcb_fingerprint'],'started_at':stamp,
            'input_bytes':len(json.dumps(payload).encode()),'model':model,'authorization_id':auth['authorization_id'],
            'validation_seconds':None,'persistence_seconds':None,'persisted_question_ids':[],
            'run_id':None,'validation_result':'NOT_RUN','cloud_attempted':False}
        directory=root/str(info['request_number']);directory.mkdir()
        save(directory/'request.json',{'messages':messages,'input':source.payload,'payload':payload})
        adapter.evidence_path=directory/'provider_response.json'
        raw=None;question=None;provider_started=None
        try:
            # Revalidate the current persisted context immediately before dispatch.
            fresh,fp=build_input(engine,actor_id=actor_id,assessment_id=assessment_id,
                                 objective_ids=[info['objective_id']])
            if fresh.binding!=source.binding: raise WorkflowHeld('LEGACY_QG_CONTEXT_MISMATCH')
            qg_attempt.reserve(engine,actor_id=actor_id,authorization_id=auth['authorization_id'],
                assessment_id=assessment_id,confirmation_id=confirmation_id,assessment_revision=p['revision'],
                objective_decision_id=None,v7_consent_id=auth['v7_consent_id'])
            with _PROVIDER_SLOTS:
                provider_started=perf_counter();record['cloud_attempted']=True
                record['provider_started_campaign_seconds']=provider_started-campaign_start
                raw=adapter.complete(messages,CompactFixedOptionCandidate)
            raw=json.loads(json.dumps(raw,default=str))
            record['provider_seconds']=round(perf_counter()-provider_started,3)
            save(directory/'candidate.json',raw)
            record['candidate']=raw
            validation_start=perf_counter()
            try:
                candidate=validate_fixed_candidate(raw,source.facts,
                    supported_formats=frozenset({'SINGLE_CHOICE','BINARY_CHOICE','ORDERED_SCALE','NUMERIC_RANGE_OPTIONS','MULTIPLE_CHOICE'}),
                    approved_population=None,period_required=False,population_basis='PROPOSED_NOT_CONFIRMED')
                if candidate.decision=='ABSTAIN_NEEDS_REVIEW':
                    record.update(validation_result='ABSTAINED',reason=candidate.abstention_code or 'MISSING_BUSINESS_FACTS',candidate=candidate.model_dump(mode='json',by_alias=True))
                else:
                    # Existing persisted questions are duplicate references, never coverage.
                    prior=qg_v7_store.read(engine,actor_id=actor_id,assessment_id=assessment_id)['questions']
                    stem=' '.join(candidate.question.casefold().split())
                    if any(' '.join(x['question_json']['stem'].casefold().split())==stem for x in prior):
                        raise WorkflowHeld('QG_DUPLICATE_EXISTING_QUESTION')
                    question=project_candidate(candidate,source,key='TMP_LEGACY_'+auth['authorization_id'].replace('-','').upper())
                    record.update(validation_result='VALID',candidate=candidate.model_dump(mode='json',by_alias=True))
            finally:
                record['validation_seconds']=round(perf_counter()-validation_start,3)
        except Exception as exc:
            record.update(validation_result='REJECTED' if raw is not None else 'EXECUTION_FAILED',
                          reason=getattr(exc,'code',str(exc)),error_type=type(exc).__name__)
        if provider_started is not None and 'provider_seconds' not in record:
            record['provider_seconds']=round(perf_counter()-provider_started,3)
        execution=dict(adapter.last_execution or {},execution_mode='LIVE',model_provider='tokenharbor',
                       duration_seconds=record.get('provider_seconds'))
        record['execution']=execution
        output=SimpleNamespace(generated_questions=[question] if question else [],model_dump=lambda **kw:{'candidate':raw,'validation_result':record['validation_result'],'reason':record.get('reason')})
        if record['cloud_attempted']:
            persistence_start=perf_counter()
            try:
                receipt={'context_id':str(context_id),'context_packet_hash':p['bcb_fingerprint'],
                    'prompt_version':prompt.version,'prompt_sha256':prompt.fingerprint,'input_adapter':SERVICE_VERSION,
                    'validation':digest({'candidate':raw,'validation_result':record['validation_result']}),
                    'generation_contract':'P1-QG-FIXED-OPTION-1.0','validator':'validate_fixed_candidate',
                    'request':info,'campaign_id':campaign_id,'raw_response':raw,'validation_result':record['validation_result'],
                    'reason':record.get('reason'),'execution':execution}
                execution.setdefault('model_requested',model)
                written=qg_v7_store.persist(engine,actor_id=actor_id,source=source,output=output,receipt=receipt,
                    authorization_id=auth['authorization_id'],execution=execution)
                record.update(run_id=written['run_id'],persisted_question_ids=written['questions_created'])
                record['persisted_question']=question.model_dump(mode='json') if question else None
            except WorkflowHeld as exc:
                if str(exc)=='QG_DUPLICATE_EXISTING_QUESTION':
                    record.update(validation_result='REJECTED',reason=str(exc))
                    output.generated_questions=[]
                    receipt.update(validation_result='REJECTED',reason=str(exc))
                    written=qg_v7_store.persist(engine,actor_id=actor_id,source=source,output=output,
                        receipt=receipt,authorization_id=auth['authorization_id'],execution=execution)
                    record['run_id']=written['run_id']
                else:
                    record.update(persistence_error=str(exc),persistence_error_type=type(exc).__name__)
            except Exception as exc:
                record.update(persistence_error=getattr(exc,'code',str(exc)),persistence_error_type=type(exc).__name__)
            record['persistence_seconds']=round(perf_counter()-persistence_start,3)
        record.update(completed_at=datetime.now(timezone.utc).isoformat(),total_seconds=round(perf_counter()-start,3),
                      campaign_elapsed_seconds=round(perf_counter()-campaign_start,3))
        save(directory/'result.json',record)
        return record
    from concurrent.futures import ThreadPoolExecutor,as_completed
    # Connections, transactions, adapters and evidence directories are never shared.
    with ThreadPoolExecutor(max_workers=min(MAX_CONCURRENCY,permissions.execution_limits()['maximum_concurrency'],len(prepared))) as executor:
        futures=[executor.submit(execute_one,item) for item in prepared]
        for future in as_completed(futures):
            record=future.result()
            results.append(record)
            persisted.extend(record['persisted_question_ids'])
            if record.get('persisted_question'): all_questions.append(record['persisted_question'])
            save(root/'progress.json',{'campaign_id':campaign_id,'results':results,'held':held})
    results.sort(key=lambda r:r['request_number'])
    summary={'contract_version':'P1-QG-FIXED-OPTION-1.0','service_version':SERVICE_VERSION,'campaign_id':campaign_id,
        'run_id':next((r['run_id'] for r in results if r['run_id']),None),'objective_ids':objective_ids,
        'requested_count':quantity,'generated_count':len(all_questions),'shortfall':quantity-len(all_questions),
        'questions':all_questions,'results':results,'held_objectives':held,'persisted_question_ids':persisted,
        'execution':{'execution_mode':'LIVE','model_requested':model,'sequential':False,'maximum_concurrency':min(MAX_CONCURRENCY,permissions.execution_limits()['maximum_concurrency'],len(prepared)),'automatic_retries':False,
            'total_seconds':round(perf_counter()-campaign_start,3),'dispatches':sum(r['cloud_attempted'] for r in results)},
        'fielding_authorized':False}
    summary['performance']=performance(results,wall_seconds=summary['execution']['total_seconds'])
    summary['artifacts_directory']=str(root)
    save(root/'summary.json',summary)
    return summary


def performance(results, *, wall_seconds):
    """Measured individual results; undefined rates remain null."""
    from statistics import median,mean
    dispatched=[r for r in results if r['cloud_attempted']]
    durations=[r['total_seconds'] for r in dispatched]
    tokens=lambda key:sum((r.get('execution',{}).get('usage') or {}).get(key,0) for r in dispatched)
    persisted=sum(len(r['persisted_question_ids']) for r in results)
    events=[]
    for r in dispatched:
        if 'provider_started_campaign_seconds' in r:
            begin=r['provider_started_campaign_seconds'];events.extend([(begin,1),(begin+r.get('provider_seconds',0),-1)])
    active=peak=0
    for _,delta in sorted(events):
        active+=delta;peak=max(peak,active)
    costs=[r.get('execution',{}).get('provider_reported_cost') for r in dispatched]
    currencies={r.get('execution',{}).get('cost_currency') for r in dispatched}
    return {'requests_authorized':len(results),'requests_dispatched':len(dispatched),'actual_concurrency_achieved':peak,
        'provider_successes':sum(r.get('execution',{}).get('http_status')==200 and r.get('execution',{}).get('schema_validation')=='VALID' for r in dispatched),
        'provider_failures':sum(not(r.get('execution',{}).get('http_status')==200 and r.get('execution',{}).get('schema_validation')=='VALID') for r in dispatched),
        'drafts_generated':sum((r.get('candidate') or {}).get('decision')=='DRAFT' for r in results),
        'abstentions':sum(r['validation_result']=='ABSTAINED' for r in results),
        'rejected_questions':sum(r['validation_result']=='REJECTED' for r in results),
        'validated_questions':sum(r['validation_result']=='VALID' for r in results),
        'persisted_questions':persisted,'input_tokens':tokens('prompt_tokens'),'output_tokens':tokens('completion_tokens'),
        'total_tokens':tokens('total_tokens'),
        'actual_cost':sum(costs) if costs and all(c is not None for c in costs) and len(currencies)==1 and None not in currencies else None,
        'cost_currency':next(iter(currencies)) if len(currencies)==1 else None,
        'fastest_request_seconds':min(durations) if durations else None,
        'slowest_request_seconds':max(durations) if durations else None,
        'average_request_seconds':round(mean(durations),3) if durations else None,
        'median_request_seconds':round(median(durations),3) if durations else None,
        'end_to_end_seconds':wall_seconds,
        'time_to_first_persisted_question_seconds':min((r['campaign_elapsed_seconds'] for r in results if r['persisted_question_ids']),default=None),
        'validated_questions_per_minute':round(sum(r['validation_result']=='VALID' for r in results)*60/wall_seconds,3) if persisted and wall_seconds else None,
        'tokens_per_persisted_question':round(tokens('total_tokens')/persisted,3) if persisted else None}
