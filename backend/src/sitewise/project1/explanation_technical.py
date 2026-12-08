"""Scoped synthetic interpretation policy inside the existing explanation engine.

Pure packet/validation helpers. No provider, store, authentication or new engine.
The service must first resolve the snapshot/chart through its existing run grant.
"""
import re
from copy import deepcopy
from sitewise.project1.contracts import WorkflowHeld,digest

LEGACY_PROMPT_VERSION='EE01-EXPLANATION-SYNTHETIC-TECHNICAL-1'
PROMPT_VERSION='EE01-EXPLANATION-SYNTHETIC-TECHNICAL-2'
CONTEXT_PROMPT_VERSION='EE01-CONTEXT-AWARE-1-CAND'
#: Additive entrepreneur-facing version. The two versions above are
#: audit-fidelity prompts: they order a verbatim echo of the funnel, every
#: option as CODE=COUNT/DENOMINATOR and the exact saved percentage string, and
#: they forbid rounding or business framing. That is correct for an audit record
#: and unreadable for the person making the decision, so this version exists
#: beside them rather than replacing them. Their outputs remain valid and are
#: still read for traceability.
ENTREPRENEUR_PROMPT_VERSION='EE01-ENTREPRENEUR-REPORT-1'
#: Second reader-facing version. Version 1 fixed readability but carried three
#: assumptions this one removes: that option counts always sum to the
#: substantive denominator (false for multi-select), that the excluded answers
#: need not be shown (so a considered "none — I would take the set alone" was
#: invisible next to "not sure"), and that an aggregate could be described as a
#: preference among the target segment (the segment filter is not linked at
#: respondent level). It also constrains repetition between fields and the
#: strength of a narrow lead. Version 1 outputs remain valid and readable; they
#: are simply not regenerated.
ENTREPRENEUR_PROMPT_VERSION_V2='EE01-ENTREPRENEUR-REPORT-2'
ENTREPRENEUR_VERSIONS=frozenset({ENTREPRENEUR_PROMPT_VERSION,ENTREPRENEUR_PROMPT_VERSION_V2})
SUPPORTED_PROMPTS=frozenset({LEGACY_PROMPT_VERSION,PROMPT_VERSION,CONTEXT_PROMPT_VERSION,
                             ENTREPRENEUR_PROMPT_VERSION,ENTREPRENEUR_PROMPT_VERSION_V2})
SCOPE='AUTHORIZED_SYNTHETIC_TECHNICAL_INTERPRETATION/1'
ENTREPRENEUR_SCOPE='AUTHORIZED_SYNTHETIC_ENTREPRENEUR_INTERPRETATION/1'
# V2 production scopes. The approved engine explains both controlled synthetic
# evidence and genuine adopted customer evidence; the scope tells a reader which
# one produced a persisted explanation. Neither scope grants report admission.
ADOPTED_SCOPE='AUTHORIZED_ADOPTED_CUSTOMER_TECHNICAL_INTERPRETATION/1'
ADOPTED_ENTREPRENEUR_SCOPE='AUTHORIZED_ADOPTED_CUSTOMER_ENTREPRENEUR_INTERPRETATION/1'
EXPLANATION_PROVENANCES=frozenset({'SYNTHETIC_TEST','ADOPTED_DYNAMIC_CUSTOMER_EVIDENCE'})
EXPLANATION_RENDER_STATES=frozenset({'SYNTHETIC_PREVIEW_ONLY','WITHHELD_NOT_AUTHORIZED'})
LIMITATION=('Synthetic technical testing evidence only. These simulated responses do not establish real customer demand, market preferences or financial viability. Production report admission remains held.')
ADOPTED_LIMITATION=('Adopted customer questionnaire evidence only. Question-level stated responses do not establish population demand, market preference or financial viability. Production report admission remains held.')


def enabled(packet):
    t=packet.get('technical_interpretation') or {}
    return (t.get('scope') in {SCOPE, ADOPTED_SCOPE}
        and t.get('real_reportable') is False
        and t.get('snapshot_id')==packet.get('snapshot_id')
        and t.get('source_fingerprint')==packet.get('source_fingerprint')
        and t.get('context_hash')==packet.get('context_id')
        and t.get('origin') in EXPLANATION_PROVENANCES)


def bind(packet,chart):
    """Called only after server-owned dynamic_chart verified the preview grant."""
    spec=chart['spec'];m=spec['measurement']
    origin=spec.get('source_provenance')
    if (origin not in EXPLANATION_PROVENANCES
        or spec['render_state'] not in EXPLANATION_RENDER_STATES
        or spec['evidence_context_hash']!=packet['context_id']
        or spec['question_id']!=packet['question']['question_id']
        or spec['question_version']!=packet['measurement_ruleset_id']
        or spec['admission']['real_reportable'] is not False):
        raise WorkflowHeld('EXPLANATION_TECHNICAL_SOURCE_INVALID')
    adopted = origin == 'ADOPTED_DYNAMIC_CUSTOMER_EVIDENCE'
    scope = ADOPTED_SCOPE if adopted else SCOPE
    limitation = ADOPTED_LIMITATION if adopted else LIMITATION
    checks=[{'code':o['code'],'label':o['label'],'count':o['count'],
             'denominator':m['V'],'percentage':o.get('percentage')} for o in spec['options']]
    if not checks or not (0<=m['V']<=m['A']<=m['S']<=m['Q']):
        raise WorkflowHeld('EXPLANATION_TECHNICAL_SOURCE_INVALID')
    hi=max(o['count'] for o in checks);lo=min(o['count'] for o in checks)
    claim='TECH:'+packet['snapshot_id']
    packet=deepcopy(packet)
    packet['technical_interpretation']={'scope':scope,'origin':origin,
        'real_reportable':False,'snapshot_id':packet['snapshot_id'],
        'source_fingerprint':packet['source_fingerprint'],'context_hash':packet['context_id'],
        'question_id':spec['question_id'],'question_version':spec['question_version'],
        'counts':m,'options':checks,'highest_codes':[o['code'] for o in checks if o['count']==hi],
        'lowest_codes':[o['code'] for o in checks if o['count']==lo],
        'mandatory_limitation':limitation,'claim_id':claim,
        'technical_authorization_basis':'EXPLICIT_OWNER_CP_EE01_EX_TECHNICAL_TEST_DECISION',
        'source_chart_sha256':digest(spec)}
    packet['reference_universe']=list(dict.fromkeys(packet['reference_universe']+[claim]))
    # This is a technical evidence reference; it is never inserted into the
    # immutable production readback's authorized_claims or admission records.
    return packet


def _approx_percent(count, denominator):
    """Deterministic half-up integer percentage, or None when V is zero.

    The model is never asked to divide. Every rounded share it may print is
    computed here, from the persisted EE-01 count and the substantive
    denominator, so a rounded figure in the prose is reproducible from the
    measurement rather than inferred by the provider.
    """
    if not denominator or count is None:
        return None
    from decimal import Decimal, ROUND_HALF_UP
    share = (Decimal(int(count)) * 100 / Decimal(int(denominator)))
    return int(share.quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _comparison_meaning(state):
    """Map the server's comparison state onto what the reader must be told."""
    text = str(state or '').upper()
    if 'TIED' in text:
        return 'TIED'
    if text == 'EXPECTED_CODE_HIGHEST_COUNT':
        return 'ALIGNED'
    if text == 'EXPECTED_CODE_NOT_HIGHEST':
        return 'DIVERGED'
    return 'UNDETERMINED'


def bind_entrepreneur(packet, chart, context, concept=None, accounting=None):
    """Attach the entrepreneur-facing reading of this one measurement.

    This is additive: ``technical_interpretation`` (written by :func:`bind`) is
    kept intact so the audit record and its validator still apply. What is added
    here is the same evidence expressed the way a reader needs it — human
    labels, deterministic rounded shares, the declared expectation and the
    comparison outcome — plus the prompt version, so :func:`validate` can tell
    which contract the candidate was asked to satisfy.
    """
    spec = chart['spec']
    m = spec['measurement']
    bindings = (context or {}).get('bindings') or {}
    # ``bind_execution_context`` re-points ``packet['context_id']`` at the
    # context-packet hash, so the chart's evidence hash is compared with the
    # binding that records it rather than with the rewritten identity.
    evidence_hash = bindings.get('evidence_context_hash') or packet['context_id']
    origin = spec.get('source_provenance')
    if (origin not in EXPLANATION_PROVENANCES
            or spec['render_state'] not in EXPLANATION_RENDER_STATES
            or spec['evidence_context_hash'] != evidence_hash
            or spec['admission']['real_reportable'] is not False
            or spec['question_id'] != packet['question']['question_id']
            or spec['question_version'] != packet['measurement_ruleset_id']
            or (bindings.get('question_id') and bindings['question_id'] != spec['question_id'])):
        raise WorkflowHeld('EXPLANATION_ENTREPRENEUR_SOURCE_INVALID')
    adopted = origin == 'ADOPTED_DYNAMIC_CUSTOMER_EVIDENCE'
    scope = ADOPTED_ENTREPRENEUR_SCOPE if adopted else ENTREPRENEUR_SCOPE
    limitation = ADOPTED_LIMITATION if adopted else LIMITATION
    if not 0 <= m['V'] <= m['A'] <= m['S'] <= m['Q']:
        raise WorkflowHeld('EXPLANATION_ENTREPRENEUR_COUNTS_INVALID')

    options = [{
        'code': o['code'],
        'label': o['label'],
        'count': o['count'],
        'approx_percent': _approx_percent(o['count'], m['V']),
        'exact_percent': o.get('percentage'),
    } for o in spec['options']]
    if not options:
        raise WorkflowHeld('EXPLANATION_ENTREPRENEUR_SOURCE_INVALID')

    # Exclusive options cannot co-occur with a feature choice, so "none of
    # these" is not a competing preference — it is the opposite answer. Marking
    # it is what lets the narrative say a lead is narrow for the right reason.
    exclusive = set((accounting or {}).get('exclusive_codes') or ())
    for option in options:
        option['exclusive'] = option['code'] in exclusive

    if accounting is not None:
        # The decomposition is supplied by the caller from the frozen snapshot
        # and refused unless it reproduces that snapshot. A narrative built on
        # an inconsistent remainder would be worse than no disclosure.
        if (accounting.get('answered') != m['A']
                or accounting.get('substantive') != m['V']
                or accounting.get('excluded_total') != m['A'] - m['V']
                or sum(item['count'] for item in accounting.get('excluded') or [])
                   != m['A'] - m['V']):
            raise WorkflowHeld('EXPLANATION_ENTREPRENEUR_ACCOUNTING_INVALID')

    high = max(o['count'] for o in options)
    low = min(o['count'] for o in options)
    comparison = (context or {}).get('comparison') or {}
    expectation = (context or {}).get('expectation') or {}
    expected_codes = [str(c) for c in (expectation.get('codes') or [])]
    expected_labels = [o['label'] for o in options if o['code'] in expected_codes]
    leading_labels = [o['label'] for o in options if o['count'] == high]
    meaning = _comparison_meaning(comparison.get('state'))

    packet = deepcopy(packet)
    # The service sets the authorised version before calling this. Preserve it
    # when it is already a reader-facing version, so binding cannot silently
    # downgrade a v2 packet to v1 and have it validated against the wrong rules.
    if packet.get('prompt_version') not in ENTREPRENEUR_VERSIONS:
        packet['prompt_version'] = ENTREPRENEUR_PROMPT_VERSION
    # Deterministic disclosure requirements travel with the packet, so a
    # provider that omits one can be corrected before validation rather than
    # causing a valid interpretation to be discarded or a false limitation to
    # stand unchallenged.
    packet['mandatory_limitations'] = ([LIMITATION, limitation] if adopted
                                       else [limitation])
    packet['entrepreneur_interpretation'] = {
        'scope': scope,
        'origin': origin,
        'real_reportable': False,
        'snapshot_id': packet['snapshot_id'],
        'source_fingerprint': packet['source_fingerprint'],
        'context_hash': packet['context_id'],
        'question_id': spec['question_id'],
        'question_version': spec['question_version'],
        'question_text': (packet.get('question') or {}).get('text')
                         or (packet.get('question') or {}).get('wording')
                         or (packet.get('question') or {}).get('stem') or '',
        'funnel': {k: m[k] for k in ('Q', 'S', 'A', 'V')},
        'options': options,
        'expected_codes': expected_codes,
        'expected_labels': expected_labels,
        'expectation_rationale': expectation.get('rationale') or '',
        'leading_labels': leading_labels,
        'trailing_labels': [o['label'] for o in options if o['count'] == low],
        'comparison_state': comparison.get('state'),
        'comparison_meaning': meaning,
        'comparison_criterion': comparison.get('criterion') or '',
        'mandatory_limitation': limitation,
        'claim_id': packet['technical_interpretation']['claim_id'],
        # Confirmed concept / offer / segment facts. Supplied by the caller from
        # the persisted business-context packet; never inferred here, and empty
        # when the caller holds none, so the prose cannot invent a concept.
        'concept': dict(concept or {}),
        # Who the concept targets, and whether the respondents are that group.
        # The questionnaire's own measurement rule says segment membership is
        # self-reported and not verified at respondent level, so the aggregate
        # may not be described as a preference *among* that segment.
        'segment': {
            'target': (concept or {}).get('customer_segment'),
            'respondent_link': 'NOT_VERIFIED',
        },
        # The answers the substantive denominator excludes, decomposed and
        # classified. ``None`` when the caller supplied none, which the reader-
        # facing validator refuses rather than papering over.
        'response_accounting': dict(accounting) if accounting is not None else None,
    }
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
        limitations=t['mandatory_limitation'],summary='Unadmitted evidence remains excluded from production findings.',
        insufficient_evidence=False,missing_evidence_references=[],
        measurement_checks=t['options'],highest_codes=t['highest_codes'],lowest_codes=t['lowest_codes'])


def _supplied_numbers(packet):
    """Figures the reader-facing input itself states in prose.

    The narrative is allowed to name the spending band, the concept and the
    expectation it was given. Only human-readable fields are read — never an
    identifier, hash or version string, whose digits are not evidence.
    """
    import re
    block = packet.get('entrepreneur_interpretation') or {}
    context = packet.get('context_aware') or {}
    texts = [str((context.get('question') or {}).get('wording') or ''),
             str((context.get('expectation') or {}).get('rationale') or '')]
    concept = block.get('concept') or {}
    for key in ('business_type', 'customer_segment', 'spend_band', 'occasion',
                'location', 'property_title', 'concept_name'):
        if isinstance(concept.get(key), str):
            texts.append(concept[key])
    numbers = set()
    for text in texts:
        numbers |= set(re.findall(r'\d+(?:\.\d+)?', text))
    return numbers


#: Number words used as grammar rather than as a quantity. The reader-facing
#: contract is written in ordinary English, where "the one recorded most often"
#: or "either option" is not a claim about how much of anything there was. The
#: generic guard cannot tell those apart, so this contract admits the words and
#: enforces the actual risk separately, in
#: :data:`ENTREPRENEUR_QUANTITY_CLAIM`: a number word attached to the evidence
#: itself ("two options", "many answers", "several respondents") is still
#: refused.
ENTREPRENEUR_GRAMMAR_WORDS = frozenset({
    'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine',
    'ten', 'eleven', 'twelve', 'several', 'many', 'few', 'hundred', 'hundreds',
    'thousand', 'thousands', 'million', 'millions'})

#: A quantity word attached to the evidence is refused unless the supplied
#: counts can carry it. Definite numerals are excluded deliberately: "both
#: options" or "the two options" is a reference to the supplied option set, and
#: every count in the narrative is already bound to the measurement one by one.
#: What is left is the vocabulary no count can justify — "many answers",
#: "several options", "the majority of responses" — where the prose would be
#: asserting a scale the evidence never measured.
ENTREPRENEUR_QUANTITY_CLAIM = (
    r'\b(?:several|many|few|hundreds?|thousands?|millions?)\b'
    r'\s+(?:of\s+(?:the\s+)?)?(?:respondents|customers|consumers|shoppers|buyers|'
    r'answers|responses|selections|options|participants|people|visits)\b'
    r'|\b(?:the|a)\s+(?:majority|minority|plurality)\s+of\s+(?:the\s+)?'
    r'(?:respondents|customers|consumers|shoppers|buyers|answers|responses|'
    r'selections|options|participants|people)\b')


def entrepreneur_allowance(packet):
    """The vocabulary this contract may use without inventing a quantity."""
    return frozenset(set(entrepreneur_literals(packet)) | ENTREPRENEUR_GRAMMAR_WORDS)


def entrepreneur_literals(packet):
    """Vocabulary the published response labels themselves supply.

    The reader-facing contract *requires* the published label, so a label such as
    "one of my regular cafes" or "RM10 to RM20" legitimately carries a number
    word or a figure the narrative could not otherwise name. This allowance is
    restricted to tokens that appear verbatim inside a supplied label, so it
    cannot admit an invented quantity: the guard still rejects every figure and
    every quantity word the evidence did not publish.
    """
    import re
    block = packet.get('entrepreneur_interpretation') or {}
    tokens = set()
    for option in block.get('options') or []:
        label = str(option.get('label') or '')
        tokens |= {word.lower() for word in
                   re.findall(r'\b(?:one|two|three|four|five|six|seven|eight|nine|ten|'
                              r'eleven|twelve|several|many|few|hundreds?|thousands?|'
                              r'millions?)\b', label, re.IGNORECASE)}
        tokens |= set(re.findall(r'\d+(?:\.\d+)?', label))
    return frozenset(tokens)


def entrepreneur_concept(bcb):
    """Project the confirmed concept / offer / segment from a business context.

    Read-only and shape-driven. Only fields the owner already confirmed are
    copied; a field that is absent stays absent, so the narrative can never be
    given a concept the owner did not declare. This is a projection of an
    existing record, not a new source of truth.
    """
    import json
    packet = (bcb or {}).get('packet_json')
    if isinstance(packet, str):
        packet = json.loads(packet)
    if not isinstance(packet, dict):
        return {}
    restored = packet.get('restored_v3') or {}
    fixed = restored.get('fixed') or {}
    details = restored.get('details') or {}
    prop = restored.get('property') or {}
    projected = {
        'business_type': fixed.get('F2'),
        'customer_segment': fixed.get('F3'),
        'spend_band': fixed.get('F4'),
        'occasion': details.get('occasion'),
        'location': prop.get('city'),
        'property_title': prop.get('title'),
    }
    projected = {key: value.strip() for key, value in projected.items()
                 if isinstance(value, str) and value.strip()}
    if projected.get('business_type'):
        projected['concept_name'] = projected['business_type']
    return projected


def _concept_name(packet):
    """The confirmed concept label, when the bound context carries one."""
    block = packet.get('entrepreneur_interpretation') or {}
    confirmed = block.get('concept') or {}
    if confirmed.get('concept_name'):
        return str(confirmed['concept_name']).strip()
    business = (packet.get('context_aware') or {}).get('business_context') or {}
    concept = business.get('concept') or {}
    if isinstance(concept, str):
        return concept.strip()
    for key in ('name', 'concept_name', 'label', 'title'):
        value = concept.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ''


def entrepreneur_baseline(packet):
    """Deterministic fallback prose written in the entrepreneur contract.

    This is the candidate used when no model candidate survives validation, and
    the document the validator is proved against before a provider is called. It
    says only what the persisted measurement and the server's own comparison
    already say: no percentage is computed, no option is promoted out of a tie,
    and no preference is attributed to real customers.
    """
    from sitewise.project1.explanation_contracts import ExplanationOutput, SCHEMA_VERSION
    e = packet['entrepreneur_interpretation']
    options = e['options']
    V = e['funnel']['V']
    simulated = e.get('origin') == 'SYNTHETIC_TEST'
    answers = 'simulated answers' if simulated else 'recorded answers'
    Answers = 'Simulated answers' if simulated else 'Recorded answers'
    leading = [o for o in options if o['label'] in e['leading_labels']]
    expected = [o for o in options if o['label'] in e['expected_labels']]

    def named(rows):
        return ' and '.join(o['label'] for o in rows) or 'the recorded options'

    def recorded(rows):
        return ', '.join(f"{o['label']} ({o['count']} of {V})" for o in rows) \
            or f"the recorded options ({V} substantive answers)"

    meaning = e['comparison_meaning']
    if meaning == 'TIED':
        headline = f'The {answers} are tied between {named(leading)}.'
        observation = (f'Of {V} substantive {answers}, {recorded(leading)} were each '
                       f'recorded. A tie means these options are level in the {"simulated" if simulated else "recorded"} data, so '
                       'none of them can be described as the preferred option.')
    elif meaning == 'ALIGNED':
        headline = f'The {answers} agree with the expected option, {named(expected)}.'
        observation = (f'The option the entrepreneur expected, {named(expected)}, was recorded as '
                       f'{recorded(expected)}. The {answers} therefore match the stated '
                       'expectation for this question.')
    elif meaning == 'DIVERGED':
        headline = f'The {answers} differ from the expected option.'
        observation = (f'The option the entrepreneur expected, {named(expected)}, was recorded as '
                       f'{recorded(expected)}. The answers recorded most often were '
                       f'{recorded(leading)}.')
    else:
        headline = f'The {answers} cannot be compared with the expectation.'
        observation = (f'The {answers} are {recorded(leading)}. No confirmed expectation '
                       'could be bound to this question, so the comparison remains undetermined.')

    concept = _concept_name(packet)
    research = ('A stated expectation is a hypothesis about this concept, not a forecast of what '
                'customers will do. The recorded responses show only how this questionnaire '
                'captured these options; they neither confirm nor refute the expectation for '
                'the wider population.')

    # The answers outside the substantive base are part of the record, not noise
    # to be omitted. The deterministic fallback states them plainly so the
    # governed candidate satisfies the same disclosure rule as a model one.
    accounting = e.get('response_accounting') or {}
    answered = e['funnel']['A']
    if accounting.get('excluded_total'):
        parts = [f"{item['label']} ({item['count']} of {answered})"
                 for item in accounting['excluded']]
        observation += (f' A further {accounting["excluded_total"]} of {answered} answers sit '
                        'outside that base and are not counted in it: ' + '; '.join(parts) + '.')
    # A lead under half the base is relative, not confirmation.
    if meaning == 'ALIGNED' and max(o['count'] for o in options) * 2 < V:
        observation += (' The leading option did not record a majority, so this is a relative '
                        'lead rather than a broad mandate.')
    if accounting.get('selection') == 'MULTI_SELECT':
        observation += (' This question allowed more than one answer, so the option counts are '
                        'numbers of respondents and do not add up to the base.')
    planning = ('Before this choice is treated as settled, check it with real customers'
                + (f' of the {concept} concept' if concept else '')
                + '. A short pilot or intercept with genuine participants would show whether the '
                  'recorded pattern holds.')
    return ExplanationOutput(
        schema_version=SCHEMA_VERSION, task_mode=packet['task_mode'],
        context_id=packet['context_id'], snapshot_id=packet['snapshot_id'],
        used_claim_ids=[e['claim_id']], headline=headline,
        observation_interpretation=observation, research_interpretation=research,
        planning_implication=planning,
        limitations='\n'.join(([LIMITATION, e['mandatory_limitation']]
            if e.get('origin') == 'ADOPTED_DYNAMIC_CUSTOMER_EVIDENCE'
            else [e['mandatory_limitation']])),
        summary=(f'{Answers} only; no wider customer position is established by this measure.'),
        insufficient_evidence=False, missing_evidence_references=[],
        measurement_checks=[], highest_codes=[], lowest_codes=[])


#: Phrases that turn an aggregate into a statement about the target segment.
#: Allowed when describing what the concept is *for* ("aimed at nearby
#: residents"); refused when they describe who answered or what they want. The
#: questionnaire's own measurement rule records segment membership as
#: self-reported and unverified at respondent level, so the second reading is
#: not supported by this evidence.
ENTREPRENEUR_POPULATION_CLAIM = (
    r'\bamong\s+(?:the\s+)?nearby\s+residents\b'
    r'|\bnearby\s+residents\s+(?:recorded|answered|reported|said|chose|prefer|preferred|want|would)\b'
    r'|\bresidents\s+(?:recorded|answered|reported|chose|prefer|preferred)\b'
)

#: Claims that the evidence settles commercial viability.
#:
#: A preference distribution cannot establish that a business will be
#: profitable, break even or be commercially viable — those depend on costs,
#: rent, staffing and demand that no question in this instrument measures.
#: Deliberately narrow: it requires an outcome assertion ("will be", "is")
#: within a short distance of the viability word, so the neutral phrase
#: "financial viability" in a limitation sentence is not caught. Verified
#: against the ten persisted v2 outputs: zero matches, so tightening the guard
#: here cannot invalidate an already-validated explanation.
ENTREPRENEUR_VIABILITY_CLAIM = (
    r'\b(?:will|would|should|is|are|was|were)\b[^.!?]{0,48}?'
    r'\b(?:profitable|profit-making|break\s+even|commercially\s+viable|financially\s+viable)\b'
)

#: Claims that the option counts total the substantive denominator. True of a
#: single-select answer and false of a multi-select one, where several
#: selections can come from the same respondent. Checked per sentence and
#: skipped when negated, because saying the counts do *not* add up is exactly
#: the correct disclosure.
ENTREPRENEUR_SUM_CLAIM = (
    r'\b(?:add|adds|added)\s+up\s+to\b'
    r'|\bsum(?:s|med)?\s+to\b'
    r'|\bthe\s+options\s+together\s+(?:account|make\s+up)\b'
)

#: Negation markers that make a sum claim a denial rather than an assertion.
ENTREPRENEUR_SUM_NEGATION = ('not ', "n't ", 'cannot ', 'never ', 'no ')

#: Language that keeps a sub-majority lead from reading as confirmation.
ENTREPRENEUR_LEAD_QUALIFIER = (
    r'\b(?:not\s+a\s+majority|no\s+majority|relative\s+lead|relative\s+one|narrow'
    r'|less\s+than\s+half|under\s+half|below\s+half|short\s+of\s+a\s+majority'
    r'|fell\s+short|did\s+not\s+hold\s+more\s+than\s+half|not\s+more\s+than\s+half'
    r'|did\s+not\s+record\s+a\s+majority|does\s+not\s+show\s+a\s+majority'
    r'|not\s+enough\s+to\s+confirm|not\s+by\s+enough|not\s+enough\s+to\s+settle'
    r'|not\s+a\s+broad\s+mandate|not\s+a\s+mandate|not\s+confirmation'
    r'|weak(?:er)?\s+lead|slight(?:ly)?\s+ahead|only\s+just|margin(?:ally)?\s+ahead'
    r'|mild|modest|thin|limited|not\s+settled|not\s+settle)\b'
)

#: Sentence frames that make a substantive-claim match an investigation rather
#: than an assertion. The reader-facing contract *requires* a conditional
#: implication and a specific thing to check with real customers, so a sentence
#: framed that way must not be read as claiming demand.
ENTREPRENEUR_INVESTIGATION = ('whether', 'check', 'test', 'investigate', 'worth ')


def _shares_run(texts, n: int) -> bool:
    """True when two different fields share a run of ``n`` consecutive words."""
    import re

    def grams(text):
        words = re.findall(r"[a-z0-9']+", str(text).lower())
        return {' '.join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}

    sets = [grams(t) for t in texts]
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            if sets[i] & sets[j]:
                return True
    return False


def _strip_labels(text, labels) -> str:
    """Replace published option labels with a single token before comparing.

    Naming the same option in two fields is required, not repetition: the label
    is supplied evidence, and a long label would otherwise register as a shared
    run of eight words and reject a correct narrative.
    """
    lowered = str(text).lower()
    for label in sorted((str(l) for l in labels if l), key=len, reverse=True):
        lowered = lowered.replace(label.lower(), ' optionlabel ')
    return lowered


def _count_is_bound_to_later_option(prose: str, end: int, option: dict, options: list[dict]) -> bool:
    """A count may grammatically introduce the *next* named option.

    The forward-only guard below resolves "Label A 14 of 56" correctly, but a
    compliant provider sentence can also say "with 5 of 56 recording Label A
    and 0 of 56 recording Label B". In that form the numeral following Label A
    belongs to Label B; treating it as Label A's count would reject a faithful
    narrative. Only an explicit reporting verb followed by a different published
    option label qualifies, so a bare list of labels still uses the strict
    forward binding.
    """
    tail = re.split(r'(?<=[.!?])\s+', prose[end:end + 120])[0]
    reported = re.search(
        r'\b(?:recording|recorded|named|showing|for)\s+["\u2018\u201c]?([^"\u2019\u201d,.;]{1,80})',
        tail, re.IGNORECASE)
    if not reported:
        return False
    reported_label = reported.group(1).strip().rstrip('"\u2019\u201d')
    return any(other is not option
               and reported_label.casefold().startswith(str(other['label']).strip().casefold())
               for other in options)


def _validate_entrepreneur(candidate, packet):
    """Ground an entrepreneur-facing narrative in the same persisted measurement.

    Deliberately different from the audit contract above: this version must NOT
    echo ``CODE=COUNT/DENOMINATOR`` lines, so requiring them would reject every
    compliant answer. What is enforced instead is that every number the prose
    uses is derivable from the measurement (counts, the substantive denominator
    or a share this module rounded half-up), that no internal response code
    leaks into the narrative, that a tie is never resolved into a single
    winner, and that the synthetic limitation and claim binding survive.
    """
    import re
    t = packet.get('entrepreneur_interpretation') or {}
    if t.get('scope') not in {ENTREPRENEUR_SCOPE, ADOPTED_ENTREPRENEUR_SCOPE} or t.get('real_reportable') is not False:
        return 'EXPLANATION_ENTREPRENEUR_AUTHORITY_INVALID'
    if t.get('context_hash') != packet.get('context_id'):
        return 'EXPLANATION_ENTREPRENEUR_AUTHORITY_INVALID'
    if candidate.used_claim_ids != [t['claim_id']] or candidate.insufficient_evidence:
        return 'EXPLANATION_ENTREPRENEUR_REFERENCE_MISMATCH'
    required_limitations = ([LIMITATION, t.get('mandatory_limitation')]
        if t.get('origin') == 'ADOPTED_DYNAMIC_CUSTOMER_EVIDENCE'
        else [t.get('mandatory_limitation')])
    required_limitations = [item for item in required_limitations
                            if isinstance(item, str) and item]
    if any(item not in candidate.limitations for item in required_limitations):
        return 'EXPLANATION_ENTREPRENEUR_LIMITATION_MISSING'

    prose = ' '.join((candidate.headline, candidate.observation_interpretation,
                      candidate.research_interpretation, candidate.planning_implication,
                      candidate.summary))
    lowered = prose.lower()

    from sitewise.project1.explanation_execution import SUBSTANTIVE_CLAIM_PATTERNS, _SUBSTANTIVE_NEGATION
    for sentence in re.split(r'(?<=[.!?])\s+', prose):
        lowered_sentence = sentence.lower()
        for pattern, _ in SUBSTANTIVE_CLAIM_PATTERNS:
            for match in re.finditer(pattern, lowered_sentence):
                # A denial is allowed whether the negation precedes the noun or
                # sits between the noun and the verb.
                if any(n in lowered_sentence[:match.start()] for n in _SUBSTANTIVE_NEGATION):
                    continue
                if any(n in match.group(0) for n in _SUBSTANTIVE_NEGATION):
                    continue
                # So is an investigation frame: "what to check with real
                # customers is whether people ... visit" asks a question, and
                # the contract requires exactly that sentence to be present.
                if any(marker in lowered_sentence[:match.start()]
                       for marker in ENTREPRENEUR_INVESTIGATION):
                    continue
                return 'EXPLANATION_ENTREPRENEUR_PRODUCTION_CLAIM'

        # Viability is a separate claim from demand, and a distribution cannot
        # settle it. Same negation and investigation exemptions, so "this does
        # not establish profitability" and "worth testing whether it can break
        # even" stay admissible.
        for match in re.finditer(ENTREPRENEUR_VIABILITY_CLAIM, lowered_sentence):
            if any(n in lowered_sentence[:match.start()] for n in _SUBSTANTIVE_NEGATION):
                continue
            if any(n in match.group(0) for n in _SUBSTANTIVE_NEGATION):
                continue
            if any(marker in lowered_sentence[:match.start()]
                   for marker in ENTREPRENEUR_INVESTIGATION):
                continue
            return 'EXPLANATION_ENTREPRENEUR_VIABILITY_CLAIM'

    # No internal response code may reach the reader. A code is only tolerated
    # when the published label itself contains it.
    #
    # Excluded-answer codes are scanned too: they are published to the reader as
    # labels ("Not sure"), so a narrative that prints NOT_SURE has leaked the
    # codebook even though no chart option carries that name.
    code_pairs = [(o['code'], o['label']) for o in t['options']]
    code_pairs += [
        (str(item.get('code') or ''), str(item.get('label') or ''))
        for item in ((t.get('response_accounting') or {}).get('excluded') or ())
    ]
    for code, label in code_pairs:
        code = code.lower()
        if not code:
            continue
        if code in str(label).lower():
            continue
        if code in lowered:
            return 'EXPLANATION_ENTREPRENEUR_INTERNAL_CODE'

    allowed = set()
    for option in t['options']:
        allowed.add(str(option['count']))
        if option.get('approx_percent') is not None:
            allowed.add(str(option['approx_percent']))
        if option.get('exact_percent'):
            allowed.add(str(option['exact_percent']))
            try:
                allowed.add(str(int(round(float(option['exact_percent'])))))
            except (TypeError, ValueError):
                pass
    for key, value in t['funnel'].items():
        allowed.add(str(value))
    # Counts of the answers the substantive base excludes are supplied
    # evidence: disclosing them is the point of the accounting block, so they
    # are admissible figures like any option count.
    accounting = t.get('response_accounting') or {}
    allowed.add(str(accounting.get('excluded_total')))
    for item in accounting.get('excluded') or ():
        allowed.add(str(item.get('count')))
        allowed |= set(re.findall(r'\d+', str(item.get('label') or '')))
    # A figure printed inside a published label is supplied evidence, not a
    # number the model produced.
    allowed |= set(entrepreneur_literals(packet))
    # So is a figure the question wording or the confirmed concept states, such
    # as the spending band the reader is being asked about.
    allowed |= _supplied_numbers(packet)
    for token in re.findall(r'\d+(?:\.\d+)?', prose):
        if token not in allowed and token.rstrip('0').rstrip('.') not in allowed:
            return 'EXPLANATION_ENTREPRENEUR_UNBOUND_NUMBER'

    # A count attached to a named option must be that option's persisted count,
    # measured against the substantive base. This is what a reader actually
    # reads, so it is checked as a pair rather than as two loose numerals: a
    # narrative that says "Very interested: 14 of 60" when the record says
    # 7 of 56 is wrong even though every individual digit appears somewhere in
    # the evidence.
    V = t['funnel']['V']
    for option in t['options']:
        label = re.escape(option['label'])
        # Forward only: the count that follows a named option belongs to that
        # option. A backward search would bind the *previous* option's count to
        # this label whenever the two appear in the same sentence, which is a
        # false positive rather than a finding. The one exception is an explicit
        # "count recording a different option" construction, where the count
        # grammatically introduces the later label.
        for match in re.finditer(label + r'[^.]{0,60}?\b(\d+)\s+of\s+(\d+)\b', prose):
            if _count_is_bound_to_later_option(prose, match.end(), option, t['options']):
                continue
            if (int(match.group(1)) != option['count']
                    or int(match.group(2)) != V):
                return 'EXPLANATION_ENTREPRENEUR_COUNT_MISMATCH'
    # The bases above the substantive one are legitimately in the evidence, so
    # an unbound-number check cannot catch a share stated against them. The
    # exception is deliberate: disclosing an excluded answer is *supposed* to be
    # counted against the answered total, so "4 of 60" is admissible exactly
    # when 4 is a supplied excluded count. An option count stated against the
    # answered total is still refused.
    excluded_counts = {int(item['count']) for item in (accounting.get('excluded') or ())}
    # The excluded total itself is a legitimate numerator against the answered
    # total: "17 of 60 answers sit outside that base" is the disclosure.
    if accounting.get('excluded_total'):
        excluded_counts.add(int(accounting['excluded_total']))
    for key in ('Q', 'S', 'A'):
        base = t['funnel'][key]
        if base == V:
            continue
        for match in re.finditer(
                rf'\b(\d+)\s+of\s+(?:the\s+|all\s+|those\s+)?{base}\b', prose):
            if int(match.group(1)) in excluded_counts:
                continue
            return 'EXPLANATION_ENTREPRENEUR_DENOMINATOR_MISMATCH'

    # A quantity word is allowed as grammar; a quantity attached to the evidence
    # is not, because nothing in this evidence measures "many" or "several".
    if re.search(ENTREPRENEUR_QUANTITY_CLAIM, lowered):
        return 'EXPLANATION_ENTREPRENEUR_UNSOURCED_QUANTITY'

    # The one error this version must never make: turning a tie into a winner.
    if t['comparison_meaning'] == 'TIED':
        if not re.search(r'\b(tie|tied|ties|equally|evenly|level with|no clear preference)\b', lowered):
            return 'EXPLANATION_ENTREPRENEUR_TIE_UNSTATED'
        if re.search(r'\bmost (popular|preferred|acceptable|important)\b', lowered):
            return 'EXPLANATION_ENTREPRENEUR_TIE_RESOLVED'
        if re.search(r'\bleading (option|choice|answer)\b', lowered):
            return 'EXPLANATION_ENTREPRENEUR_TIE_RESOLVED'

    if packet.get('prompt_version') == ENTREPRENEUR_PROMPT_VERSION_V2:
        accounting = t.get('response_accounting')
        if not isinstance(accounting, dict):
            return 'EXPLANATION_ENTREPRENEUR_ACCOUNTING_REQUIRED'
        labels = [o['label'] for o in t['options']]
        labels += [item.get('label') for item in accounting.get('excluded') or ()]
        answered = t['funnel']['A']
        # Every excluded code that carried answers must reach the reader, by
        # count or by its published label. Silence about the remainder is the
        # defect this version exists to fix.
        if accounting.get('excluded_total'):
            for item in accounting['excluded']:
                count = int(item['count'])
                label = str(item.get('label') or '').strip().lower()
                if f'{count} of {answered}' in lowered:
                    continue
                if label and label in lowered:
                    continue
                return 'EXPLANATION_ENTREPRENEUR_EXCLUSION_UNDISCLOSED'
        if re.search(ENTREPRENEUR_POPULATION_CLAIM, lowered):
            return 'EXPLANATION_ENTREPRENEUR_POPULATION_CLAIM'
        if accounting.get('selection') == 'MULTI_SELECT':
            for sentence in re.split(r'(?<=[.!?])\s+', prose):
                lowered_sentence = sentence.lower()
                for match in re.finditer(ENTREPRENEUR_SUM_CLAIM, lowered_sentence):
                    if any(n in lowered_sentence[:match.start()]
                           for n in ENTREPRENEUR_SUM_NEGATION):
                        continue
                    return 'EXPLANATION_ENTREPRENEUR_MULTI_SELECT_SUM'
        if _shares_run((_strip_labels(candidate.headline, labels),
                        _strip_labels(candidate.observation_interpretation, labels),
                        _strip_labels(candidate.research_interpretation, labels),
                        _strip_labels(candidate.planning_implication, labels),
                        _strip_labels(candidate.summary, labels)), 8):
            return 'EXPLANATION_ENTREPRENEUR_REPETITION'
        if _shares_run((_strip_labels(candidate.headline, labels),
                        _strip_labels(candidate.summary, labels)), 6):
            return 'EXPLANATION_ENTREPRENEUR_REPETITION'
        # A lead that is under half the substantive base is a relative lead.
        # The comparison engine still decides the state; this only stops the
        # prose from presenting that state as confirmation.
        if t['comparison_meaning'] == 'ALIGNED':
            lead = max(o['count'] for o in t['options'])
            if lead * 2 < V and not re.search(ENTREPRENEUR_LEAD_QUALIFIER, lowered):
                return 'EXPLANATION_ENTREPRENEUR_LEAD_OVERSTATED'
    return None


def validate(candidate,packet):
    """Bind each echoed code/label/count/base/share and both extrema to EE-01."""
    if not enabled(packet):return 'EXPLANATION_TECHNICAL_AUTHORITY_INVALID'
    if packet.get('prompt_version') in ENTREPRENEUR_VERSIONS:
        return _validate_entrepreneur(candidate,packet)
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
    if t.get('mandatory_limitation') not in candidate.limitations:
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
