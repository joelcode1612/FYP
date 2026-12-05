"""The live compact wire must require the citations its validator enforces."""
import pytest
from pydantic import ValidationError
from sitewise.project1.qg_fixed_options import CompactFixedOptionCandidate

def test_compact_schema_requires_citations_without_adding_response_duplicates():
    schema = CompactFixedOptionCandidate.model_json_schema()
    assert 'used_confirmed_facts' in schema['required']
    assert 'denominator_specification' in schema['required']
    assert schema['properties']['denominator_specification']['maxLength']==500
    assert 'response_codes' not in schema['properties']
    assert 'response_options' not in schema['properties']

def test_missing_citations_cannot_silently_default_to_empty():
    with pytest.raises(ValidationError) as failure:
        CompactFixedOptionCandidate.model_validate({
            'decision': 'DRAFT', 'question': 'How interested are you?',
            'justification': 'Measures the proposed concept.'})
    assert any(e['loc']==('used_confirmed_facts',) for e in failure.value.errors())

def test_information_preference_limitation_is_not_an_optimal_price_claim():
    from sitewise.project1.qg_contract import prohibited_claim_findings
    findings=prohibited_claim_findings('No selection implies acceptability, willingness to pay or an optimal price.')
    assert findings and all(f['negated'] for f in findings)
    assert any(not f['negated'] for f in prohibited_claim_findings('A selection establishes an optimal price.'))
    assert any(not f['negated'] for f in prohibited_claim_findings('No selection implies demand, but this establishes an optimal price.'))

def test_reviewed_membership_linkage_does_not_invent_historical_visitor_group():
    from sitewise.services.routing_pool_integration import segment_interest_linkage
    def item(purpose,codes):
        return {'objective_id':'O06','question_purpose':purpose,'candidate_id':purpose,
            'v7_question':{'options':[{'code':c} for c in codes],
                'measurement_rules':{'non_substantive_codes':['PREFER_NOT_TO_SAY']}}}
    result=segment_interest_linkage([item('EXPLORATION',['OFFICE_WORKER','NOT_OFFICE_WORKER','PREFER_NOT_TO_SAY']),
        item('VALIDATION',['LOW','MID','HIGH','PREFER_NOT_TO_SAY'])])['O06']
    assert result['state']=='QUESTION_VERSIONS_LINKED_EVIDENCE_PENDING'
    assert result['overlap_code'] is None
    assert result['nonresponse_code']=='PREFER_NOT_TO_SAY'
