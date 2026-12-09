"""Application adapter for the existing CUST03 validators/A2 gate interpreter.

No independent branch interpreter or new scientific rules are introduced.
"""
from sitewise.domain.customer_questionnaire import classify_answer, digest, q01_screen

FACTS = {'Q01_SCREEN','Q01_COMPLETED','Q02_VISIBLE','Q04_ANSWER',
         'APPROVED_EXACT_OFFER_STIMULUS','OPTIONAL_CONTEXT_ENABLED','CONCEPT_READY',
         'MENU_READY','OCCASION_READY','FEATURE_BANK_READY'}


class CqRefused(ValueError):
    """A refusal the caller can act on, or at least understand.

    ``code`` stays the machine contract -- every consumer already branches on it
    and it must not change. ``message`` and ``blockers`` are the *actionable*
    half, and they exist because one refusal sentence for every cause is not a
    report: an entrepreneur whose study area is undecided and one whose
    publication principal is missing saw the identical string, so neither could
    tell what to do next (Stage 5 §9).

    Both are optional and default to ``None``/``{}``, so every existing
    ``CqRefused(code, status)`` keeps working unchanged. The route layer fills a
    default sentence per code for refusals that carry no message, which is what
    makes the specific wording a property of the *cause* rather than of the
    call site remembering to pass it.
    """

    def __init__(self, code, status=409, *, message=None, blockers=None, detail=None):
        self.code,self.status=code,status
        self.message=message
        self.blockers=list(blockers or ())
        self.detail=dict(detail or {})
        super().__init__(code)


#: What each refusal means, for the codes that can be raised without a message.
#:
#: The refusal type carries its own ``message`` wherever the call site knows
#: something specific (which declaration is undecided, which revision is
#: confirmed). This table is the floor, not the ceiling: it exists so that a bare
#: ``CqRefused(code, status)`` still answers with a sentence a reader can act on
#: instead of one sentence shared by every failure mode -- which is what made an
#: undecided study area, a missing principal and a stale confirmation
#: indistinguishable (Stage 5 §9).
REFUSAL_MESSAGES: dict[str, str] = {
    # -- authentication and ownership -----------------------------------
    'CQ_ACTOR_REQUIRED':
        'No authenticated actor is bound to this request.',
    'CQ_PUBLICATION_ASSESSMENT_NOT_FOUND':
        'No assessment with that identifier is visible to this account.',
    'CQ_PUBLICATION_ASSESSMENT_INVALID':
        'The assessment identifier in the path is not a universally unique '
        'identifier.',
    # -- the confirmed document ------------------------------------------
    'CQ_PUBLICATION_REVISION_UNCONFIRMED':
        'This revision has not been confirmed, so its declarations are not '
        'frozen and nothing can be published from it.',
    'CQ_PUBLICATION_CONTEXT_UNAVAILABLE':
        'No persisted business context exists for the confirmed revision.',
    'CQ_PUBLICATION_CONTEXT_STALE':
        'The business context belongs to a different revision than the '
        'confirmed one.',
    'CQ_PUBLICATION_BOUND_CONTEXT_UNAVAILABLE':
        'This revision is already bound to a business context that is no longer '
        'persisted.',
    'CQ_PUBLICATION_SLOTS_UNRESOLVED':
        'A governed questionnaire slot is still unresolved, so the instrument '
        'cannot be rendered.',
    # -- the instrument ---------------------------------------------------
    'CQ_PUBLICATION_NO_AUTHORIZED_QUESTIONS':
        'No question survived authorisation, so the release would be empty.',
    'CQ_PUBLICATION_ROUTING_DESIGN_STALE':
        'An adopted routing design could not be applied to this instrument.',
    'CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED':
        'Every confirmed question needs exactly one current owner routing '
        'disposition before this questionnaire can be published. The blocked '
        'questions are listed below; each needs its routing candidate reviewed '
        'and adopted, or its independence confirmed.',
    'CQ_PUBLICATION_OPTIONS_UNAUTHORISED':
        'The requested publication options are owner decisions that have not '
        'been taken.',
    # -- deployment and infrastructure -------------------------------------
    'CQ_PUBLICATION_DISABLED':
        'Publication is switched off in this deployment.',
    'CQ_PUBLICATION_TARGET_UNVERIFIED':
        'The publication database principal is not configured for this '
        'deployment, so nothing can be written.',
    'CQ_PUBLICATION_CAMPAIGN_UNAVAILABLE':
        'The campaign for this release could not be bound.',
    'CQ_PUBLICATION_STALE_PREVIEW':
        'The questionnaire changed since it was previewed.',
    'CQ_PUBLICATION_REQUIREMENTS_NOT_SATISFIED':
        'One or more of the seven publication requirements is not satisfied. '
        'Nothing was published. The outstanding requirements are listed below, '
        'each with the reason it failed and the action that clears it.',
    'CQ_CONFIRMED_POOL_REQUIRED':
        'This assessment has no confirmed Stage 4 question pool, so it has no '
        'dynamic questionnaire to publish. The legacy publication path was '
        'retired because it produced releases that could never be distributed. '
        'Confirm the question pool in Stage 4, then publish again.',
    'CQ_PUBLICATION_TARGET_INVALID':
        'The respondent target must be a whole number between 1 and 9999.',
    # -- fielding ----------------------------------------------------------
    # The most common refusal in a held deployment, and until now the one with no
    # sentence of its own: it fell through to the generic fallback, so "this
    # release is not authorised for customers yet" read the same as a broken
    # questionnaire.
    'PRODUCTION_FIELDING_HOLD':
        'Customer participation is not authorised in this deployment. Publishing '
        'a questionnaire does not authorise fielding: inviting a respondent and '
        'starting a session both require a separate fielding authorisation.',
    'CQ_CAMPAIGN_NOT_FOUND':
        'No campaign with that identifier is visible to this account. A campaign '
        'is visible to its owner and to respondents who have been invited to it.',
}

#: Which of the codes above are a property of the *deployment* rather than of
#: the document. The screen renders these differently: a document refusal is
#: something the owner can fix, an infrastructure refusal is not.
INFRASTRUCTURE_CODES = frozenset({
    'CQ_PUBLICATION_DISABLED',
    'CQ_PUBLICATION_TARGET_UNVERIFIED',
    'CQ_CONTRACT_UNAVAILABLE',
    'PRODUCTION_FIELDING_HOLD',
})

#: Refusals that are about *who is asking*, not about what is being published.
#: Kept apart from ``DOCUMENT`` because the remedy is different -- sign in again,
#: or use the account that owns the record -- and because reporting "this
#: questionnaire is not ready" for another account's identifier would confirm
#: that the identifier exists.
ACCESS_CODES = frozenset({
    'CQ_ACTOR_REQUIRED',
    'CQ_PUBLICATION_ASSESSMENT_NOT_FOUND',
    'CQ_PUBLICATION_ASSESSMENT_INVALID',
})


def refusal_detail(exc: 'CqRefused') -> dict:
    """The refusal as data, with its own specific cause intact.

    ``code`` is unchanged and remains the machine contract. ``message`` is the
    actionable sentence. ``blockers`` carries the structured reasons when the
    cause names something (an unresolved declaration, an unapplied design, an
    unauthorised question), so the screen can list them rather than parse a
    sentence. ``category`` separates the three things a reader must not confuse:
    "the document is not ready" (``DOCUMENT``), "you are not the right caller"
    (``ACCESS``), and "this deployment cannot publish" (``INFRASTRUCTURE``).
    """
    if exc.code in INFRASTRUCTURE_CODES:
        category = 'INFRASTRUCTURE'
    elif exc.code in ACCESS_CODES:
        category = 'ACCESS'
    else:
        category = 'DOCUMENT'
    detail = {
        'code': exc.code,
        'message': exc.message or REFUSAL_MESSAGES.get(exc.code)
                   or 'The questionnaire operation was refused.',
        'category': category,
    }
    if exc.blockers:
        detail['blockers'] = exc.blockers
    for key, value in (exc.detail or {}).items():
        detail.setdefault(key, value)
    return detail


def verify_release(manifest, policy, contract, reference):
    from sitewise.services.dynamic_cq_release import is_dynamic,verify
    if is_dynamic(manifest):return verify(manifest,policy)
    if manifest.get('contract_version')!='cq-manifest/1' or manifest.get('lane') not in {'BASELINE','ENTREPRENEUR_SPECIFIC'}:
        raise CqRefused('CQ_MANIFEST_INVALID')
    items=manifest.get('questions',[])
    # The fixed core must still be the frozen codebook, complete and in order.
    # Additional (Section B) questions are additive and follow it; they are
    # validated separately below because they have no contract entry.
    contract_ids=[x['id'] for x in contract['items']]
    if [x['id'] for x in items][:len(contract_ids)] != contract_ids:
        raise CqRefused('CQ_QUESTION_IDENTITIES_INVALID')
    fixed=items[:len(contract_ids)]
    additional=items[len(contract_ids):]
    transition_bundle=policy.get('confirmed_pool_transitions')
    if transition_bundle is not None:
        from sitewise.project1.routing_design_engine import transition_design_from_dict,transition_digest,TransitionRefused
        try:
            design=transition_design_from_dict(transition_bundle['design'])
            versions={q['id']:q['version'] for q in additional if q['id'] in {i.question_id for i in design.questions}}
            if (set(versions)!={q.question_id for q in design.questions}
                or versions!=transition_bundle['question_versions']
                or transition_bundle['design_digest']!=transition_digest(design)
                or not transition_bundle.get('adoption_ids')):
                raise TransitionRefused('AR_RELEASE_QUESTION_VERSION_MISMATCH')
        except (KeyError,TypeError,TransitionRefused):
            raise CqRefused('CQ_TRANSITION_DESIGN_INVALID') from None
    for extra in additional:
        if str(extra.get('section') or '')!='B_ADDITIONAL':
            # Only a marked Section B item may sit past the frozen codebook.
            raise CqRefused('CQ_QUESTION_IDENTITIES_INVALID')
        if extra['id'] in contract_ids:
            raise CqRefused('CQ_QUESTION_IDENTITIES_INVALID')
    if len({x['id'] for x in items}) != len(items):
        raise CqRefused('CQ_QUESTION_IDENTITIES_INVALID')
    if policy['gate'].get('unresolved_token_policy')!='NOT_SHOWN' or policy['gate'].get('undecided_input_policy')!='NOT_SHOWN':
        raise CqRefused('CQ_UNRESOLVED_POLICY_MUST_HOLD')
    positions={q['id']:i for i,q in enumerate(items)}
    authorized=manifest.get('authorized_question_ids',[])
    if (len(authorized)!=len(set(authorized)) or not set(authorized)<=set(positions)
            or 'Q01' not in authorized or manifest.get('locales') not in (['EN'], ['EN','BM'])):
        raise CqRefused('CQ_QUESTION_AUTHORITY_INVALID')
    for kind,stimulus in manifest.get('stimuli',{}).items():
        if kind not in {'concept','menu','offer','occasion','features'} or not stimulus.get('version') or any(
                not stimulus.get('text',{}).get(lang) for lang in manifest['locales']):
            raise CqRefused('CQ_STIMULUS_VERSION_INVALID')
    order=manifest.get('stimulus_order',[])
    if len(order)!=len(set(order)) or set(order)!=set(manifest['stimuli']):
        raise CqRefused('CQ_STIMULUS_ORDER_INVALID')
    for item,source in zip(fixed,contract['items']):
        if item['type']!=source['type'] or item['codes']!=source['codes'] or item['validation']!=source:
            raise CqRefused('CQ_CODEBOOK_MISMATCH')
        if not isinstance(item['required_for_presentation'],bool) or not isinstance(item['required_for_answer'],bool):
            raise CqRefused('CQ_REQUIREDNESS_UNVERIFIED')
        for language in manifest['locales']:
            if not item['wording'].get(language) or set(item['labels'].get(language,{})) != set(source['codes']):
                raise CqRefused('CQ_LANGUAGE_VERSION_INCOMPLETE')
        if any(d not in positions or positions[d]>=positions[item['id']] for d in item['dependencies']):
            raise CqRefused('CQ_ROUTING_DEPENDENCY_INVALID')
        expected=[] if item['id']=='Q01' else ['Q01']+(['Q04'] if item['id']=='Q08' else [])
        if item['dependencies']!=expected:
            raise CqRefused('CQ_ROUTING_DEPENDENCY_INVALID')
        token=policy['item_show_gate'].get(item['id'])
        if token not in policy['gate']['token_predicates']:
            raise CqRefused('CQ_GATE_UNREGISTERED')
        features=item['feature_ids']
        if (len(features)!=len(set(features)) or len(features)>4 or
                (features and item['id']!='Q10') or any(not isinstance(f,str) or not f or ':' in f for f in features)):
            raise CqRefused('CQ_FEATURE_BANK_INVALID')
        if item['id']=='Q10' and item['id'] in authorized and 'features' in manifest['stimuli'] and not features:
            raise CqRefused('CQ_FEATURE_BANK_INVALID')
    # Section B. Its contract is the composition record it carries, not a
    # frozen codebook entry, so the checks are the ones that can be made
    # truthfully: identity, option set, labels, routing position and a gate the
    # interpreter actually implements.
    for item in additional:
        qid=item['id']
        validation=item.get('validation')
        if not isinstance(validation,dict) or str(validation.get('item_id'))!=str(qid):
            raise CqRefused('CQ_CODEBOOK_MISMATCH')
        codes=item.get('codes')
        if not isinstance(codes,list) or len(codes)<2 or len(set(codes))!=len(codes):
            raise CqRefused('CQ_ADDITIONAL_OPTIONS_INVALID')
        if not isinstance(item.get('required_for_presentation'),bool) or not isinstance(item.get('required_for_answer'),bool):
            raise CqRefused('CQ_REQUIREDNESS_UNVERIFIED')
        for language in manifest['locales']:
            if not item.get('wording',{}).get(language) or set(item.get('labels',{}).get(language,{}))!=set(codes):
                raise CqRefused('CQ_LANGUAGE_VERSION_INCOMPLETE')
        if item.get('dependencies')!=['Q01']:
            raise CqRefused('CQ_ROUTING_DEPENDENCY_INVALID')
        if any(d not in positions or positions[d]>=positions[qid] for d in item['dependencies']):
            raise CqRefused('CQ_ROUTING_DEPENDENCY_INVALID')
        token=policy['item_show_gate'].get(qid) or item.get('gate_token')
        if token not in policy['gate']['token_predicates']:
            raise CqRefused('CQ_GATE_UNREGISTERED')
        if item.get('feature_ids'):
            # No governed feature bank exists for an additional question, so
            # claiming one would be an unverifiable assertion.
            raise CqRefused('CQ_FEATURE_BANK_INVALID')
    for predicate in policy['gate']['token_predicates'].values():
        for clause in predicate.get('clauses',[]):
            # The sealed A2 interpreter only implements a true const. Reject
            # unsupported false consts rather than editing its pinned bytes.
            if clause.get('op')=='const':
                if clause.get('value') is not True: raise CqRefused('CQ_UNSUPPORTED_REFERENCE_PREDICATE')
            elif clause.get('op') not in {'eq','is_true'} or clause.get('lhs') not in FACTS:
                raise CqRefused('CQ_ROUTING_DEPENDENCY_INVALID')
    if manifest['mode'] not in {'C0','C1'} or manifest['q02_policy'] not in {'SHOW_ALL','ELIGIBLE_ONLY','UNDECIDED'}:
        raise CqRefused('CQ_POLICY_VERSION_INVALID')
    if manifest['lane']=='ENTREPRENEUR_SPECIFIC':
        # Was an unconditional refusal: no adapter bound an owner's confirmed
        # context to a release, so the questionnaire Stage 5 actually produces
        # could never be released. The adapter now has to *establish* that
        # authority -- a binding block plus a stem reproduced from a governed
        # template -- before this returns. Everything it cannot verify still
        # raises, and it raises its own specific code so a caller can tell
        # "unbound" from "wording was edited" from "no governed label exists".
        from sitewise.project1.cq_entrepreneur_adapter import (
            verify_assignment_authority,
        )
        verify_assignment_authority(manifest)


def route(manifest, policy, latest, exposures, reference):
    """Topological adapter around A2.gate; context-bound answers never resurrect."""
    effective={}; decisions=[]
    for item in manifest['questions']:
        q=item['id']; a1=effective.get('Q01',{})
        screen=q01_screen(manifest['questions'][0]['validation'],a1.get('state','SKIPPED'),a1.get('value'))
        a4=effective.get('Q04',{})
        ready=lambda kind: kind in manifest['stimuli'] and exposures.get(kind)==digest(manifest['stimuli'][kind])
        facts={'Q01_SCREEN':screen,'Q01_COMPLETED':bool(a1),
            'Q02_VISIBLE':manifest['q02_policy']=='SHOW_ALL' or (manifest['q02_policy']=='ELIGIBLE_ONLY' and screen=='ELIGIBLE'),
            'Q04_ANSWER':('ZERO' if a4.get('value')=='ZERO' else 'SUBSTANTIVE_NONZERO')
                if a4.get('state')=='ANSWERED_SUBSTANTIVE' else a4.get('state','NOT_ANSWERED'),
            'CONCEPT_READY':ready('concept'),'MENU_READY':ready('menu'),
            'OCCASION_READY':ready('occasion'),'FEATURE_BANK_READY':ready('features'),
            'APPROVED_EXACT_OFFER_STIMULUS':ready('offer'),
            'OPTIONAL_CONTEXT_ENABLED':manifest['optional_context']}
        # A fixed-core question is gated by the frozen map. A Section B question
        # has no entry there, so it carries its own token -- which
        # verify_release already required to be one the interpreter implements.
        token=policy['item_show_gate'].get(q) or item.get('gate_token')
        if token not in policy['gate']['token_predicates']:
            raise CqRefused('CQ_GATE_UNREGISTERED')
        verdict,reason=reference.gate(token,facts,policy)
        if q not in manifest['authorized_question_ids']:
            verdict,reason='NOT_SHOWN','QUESTION_AUTHORITY_UNVERIFIED'
        dependencies={d:effective.get(d,{}).get('event_id') for d in item['dependencies']}
        kinds=item['stimulus_dependencies']
        context=digest({'manifest':manifest['version'],'policy':manifest['policy_version'],
            'dependencies':dependencies,'exposures':{k:exposures.get(k) for k in kinds}})
        slots=[q+':'+f for f in item['feature_ids']] if q=='Q10' and item['feature_ids'] else [q]
        for slot in slots:
            prior=latest.get(slot)
            valid=bool(prior and verdict=='SHOWN' and prior['context_digest']==context)
            state=prior['state'] if valid else 'NOT_SHOWN' if verdict!='SHOWN' else 'PENDING'
            decision={'slot_id':slot,'question_id':q,'verdict':verdict,'reason':reason,
                'gate':token,'facts':facts,'runtime_version':'cq-runtime/1','context_digest':context,'state':state,
                'event_id':str(prior['id']) if valid else None,
                'value':prior['value_json'] if valid else None}
            decisions.append(decision)
            if valid:
                effective[q]={'state':state,'value':prior['value_json'],'event_id':str(prior['id'])}
    return decisions,effective
