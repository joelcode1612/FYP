"""Read-only Stage 2 required declarations; never objective readiness counts."""
from sitewise.modules.decision_engine.domain.m2_rules import missing_required_items,resolve_m2_items


def project(items,answers):
    # M2Service has already applied the registered Restored V3 runtime. Do not
    # reactivate an inactive adaptive item by applying generic requiredness again.
    applicable=[i for i in items if i.get('effective_required') is not False]
    resolved=resolve_m2_items(applicable,answers)
    missing=set(missing_required_items(applicable,answers))
    fields={}
    for item in resolved:
        key=item['item_key']
        if key not in missing:continue
        fields[key]={'field_id':key,'name':item.get('question_text') or key,
            'stage':'Business Description','stage_key':'business_requirements',
            'explanation':'Complete and save this required business declaration in Stage 2.'}
    return {'verified':True,'missing_inputs':list(fields.values()),'missing_count':len(fields),
        'basis':'STAGE_2_EFFECTIVE_REQUIRED_DECLARATIONS','measurement_prerequisites_included':False}


def read(service,assessment_id,actor_id):
    data=service.read_assessment(assessment_id,actor_id)
    result=project(data['items'],data['answers'])
    result.update(assessment_id=str(assessment_id),assessment_revision=data['assessment']['revision'],
        confirmed_context_current=data['current_confirmation_valid'])
    return result
