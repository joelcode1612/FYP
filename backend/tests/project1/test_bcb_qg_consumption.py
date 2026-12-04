from types import SimpleNamespace
from sitewise.project1.qg_v7_input import confirmed_facts,offer_from_packet
from sitewise.project1.measurement_stimulus import from_packet
from sitewise.services.legacy_qg_generation import scope_request_input,request_hold
from sitewise.project1.qg_fixed_options import equivalent_question_measurement


def packet():
    d={'exact':False,'products':['Other beverages','Bread and pastries'],
       'services':['Delivery','Takeaway'],'features':['Advance ordering','Quick collection'],'occasion':'Social visit'}
    return {'context_version':'BCB-RESTORED-V3/1',
      'restored_v3':{'fixed':{'F2':'Café','F3':'Students','F4':'Below RM10','F5':['Financial planning']},
        'details':d,'adaptive':{'A5':'Walking'},'property':{'id':'MD-test','address':'Alma','state':'Pulau Pinang'}},
      'source_references':{'snapshot_digest':'snapshot', 'answer_revisions':[
        {'item_key':'V3_DETAILS','answer_revision_id':'details-revision','value':{**d,'exact':'NO'}},
        {'item_key':'A5','answer_revision_id':'travel-revision','value':'Walking'},
        {'item_key':'F5','answer_revision_id':'prep-revision','value':['Financial planning']}]},
      'measurement_readiness':[{'id':'O02','ready':True},{'id':'O03','ready':False}],
      'objective_definitions':[{'id':'O02','definition':'Product categories'}],
      'deterministic_findings':[]}


def test_details_keep_the_exact_supporting_revision_and_list_values():
    facts=confirmed_facts(packet(),offer_refs={})
    relevant=[f for f in facts if any(t in f.value for t in ('product categories','fulfilment formats','Customer-facing features','Intended occasion'))]
    assert len(relevant)==4 and all(f.source_ref=='bcb:V3_DETAILS@details-revision' for f in relevant)
    assert next(f for f in facts if 'Preparations completed' in f.value).source_ref=='bcb:F5@prep-revision'
    assert next(f for f in facts if 'Walking' in f.value).value.startswith('Expected customer travel mode')


def test_reference_sharing_never_discards_distinct_confirmed_attributes():
    p=packet();facts=confirmed_facts(p,offer_refs={})
    s=SimpleNamespace(payload={'contract_version':'test','schema_version':'test',
        'confirmed_bcb_projection':[f.model_dump() for f in facts],'business_conflicts':[]},
        bcb_packet=p,facts=SimpleNamespace(objective_text='Product preference'),
        binding=SimpleNamespace(bcb_fingerprint='frozen'),objective_definition={},prior_question_measurements=[])
    scope_request_input(s,'O02','VALIDATION')
    text=' '.join(f['value'] for f in s.payload['confirmed_facts']['facts'])
    for value in ['Delivery','Takeaway','Advance ordering','Quick collection','Social visit','Bread and pastries']:
        assert value in text
    a=s.payload['semantic_attributes'];assert a['expected_customer_travel_mode']=='Walking'
    assert a['service_fulfilment_formats']==['Delivery','Takeaway']
    assert a['customer_segments']=='Students' and a['ordering_capabilities']==['Advance ordering']
    assert s.payload['measurement_readiness']['ready'] is True


def test_categories_and_budget_band_do_not_complete_an_exact_offer():
    p=packet();offer,_,_=offer_from_packet(p)
    assert offer.missing()
    assert request_hold(SimpleNamespace(offer=offer,payload={}), 'O03','VALIDATION')=='MISSING_EXACT_OFFER_TERMS'
    stimulus=from_packet(p)
    assert stimulus['product_categories']==['Other beverages','Bread and pastries']
    assert stimulus['service_modes']==['Delivery','Takeaway']
    assert 'product_name' not in stimulus and 'price_myr' not in stimulus


def test_declared_exact_offer_reads_restored_details_and_source_revision():
    p=packet();details=p['restored_v3']['details'];details.update(exact=True,product='Named bread',portion='1 portion',price='RM5',fulfil='Takeaway',charges='No mandatory extra charge')
    p['source_references']['answer_revisions'][0]['value']=dict(details)
    offer,refs,_=offer_from_packet(p)
    assert not offer.missing()
    assert set(refs.values())=={'bcb:V3_DETAILS@details-revision'}


def test_exact_offer_gaps_name_every_missing_stage2_field():
    """An incomplete declaration reports the exact fields, not a vague hold."""
    from sitewise.project1.qg_v7_input import exact_offer_gaps,OFFER_FIELD_LABELS
    assert exact_offer_gaps(packet()) == [
        'Product name', 'Quantity / portion', 'Total price (RM)',
        'Service format', 'Charge condition',
    ]
    assert len(OFFER_FIELD_LABELS) == 5


def test_exact_offer_hold_reason_names_fields_and_is_silent_when_complete():
    """The Stage 4 blocking text comes from the same parser as the verdict."""
    from sitewise.project1.qg_v7_input import exact_offer_hold_reason
    assert exact_offer_hold_reason(packet()) == (
        'Exact offer incomplete: Product name, Quantity / portion, '
        'Total price (RM), Service format, Charge condition. '
        'Declare these in Stage 2.'
    )
    p = packet(); details = p['restored_v3']['details']
    details.update(exact=True, product='Flat White', portion='12 oz',
                   price='12.00', fulfil='Takeaway',
                   charges='All charges included')
    p['source_references']['answer_revisions'][0]['value'] = dict(details)
    assert exact_offer_hold_reason(p) == ''


def test_complete_valid_offer_makes_o03_ready_without_any_override():
    """All five valid terms in the confirmed BCB are enough by themselves."""
    from sitewise.project1.qg_v7_input import _readiness,exact_offer_gaps
    p=packet();details=p['restored_v3']['details']
    details.update(exact=True, product='Flat White', portion='12 oz',
                   price='12.00', fulfil='Takeaway', charges='All charges included')
    p['source_references']['answer_revisions'][0]['value']=dict(details)
    p['measurement_readiness']=[{'id':'O02','ready':True},{'id':'O03','ready':True}]
    offer,_,_=offer_from_packet(p)
    assert offer.missing() == []
    assert exact_offer_gaps(p) == []
    assert _readiness(p, offer)['O03'] is True


def test_incomplete_offer_stays_held_even_if_the_engine_row_is_ready():
    """A stale or over-generous engine row cannot by itself unlock O03."""
    from sitewise.project1.qg_v7_input import _readiness
    p=packet()
    p['measurement_readiness']=[{'id':'O03','ready':True}]
    offer,_,_=offer_from_packet(p)
    assert _readiness(p, offer)['O03'] is False


def test_duplicate_semantics_cross_objectives_but_distinct_populations_survive():
    left={'stem':'Which product do you prefer?','objective_id':'O01','question_purpose':'VALIDATION',
      'response_format':'SINGLE_CHOICE','min_selections':1,'max_selections':1,
      'options':[{'code':'A','label':'Bread'},{'code':'B','label':'Beverages'}],
      'measurement_rules':{'construct':'Product preference','population':'Students','interpretation':'Share choosing each product'}}
    right={**left,'stem':'Choose your preferred category.','objective_id':'O02',
      'options':[{'code':'X','label':'Beverages'},{'code':'Y','label':'Bread'}]}
    assert equivalent_question_measurement(left,right)
    right={**right,'measurement_rules':{**right['measurement_rules'],'population':'Non-students'}}
    assert not equivalent_question_measurement(left,right)


def test_walking_does_not_authorize_walk_in_validation_but_exploration_remains_possible():
    import pytest
    from sitewise.project1.contracts import WorkflowHeld
    from sitewise.services.legacy_qg_generation import validate_attribute_roles
    source=SimpleNamespace(bcb_packet=packet(),question_purpose='VALIDATION')
    candidate=SimpleNamespace(question='How interested are you in this café with walk-in service?')
    with pytest.raises(WorkflowHeld,match='QG_UNDECLARED_FULFILMENT_MODE'):
        validate_attribute_roles(candidate,source)
    source.question_purpose='EXPLORATION'
    candidate.question='If available hypothetically, would you prefer dine-in or takeaway?'
    validate_attribute_roles(candidate,source)
