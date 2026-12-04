"""Scoped synthetic interpretation policy inside the existing explanation engine.

Pure packet/validation helpers. No provider, store, authentication or new engine.
The service must first resolve the snapshot/chart through its existing run grant.
"""
from copy import deepcopy
from sitewise.project1.contracts import WorkflowHeld,digest

LEGACY_PROMPT_VERSION='EE01-EXPLANATION-SYNTHETIC-TECHNICAL-1'
PROMPT_VERSION='EE01-EXPLANATION-SYNTHETIC-TECHNICAL-2'
SUPPORTED_PROMPTS=frozenset({LEGACY_PROMPT_VERSION,PROMPT_VERSION})
SCOPE='AUTHORIZED_SYNTHETIC_TECHNICAL_INTERPRETATION/1'
LIMITATION=('Synthetic technical testing evidence only. These simulated responses do not establish real customer demand, market preferences or financial viability. Production report admission remains held.')


def enabled(packet):
    t=packet.get('technical_interpretation') or {}
    return (t.get('scope')==SCOPE and t.get('real_reportable') is False
        and t.get('snapshot_id')==packet.get('snapshot_id')
        and t.get('source_fingerprint')==packet.get('source_fingerprint')
        and t.get('context_hash')==packet.get('context_id')
        and t.get('origin')=='SYNTHETIC_TEST')


def bind(packet,chart):
    """Called only after server-owned dynamic_chart verified the preview grant."""
    spec=chart['spec'];m=spec['measurement']
    if (spec['source_provenance']!='SYNTHETIC_TEST'
        or spec['render_state']!='SYNTHETIC_PREVIEW_ONLY'
        or spec['evidence_context_hash']!=packet['context_id']
        or spec['question_id']!=packet['question']['question_id']
        or spec['question_version']!=packet['measurement_ruleset_id']
        or spec['admission']['real_reportable'] is not False):
        raise WorkflowHeld('EXPLANATION_TECHNICAL_SOURCE_INVALID')
    checks=[{'code':o['code'],'label':o['label'],'count':o['count'],
             'denominator':m['V'],'percentage':o.get('percentage')} for o in spec['options']]
    if not checks or not (0<=m['V']<=m['A']<=m['S']<=m['Q']):
        raise WorkflowHeld('EXPLANATION_TECHNICAL_SOURCE_INVALID')
    hi=max(o['count'] for o in checks);lo=min(o['count'] for o in checks)
    claim='TECH:'+packet['snapshot_id']
    packet=deepcopy(packet)
    packet['technical_interpretation']={'scope':SCOPE,'origin':'SYNTHETIC_TEST',
        'real_reportable':False,'snapshot_id':packet['snapshot_id'],
        'source_fingerprint':packet['source_fingerprint'],'context_hash':packet['context_id'],
        'question_id':spec['question_id'],'question_version':spec['question_version'],
        'counts':m,'options':checks,'highest_codes':[o['code'] for o in checks if o['count']==hi],
        'lowest_codes':[o['code'] for o in checks if o['count']==lo],
        'mandatory_limitation':LIMITATION,'claim_id':claim,
        'technical_authorization_basis':'EXPLICIT_OWNER_CP_EE01_EX_TECHNICAL_TEST_DECISION',
        'source_chart_sha256':digest(spec)}
    packet['reference_universe']=list(dict.fromkeys(packet['reference_universe']+[claim]))
    # This is a technical evidence reference; it is never inserted into the
    # immutable production readback's authorized_claims or admission records.
    return packet


def baseline(packet):
    from sitewise.project1.explanation_contracts import ExplanationOutput,SCHEMA_VERSION
    t=packet['technical_interpretation']
    return ExplanationOutput(schema_version=SCHEMA_VERSION,task_mode=packet['task_mode'],
        context_id=packet['context_id'],snapshot_id=packet['snapshot_id'],
        used_claim_ids=[t['claim_id']],headline='Synthetic technical interpretation pending',
        observation_interpretation='Persisted aggregate measurements are available for technical evaluation.',
        research_interpretation='This test evaluates measurement and explanation integration, not market findings.',
        planning_implication='Evaluate the technical pipeline only; no business recommendation is authorized.',
        limitations=LIMITATION,summary='Synthetic evidence remains excluded from production findings.',
        insufficient_evidence=False,missing_evidence_references=[],
        measurement_checks=t['options'],highest_codes=t['highest_codes'],lowest_codes=t['lowest_codes'])


def validate(candidate,packet):
    """Bind each echoed code/label/count/base/share and both extrema to EE-01."""
    if not enabled(packet):return 'EXPLANATION_TECHNICAL_AUTHORITY_INVALID'
    t=packet['technical_interpretation']
    actual=[o.model_dump() for o in candidate.measurement_checks]
    if actual!=t['options'] or candidate.highest_codes!=t['highest_codes'] or candidate.lowest_codes!=t['lowest_codes']:
        return 'EXPLANATION_TECHNICAL_EVIDENCE_MISMATCH'
    if candidate.used_claim_ids!=[t['claim_id']] or candidate.insufficient_evidence:
        return 'EXPLANATION_TECHNICAL_REFERENCE_MISMATCH'
    prose=' '.join((candidate.headline,candidate.observation_interpretation,candidate.research_interpretation,candidate.planning_implication,candidate.summary)).lower()
    import re
    # No synthetic evidence licenses actual respondent/customer preference claims.
    from sitewise.project1.explanation_execution import SUBSTANTIVE_CLAIM_PATTERNS,_SUBSTANTIVE_NEGATION
    for sentence in re.split(r'(?<=[.!?])\s+',prose):
        for pattern,_ in SUBSTANTIVE_CLAIM_PATTERNS:
            for match in re.finditer(pattern,sentence):
                if not any(n in sentence[:match.start()] for n in _SUBSTANTIVE_NEGATION):
                    return 'EXPLANATION_TECHNICAL_PRODUCTION_CLAIM'
    if LIMITATION not in candidate.limitations:
        return 'EXPLANATION_TECHNICAL_LIMITATION_MISSING'
    if candidate.origin=='LLM':
        # Exact code-bound evidence lines make swapped counts/shares detectable,
        # rather than merely admitting any numeral found elsewhere in the input.
        text=' '.join((candidate.headline,candidate.observation_interpretation,
            candidate.research_interpretation,candidate.planning_implication,candidate.summary))
        for o in t['options']:
            line=f"{o['code']}={o['count']}/{o['denominator']}; percentage={o['percentage'] if o['percentage'] is not None else 'WITHHELD'}"
            if line not in candidate.observation_interpretation:
                return 'EXPLANATION_TECHNICAL_CODE_VALUE_MISMATCH'
            text=text.replace(line,'')
        m=t['counts'];funnel=f"Q={m['Q']}; S={m['S']}; A={m['A']}; V={m['V']}"
        if funnel not in candidate.observation_interpretation:
            return 'EXPLANATION_TECHNICAL_FUNNEL_MISMATCH'
        text=text.replace(funnel,'')
        for o in t['options']:text=text.replace(o['label'],'')
        # Detect even terminal numerals (e.g. '30.') and signed/decimal forms.
        # EE-01 is the registered engine identity, not a measured quantity.
        text=text.replace('EE-01','')
        if re.search(r'\d',text):return 'EXPLANATION_TECHNICAL_UNBOUND_NARRATIVE_NUMBER'
        for title,key in (('Highest codes','highest_codes'),('Lowest codes','lowest_codes')):
            line=title+': '+', '.join(t[key])
            if line not in candidate.observation_interpretation:
                return 'EXPLANATION_TECHNICAL_COMPARISON_MISMATCH'
            text=text.replace(line,'')
        if re.search(r'\b(highest|lowest|leading|top|bottom|unique)\b|most selected|least selected',text,re.I):
            return 'EXPLANATION_TECHNICAL_UNBOUND_COMPARISON'
    return None


def output_type(packet):
    """Narrow the existing response contract to this exact request identity."""
    from typing import Literal
    from pydantic import create_model
    from sitewise.project1.explanation_contracts import ExplanationOutput
    return create_model('ExplanationOutput',__base__=ExplanationOutput,
        context_id=(Literal[packet['context_id']],...),
        snapshot_id=(Literal[packet['snapshot_id']],...),
        task_mode=(Literal[packet['task_mode']],...),
        origin=(Literal['LLM'],...))

def offline_report_fixture(snapshot,spec):
    """Authorized non-LLM technical fixture using the existing output contract.

    Values are copied from the verified ChartSpec, never recalculated by a model.
    This renderer grants no findings/admission and writes no explanation records.
    """
    from sitewise.project1.explanation_contracts import ExplanationOutput,SCHEMA_VERSION
    if (spec.get('source_provenance')!='SYNTHETIC_TEST'
        or spec.get('admission',{}).get('real_reportable') is not False
        or spec.get('question_id')!=snapshot['slot_id']
        or spec.get('question_version')!=snapshot['question_version']):
        raise WorkflowHeld('EXPLANATION_OFFLINE_FIXTURE_SOURCE_INVALID')
    m=spec['measurement'];states=snapshot.get('counts_json') or {}
    if not 0<=m['V']<=m['A']<=m['S']<=m['Q']:
        raise WorkflowHeld('EXPLANATION_OFFLINE_FIXTURE_COUNTS_INVALID')
    shown=spec['render_state']=='SYNTHETIC_PREVIEW_ONLY'
    if spec['render_state'] not in ('SYNTHETIC_PREVIEW_ONLY','NOT_SHOWN'):
        raise WorkflowHeld('EXPLANATION_OFFLINE_FIXTURE_DISCLOSURE_INVALID')
    observation=(f"Q={m['Q']}; S={m['S']}; A={m['A']}; V={m['V']}. ")
    if shown:
        observation+=' '.join(f"{o['label']} [{o['code']}]: {o['count']}; saved share of V: {o.get('percentage') if o.get('percentage') is not None else 'withheld'}." for o in spec['options'])
        observation+=f" Separately recorded: skipped {states.get('SKIPPED',0)}, refused {states.get('REFUSED',0)}, non-substantive {states.get('ANSWERED_NON_SUBSTANTIVE',0)}."
    else:observation+='Routing did not present this alternative. There is no response distribution, not zero customer demand.'
    candidate=ExplanationOutput(schema_version=SCHEMA_VERSION,task_mode='CLAIM_EXPLANATION',
        context_id=spec['evidence_context_hash'],snapshot_id=str(snapshot['id']),
        used_claim_ids=[],headline='Offline synthetic technical explanation',
        observation_interpretation=observation,
        research_interpretation='Question-version results only. Different constructs, alternatives and denominators remain separate; no objective-wide or segment-specific estimate is inferred.',
        planning_implication='Use this evidence to verify questionnaire, measurement and report integration. Complete unresolved research measurements before considering production interpretation.',
        limitations=LIMITATION+' O03 exact-price acceptability and full O05 feature importance remain unresolved. EVIDENCE_INSUFFICIENT is not complete research coverage.',
        summary='Authorized offline fixture; no cloud model ran and no production finding is admitted.',
        insufficient_evidence=True,missing_evidence_references=['SYNTHETIC_DATA_NOT_REPORTABLE'],origin='DETERMINISTIC_TEMPLATE')
    if len(observation)>2000:raise WorkflowHeld('EXPLANATION_OFFLINE_FIXTURE_TOO_LARGE')
    from sitewise.project1.explanation_execution import validate_authoritative,narrative_codes
    from sitewise.project1.explanation_contracts import extract_numbers
    from sitewise.project1.contracts import canonical,no_authority
    from sitewise.project1.explanation_prompt import PROMPT_VERSION as BASE_PROMPT
    packet={'context_id':candidate.context_id,'snapshot_id':candidate.snapshot_id,
        'task_mode':candidate.task_mode,'reference_universe':['SYNTHETIC_DATA_NOT_REPORTABLE']}
    checks=validate_authoritative(candidate,packet=packet,baseline=candidate,
        effective_state='VALID_APPROVED',allowed_claim_ids=set(),
        allowed_numbers=extract_numbers(canonical({'snapshot':snapshot,'spec':spec})),
        own_tokens=narrative_codes(candidate),
        registry_literals=frozenset(word.lower() for o in spec.get('options',[]) for word in o['label'].split()),
        prompt_version=BASE_PROMPT,authority_markers=no_authority())
    if any(not check.passed for check in checks):
        raise WorkflowHeld(next(check.code for check in checks if not check.passed))
    return {'state':'AVAILABLE_OFFLINE_FIXTURE','origin':'AUTHORIZED_OFFLINE_FIXTURE',
        'producer':'EE01-EXPLANATION-OFFLINE-REPORT-FIXTURE/1','llm_execution':'NOT_ATTEMPTED',
        'snapshot_id':str(snapshot['id']),'source_fingerprint':snapshot['fingerprint'],
        'context_hash':spec['evidence_context_hash'],'question_version':snapshot['question_version'],
        'campaign_id':str(snapshot['campaign_id']),'release_id':str(snapshot['release_id']),
        'validation_status':'valid','validation':[check.as_record() for check in checks],
        'admitted':False,'real_reportable':False,'candidate':candidate.model_dump()}
