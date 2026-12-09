"""Dynamic manifest adapter over the existing release store and TransitionDesign.

No fixed questionnaire substitution, fielding decision or routing adoption occurs.
"""
from copy import deepcopy
import re
from sitewise.domain.customer_questionnaire import digest
from sitewise.domain.cq_runtime import CqRefused

CONTRACT='cq-dynamic-manifest/1'
SOURCE_HASH=digest({'contract':CONTRACT,'routing':'TransitionDesign','answers':'CUST03'})


def _enforce_release_quantity(*, questions=None, question_ids=None, stage):
    """CP15 ceiling at the release boundary; a refusal never truncates."""
    from sitewise.project1.contracts import WorkflowHeld
    from sitewise.services.confirmed_question_pool import (
        POOL_QUANTITY_REFUSAL, enforce_maximum, enforce_maximum_count,
    )
    try:
        if questions is not None:
            return enforce_maximum(questions, stage=stage)
        return enforce_maximum_count(
            count=len(question_ids or ()), fixed_count=None,
            generated_count=None, question_ids=question_ids or (), stage=stage)
    except WorkflowHeld as exc:
        raise CqRefused(POOL_QUANTITY_REFUSAL, 409) from None


def is_dynamic(manifest):return manifest.get('contract_version')==CONTRACT


def build(pool,bundle,*,binding,notice):
    from sitewise.services.questionnaire_composition import build_additional_item
    from sitewise.services.cq_release_builder import _additional_item
    _enforce_release_quantity(questions=pool.get('questions') or [],
                              stage='DYNAMIC_CQ_RELEASE_BUILD')
    questions=[]
    for index,candidate in enumerate(pool['questions']):
        if (not candidate.get('v7_question') or candidate.get('execution_mode')!='LIVE'
            or candidate.get('selection_confirmed') is not True or candidate.get('accepted_for_questionnaire') is not True):
            raise CqRefused('CQ_DYNAMIC_LIVE_CONFIRMED_POOL_REQUIRED',409)
        item=_additional_item(build_additional_item(candidate,order=index),
            {'item_show_gate':{},'gate':{'token_predicates':{'Q01_ELIGIBLE':{}}}})
        item.update(type=item['validation']['type'],dependencies=[],stimulus_dependencies=[],gate_token='ADOPTED_TRANSITION_DESIGN')
        questions.append(item)
    if not questions:raise CqRefused('CQ_CONFIRMED_POOL_REQUIRED',409)
    policy={'version':'TransitionDesign/'+bundle['design_digest'],'q01_option_state_map':{},
        'confirmed_pool_transitions':deepcopy(bundle)}
    identity=digest({'binding':binding,'questions':questions,'policy':policy,'notice':notice['notice_hash']})
    text='\n\n'.join(d['statement'] for d in notice['disclosures'] if d.get('statement'))
    manifest={'contract_version':CONTRACT,'builder_version':CONTRACT,'lane':'ENTREPRENEUR_SPECIFIC',
        'version':identity,'bank_version':'dynamic-'+identity[:48],'spec_version':CONTRACT,
        'title':'Customer questionnaire','locales':['EN'],'questions':questions,
        'authorized_question_ids':[q['id'] for q in questions],'source_hash':SOURCE_HASH,
        'policy_hash':digest(policy),'policy_version':policy['version'],'assignment':deepcopy(binding),
        'consent_version':notice['notice_hash'],'consent_text':{'EN':text},
        'consent_notice_hash':notice['notice_hash'],'stimuli':{},'stimulus_order':[],
        'optional_context':False,'mode':'C0','q02_policy':'UNDECIDED'}
    verify(manifest,policy)
    return manifest,policy


def verify(manifest,policy):
    from sitewise.project1.routing_design_engine import (
        internal_fact_ids, transition_design_from_dict, transition_digest,
    )
    from sitewise.project1.routing_design_engine import TransitionRefused
    try:
        questions=manifest['questions'];ids=[q['id'] for q in questions]
        _enforce_release_quantity(question_ids=ids,
                                  stage='DYNAMIC_CQ_RELEASE_VERIFY')
        bundle=policy['confirmed_pool_transitions'];design=transition_design_from_dict(bundle['design'])
        # A ready-set design carries server-owned derived nodes alongside the
        # respondent questions. They are computed from a primary answer and are
        # never asked, so they can never be manifest items; comparing the full
        # node set with the manifest refused every adaptive questionnaire at the
        # release boundary. The respondent-facing nodes must still match exactly,
        # and the derived nodes remain validated by transition_design_from_dict
        # (ready-set policy plus derived-fact contract) above.
        respondent_nodes={q.question_id for q in design.questions}-set(internal_fact_ids(design))
        if (not is_dynamic(manifest) or manifest['source_hash']!=SOURCE_HASH
            or manifest['policy_hash']!=digest(policy) or not ids or len(set(ids))!=len(ids)
            or manifest['authorized_question_ids']!=ids or manifest['locales']!=['EN']
            or not bundle.get('adoption_ids') or bundle['design_digest']!=transition_digest(design)
            or respondent_nodes!=set(ids)
            or bundle['question_versions']!={q['id']:q['version'] for q in questions}):
            raise ValueError('binding')
        for q in questions:
            node=next(n for n in design.questions if n.question_id==q['id'])
            if (not re.fullmatch(r'v7:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',q['id'])
                or not re.fullmatch('[0-9a-f]{64}',q['version']) or not q.get('measurement_specification')
                or len(q['codes'])<2 or len(set(q['codes']))!=len(q['codes'])
                or q['validation']['codes']!=q['codes'] or q['validation']['id']!=q['id']
                or tuple(q['codes'])!=node.codes or q['required_for_answer']!=node.required
                or set(q['labels']['EN'])!=set(q['codes']) or not q['wording']['EN']
                or q['stimulus_dependencies'] or q['dependencies']):raise ValueError('question')
    except (KeyError,TypeError,ValueError,TransitionRefused):
        raise CqRefused('CQ_DYNAMIC_RELEASE_BINDING_INVALID',503) from None


def seed_route(manifest):
    """Only seed the existing TransitionDesign interpreter; these are not gates."""
    return [{'slot_id':q['id'],'question_id':q['id'],'verdict':'SHOWN',
        'reason':'AR_PENDING_EVALUATION','state':'PENDING','event_id':None,'value':None,
        'context_digest':digest([manifest['version'],q['id']]),'gate':'ADOPTED_TRANSITION_DESIGN',
        'facts':{},'runtime_version':CONTRACT} for q in manifest['questions']],{}
