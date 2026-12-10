"""Restore the demonstrated fixed-option generator behind current Stage 4.

Uses the existing fixed-option input builder, schema, validator and provider.
Only the persistence projection is adapted to the current question-pool store.
No V7 Output/coverage validator is invoked and no fallback bank is sent to AI.
"""
import json
import re
from dataclasses import dataclass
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

# Owner-adopted 2026-12-07 after the bounded A/B/C comparison and production
# adoption verification. B is the immediate rollback; A remains the historical
# rollback. A new fingerprint means every execution slot must be freshly bound.
PROMPT_KEY='QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1'
ADAPTIVE_PROMPT_KEY='QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_ADAPTIVE_AWARE_2'
ROLLBACK_PROMPT_KEY='QG_FIXED_OPTION_COMPACT_RELIABILITY_1'
HISTORICAL_ROLLBACK_PROMPT_KEY='QG_FIXED_OPTION_COMPACT'
SERVICE_VERSION='LEGACY-QG-INDIVIDUAL-OBJECTIVE-INTENTS/5'
ADAPTIVE_SERVICE_VERSION='LEGACY-QG-INDIVIDUAL-OBJECTIVE-INTENTS-ADAPTIVE/1'
MAX_CONCURRENCY=10
from threading import BoundedSemaphore
_PROVIDER_SLOTS=BoundedSemaphore(MAX_CONCURRENCY)


def adaptive_enabled() -> bool:
    """Whether the verified adaptive-aware prompt/planner is active.

    This is the single shared switch for QG and AR. A change alters generation
    provenance and fingerprint, so every execution slot requires fresh consent.
    """
    return bool(getattr(config.settings, 'adaptive_qg_enabled', False))


def active_prompt_key() -> str:
    return ADAPTIVE_PROMPT_KEY if adaptive_enabled() else PROMPT_KEY


def active_service_version() -> str:
    return ADAPTIVE_SERVICE_VERSION if adaptive_enabled() else SERVICE_VERSION


@dataclass(frozen=True)
class AdditionalObjectiveDefinition:
    """The catalogue definition of an approved additional objective.

    Mirrors ``objective_registry.FixedObjective`` so the per-request payload is
    built by the same code path, while stating that the objective is not one of
    the six mandatory registry entries.
    """
    objective_id: str
    name: str
    construct: str
    report_section: str | None
    mapping_blocker: str | None = None
    mandatory: bool = False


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
    from sitewise.project1.objective_identity import catalogue_identity,ObjectiveIdentityError
    try:
        oid=catalogue_identity(oid)
    except ObjectiveIdentityError as exc:
        raise WorkflowHeld(exc.code) from None
    context=load_confirmed_context(engine,actor_id=actor_id,assessment_id=assessment_id)
    with engine.connect() as conn:
        _bind(conn,actor_id)
        # An approval taken at an earlier revision is revalidated against this
        # confirmation's packet by the input assembly; passing it through keeps
        # the authority resolver from demanding a second approval.
        from sitewise.project1.qg_v7_input import (_is_restored_v3,
            _restored_justifications)
        carried={}
        if _is_restored_v3(context['packet']):
            carried={o:str(r['decision_id']) for o,r in _restored_justifications(
                conn,assessment_id=assessment_id,packet=context['packet']).items()}
        authority=_authority(conn,assessment_id=assessment_id,confirmation_id=context['confirmation_id'],
                             revision=context['revision'],objective_id=oid,
                             restored_decisions=carried)
    from sitewise.project1.objective_registry import get
    packet=dict(context['packet']);packet['packet_hash']=context['context_packet_hash']
    if oid in ('O01','O02','O03','O04','O05','O06'):
        definition=get('O'+str(int(oid[1:])))
        authority_ref='registry:'+authority['registry_authority_id']
    else:
        # An approved additional objective. Its authority is the owner's
        # Restored V3 justification decision for this confirmation, and its
        # definition is the published catalogue entry -- not a BDJ proposal,
        # which cannot exist for a deterministic assessment.
        from sitewise.project1.qg_v7_input import _restored_catalogue
        from sitewise.services.restored_v3_explanation import PLAIN_OBJECTIVES
        entry=_restored_catalogue().get(oid)
        if entry is None or not authority.get('decision_id'):
            raise WorkflowHeld('LEGACY_QG_ADDITIONAL_OBJECTIVE_COMPATIBILITY_NOT_ESTABLISHED')
        plain=PLAIN_OBJECTIVES.get(oid)
        definition=AdditionalObjectiveDefinition(objective_id=oid,
            name=str(entry.get('name') or oid),
            construct=str(entry.get('definition') or (plain[1] if plain else None) or entry.get('name')),
            report_section=None)
        authority_ref='decision:'+str(authority['decision_id'])
        from sitewise.project1.qg_v7_input import build_input as canonical_input
        canonical,_=canonical_input(engine,actor_id=actor_id,assessment_id=assessment_id,bank='customer')
        admitted=next((o for o in canonical.objectives if o.objective_id==oid),None)
        if admitted is None or not admitted.eligible():
            raise WorkflowHeld('LEGACY_QG_ADDITIONAL_OBJECTIVE_COMPATIBILITY_NOT_ESTABLISHED')
    facts=facts_from_objective(packet,objective_id=oid,objective_text=definition.construct,
                              authority_ref=authority_ref)
    offer,refs,offer_facts=offer_from_packet(packet)
    projection=confirmed_facts(packet,offer_refs=refs)
    for fact in offer_facts:
        if not any((f.source_ref,f.value)==(fact.source_ref,fact.value) for f in projection):
            projection.append(fact)
    from sitewise.project1.qg_contract import _numbers,_currency
    factual_text='\n'.join(f.value for f in projection)
    facts=facts.model_copy(update={
        'confirmed_offers':list(dict.fromkeys(facts.confirmed_offers+[f.value for f in projection]))[:32],
        'confirmed_numbers':sorted(set(facts.confirmed_numbers)|set(_numbers(factual_text))),
        'confirmed_currency':sorted(set(facts.confirmed_currency)|set(_currency(factual_text))),
        'source_refs':list(dict.fromkeys(facts.source_refs+[f.source_ref for f in projection]))[:64]})
    payload=build_qg_input(facts,policy_version=active_service_version())
    # The historical Section A coverage projection is not an authorized pool.
    from sitewise.project1 import research_coverage
    payload.pop(research_coverage.COVERAGE_FIELD,None)
    # The backend retains the full verified facts for validation and provenance.
    # Only a relevant, non-repeated projection is sent to the model.
    payload['confirmed_bcb_projection']=[f.model_dump() for f in projection]
    payload['business_conflicts']=data_conflicts(packet,offer)
    payload['business_uncertainties']={'confirmed_uncertainty':packet.get('confirmed_uncertainty')}
    ready=True  # Measurement holds are resolved per question purpose below.
    # Purpose-specific readiness, computed by the same rule the canonical
    # objectives route reports. The planner uses it to order the defined intents
    # by what this confirmation actually authorizes (O03 exploration).
    from sitewise.project1.qg_v7_input import _exploration_readiness
    explore=bool(_exploration_readiness(packet,offer).get(oid,False))
    objective=SimpleNamespace(objective_id=oid,measurement_basis='PROPOSED_NOT_CONFIRMED',
        approved_measurement=None,measurement_ready=ready,exploration_ready=explore,
        exact_offer_required=oid=='O03',eligible=lambda:True)
    if oid not in ('O01','O02','O03','O04','O05','O06'):
        objective=admitted
    binding=Binding(assessment_id=str(assessment_id),confirmation_id=context['confirmation_id'],
        revision=context['revision'],bcb_fingerprint=context['context_packet_hash'],
        instrument_id=str(context['instrument']['id']),instrument_version=str(context['instrument']['version_tag']),
        bank_fingerprint=digest([]))
    source=LegacySource(binding,SimpleNamespace(selected_objective_ids=[oid],requested_count=requested_count),[objective],payload,facts)
    payload.update(maximum_questions=1,selected_objective_ids=[oid])
    source.bcb_packet=packet
    from dataclasses import asdict, dataclass
    source.objective_definition=asdict(definition)
    if oid.startswith('AO'):
        source.objective_definition['catalogue']=entry
    source.facts_by_objective={oid:facts}
    previous=qg_v7_store.read(engine,actor_id=actor_id,assessment_id=assessment_id)
    from sitewise.project1.qg_v7_input import customer_bank_questions
    bank_questions, _ = customer_bank_questions()
    source.fixed_bank_questions = [q.model_dump(mode='json',by_alias=True) for q in bank_questions]
    source.prior_question_measurements=[{'question_id':q.question_id, 'stem':q.stem,
        'response_labels':[o.label for o in q.options]} for q in bank_questions]
    for row in previous['questions']:
        if row.get('state')=='REJECTED':continue
        body=row['question_json'];rules=body.get('measurement_rules') or {}
        source.prior_question_measurements.append({'question_id':'v7:'+str(row['question_row_id']),
            'question_version':row['question_sha256'],'objective_id':row['objective_id'],
            'question_purpose':body.get('question_purpose'),'stem':body['stem'],
            'construct':rules.get('construct'),'population':rules.get('population'),
            'response_labels':[o['label'] for o in body.get('options',[])]})
    source.offer=offer
    return source,{'confirmation_id':context['confirmation_id'],'context_id':context['context_id'],
        'revision':context['revision'],'assessment_id':str(assessment_id),'bcb_fingerprint':context['context_packet_hash'],
        # Carried so every later authority check in the same request uses the
        # decision this builder already revalidated, instead of falling back to
        # the BDJ admission lookup.
        'restored_decisions':carried,
        'input_version':active_service_version()}



# Server-owned request intents distinguish repeated requests for one objective.
# They are draft measurement aims, never additions to the confirmed BCB.
INTENTS={
 'O01': [('VALIDATION','General concept interest grounded in the confirmed concept, without assuming unstated service formats.'),
         ('EXPLORATION','Hypothetical occasion when the concept could be useful; offer closed alternatives and a none option.')],
 'O02': [('VALIDATION','Preference among confirmed products, including neither/no preference where appropriate.'),
         ('EXPLORATION','Hypothetical additional product preferences relevant to the concept; clearly identify them as suggestions, not offerings.')],
 'O04': [('VALIDATION','Preference among confirmed allowed service modes; withhold if the service-mode contradiction remains.'),
         ('EXPLORATION','Stated preference among explicitly hypothetical service modes relevant to the concept, including neither/no preference. Dine-in, takeaway or other alternatives are research suggestions, never confirmed offerings; do not measure satisfaction with an existing service.')],
 'O05': [('VALIDATION','Importance of the confirmed convenience emphasis.'),
         ('EXPLORATION','Hypothetical experience improvement preferences relevant to this concept; clearly distinguish suggested features.')],
 'O06': [('VALIDATION','Self-reported interest within the intended customer groups; intended groups are not verified respondent segments.'),
         ('EXPLORATION','Segment-identification support item: use the declared customer segment (semantic_attributes.customer_segments) to ask self-reported membership, with a meaningful non-membership and prefer-not-to-say option. Use only the currently declared segment; do not substitute a segment from a different assessment. Use mutually exclusive readable options. This supplies self-reported membership for later linkage to an independently answered interest item; it does not itself measure interest, verify external membership, or establish a segment finding. Disclose this support role and the need for same-session linkage.')],
 'O03': [('VALIDATION','Exact-offer price acceptability; withhold if mandatory terms are missing.'),
         ('EXPLORATION','Explore price-decision information preferences: which price or mandatory-charge information customers need before judging value. No invented amounts, no exact-offer acceptability, no willingness-to-pay or optimal-price inference.')],
 # Approved additional objectives. Wording follows the restored catalogue's
 # published definition and boundary; these are measured only when the
 # confirmation's own engine marks them ready and relevant, and the owner has
 # approved the justification for this revision.
 'AO01': [('VALIDATION','Stated choice of this business over the alternative the respondent normally uses, including a genuine no-alternative and unsure option. Intended choice only: not sales, competitor strength or market share.')],
 'AO02': [('VALIDATION','Stated likelihood of stopping to buy during a trip the respondent already makes, with an option for trips that do not pass the location. Disclose that journey screening is required.')],
 'AO03': [('VALIDATION','Perceived difficulty reaching the confirmed location: neutral barrier options without suggesting a cause, and a no-difficulty option. Report perceived barriers only, never verified physical obstacles or causal effects.')]
}


def scope_request_input(source, objective_id, purpose):
    """Project current BCB facts once; scope uncertainty to this measurement."""
    full=source.payload
    facts=full['confirmed_bcb_projection']
    restored = any(str(f.get('source_ref','')).startswith('bcb:restored_v3@')
                   or str(f.get('source_ref','')).startswith('bcb:F')
                   for f in facts)
    if restored:
        # Restored V3 cites its confirmed inputs as `bcb:<item>@<revision>` and
        # `bcb:restored_v3@<snapshot>`; the per-objective scoping below is
        # written for the v1 `M2V2-*` vocabulary and would filter every fact
        # out. The engine's own readiness verdict already decided which
        # objectives are measurable, so the prompt receives the whole confirmed
        # business context — each fact still names its own answer revision.
        keys=None
    else:
        keys={
          'O01':('bcb:concept','M2V2-13','M2V2-01','M2V2-04','M2V2-06','M2V2-07'),
          'O02':('bcb:concept','M2V2-13','M2V2-01','M2V2-04'),
          'O03':('bcb:concept','M2V2-13','M2V2-14','M2V2-01'),
          'O04':('bcb:concept','M2V2-02','M2V2-15','M2V2-04','M2V2-07'),
          'O05':('bcb:concept','M2V2-13','M2V2-06','M2V2-04','M2V2-01'),
          'O06':('bcb:concept','M2V2-13','M2V2-04','M2V2-07','M2V2-01')
        }.get(objective_id)
    projected=[];seen=set()
    for fact in facts:
        ref=fact['source_ref']
        if keys is not None and not any(k in ref for k in keys): continue
        identity=(ref,fact['value'])
        if identity in seen: continue
        item=dict(fact)
        if ref=='bcb:concept':
            # Exact confirmed concept anchor; the long narrative repeated the
            # individual product/group/format/emphasis facts below it.
            item['value']=item['value'].split(' with a ',1)[0]
        projected.append(item);seen.add(identity)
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
      'policy_version':active_service_version(),
      'confirmed_facts':{'objective_id':objective_id,'objective_text':source.facts.objective_text,
          'context_hash':source.binding.bcb_fingerprint,'facts':projected,
          'confirmed_numbers':sorted(_numbers(values)),'confirmed_currency':sorted(_currency(values))},
      'applicable_uncertainties':uncertainties}
    if objective_id=='O03':
        source.payload['exact_offer']={
            key:(getattr(source.offer,key).model_dump() if getattr(source.offer,key) else None)
            for key in ('product','portion','price','service','charges')}
        source.payload['pricing_measurement_boundary']=(
            'VALIDATION evaluates only the complete confirmed exact offer. '
            'EXPLORATION may measure pricing-information needs or uncertainty; '
            'it does not fulfil exact-price acceptability, willingness to pay, or optimal price.')
    packet=getattr(source,'bcb_packet',{})
    if restored:
        r=packet.get('restored_v3') or {};details=r.get('details') or {};prop=r.get('property') or {}
        source.payload['semantic_attributes']={
            'concept_type':(r.get('fixed') or {}).get('F2'),
            'customer_segments':(r.get('fixed') or {}).get('F3'),
            'spending_band_not_exact_offer':(r.get('fixed') or {}).get('F4'),
            'product_categories':details.get('products',[]),
            'service_fulfilment_formats':details.get('services',[]),
            'customer_facing_features':details.get('features',[]),
            'ordering_capabilities':[v for v in details.get('features',[]) if v=='Advance ordering'],
            'customer_occasion':details.get('occasion'),
            'expected_customer_travel_mode':(r.get('adaptive') or {}).get('A5'),
            'selected_property':{k:prop.get(k) for k in ('id','address','state','dataset_validation')},
        }
        source.payload['objective_definition']={
            'registry':getattr(source,'objective_definition',{}),
            'confirmed_bcb':next((o for o in packet.get('objective_definitions',[]) if o.get('id')==objective_id),{})}
        source.payload['measurement_readiness']=next((o for o in packet.get('measurement_readiness',[]) if o.get('id')==objective_id),{})
        source.payload['measurement_readiness_semantics']='ready describes stimulus readiness; can/coverage is not generation permission. Execution authorization is enforced by the backend.'
        source.payload['relevant_deterministic_findings']=[f for f in packet.get('deterministic_findings',[]) if f.get('map')==objective_id]
        source.payload['attribute_boundaries']={
            'travel_mode':'Walking is expected customer travel, never walk-in service, dine-in, ordering or collection.',
            'service_fulfilment':'Only values in service_fulfilment_formats are confirmed formats; other modes must be explicitly hypothetical.',
            'product_categories':'Category labels are not named exact products or approved menu items.',
            'features':'Advance ordering does not declare an online/app channel. Quick collection is a feature, not travel mode.',
            'property_location':'A property address is not independent approval of a study-area or customer catchment definition.'}
    source.payload['prior_question_measurements']=getattr(source,'prior_question_measurements',[])
    source.payload['prior_question_reference_policy']='Duplicate references only: never approved business facts, confirmed measurement coverage, or authority to invent an offering.'
    # Rebuild the input fingerprint for the actual transmitted projection.
    source.payload['source_fingerprint']=digest(source.payload)
    source.payload['response_schema_sha256']=digest(CompactFixedOptionCandidate.model_json_schema())


def validate_attribute_roles(candidate,source):
    """A travel answer cannot license an undeclared confirmed service format."""
    packet=getattr(source,'bcb_packet',{})
    if packet.get('context_version')!='BCB-RESTORED-V3/1' or getattr(source,'question_purpose',None)!='VALIDATION':return
    declared=' '.join(((packet.get('restored_v3') or {}).get('details') or {}).get('services') or []).casefold()
    stem=candidate.question.casefold()
    for mode in ('walk-in','dine-in'):
        if re.search(mode.replace('-','[- ]?'),stem) and not re.search(mode.replace('-','[- ]?'),declared):
            raise WorkflowHeld('QG_UNDECLARED_FULFILMENT_MODE')


def request_hold(source, objective_id, purpose):
    """Block only the measurement that requires unresolved confirmed stimulus."""
    conflicts=source.payload.get('business_conflicts',[])
    if objective_id not in ('O01','O02','O03','O04','O05','O06'):
        objective=next((o for o in source.objectives if o.objective_id==objective_id),None)
        if objective is None or not objective.eligible():
            return 'ADDITIONAL_OBJECTIVE_NOT_AUTHORIZED'
        if not objective.ready_for(purpose):
            return 'ADDITIONAL_OBJECTIVE_MEASUREMENT_NOT_READY'
    if purpose=='VALIDATION' and objective_id=='O04' and any(c['code']=='SERVICE_MODEL_NOT_OFFERED' for c in conflicts):
        return 'SERVICE_MODEL_CONFLICT'
    if purpose=='VALIDATION' and objective_id=='O03' and source.offer.missing():
        return 'MISSING_EXACT_OFFER_TERMS'
    return None


def prepare_requests(engine, *, actor_id,assessment_id,objective_ids,quantity,question_counts=None,request_purposes=None,feedback=None):
    """Plan the individual requests for one round.

    ``feedback`` carries the validator's own reason from an earlier round, keyed
    by objective. It is appended to the instruction so a recovery dispatch knows
    what the previous attempt got wrong; it never overrides the instrument, the
    intent or the confirmed facts, and it is empty for a first round.
    """
    ids=list(dict.fromkeys(objective_ids))
    if not ids or type(quantity) is not int or not 1<=quantity<=20:
        raise WorkflowHeld('LEGACY_QG_INVALID_REQUEST_PLAN')
    counts=question_counts or {o:quantity//len(ids)+(i<quantity%len(ids)) for i,o in enumerate(ids)}
    if set(counts)-set(ids) or sum(counts.values())!=quantity or any(type(n) is not int or n<0 for n in counts.values()):
        raise WorkflowHeld('LEGACY_QG_INVALID_REQUEST_PLAN')
    if request_purposes is not None:
        if set(request_purposes)!=set(ids) or sum(map(len,request_purposes.values()))!=quantity:
            raise WorkflowHeld('LEGACY_QG_INVALID_REQUEST_PLAN')
        if any(any(p not in ('VALIDATION','EXPLORATION') for p in v) for v in request_purposes.values()):
            raise WorkflowHeld('LEGACY_QG_INVALID_REQUEST_PLAN')
    requests,held=[],[]
    number=0
    purpose_ordinals={}
    # Owner-approved, assessment-scoped adaptive measurements that have no
    # persisted question yet. They are asked for by intent, so the request
    # carries the declared role and applicability instead of being flattened to
    # an unrelated independent item. Nothing here applies to another assessment.
    from sitewise.project1 import assessment_measurement_declarations as declarations
    from sitewise.project1.questionnaire_measurement_plan import declared_plan_for_intent
    declared_pending=declarations.pending(assessment_id)
    declared_plans=declarations.plan_rows(assessment_id)
    for oid in ids:
        probe,_=build_input(engine,actor_id=actor_id,assessment_id=assessment_id,objective_ids=[oid])
        from sitewise.project1.additional_measurement_intents import coverage
        intent_rows = coverage(probe.objectives[0], probe.bcb_packet)
        intents = [(r['purpose'], r['instruction']) for r in intent_rows] or INTENTS.get(oid) or [
            ('VALIDATION', 'Measure the admitted objective as defined: '+probe.facts.objective_text)]
        declared_for_objective=[m for m in declared_pending
                                if str(m.get('objective_id'))==oid]
        if request_purposes is not None:
            if declared_for_objective:
                # A declaration is the authoritative plan for this objective, so
                # each named purpose consumes one declared measurement of that
                # purpose. A purpose the declaration does not define is refused
                # rather than satisfied with an invented construct; naming fewer
                # purposes is how a targeted recovery asks for the remainder.
                remaining=list(declared_for_objective)
                plan=[]
                for purpose in request_purposes[oid]:
                    match=next((m for m in remaining if str(m['purpose'])==str(purpose)),None)
                    if match is None:
                        raise WorkflowHeld('QG_DECLARED_MEASUREMENT_PURPOSE_MISMATCH')
                    remaining.remove(match)
                    plan.append({'purpose':str(match['purpose']),
                                 'intent':str(match['construct']),'declared':match})
            else:
                used = {}
                plan = []
                for purpose in request_purposes[oid]:
                    matches = [pair for pair in intents if pair[0] == purpose]
                    if not matches:
                        raise WorkflowHeld('LEGACY_QG_INTENT_PURPOSE_NOT_SUPPORTED')
                    index = used.get(purpose, 0)
                    plan.append({'purpose':purpose,'intent':matches[index % len(matches)][1],
                                 'declared':None})
                    used[purpose] = index + 1
        elif declared_for_objective:
            # No purpose was named, so the declaration alone decides what this
            # objective asks for; nothing outside it is invented for the
            # objective, and no unrelated intent is substituted by position.
            plan=[{'purpose':str(m['purpose']),'intent':str(m['construct']),'declared':m}
                  for m in declared_for_objective]
        else:
            wanted=list(range(counts.get(oid,0)))
            # The caller named no purpose, so the first defined intent used to
            # win by position. For an objective with a separate exploration
            # construct (O03), that meant asking for the exact-offer validation
            # even when the declaration only supports exploration, and the
            # request was held for a purpose nobody had chosen. Order the
            # defined intents by what the confirmed declaration authorizes, then
            # take the requested number; a purpose that is still held keeps its
            # own hold entry rather than being silently replaced.
            probe,_=build_input(engine,actor_id=actor_id,assessment_id=assessment_id,objective_ids=[oid])
            explore_ok=any(getattr(o,'objective_id',None)==oid and getattr(o,'exploration_ready',False)
                           for o in (getattr(probe,'objectives',None) or ()))
            if explore_ok:
                authorized=sorted(range(len(intents)),
                    key=lambda i:(request_hold(probe,oid,intents[i][0]) is not None,i))
                ordinals=authorized
            else:
                ordinals=list(range(len(intents)))
            plan=[{'purpose':intents[ordinals[i % len(ordinals)]][0],
                   'intent':intents[ordinals[i % len(ordinals)]][1],'declared':None}
                  for i in wanted]
        for ordinal,entry in enumerate(plan):
            purpose,intent=entry['purpose'],entry['intent']
            number+=1
            source,p=build_input(engine,actor_id=actor_id,assessment_id=assessment_id,objective_ids=[oid])
            if entry['declared'] is not None:
                # Declared measurements are dispatched by intent: the declared
                # role, population, applicability and prerequisite are carried
                # into the request instead of being flattened to an
                # unrelated independent item.
                intent_id=str(entry['declared']['intent_id'])
                selected_intent=None
                declared=declared_plans.get(intent_id) or declarations.plan_row(entry['declared'])
            else:
                if ordinal >= len(intents):
                    intent += (' Develop a distinct, nonredundant measurement within this construct and purpose; '
                        'do not paraphrase another item or invent a new obligation. Abstain if no distinct meaningful item remains.')
                selected_intent = next((r for r in intent_rows if r['purpose']==purpose and intent.startswith(r['instruction'])), None)
                intent_id = selected_intent['intent_id'] if selected_intent else None
                declared = declared_plan_for_intent(intent_id)
            reason = (selected_intent['blocker'] if selected_intent else None) or request_hold(source,oid,purpose)
            if reason:
                held.append({'request_number':number,'objective_id':oid,'purpose':purpose,
                             'measurement_intent_id':intent_id,'scope':'QUESTION_PURPOSE','reason':reason})
                continue
            scope_request_input(source,oid,purpose)
            from sitewise.project1.qg_contract import ABSTENTION_CODES,MISSING_FACT_CODES
            # An authoritative plan row outranks the catalogue's coarse role
            # vocabulary: it is the only place a conditional follow-up and its
            # prerequisite can be declared. Without such a row the measurement
            # stays independent, which is the correct default rather than an
            # invented dependency.
            declared_role = (declared or {}).get('measurement_role')
            if declared_role == 'CONDITIONAL_FOLLOW_UP' and not (declared or {}).get('applicability_prerequisites'):
                raise WorkflowHeld('QG_CONDITIONAL_FOLLOW_UP_PREREQUISITE_REQUIRED')
            source.payload['individual_request']={'request_number':number,'objective_request_number':ordinal+1,
                'maximum_questions':1,'question_purpose':purpose,'measurement_intent':intent,
                'measurement_intent_id':intent_id,
                'measurement_role':declared_role or (selected_intent['role'] if selected_intent else None),
                'declared_measurement_plan':declared,
                'instructions':(
                    'Return one legacy candidate. Generate DRAFT with fixed_measurement whenever a grounded, answerable measurement within this objective and purpose remains possible. '
                    'Unknown customer preferences are research targets, not missing business prerequisites. EXPLORATION may use relevant explicitly hypothetical products, services, features and occasions; never assert they are confirmed offerings. '
                    'A business conflict blocks only a measurement that genuinely depends on the unresolved fact. Reference periods are needed only for constructs that require a time window. '
                    'Keep the intended construct. If legitimate narrowing or a segment-identification support item is necessary, disclose it in construct_interpretation and limitations; do not claim the support item measures segment interest. '
                    'Registry authority is server-bound; verification of respondent membership is a later sampling/interpretation requirement, not proof required before proposing an item.'
                    + ((' Correction required by the previous attempt: ' + feedback[oid]) if (feedback or {}).get(oid) else '')),
                'accepted_abstention_codes':list(ABSTENTION_CODES),'accepted_missing_fact_codes':list(MISSING_FACT_CODES),
                'abstention_instruction':'Abstain only if no scientifically meaningful, source-grounded and answerable measurement remains within this authorized objective and purpose. State the specific dependency and use an accepted code; uncertainty alone is not a reason to abstain.'}
            source.question_purpose=purpose
            # The slot descriptor needs an ordinal per (objective, purpose): two
            # measurements of the same objective and purpose are otherwise
            # indistinguishable, and the second would try to spend the first
            # one's single-use consent.
            slot_key=(oid,purpose)
            ordinal=purpose_ordinals.get(slot_key,0)
            purpose_ordinals[slot_key]=ordinal+1
            requests.append((source,p,{'request_number':number,'objective_id':oid,'purpose':purpose,'measurement_intent':intent,'measurement_intent_id':intent_id,'ordinal':ordinal}))
    return requests,held


def project_candidate(candidate,source,*,key):
    """Lossless legacy-to-existing-pool representation, not content validation."""
    m=candidate.fixed_measurement
    denominator=candidate.denominator_specification
    separate=[]
    # A subgroup base is not the one partition this release adapter represents.
    # Refuse ambiguity rather than recoding a valid non-member as nonresponse.
    if re.search(r'\bmember (?:denominator|base)\b',denominator,re.I):
        raise WorkflowHeld('LEGACY_POOL_DENOMINATOR_MAPPING_REQUIRED')
    for clause in re.split(r'[;.]|\bbut\b',denominator,flags=re.I):
        if 'numerator' in clause.casefold():
            continue
        exclusion=(re.search(r'^\s*excluded\b[^:]*:',clause,re.I)
            or re.search(r'\b(?:are|is)\s+(?:excluded|non-substantive)',clause,re.I)
            or re.search(r'\bexcluded from (?:that |the |all )?(?:\w+ )?denominator',clause,re.I))
        if exclusion:
            separate.extend(code for code in candidate.response_codes
                if re.search(r'\b'+re.escape(code)+r'\b',clause))
        else:
            for code in candidate.response_codes:
                if re.search(r'\b'+re.escape(code)+r'\b\s+(?:(?:is|are|responses?|respondents?)\s+)*(?:reported separately|excluded|not included)',clause,re.I):
                    separate.append(code)
    separate=list(dict.fromkeys(separate))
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
        'measurement_intent_id':source.payload.get('individual_request',{}).get('measurement_intent_id'),
        'measurement_role':source.payload.get('individual_request',{}).get('measurement_role'),
        'declared_measurement_plan':source.payload.get('individual_request',{}).get('declared_measurement_plan'),
        'restored_decision_id':next((o.decision_ref.removeprefix('decision:') for o in source.objectives
            if getattr(o,'decision_ref',None) and o.objective_id.startswith('AO')),None),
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


def generate(engine, *, actor_id,assessment_id,confirmation_id,context_id,objective_ids,quantity,model=None,consent_id=None,question_counts=None,request_purposes=None,output_token_limit=4000,recovery_rounds=None,artifacts_root=None,feedback=None,recovery_of_campaign_id=None):
    """Execute separately consented individual requests with bounded concurrency.

    A shortfall is recovered automatically, for a bounded number of rounds. The
    rule is ``Remaining = MAX(0, Requested - Successfully Persisted)``, computed
    independently per objective, and a recovery round asks only for that
    difference: questions that were already persisted are never regenerated and
    their provenance is untouched.

    Recovery is not a retry. A retry re-sends a request that already ran; every
    recovery dispatch is a new request, consumes its own pre-granted consent slot
    and is recorded as its own attempt. That is why the campaign has one parent
    identity and one child per round, and why the execution budget is counted in
    slots rather than in wall-clock time.
    """
    campaign_start=perf_counter()
    from datetime import datetime,timezone
    from pathlib import Path
    from threading import Lock
    from uuid import uuid4
    from sitewise.services.qg_v7_generation import _authority,_bind,ALLOWED_MODELS
    from sitewise.services import qg_v7_execution as permissions
    from sitewise.services.qg_generation_status import read as execution_status
    from sitewise.services.qg_recovery import (
        Budget,MAX_RECOVERY_ROUNDS,classify,next_round,recovery_targets,remaining_by_objective,total)
    previous=execution_status(engine,actor_id=actor_id,assessment_id=assessment_id,
        confirmation_id=confirmation_id,context_id=context_id)
    if previous['unresolved']:raise WorkflowHeld('QG_EXECUTION_UNRESOLVED_CHECK_STATUS')
    # A manual retry completes named slots of the parent scope, so every plan it
    # builds -- its first round and any automatic recovery round -- must be
    # numbered in the parent's ordinal space. ``None`` for an ordinary campaign,
    # which then keeps the local 0..n-1 enumeration it has always used.
    recovery_slot_ordinals=None
    if recovery_of_campaign_id:
        from sitewise.services.qg_generation_scope import slot_ordinals_from_scope
        recovery_slot_ordinals=slot_ordinals_from_scope(previous.get('generation_scope'))
    requests,held=prepare_requests(engine,actor_id=actor_id,assessment_id=assessment_id,
                                  objective_ids=objective_ids,quantity=quantity,question_counts=question_counts,request_purposes=request_purposes,feedback=feedback)
    if recovery_slot_ordinals is not None:
        from sitewise.services.qg_generation_scope import rebind_requests
        requests=rebind_requests(requests,recovery_slot_ordinals)
    if not requests: raise WorkflowHeld('LEGACY_QG_NO_EXECUTABLE_REQUESTS')
    if recovery_of_campaign_id:
        # A retry may only spend the eligible slots the server derived. The
        # preview, consent grant and this dispatch all validate the same plan.
        from sitewise.services.qg_generation_scope import assert_plan_matches_scope
        assert_plan_matches_scope(previous.get('generation_scope'),
            [info for _,_,info in requests], recovery_of_campaign_id)
    # The owner's selected default, not the EE-01 explanation constant: that one
    # is sealed into stored explanation identities and must not move.
    # Consent and dispatch must resolve the same default; see
    # qg_v7_execution.default_qg_model().
    model=model or permissions.default_qg_model()
    if model not in ALLOWED_MODELS: raise WorkflowHeld('LEGACY_QG_MODEL_NOT_AUTHORIZED')
    # The authorized alternate, when this deployment has one. ``None`` is the
    # normal case and leaves every dispatch exactly as it was: no sibling
    # adapter is built, no backup slot is minted and no rescue is advertised
    # that the disclosure would refuse one gate later.
    backup_model=permissions.qg_backup_model()
    if not config.tokenharbor_available(): raise WorkflowHeld('PROVIDER_NOT_CONFIGURED')
    adaptive=adaptive_enabled()
    prompt=PROMPTS[active_prompt_key()]
    plan_provenance=[]
    if adaptive:
        # One server-owned plan per consented dispatch, injected before the
        # execution manifest is issued so the exact plan is covered by consent
        # and by the prompt fingerprint. Nothing here approves a routing rule.
        from sitewise.services.adaptive_generation_context import inject_application_plan
        for source,p,info in requests:
            provenance=inject_application_plan(source,info)
            plan_provenance.append({'request_number':info.get('request_number'),
                'objective_id':info.get('objective_id'),'purpose':info.get('purpose'),**provenance})
    max_rounds=MAX_RECOVERY_ROUNDS if recovery_rounds is None else max(0,min(int(recovery_rounds),MAX_RECOVERY_ROUNDS))
    limits=permissions.execution_limits(output_token_limit)
    # One slot per planned request per authorized round. The budget is expressed
    # in the units this deployment can actually enforce; cost is not invented.
    # One slot per planned request per authorized round. A rescue on the
    # alternate model consumes its own reservation, so when one is authorized
    # the worst case is twice the plan -- exactly the ``backup_calls`` the
    # manifest discloses. With no backup authorized this is byte-for-byte the
    # number it always was, so no existing envelope or acknowledgement moves.
    capacity=max(1,len(requests))*(1+max_rounds)*(2 if backup_model else 1)
    if previous.get('acknowledged_unavailable_outputs'):
        ceiling=(previous.get('active_recovery_acknowledgement') or {}).get('cumulative_dispatch_ceiling',33)
        capacity=min(capacity,max(0,ceiling-previous['dispatch_accounting']['reserved_dispatches']))
    budget=Budget(capacity,capacity*limits['maximum_output_tokens'])
    budget_lock=Lock()
    campaign_id=str(uuid4())
    # ``artifacts_root`` exists so offline verification can run the whole loop,
    # recovery included, without writing into the deployment's evidence tree.
    base=Path(artifacts_root) if artifacts_root else Path(__file__).resolve().parents[3]/'var'/'legacy_qg_individual'
    # A manual retry names the campaign whose outstanding scope it completes.
    # The server verifies that the parent belongs to the same owner binding;
    # all cumulative counts are then derived from artifacts and committed rows,
    # never from a client-side sum. An additional generation request omits this
    # field and opens its own scope.
    scope_id=campaign_id
    recovery_parent=str(recovery_of_campaign_id) if recovery_of_campaign_id else None
    if recovery_parent:
        parent=base/str(assessment_id)/recovery_parent
        parent_summary=json.loads((parent/'summary.json').read_text(encoding='utf-8')) if (parent/'summary.json').exists() else None
        parent_plan=json.loads((parent/'plan.json').read_text(encoding='utf-8')) if (parent/'plan.json').exists() else None
        parent_confirmation=str((parent_plan or {}).get('confirmation_id') or (parent_summary or {}).get('confirmation_id') or '')
        parent_context=str((parent_plan or {}).get('context_id') or (parent_summary or {}).get('context_id') or '')
        if not parent_summary and not parent_plan:raise WorkflowHeld('QG_RECOVERY_SCOPE_CAMPAIGN_NOT_FOUND')
        if parent_confirmation and parent_confirmation!=str(confirmation_id):raise WorkflowHeld('QG_RECOVERY_SCOPE_BINDING_MISMATCH')
        if parent_context and parent_context!=str(context_id):raise WorkflowHeld('QG_RECOVERY_SCOPE_BINDING_MISMATCH')
        scope_id=str((parent_summary or {}).get('scope_id') or recovery_parent)
    root=base/str(assessment_id)/campaign_id
    previous_pool_retirement=None
    if not recovery_parent:
        # A full regeneration starts a clean active workflow: the previous
        # campaign's confirmed selection is retired with append-only DESELECT
        # events, so historical questions cannot satisfy the new pool, and the
        # owner must confirm the questions this attempt produces. A targeted
        # retry keeps the parent's scope and must not discard valid work.
        #
        # The retirement is *staged*, not performed here. Until this campaign has
        # persisted a question the previous generation is still the active one
        # (``active_generation`` only promotes a group that produced questions),
        # so withdrawing its confirmed selections now would leave a failed
        # attempt with an active generation and an empty pool. Activation and
        # retirement therefore happen together, after the first persisted row;
        # this call is the fail-fast check that the retirement will be legal at
        # all, and it writes nothing.
        from sitewise.services import v7_question_selection as selection
        scope_binding=requests[0][0].binding
        previous_pool_retirement=selection.reset_confirmed_pool(engine,actor_id=actor_id,
            assessment_id=assessment_id,revision=scope_binding.revision,
            confirmation_id=scope_binding.confirmation_id,
            context_packet_hash=scope_binding.bcb_fingerprint,dry_run=True,
            rationale=('Full Question Generation regeneration: the previous active confirmed '
                       'pool is retired and the newly generated questions must be confirmed.'))
        previous_pool_retirement['applied']=False
    def retire_previous_pool_once():
        """Withdraw the previous selection, but only once this campaign is real.

        Called after every round that persisted at least one question, so the
        replacement generation and the retirement of its predecessor become one
        transition. A campaign that persists nothing leaves the previous pool
        exactly as it was.
        """
        if previous_pool_retirement is None or previous_pool_retirement['applied'] or not persisted:
            return
        try:
            applied=selection.reset_confirmed_pool(engine,actor_id=actor_id,
                assessment_id=assessment_id,revision=scope_binding.revision,
                confirmation_id=scope_binding.confirmation_id,
                context_packet_hash=scope_binding.bcb_fingerprint,
                rationale=('Full Question Generation regeneration: the previous active confirmed '
                           'pool is retired and the newly generated questions must be confirmed.'))
        except WorkflowHeld as exc:
            # The binding moved while the campaign ran. The new generation is
            # still authoritative for the pool (selection is scope-filtered), so
            # the campaign's questions are not discarded; the unretired events
            # are reported instead of being silently swallowed.
            previous_pool_retirement.update(applied=True,retirement_refused=getattr(exc,'code',str(exc)))
            return
        previous_pool_retirement.update(applied,applied=True)
    root.mkdir(parents=True,exist_ok=False)
    def save(path,value):
        path.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    requested_by_objective={}
    for _,_,info in requests:
        requested_by_objective[info['objective_id']]=requested_by_objective.get(info['objective_id'],0)+1
    original_binding=requests[0][0].binding
    slot=0
    rounds=[];all_questions=[];persisted=[];campaign_plan=[];all_results=[]
    def prepare_round(round_requests,round_index):
        """Issue one consent per request for this round, before the first POST."""
        prepared=[]
        with engine.begin() as conn:
            _bind(conn,actor_id)
            for source,p,info in round_requests:
                source.execution_limits={**limits,'maximum_concurrency':max(1,min(10,len(round_requests)))}
                if str(confirmation_id)!=p['confirmation_id'] or str(context_id)!=p['context_id']:
                    raise WorkflowHeld('LEGACY_QG_CONTEXT_MISMATCH')
                # The configured identity policy must reach this adapter. It was
                # omitted here, so the deployment's documented tolerance for the
                # free-tier alias never applied to the QG dispatch path: every
                # call to ``deepseek-v4.1-flash:free`` was answered by
                # ``deepseek-v4.1-flash`` and refused as PROVIDER_MODEL_MISMATCH
                # before the body was persisted. Measured live on
                # fa3f8b7b-92df-45bb-9a38-e58e0764e40b: five slots, five
                # refusals, zero questions. The sibling V7 path and ``qg_live``
                # already pass it; this was the one construction site that did
                # not, which is why the defect only appeared on real execution.
                adapter=provider.TokenHarbor(config.settings.tokenharbor_api_key,enabled=True,model=model,
                    structured_mode=config.settings.tokenharbor_structured_mode,timeout=source.execution_limits['timeout_seconds'],
                    identity_exception=config.settings.tokenharbor_model_identity_exception,
                    max_tokens=source.execution_limits['maximum_output_tokens'])
                messages=prompt.messages(source.payload,CompactFixedOptionCandidate.model_json_schema())
                payload=adapter.prepare_payload(messages,CompactFixedOptionCandidate)
                authority=_authority(conn,assessment_id=assessment_id,confirmation_id=confirmation_id,
                                     revision=p['revision'],objective_id=info['objective_id'],
                                     restored_decisions=p.get('restored_decisions'))
                # An explicit consent id is only ever the slot it was granted for:
                # round 0, single request. A recovery dispatch resolves its own
                # pre-granted slot and can never borrow that id.
                explicit=consent_id if (round_index==0 and len(round_requests)==1) else None
                auth=permissions.issue(_TransactionEngine(conn),actor_id=actor_id,source=source,provenance=p,
                    authority=authority,model=model,consent_id=explicit,
                    objective_id=info['objective_id'],round_index=round_index,
                    purpose=info['purpose'],ordinal=info.get('ordinal',0))
                # The sibling adapter is identical in credentials, endpoint,
                # structured mode, timeout and identity policy, and differs only
                # in the model identity -- so a rescue cannot become a second,
                # silently differently-configured provider. It is carried, not
                # dispatched: the authorization for it is issued only if the
                # primary ends in a conclusive refusal.
                #
                # ``with_model`` is asked for rather than assumed. An adapter that
                # cannot produce a sibling has no alternate identity to rescue on,
                # so the slot simply has no backup -- which is the documented
                # no-backup shape rather than a hard failure of a generation that
                # would otherwise have succeeded on the primary. Assuming it was
                # present turned every scripted/diagnostic adapter into an
                # AttributeError the moment the deployment switched the fallback on.
                backup=None
                if backup_model and hasattr(adapter,'with_model'):
                    backup={'adapter':adapter.with_model(backup_model),'model':backup_model,
                            'authority':authority,'source':source,'provenance':p}
                prepared.append((source,p,info,adapter,messages,payload,auth,backup))
        return prepared
    def dispatch_authorized_backup(*,primary_exc,adapter,directory,backup,messages,record,source,info):
        """At most one attempt on the disclosed alternate model, or ``None``.

        ``None`` means the primary's failure stands unchanged. Eligibility is
        the shared policy (``model_fallback.decide``): only a conclusive provider
        refusal qualifies. An unknown outcome -- a timeout whose request may
        already have been processed -- is *never* retried on another model,
        because that would be a second generation rather than a recovery.

        Returns ``(raw, answering_adapter)`` on success so the caller can record
        which model actually answered.
        """
        from sitewise.project1 import model_fallback
        # Read the model off the adapter rather than assuming it: a test double
        # need not carry one, and an adapter built by ``with_model`` carries its
        # own. ``getattr`` also keeps a fake from turning a provider refusal into
        # an AttributeError, which would disguise the real failure classification.
        primary_model=getattr(adapter,'model',None)
        if backup is None:
            record['fallback']={'attempted':False,'reason':'NO_AUTHORIZED_BACKUP',
                                'primary_model':primary_model}
            return None
        decision=model_fallback.decide(primary_exc)
        record['fallback']={'attempted':False,'decision':decision.as_dict(),
                            'primary_model':primary_model}
        if not decision.eligible:
            # Unknown outcomes, credential/payment refusals and validation
            # failures all leave the primary's failure standing. A fallback is
            # not a way around a refusal.
            return None
        backup_adapter=backup['adapter'];backup_name=backup['model']
        backup_adapter.evidence_path=directory/'provider_response_fallback.json'
        try:
            backup_auth=permissions.issue(engine,actor_id=actor_id,source=backup['source'],
                provenance=backup['provenance'],authority=backup['authority'],
                model=backup_name,consent_id=None,objective_id=info['objective_id'],
                round_index=info.get('round',0),purpose=info['purpose'],
                ordinal=info.get('ordinal',0))
        except WorkflowHeld as refused:
            record['fallback'].update({'outcome':'REFUSED',
                'refusal':getattr(refused,'code',str(refused))})
            return None
        with budget_lock:
            allowed,blocked=budget.reserve(str(backup_auth['authorization_id']),
                objective_id=info['objective_id'],
                estimated_tokens=source.execution_limits['maximum_output_tokens'])
        if not allowed:
            record['fallback'].update({'outcome':'REFUSED',
                'refusal':blocked or 'QG_EXECUTION_BUDGET_EXHAUSTED'})
            return None
        try:
            qg_attempt.reserve(engine,actor_id=actor_id,authorization_id=backup_auth['authorization_id'],
                assessment_id=assessment_id,confirmation_id=confirmation_id,
                assessment_revision=backup['provenance']['revision'],objective_decision_id=None,
                v7_consent_id=backup_auth['v7_consent_id'])
        except WorkflowHeld as refused:
            # The slot could not be claimed, so nothing is dispatched and the
            # reservation is given back rather than left spent.
            with budget_lock:
                budget.reconcile(str(backup_auth['authorization_id']),None,attempted=False)
            record['fallback'].update({'outcome':'REFUSED',
                'refusal':getattr(refused,'code',str(refused))})
            return None
        started=perf_counter()
        try:
            raw=backup_adapter.complete(messages,CompactFixedOptionCandidate)
        except Exception as failed:
            record['fallback'].update({'outcome':'FAILED','model':backup_name,
                'detail':getattr(failed,'code',str(failed)),'error_type':type(failed).__name__,
                'seconds':round(perf_counter()-started,3)})
            return None
        record['fallback'].update({'outcome':'RETURNED','model':backup_name,
            'seconds':round(perf_counter()-started,3),
            'authorization_id':str(backup_auth['authorization_id'])})
        return raw,backup_adapter
    def execute_one(item):
        source,p,info,adapter,messages,payload,auth,backup=item
        start=perf_counter();stamp=datetime.now(timezone.utc).isoformat()
        record={**info,'prompt_version':prompt.version,'prompt_sha256':prompt.fingerprint,
            'bcb_revision':p['revision'],'bcb_fingerprint':p['bcb_fingerprint'],'started_at':stamp,
            'input_bytes':len(json.dumps(payload).encode()),'model':model,'authorization_id':auth['authorization_id'],
            'validation_seconds':None,'persistence_seconds':None,'persisted_question_ids':[],
            'run_id':None,'validation_result':'NOT_RUN','cloud_attempted':False}
        if adaptive:
            record['measurement_plan']=next((v for v in plan_provenance
                if v.get('request_number')==info.get('request_number')),None)
        directory=root/str(info['slot']);directory.mkdir()
        save(directory/'request.json',{'messages':messages,'input':source.payload,'payload':payload})
        save(directory/'started.json',record)
        adapter.evidence_path=directory/'provider_response.json'
        raw=None;question=None;provider_started=None
        # Which adapter actually answered. It starts as the primary and is
        # replaced only when an authorized backup returns a body, so the
        # execution receipt names the model that produced the answer rather
        # than the one that was attempted first.
        dispatch_adapter=adapter
        try:
            # Revalidate the current persisted context immediately before dispatch.
            fresh,fp=build_input(engine,actor_id=actor_id,assessment_id=assessment_id,
                                 objective_ids=[info['objective_id']])
            if fresh.binding!=source.binding: raise WorkflowHeld('LEGACY_QG_CONTEXT_MISMATCH')
            with engine.connect() as authority_conn:
                _bind(authority_conn, actor_id)
                current_authority = _authority(authority_conn, assessment_id=assessment_id,
                    confirmation_id=confirmation_id, revision=p['revision'], objective_id=info['objective_id'],
                    restored_decisions=fp.get('restored_decisions'))
                if current_authority.get('decision_id') != p.get('restored_decisions', {}).get(info['objective_id']):
                    raise WorkflowHeld('QG_V7_ADDITIONAL_APPROVAL_NOT_CURRENT')
            # The budget is checked here, not before planning: a round may be
            # planned and still lose its last slot to a sibling dispatch.
            with budget_lock:
                allowed,blocked=budget.reserve(str(auth['authorization_id']),objective_id=info['objective_id'],
                    estimated_tokens=source.execution_limits['maximum_output_tokens'])
            if not allowed:
                raise WorkflowHeld(blocked or 'QG_EXECUTION_BUDGET_EXHAUSTED')
            record['budget_reserved']=True
            # Budget is retained before the durable single-use consent is spent.
            qg_attempt.reserve(engine,actor_id=actor_id,authorization_id=auth['authorization_id'],
                assessment_id=assessment_id,confirmation_id=confirmation_id,assessment_revision=p['revision'],
                objective_decision_id=None,v7_consent_id=auth['v7_consent_id'])
            with _PROVIDER_SLOTS:
                provider_started=perf_counter();record['cloud_attempted']=True
                record['provider_started_campaign_seconds']=provider_started-campaign_start
                try:
                    raw=adapter.complete(messages,CompactFixedOptionCandidate)
                except WorkflowHeld as primary_exc:
                    # One bounded recovery on the disclosed alternate model, and
                    # only for a conclusive provider refusal. Anything else --
                    # including an unknown outcome -- re-raises the original
                    # failure unchanged, so the primary's attempt keeps its own
                    # receipt and no duplicate generation is triggered.
                    rescued=dispatch_authorized_backup(primary_exc=primary_exc,adapter=adapter,
                        directory=directory,backup=backup,messages=messages,record=record,
                        source=source,info=info)
                    if rescued is None:
                        raise
                    raw,dispatch_adapter=rescued
            raw=json.loads(json.dumps(raw,default=str))
            record['provider_seconds']=round(perf_counter()-provider_started,3)
            save(directory/'candidate.json',raw)
            record['candidate']=raw
            validation_start=perf_counter()
            try:
                candidate=validate_fixed_candidate(raw,source.facts,
                    supported_formats=frozenset({'SINGLE_CHOICE','BINARY_CHOICE','ORDERED_SCALE','NUMERIC_RANGE_OPTIONS','MULTIPLE_CHOICE'}),
                    approved_population=None,period_required=False,population_basis='PROPOSED_NOT_CONFIRMED')
                if candidate.decision=='DRAFT':validate_attribute_roles(candidate,source)
                if candidate.decision=='ABSTAIN_NEEDS_REVIEW':
                    record.update(validation_result='ABSTAINED',reason=candidate.abstention_code or 'MISSING_BUSINESS_FACTS',candidate=candidate.model_dump(mode='json',by_alias=True))
                else:
                    # Existing persisted questions are duplicate references, never coverage.
                    prior=[r for r in qg_v7_store.read(engine,actor_id=actor_id,assessment_id=assessment_id)['questions'] if r.get('state')!='REJECTED']
                    from sitewise.project1.qg_fixed_options import equivalent_question_measurement
                    projected = project_candidate(candidate,source,key='TMP_DUPLICATE_CHECK')
                    if any(equivalent_question_measurement(projected.model_dump(mode='json'), q)
                           for q in getattr(source,'fixed_bank_questions',[])):
                        raise WorkflowHeld('QG_DUPLICATE_EXISTING_QUESTION')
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
        finally:
            if record.get('budget_reserved'):
                with budget_lock:
                    budget.reconcile(str(auth['authorization_id']),adapter.last_execution
                        if record['cloud_attempted'] else None,attempted=record['cloud_attempted'])
        if provider_started is not None and 'provider_seconds' not in record:
            record['provider_seconds']=round(perf_counter()-provider_started,3)
        execution=dict(dispatch_adapter.last_execution or {},execution_mode='LIVE',model_provider='tokenharbor',
                       duration_seconds=record.get('provider_seconds'))
        # Model provenance: the adapter that answered, plus the fallback
        # decision itself (attempted / eligible / outcome). An auditor can then
        # tell a primary answer from a rescued one without reading the artifacts.
        if record.get('fallback') is not None:
            execution['fallback']=record['fallback']
            if record['fallback'].get('outcome')=='RETURNED':
                execution['answered_by_fallback']=True
        record['execution']=execution
        output=SimpleNamespace(generated_questions=[question] if question else [],model_dump=lambda **kw:{'candidate':raw,'validation_result':record['validation_result'],'reason':record.get('reason')})
        if record['cloud_attempted']:
            persistence_start=perf_counter()
            try:
                receipt={'context_id':str(context_id),'context_packet_hash':p['bcb_fingerprint'],
                    'prompt_version':prompt.version,'prompt_sha256':prompt.fingerprint,'input_adapter':active_service_version(),'restored_decision_id':auth.get('restored_decision_id'),
                    'measurement_intent_id':info.get('measurement_intent_id'),
                    # Server-owned plan provenance. Persisted because the QG
                    # response contract never echoes the measurement role, and
                    # the confirmed pool must be able to state it authoritatively.
                    'measurement_plan':record.get('measurement_plan'),
                    'validation':digest({'candidate':raw,'validation_result':record['validation_result']}),
                    'generation_contract':'P1-QG-FIXED-OPTION-1.0','validator':'validate_fixed_candidate',
                    'request':info,'campaign_id':campaign_id,'round':info.get('round',0),'raw_response':raw,'validation_result':record['validation_result'],
                    'reason':record.get('reason'),'execution':execution}
                execution.setdefault('model_requested',model)
                written=qg_v7_store.persist(engine,actor_id=actor_id,source=source,output=output,receipt=receipt,
                    authorization_id=auth['authorization_id'],execution=execution)
                record.update(run_id=written['run_id'],persisted_question_ids=written['questions_created'])
                record['already_existed_question_ids']=written.get('questions_already_existed',[])
                record['persisted_question']=question.model_dump(mode='json') if question and written['questions_created'] else None
            except WorkflowHeld as exc:
                if str(exc) in ('QG_DUPLICATE_EXISTING_QUESTION','QG_DUPLICATE_MEASUREMENT'):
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
    def run_round(round_requests,held_round,round_index,requested_round):
        """Prepare and execute one round; returns its results and plan rows."""
        nonlocal slot
        # Ordinal within (objective, purpose) must match the enumeration the
        # consent envelope used, or the dispatch would present a descriptor that
        # no granted slot matches.
        ordinals={}
        for source,p,info in round_requests:
            slot+=1
            info['slot']=slot
            info['round']=round_index
            if recovery_slot_ordinals is not None:
                # A retry's slot identity belongs to the parent scope and does
                # not move between its rounds: the envelope granted one slot per
                # round *per ordinal*. Renumbering from zero here would address a
                # different granted slot than the one the preview disclosed.
                continue
            key=(info['objective_id'],info['purpose'])
            info['ordinal']=ordinals.get(key,0)
            ordinals[key]=info['ordinal']+1
        prepared=prepare_round(round_requests,round_index)
        plan_rows=[{**info,'authorization_id':auth['authorization_id'],'round':round_index}
                   for _,_,info,_,_,_,auth,_ in prepared]
        campaign_plan.extend(plan_rows)
        save(root/'plan.json',{'campaign_id':campaign_id,'assessment_id':str(assessment_id),
            'confirmation_id':str(confirmation_id),'context_id':str(context_id),
            'scope_id':scope_id,'recovery_of_campaign_id':recovery_parent,
            'requested_count':quantity,'maximum_recovery_rounds':max_rounds,'held':held,
            'requests':campaign_plan,
            'rounds':[{'round':r.get('round'),'label':r.get('label')} for r in rounds]})
        results=[]
        if prepared:
            # Connections, transactions, adapters and evidence directories are never shared.
            with ThreadPoolExecutor(max_workers=min(MAX_CONCURRENCY,limits['maximum_concurrency'],len(prepared))) as executor:
                futures=[executor.submit(execute_one,item) for item in prepared]
                for future in as_completed(futures):
                    record=future.result()
                    results.append(record)
                    persisted.extend(record['persisted_question_ids'])
                    if record.get('persisted_question'): all_questions.append(record['persisted_question'])
                    save(root/'progress.json',{'campaign_id':campaign_id,'round':round_index,
                        'results':results,'held':held})
        results.sort(key=lambda r:r['request_number'])
        all_results.extend(results)
        return results,plan_rows,held_round
    def binding_current():
        """The assessment must still be the one the envelope was granted for.

        The rebuild used to pass every objective in the campaign, but the input
        builder is single-objective by contract
        (``LEGACY_QG_INDIVIDUAL_REQUEST_REQUIRED``), so the rebuild always
        raised and this check answered False. Every campaign with more than one
        objective therefore skipped its recovery rounds and reported
        ``ASSESSMENT_BINDING_CHANGED`` -- a false reason that made an
        unrecoverable campaign look like a concurrent edit.

        The binding carries no per-objective field, so rebuilding it for the
        first planned request is enough: that is the request whose binding was
        captured as ``original_binding``.
        """
        try:
            fresh,_=build_input(engine,actor_id=actor_id,assessment_id=assessment_id,
                objective_ids=[requests[0][2]['objective_id']])
            return fresh.binding==original_binding
        except (WorkflowHeld,KeyError,TypeError):
            return False
    persisted_by_objective={}
    feedback=dict(feedback or {})
    failed_purposes={}
    round_index=0
    pending=(requests,held,quantity)
    while True:
        round_requests,held_round,requested_round=pending
        if round_index>0 and not binding_current():
            rounds.append({'round':round_index,'label':f'Recovery {round_index}','skipped':True,
                           'stopped_because':'ASSESSMENT_BINDING_CHANGED',
                           'detail':'The confirmed assessment, revision or context changed during the campaign.'})
            break
        try:
            results,plan_rows,held_round=run_round(round_requests,held_round,round_index,requested_round)
        except WorkflowHeld as exc:
            # Consent that expired, was revoked or no longer binds stops the
            # campaign — but it must not discard the rounds already paid for.
            # Record the refused round and return the same partial summary a
            # finished campaign returns, so saved questions stay reviewable.
            code=getattr(exc,'code',str(exc))
            rounds.append({'round':round_index,
                'label':'Initial' if round_index==0 else f'Recovery {round_index}',
                'requested':requested_round,'dispatched':0,'persisted':0,
                'held':len(held_round or []),
                'accounting':campaign_accounting(requested_round,held_round or [],[],[],finished=True),
                'verdicts':[],'outcome_counts':{},'refused_because':code,
                'stopped_because':'AUTHORIZATION_REFUSED',
                'detail':'The execution consent for this round is no longer valid.',
                'remaining_after':dict(remaining_by_objective(requested_by_objective,persisted_by_objective))})
            break
        # The replacement generation now exists, so retiring its predecessor's
        # confirmed selection is no longer a premature withdrawal. No-op on a
        # round that persisted nothing, and after the first application.
        retire_previous_pool_once()
        account=campaign_accounting(requested_round,held_round,results,plan_rows,finished=True)
        for outcome in account['outcomes']:
            if outcome['outcome']=='SUCCESSFULLY_PERSISTED':
                oid=outcome.get('objective_id')
                persisted_by_objective[oid]=persisted_by_objective.get(oid,0)+len(outcome['question_ids'])
        verdicts=[]
        for outcome in account['outcomes']:
            verdict=classify(outcome['outcome'],outcome.get('reason'))
            verdict.update(request_number=outcome['request_number'],
                           objective_id=outcome.get('objective_id'),
                           purpose=outcome.get('purpose'),round=round_index)
            verdicts.append(verdict)
        # Only this round's outstanding purposes may be recovered. Keeping a
        # prior round's failures here can regenerate a purpose that just saved.
        failed_purposes={}
        for verdict in verdicts:
            if verdict['disposition']!='RECOVERABLE':continue
            oid=verdict.get('objective_id')
            if not oid:continue
            if verdict.get('purpose'):failed_purposes.setdefault(oid,[]).append(verdict['purpose'])
            if verdict.get('feedback'):
                existing=feedback.get(oid,'')
                if verdict['feedback'] not in existing:
                    feedback[oid]=(existing+' '+verdict['feedback']).strip()
        remaining=remaining_by_objective(requested_by_objective,persisted_by_objective)
        rounds.append({'round':round_index,
            'label':'Initial' if round_index==0 else f'Recovery {round_index}',
            'requested':requested_round,'dispatched':sum(r['cloud_attempted'] for r in results),
            'persisted':account['persisted_count'],'held':len(held_round),
            'accounting':account,
            'verdicts':[{k:v for k,v in verdict.items() if k in
                         ('request_number','objective_id','purpose','outcome','category','label','disposition','recoverable')}
                        for verdict in verdicts],
            'outcome_counts':account['outcome_counts'],
            'remaining_after':dict(remaining)})
        save(root/'progress.json',{'campaign_id':campaign_id,'round':round_index,
            'results':results,'held':held,'rounds':rounds})
        unresolved=any(v['disposition']=='RECONCILE_FIRST' for v in verdicts)
        # Progress means the round persisted at least one new question. A round
        # that persisted nothing for the remaining slots has no measurement
        # capacity left, whatever the failure code said.
        progress=account['persisted_count']>0
        decision=next_round(round_index=round_index,maximum_rounds=max_rounds,remaining=remaining,
            verdicts=verdicts,budget=budget,unresolved=unresolved,progress=progress or round_index==0)
        rounds[-1]['stopped_because']=decision['stopped_because']
        if not decision['run']:
            break
        targets=recovery_targets(remaining=remaining,verdicts=verdicts,budget=budget)
        if not targets:
            rounds[-1]['stopped_because']='NO_RECOVERABLE_FAILURE'
            break
        purposes={oid:[(failed_purposes.get(oid) or ['VALIDATION'])[min(i,len(failed_purposes.get(oid) or ['VALIDATION'])-1)]
                       for i in range(count)] for oid,count in targets.items()}
        try:
            recovery_requests,recovery_held=prepare_requests(engine,actor_id=actor_id,assessment_id=assessment_id,
                objective_ids=list(targets),quantity=sum(targets.values()),question_counts=targets,
                request_purposes=purposes,feedback=feedback)
            if recovery_slot_ordinals is not None:
                # Same ordinal space as the retry's first round. A recovery round
                # inside a retry re-asks a subset of the scope's slots, so it must
                # not mint numbers the scope does not own; addressing it from zero
                # is what would let it present a descriptor no consent covers.
                from sitewise.services.qg_generation_scope import rebind_requests
                recovery_requests=rebind_requests(recovery_requests,recovery_slot_ordinals)
        except WorkflowHeld as exc:
            rounds[-1]['stopped_because']='RECOVERY_PLAN_REFUSED'
            rounds[-1]['detail']=getattr(exc,'code',str(exc))
            break
        if not recovery_requests:
            rounds[-1]['stopped_because']='NO_MEASUREMENT_CAPACITY'
            break
        round_index+=1
        pending=(recovery_requests,recovery_held,sum(targets.values()))
    execution={'execution_mode':'LIVE','model_requested':model,'sequential':False,
        'maximum_concurrency':limits['maximum_concurrency'],'automatic_retries':False,
        'automatic_recovery_rounds':max_rounds,'recovery_rounds_used':max(0,len([r for r in rounds if 'accounting' in r])-1),
        'total_seconds':round(perf_counter()-campaign_start,3),
        'dispatches':sum(r.get('dispatched',0) for r in rounds if 'accounting' in r),
        'budget':budget.snapshot()}
    summary={'contract_version':'P1-QG-FIXED-OPTION-1.0','service_version':active_service_version(),'campaign_id':campaign_id,
        'scope_id':scope_id,'recovery_of_campaign_id':recovery_parent,
        'run_id':next((r['run_id'] for r in all_results if r.get('run_id')),None),
        'objective_ids':objective_ids,'requested_count':quantity,
        'generated_count':len(all_questions),'shortfall':max(0,quantity-len(all_questions)),
        'questions':all_questions,'results':all_results,
        'held_objectives':held,'persisted_question_ids':persisted,'rounds':rounds,
        # Evidence that activating this generation and retiring its predecessor
        # were one transition: ``applied`` is false when nothing was persisted.
        'previous_pool_retirement':previous_pool_retirement,
        'maximum_recovery_rounds':max_rounds,'execution':execution,'fielding_authorized':False}
    summary['accounting']=campaign_totals(quantity,rounds,held)
    summary['performance']=performance(all_results,wall_seconds=execution['total_seconds'])
    summary['yield']=yield_report(quantity,requested_by_objective,persisted_by_objective)
    summary['artifacts_directory']=str(root)
    save(root/'summary.json',summary)
    return summary


def yield_report(requested_count,requested_by_objective,persisted_by_objective):
    """Generation yield, overall and per objective, from persisted rows only."""
    persisted=sum(persisted_by_objective.values())
    return {'requested':requested_count,'persisted':persisted,
        'shortfall':max(0,requested_count-persisted),
        # A legacy campaign could return two questions for one request, so
        # persisted rows may outnumber the requested quantity. Yield is the
        # completion ratio against what was asked for, so it is capped; the
        # surplus is reported separately rather than hidden inside 150%.
        'over_delivered':max(0,persisted-requested_count),
        'percent':min(100,round(100*persisted/requested_count)) if requested_count else 0,
        'outcome':('COMPLETE' if persisted>=requested_count else ('PARTIAL' if persisted else 'NONE')),
        'by_objective':[{'objective_id':oid,'requested':wanted,
                         'persisted':persisted_by_objective.get(oid,0),
                         'shortfall':max(0,wanted-persisted_by_objective.get(oid,0))}
                        for oid,wanted in requested_by_objective.items()]}


def campaign_totals(requested_count,rounds,held):
    """One campaign-level account across every round, with its own slot numbers.

    ``requested_count`` stays the number the owner asked for: a campaign that
    needed three rounds to produce ten questions is ten requested, ten persisted
    — not thirty requested. What the extra rounds consumed is reported separately
    as dispatches and provider calls.
    """
    reports=[r for r in rounds if 'accounting' in r]
    outcomes=[]
    for report in reports:
        for outcome in report['accounting']['outcomes']:
            outcomes.append({**outcome,'round':report['round']})
    counts={c:sum(o['outcome']==c for o in outcomes) for c in (
        'HELD_BEFORE_DISPATCH','PENDING','RUNNING','SUCCESSFULLY_PERSISTED','ALREADY_EXISTED',
        'PROVIDER_EXECUTION_FAILED','VALIDATION_REJECTED','DUPLICATE_REJECTED','ABSTAINED','PERSISTENCE_FAILED','CANCELLED_OR_INTERRUPTED')}
    persisted=sum(len(o['question_ids']) for o in outcomes if o['outcome']=='SUCCESSFULLY_PERSISTED')
    categories={}
    from sitewise.services.qg_recovery import classify
    for outcome in outcomes:
        if outcome['outcome']=='SUCCESSFULLY_PERSISTED':continue
        verdict=classify(outcome['outcome'],outcome.get('reason'))
        categories[verdict['category']]=categories.get(verdict['category'],0)+1
    return {'requested_count':requested_count,'planned_executable':sum(r['accounting']['planned_executable'] for r in reports),
        'terminal_executable':sum(r['accounting']['terminal_executable'] for r in reports),
        'persisted_count':persisted,'shortfall':max(0,requested_count-persisted),
        'over_delivered':max(0,persisted-requested_count),
        'outcomes':outcomes,'outcome_counts':counts,
        'rounds_completed':len(reports),'provider_calls_planned':sum(r['dispatched'] for r in reports),
        'failure_categories':categories,
        'execution_percent':round(100*sum(r['accounting']['terminal_executable'] for r in reports)/max(1,sum(r['accounting']['planned_executable'] for r in reports))),
        'yield_percent':min(100,round(100*persisted/requested_count)) if requested_count else 0}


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


def campaign_accounting(requested, held, results, requests=None, *, finished=False):
    """One exclusive outcome per requested slot; persistence is receipt-based."""
    held_by={int(r['request_number']):r for r in held}
    done={int(r['request_number']):r for r in results}
    planned={int(r['request_number']):r for r in requests or []}
    outcomes=[]
    for number in range(1,requested+1):
        r=done.get(number)
        if number in held_by: category='HELD_BEFORE_DISPATCH'; detail=held_by[number]
        elif r:
            detail=r; reason=str(r.get('reason',''))
            if r.get('persistence_error'):category='PERSISTENCE_FAILED'
            elif r.get('persisted_question_ids'):category='SUCCESSFULLY_PERSISTED'
            elif r.get('already_existed_question_ids'):category='ALREADY_EXISTED'
            elif 'DUPLICATE' in reason:category='DUPLICATE_REJECTED'
            elif r.get('validation_result')=='ABSTAINED':category='ABSTAINED'
            elif r.get('validation_result')=='REJECTED':category='VALIDATION_REJECTED'
            elif r.get('validation_result')=='EXECUTION_FAILED':category='PROVIDER_EXECUTION_FAILED' if r.get('cloud_attempted') else 'CANCELLED_OR_INTERRUPTED'
            else:category='PERSISTENCE_FAILED'
        else:
            detail=planned.get(number,{})
            category='CANCELLED_OR_INTERRUPTED' if finished else ('RUNNING' if detail.get('started_at') else 'PENDING')
        outcomes.append({'request_number':number,'outcome':category,'objective_id':detail.get('objective_id'),
            'purpose':detail.get('purpose'),'reason':detail.get('reason') or detail.get('persistence_error'),
            'authorization_id':detail.get('authorization_id'),'question_ids':detail.get('persisted_question_ids',[])})
    counts={c:sum(r['outcome']==c for r in outcomes) for c in (
        'HELD_BEFORE_DISPATCH','PENDING','RUNNING','SUCCESSFULLY_PERSISTED','ALREADY_EXISTED',
        'PROVIDER_EXECUTION_FAILED','VALIDATION_REJECTED','DUPLICATE_REJECTED','ABSTAINED','PERSISTENCE_FAILED','CANCELLED_OR_INTERRUPTED')}
    executable=requested-counts['HELD_BEFORE_DISPATCH']
    terminal=executable-counts['PENDING']-counts['RUNNING']
    persisted=sum(len(r['question_ids']) for r in outcomes if r['outcome']=='SUCCESSFULLY_PERSISTED')
    return {'requested_count':requested,'planned_executable':executable,'terminal_executable':terminal,
        'persisted_count':persisted,'shortfall':max(0,requested-persisted),
        'over_delivered':max(0,persisted-requested),'outcomes':outcomes,'outcome_counts':counts,
        'execution_percent':round(100*terminal/executable) if executable else 100,
        'yield_percent':min(100,round(100*persisted/requested)) if requested else 0}
