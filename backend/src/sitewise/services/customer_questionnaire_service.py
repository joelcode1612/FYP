"""CQ orchestration over existing CUST03 validation and A2 routing, no LLM.

The existing synthetic factory stays isolated. Production approval is supplied
by a separate trusted port, not promoted from candidate booleans or filenames.
"""
from uuid import UUID,uuid4

from sitewise.domain.cq_runtime import CqRefused,route,verify_release
from sitewise.domain.customer_questionnaire import classify_answer,digest
from sitewise.project1 import consent_notice
from sitewise.services.customer_questionnaire_candidate import load_sources,SOURCE_SHA


class CustomerQuestionnaireService:
    def __init__(self,store,authority):
        self.store,self.authority=store,authority
        self.contract,_,self.reference=load_sources()

    def _release(self,unit,rid,actor,operation):
        release=unit.release(rid)
        if release is None: raise CqRefused('CQ_MANIFEST_NOT_FOUND',404)
        manifest,policy=release['manifest_json'],release['policy_json']
        from sitewise.services.dynamic_cq_release import is_dynamic,SOURCE_HASH
        if (digest(manifest)!=release['manifest_hash'] or digest(policy)!=release['policy_hash']
                or manifest['source_hash']!=(SOURCE_HASH if is_dynamic(manifest) else SOURCE_SHA) or manifest['policy_hash']!=release['policy_hash']):
            raise CqRefused('CQ_MANIFEST_INTEGRITY_INVALID',503)
        verify_release(manifest,policy,self.contract,self.reference)
        bank=unit.bank(manifest['bank_version'])
        if bank is None or bank['questions_json']!=manifest['questions'] or bank['content_hash']!=digest(manifest['questions']):
            raise CqRefused('CQ_BANK_VERSION_INVALID',503)
        assignments=unit.assignments(rid)
        expected={}
        for q in manifest['questions']:
            slots=[q['id']+':'+f for f in q['feature_ids']] if q['id']=='Q10' and q['feature_ids'] else [q['id']]
            for slot in slots: expected[slot]=(q['version'],digest(q),q['id'])
        actual={a['slot_id']:(a['question_version'],a['content_hash'],a['question_id']) for a in assignments}
        if actual!=expected or any(a['bank_version']!=manifest['bank_version'] for a in assignments):
            raise CqRefused('CQ_ASSIGNMENT_VERSION_INVALID',503)
        grant=self.authority.authorize(unit,release,actor,operation)
        if grant.scope not in {'PRODUCTION','ISOLATED_TEST'} or not grant.receipt:
            raise CqRefused('PRODUCTION_FIELDING_HOLD',503)
        if grant.scope=='PRODUCTION' and (release['source_class']!='ADOPTED' or not grant.production_fielding_authorized):
            raise CqRefused('PRODUCTION_FIELDING_HOLD',503)
        # Defence in depth, not a replacement for the two locks above. A human-facing
        # scope may not proceed on a notice whose disclosures are still unapproved
        # (OD-08). This is refused at the single release choke point so no caller --
        # manifest, invitations, start, consent -- can route around it.
        consent_notice.require_approved((grant.measurement_context or {}).get('consent_notice') or consent_notice.build_notice(self.contract,scope=grant.scope))
        return release,manifest,policy,grant

    def manifest(self,rid,actor):
        with self.store.open(actor) as unit:
            release,manifest,_,grant=self._release(unit,rid,actor,'manifest')
            return {'contract_version':'cq-release/1','release_id':rid,'manifest_hash':release['manifest_hash'],
                'execution_scope':grant.scope,'production_fielding_authorized':grant.production_fielding_authorized,
                'manifest':manifest}

    def create_campaign(self,aid,rid,actor):
        with self.store.open(actor) as unit:
            # Ownership is answered by a SECURITY DEFINER predicate, not by
            # reading m2_assessments: this transaction runs as the CQ write
            # principal, which holds no privilege on the M2 tables.
            if not unit.assessment_owned(aid): raise CqRefused('CQ_ASSESSMENT_NOT_FOUND',404)
            # The campaign row is inserted BEFORE the release is validated,
            # because a release is only visible through a campaign that
            # references it (`cq_manifest_releases` SELECT is
            # `id IN (SELECT release_id FROM cq_campaigns)`). Validating first
            # was a deadlock: `_release` could never see the row it was asked
            # to validate, so every campaign creation returned
            # CQ_MANIFEST_NOT_FOUND. (DD-CQ-21)
            #
            # Nothing is committed by the insert. `PostgresCqStore.open` rolls
            # the whole block back on any refusal and `commit()` is the last
            # statement, so a release that fails validation leaves no campaign.
            row=unit.create_campaign(aid,actor,rid)
            self._release(unit,rid,actor,'campaign')
            if row['release_id']!=rid or row['owner_user_id']!=actor:
                raise CqRefused('CQ_ASSESSMENT_ALREADY_HAS_CAMPAIGN')
            unit.commit();return row

    def invite(self,cid,respondent,actor):
        with self.store.open(actor) as unit:
            campaign=unit.campaign(cid)
            if campaign is None or campaign['owner_user_id']!=actor: raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
            _,_,_,grant=self._release(unit,campaign['release_id'],actor,'invite')
            allowed=(grant.measurement_context or {}).get('allowed_respondent_ids')
            if allowed is not None and str(respondent) not in allowed:
                raise CqRefused('CQ_CONTROLLED_PRETEST_RECIPIENT_REQUIRED',403)
            unit.add_participant(cid,respondent);unit.commit()
            return {'campaign_id':cid,'respondent_id':respondent}

    @staticmethod
    def _invitation_session_summary(view):
        """Minimum respondent-facing session facts carried by an invitation.

        These are read from the authoritative session view, never from the mere
        presence of a session id. The view already applies release, manifest,
        respondent and lifecycle authority, so this adds no second routing
        decision and no client-visible database detail.
        """
        saved=0
        for row in view['routing']:
            if row.get('verdict')=='SHOWN' and row.get('event_id'):
                saved+=1
        return {'status':view['status'],'lifecycle_status':view.get('lifecycle_status'),
            'saved_answer_count':saved,'consented':view['consented'],
            'can_submit':view['can_submit']}

    def invitations(self,actor):
        with self.store.open(actor) as unit:
            result=[];held=False;holds=[]
            for row in unit.invitations(actor):
                try: release,m,_,grant=self._release(unit,row['release_id'],actor,'participate')
                except CqRefused as exc:
                    held=True;holds.append({'code':exc.code});continue
                summary=None
                if row['session_id'] is not None:
                    try:
                        s,sr,sm,sp,sg=self._load(unit,row['session_id'],actor)
                        summary=self._invitation_session_summary(self._view(unit,s,sr,sm,sp,sg))
                    except CqRefused as exc:
                        # An unreadable saved session must not be advertised as
                        # paused or completed. The card stays available but is
                        # explicitly UNAVAILABLE to the respondent.
                        summary={'status':'UNAVAILABLE','lifecycle_status':exc.code,
                            'saved_answer_count':0,'consented':False,'can_submit':False}
                result.append({'campaign_id':row['id'],'release_id':row['release_id'],
                    'manifest_hash':release['manifest_hash'],
                    'title':f"{m['title']} ({len(m['questions'])} questions)",
                    'session_id':row['session_id'],'session_summary':summary,
                    'execution_scope':grant.scope,
                    'participant_kind':(grant.measurement_context or {}).get('participant_kind'),
                    'development_only':(grant.measurement_context or {}).get('participant_kind')=='HUMAN_DEVELOPMENT_PRETEST',
                    'research_mode':(grant.measurement_context or {}).get('research_mode'),
                    'development_authority_receipt':grant.receipt if (grant.measurement_context or {}).get('participant_kind')=='HUMAN_DEVELOPMENT_PRETEST' else None,
                    'production_fielding_authorized':grant.production_fielding_authorized})
            return {'contract_version':'cq-invitations/1','state':'ready' if result else 'held' if held else 'empty',
                'code':'PRODUCTION_FIELDING_HOLD' if held and not result else None,
                # Additive: names the authorisation step that refused this
                # respondent. There is no "runtime switched off" cause: the
                # former CQ_RUNTIME_ENABLED flag was retired on 2026-12-10, so
                # a `held` state is always an authorisation answer.
                'reason':holds[0]['code'] if held and not result else 'NO_INVITATION_FOR_ACCOUNT' if not result else None,
                'availability_blockers':list({h['code']:h for h in holds}.values()),
                'invitations':result}

    def start(self,cid,manifest_hash,locale,actor):
        with self.store.open(actor) as unit:
            campaign=unit.campaign(cid)
            if campaign is None or not unit.participant(cid,actor): raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
            release,m,p,g=self._release(unit,campaign['release_id'],actor,'participate')
            if manifest_hash!=release['manifest_hash']: raise CqRefused('CQ_STALE_MANIFEST')
            if locale not in m['locales']: raise CqRefused('CQ_LOCALE_NOT_AUTHORIZED',422)
            session=unit.create_session(campaign,actor,locale)
            if session['locale']!=locale: raise CqRefused('CQ_SESSION_ALREADY_PINNED_TO_LOCALE')
            if g.measurement_context is not None:
                context=dict(g.measurement_context)
                trusted_source=(g.scope=='ISOLATED_TEST' and context.get('source_class')=='SYNTHETIC_FIXTURE') or (
                    g.scope=='PRODUCTION' and g.production_fielding_authorized and context.get('source_class')=='ADOPTED')
                if (not trusted_source
                    or context.get('research_mode') not in {'COGNITIVE_PRETEST','CUSTOMER_DEMAND_SURVEY','DEVELOPER_PREVIEW'}
                    or context.get('eligibility') not in {'ELIGIBLE','INELIGIBLE','UNRESOLVED'}
                    or not context.get('qualification_version') or not context.get('receipt')):
                    raise CqRefused('CQ_QUALIFICATION_SOURCE_UNVERIFIED',503)
                context.update(session_id=str(session['id']),assessment_id=str(campaign['assessment_id']),
                    campaign_id=str(cid),owner_user_id=str(campaign['owner_user_id']),respondent_user_id=str(actor),
                    manifest_hash=manifest_hash,instrument_version=m['version'],bank_version=m['bank_version'],
                    routing_version=m['policy_version'],consent_version=m['consent_version'],
                    consent_hash=digest(m['consent_text'][locale]))
                existing=unit.control(session['id'])
                if existing and existing['source_hash']!=digest(context):
                    raise CqRefused('CQ_QUALIFICATION_SOURCE_CHANGED')
                if not existing:
                    unit.insert_control(session_id=session['id'],research_mode=context['research_mode'],
                        eligibility=context['eligibility'],qualification_version=context['qualification_version'],
                        source_json=context,source_hash=digest(context))
            session['_paused']=unit.paused(session['id'])
            result=self._view(unit,session,release,m,p,g);unit.commit();return result

    def _load(self,unit,sid,actor,lock=False):
        session=unit.owned_session(sid,actor,lock)
        if session is None: raise CqRefused('CQ_SESSION_NOT_FOUND',404)
        release,m,p,g=self._release(unit,session['release_id'],actor,'participate')
        campaign=unit.campaign(session['campaign_id'])
        if campaign is None or campaign['release_id']!=session['release_id'] or not unit.participant(campaign['id'],actor):
            raise CqRefused('CQ_SESSION_BINDING_INVALID',403)
        session['_paused']=unit.paused(sid)
        return session,release,m,p,g

    @staticmethod
    def _active(session,revision,manifest_hash,release,consent=True):
        if manifest_hash!=release['manifest_hash']: raise CqRefused('CQ_STALE_MANIFEST')
        if session['revision']!=revision: raise CqRefused('CQ_STALE_REVISION')
        if session['state']!='ACTIVE': raise CqRefused('CQ_SESSION_CLOSED')
        if session.get('_paused'): raise CqRefused('CQ_SESSION_PAUSED')
        if consent and not session['consented']: raise CqRefused('CQ_CONSENT_REQUIRED',403)

    def _view(self,unit,s,release,m,p,g):
        latest=unit.latest(s['id'])
        from sitewise.services.dynamic_cq_release import is_dynamic,seed_route
        rows,effective=seed_route(m) if is_dynamic(m) else route(m,p,latest,unit.exposure_map(s['id']),self.reference)
        rows,effective=self._transition_route(release,m,p,g,latest,rows,effective)
        adaptive=next((r['egd_execution'] for r in rows if 'egd_execution' in r),None)
        if s['state']=='WITHDRAWN':
            rows=[{**r,'verdict':'NOT_SHOWN','reason':'CONSENT_WITHDRAWN','state':'NOT_SHOWN','event_id':None,'value':None} for r in rows]
            effective={}
        can_act=s['consented'] and s['state']=='ACTIVE' and not s.get('_paused')
        next_slot=next((r['slot_id'] for r in rows if r['verdict']=='SHOWN' and r['state']=='PENDING'),None) if can_act else None
        screen=next((r for r in rows if r['question_id']=='Q01'),{})
        from sitewise.domain.customer_questionnaire import q01_screen
        a1=effective.get('Q01',{})
        disposition=('ELIGIBLE' if g.scope=='PRODUCTION' and g.production_fielding_authorized else 'UNRESOLVED') if is_dynamic(m) else q01_screen(m['questions'][0]['validation'],a1.get('state','SKIPPED'),a1.get('value'))
        used={k for q in m['questions'] if q['id'] in m['authorized_question_ids'] for k in q['stimulus_dependencies']}
        exposure=unit.exposure_map(s['id'])
        stimulus=next((k for k in m['stimulus_order'] if k in used and k not in exposure),None) if can_act and disposition=='ELIGIBLE' else None
        receipt=unit.receipt(s['id'])
        # latest() retains the insertion order of first answered questions
        # while updating their latest revision. Navigation must follow actual
        # adaptive delivery, not the manifest's display order. Filter out
        # invalidated evidence; this field changes no routing or receipt hash.
        current_answered={r['slot_id'] for r in rows if r.get('event_id') and r['verdict']=='SHOWN'}
        answered_order=[qid for qid in latest if qid in current_answered]
        if receipt:
            body=dict(receipt['payload_json']);claimed=body.pop('receipt_hash',None)
            if (claimed!=receipt['receipt_hash'] or digest(body)!=claimed or body['session_id']!=str(s['id'])
                    or body['manifest_hash']!=release['manifest_hash']):
                raise CqRefused('CQ_RECEIPT_INTEGRITY_INVALID',503)
            # CP-01 compatibility: receipts sealed before execution-scope
            # propagation was corrected recorded the nested scope as the
            # authorization-class literal. The receipt payload is never rewritten,
            # so verification reproduces the sealed label while the live view
            # reports the scope the grant actually admitted.
            sealed=((body.get('adaptive_execution') or {}).get('scope'))
            verify_rows=([{**r,'egd_execution':{**r['egd_execution'],'scope':sealed}}
                if 'egd_execution' in r else r for r in rows] if sealed else rows)
            if s['state']=='SUBMITTED' and (body['effective_answers']!=verify_rows or body['decision_hash']!=digest(verify_rows)):
                raise CqRefused('CQ_RECEIPT_ROUTING_MISMATCH',503)
        # Additive outcome vocabulary for the respondent UI. It is derived from
        # the authoritative state/adaptive execution already computed above; it
        # never enters the manifest, routing receipt or decision hashes. A
        # submitted EVIDENCE_INSUFFICIENT collection is deliberately not called
        # COMPLETED, and a screen-out is never called a submission.
        adaptive_status=adaptive.get('status') if isinstance(adaptive,dict) else None
        if s['state']=='WITHDRAWN':
            lifecycle_status='WITHDRAWN'
        elif adaptive_status=='SCREEN_OUT' or disposition=='INELIGIBLE':
            lifecycle_status='SCREENED_OUT'
        elif s['state']=='SUBMITTED':
            if adaptive_status=='EVIDENCE_INSUFFICIENT':
                lifecycle_status='EVIDENCE_INSUFFICIENT'
            elif adaptive_status in {'NORMAL_COMPLETE','EARLY_COMPLETE'}:
                # Completion describes the adopted evidence result; production
                # eligibility/admission remains a separate authority decision.
                lifecycle_status='COMPLETED'
            elif m.get('synthetic_test') is not None and disposition=='UNRESOLVED':
                lifecycle_status='UNRESOLVED'
            else:
                lifecycle_status='COMPLETED'
        elif adaptive_status=='EVIDENCE_INSUFFICIENT':
            lifecycle_status='EVIDENCE_INSUFFICIENT'
        else:
            lifecycle_status='IN_PROGRESS'
        return {'contract_version':'cq-session/1','session_id':s['id'],'campaign_id':s['campaign_id'],
            'release_id':s['release_id'],'manifest_hash':release['manifest_hash'],
            'manifest':m,'execution_scope':g.scope,'production_fielding_authorized':g.production_fielding_authorized,
            'revision':s['revision'],'status':'PAUSED' if s['state']=='ACTIVE' and s.get('_paused') else s['state'],'consented':s['consented'],
            'lifecycle_version':'cq-lifecycle/1','lifecycle_status':lifecycle_status,'render_ack_version':'cq-render/1',
            'locale':s['locale'],'routing':rows,'answered_question_order':answered_order,
            'next_slot_id':next_slot if stimulus is None else None,
            'next_stimulus_kind':stimulus,'can_submit':can_act and next_slot is None and stimulus is None
                and (adaptive is None or adaptive['can_submit']),
            'screen_disposition':disposition,'receipt':receipt['payload_json'] if receipt else None,
            # Additive sibling of the manifest, never part of it: inserting a key into
            # `m` would break digest(manifest)==release['manifest_hash'].
            'participant_kind':(g.measurement_context or {}).get('participant_kind'),
            'development_only':(g.measurement_context or {}).get('participant_kind')=='HUMAN_DEVELOPMENT_PRETEST',
            'research_mode':(g.measurement_context or {}).get('research_mode'),
            'development_authority_receipt':g.receipt if (g.measurement_context or {}).get('participant_kind')=='HUMAN_DEVELOPMENT_PRETEST' else None,
            'development_instrument_run_id':(g.measurement_context or {}).get('synthetic_execution_run_id'),
            'consent_notice':((g.measurement_context or {}).get('consent_notice') or
                (consent_notice.synthetic_notice(m,locale=s['locale']) if g.scope=='ISOLATED_TEST'
                 else consent_notice.build_notice(self.contract,scope=g.scope))),
            # The consent event records the instrument's consent version. The
            # privacy notice hash is a separate sibling integrity value: using
            # it here made production snapshots unmeasurable, because EE-01
            # binds consent to the version named by the frozen manifest.
            'effective_consent_version':m['consent_version'],
            **({'adaptive_execution':adaptive} if adaptive else {})}

    def read(self,sid,actor):
        with self.store.open(actor) as unit:
            return self._view(unit,*self._load(unit,sid,actor))

    @staticmethod
    def _transition_route(release,manifest,policy,grant,latest,rows,effective):
        """Pinned adopted policy only; no provider is reachable from this path."""
        bundle=policy.get('confirmed_pool_transitions')
        if bundle is None: return rows,effective
        from sitewise.project1.routing_design_engine import (transition_design_from_dict,
            execute_release_transitions,RecordedTransitionAnswer,TransitionRefused)
        try:
            design=transition_design_from_dict(bundle['design'])
            # A ready-set design carries server-owned derived nodes beside the
            # respondent questions. They are computed from a primary answer and are
            # never assigned, shown or answered, so they can never have an
            # assignment row. Comparing the full node set with the release
            # assignments refused every adaptive questionnaire at the respondent
            # boundary (AR_RELEASE_QUESTION_SET_MISMATCH on session start). The
            # respondent-facing nodes must still match the assignments exactly.
            from sitewise.project1.routing_design_engine import internal_fact_ids
            identities={q.question_id for q in design.questions}-set(internal_fact_ids(design))
            base={r['question_id']:r for r in rows if r['question_id'] in identities}
            if set(base)!=identities: raise TransitionRefused('AR_RELEASE_QUESTION_SET_MISMATCH')
            if not any(r['verdict']=='SHOWN' for r in base.values()):
                return rows,effective  # Existing screen/stimulus authority still governs.
            from sitewise.project1.routing_design_engine import ReadySetTransitionDesign
            if isinstance(design,ReadySetTransitionDesign):
                return CustomerQuestionnaireService._ready_set_route(release,manifest,grant,latest,rows,effective,design)
            accepted=[];contexts={};resolved={};execution=None
            # Replay only effective answers whose presentation context still
            # matches the pinned policy and earlier accepted answer versions.
            for _ in range(len(design.questions)+1):
                execution=execute_release_transitions(design,grant=grant,release=release,answers=tuple(accepted))
                qid=execution['next_question_id']
                if qid is None: break
                context=digest({'manifest':manifest['version'],'policy':manifest['policy_version'],
                    'design':bundle['design_digest'],'accepted_events':[a.event_id for a in accepted]})
                contexts[qid]=context
                prior=latest.get(qid)
                if base[qid]['verdict']!='SHOWN': raise TransitionRefused('AR_BASE_GATE_UNRESOLVED')
                if not prior or prior['context_digest']!=context:
                    break
                value=prior['value_json'];codes=tuple(value if isinstance(value,list) else [value]) if value is not None else ()
                accepted.append(RecordedTransitionAnswer(qid,codes,str(prior['id'])))
                resolved[qid]=prior
            else: raise TransitionRefused('AR_TRANSITION_REPLAY_BOUND_EXCEEDED')
            skipped={t['question_id'] for t in execution['trace'] if t.get('state')=='SKIP_NOT_APPLICABLE'}
            next_id=execution['next_question_id'];out=[];effective={k:v for k,v in effective.items() if k not in identities}
            for row in rows:
                qid=row['question_id']
                if qid not in identities: out.append(row);continue
                prior=resolved.get(qid)
                shown=row['verdict']=='SHOWN' and (prior is not None or qid==next_id)
                updated={**row,'verdict':'SHOWN' if shown else 'NOT_SHOWN',
                    'reason':('AR_RESOLVED' if prior else 'AR_AWAITING_ANSWER') if shown else
                             ('AR_NOT_APPLICABLE' if qid in skipped else 'AR_NOT_REACHED'),
                    'state':prior['state'] if prior else 'PENDING' if shown else 'NOT_SHOWN',
                    'event_id':str(prior['id']) if prior else None,'value':prior['value_json'] if prior else None,
                    'context_digest':contexts.get(qid,row['context_digest']),
                    'transition_execution_digest':execution['execution_digest']}
                out.append(updated)
                if prior: effective[qid]={'state':prior['state'],'value':prior['value_json'],'event_id':str(prior['id'])}
            return out,effective
        except (TransitionRefused,KeyError,TypeError) as exc:
            raise CqRefused(str(exc) if isinstance(exc,TransitionRefused) else 'AR_RELEASE_TRANSITION_BINDING_INVALID',503) from None

    @staticmethod
    def _ready_set_route(release,manifest,grant,latest,rows,effective,design):
        """Normal CQ adapter for the approved versioned interpreter branch.

        Existing transactions, render acknowledgements and answer events remain
        authoritative. Nothing here creates an answer, receipt or approval.
        """
        from sitewise.project1.routing_design_engine import (ready_set_dependencies,ready_set_answer_context,
            _ready_condition_state,RecordedTransitionAnswer,execute_release_transitions,TransitionRefused,
            DERIVED_INTERNAL_PREFIX,derived_fact_state,internal_fact_ids)
        internal=internal_fact_ids(design)
        fact_records={DERIVED_INTERNAL_PREFIX+str(r['fact_id']):r for r in design.derived_facts}
        # Internal facts stay in the interpreter DAG, never in the respondent
        # manifest, progress, answer targets or question count.
        questions={q.question_id:q for q in design.questions if q.question_id not in internal}
        design_questions={q.question_id:q for q in design.questions}
        parents=ready_set_dependencies(design)
        base={r['question_id']:r for r in rows if r['question_id'] in questions}
        rules={r.question_id:r for r in design.ready_set_policy.question_rules}
        for rule in rules.values():
            for kind,version in rule.stimulus_versions:
                if (manifest.get('stimuli',{}).get(kind) or {}).get('version')!=version:
                    raise TransitionRefused('AR_EGD_STIMULUS_BINDING_INVALID')
        contexts={q:ready_set_answer_context(design,manifest,q,latest) for q in questions}
        accepted={};resolved={};skipped=set();pending=set(questions);done=set();internal_done=set()

        def _derived_view():
            """`accepted` plus the derived facts it already determines.

            Applicability of a conditional follow-up is expressed against an
            internal node, and the interpreter materialises that node from its
            source answer. Replaying without materialising it meant
            `applicable` was never True for a derived-gated follow-up, so its
            answer was never accepted, so the interpreter kept naming it as the
            next question: the respondent was shown the same question for ever.
            The node is only read here; `accepted` stays respondent-only because
            an internal answer may not be supplied to the interpreter.
            """
            view=dict(accepted)
            for node_id,record in fact_records.items():
                source=accepted.get(record['source_question_id'])
                if source is not None:
                    state=derived_fact_state(record,source.codes)
                    if state!='UNRESOLVED':
                        view[node_id]=RecordedTransitionAnswer(node_id,(state,),'derived:'+node_id)
            return view

        while pending:
            progressed=False
            for qid in sorted(pending):
                if parents[qid]-internal-done:
                    continue
                view=_derived_view()
                # A follow-up whose internal gate is not decided yet waits for the
                # round that decides it, rather than being dropped as unanswered.
                if any(parent not in view for parent in parents[qid]&internal):
                    continue
                applicable=_ready_condition_state(design_questions[qid].applicability,view,
                                                 design_questions,skipped)
                if applicable is False:skipped.add(qid)
                prior=latest.get(qid)
                if (prior and base[qid]['verdict']=='SHOWN' and applicable is True
                    and parents[qid]-internal<=set(accepted)|skipped
                    and prior['context_digest']==contexts[qid]):
                    value=prior['value_json'];codes=tuple(value if isinstance(value,list) else [value]) if value is not None else ()
                    accepted[qid]=RecordedTransitionAnswer(qid,codes,str(prior['id']));resolved[qid]=prior
                pending.discard(qid);done.add(qid);progressed=True
            for node_id,record in fact_records.items():
                source=accepted.get(record['source_question_id'])
                if source is not None and derived_fact_state(record,source.codes)!='UNRESOLVED':
                    internal_done.add(node_id)
            if not progressed:
                # Every remaining question depends on a gate that cannot be
                # decided from the answers recorded so far. The interpreter
                # reports that state itself; replay does not invent one.
                break
        execution=execute_release_transitions(design,grant=grant,release=release,
            answers=tuple(accepted[q] for q in sorted(accepted)),
            blocked_questions=tuple(sorted(q for q in questions if base[q]['verdict']!='SHOWN')))
        next_id=execution['next_question_id']
        if next_id in internal:
            raise TransitionRefused('AR_INTERNAL_FACT_EXPOSED')
        out=[]
        effective={q:v for q,v in effective.items() if q not in questions}
        for row in rows:
            qid=row['question_id']
            if qid not in questions:out.append(row);continue
            prior=resolved.get(qid);shown=base[qid]['verdict']=='SHOWN' and (prior is not None or qid==next_id)
            updated={**row,'verdict':'SHOWN' if shown else 'NOT_SHOWN',
                'reason':('AR_RESOLVED' if prior else 'AR_AWAITING_ANSWER') if shown else 'AR_EGD_'+execution['eligibility'][qid],
                'state':prior['state'] if prior else 'PENDING' if shown else 'NOT_SHOWN',
                'event_id':str(prior['id']) if prior else None,'value':prior['value_json'] if prior else None,
                'context_digest':contexts[qid],'transition_execution_digest':execution['execution_digest']}
            if not any('egd_execution' in r for r in out):updated['egd_execution']=execution
            out.append(updated)
            if prior:effective[qid]={'state':prior['state'],'value':prior['value_json'],'event_id':str(prior['id'])}
        return out,effective

    def consent(self,sid,actor,*,revision,manifest_hash,request_id,consented,version):
        with self.store.open(actor) as unit:
            s,release,m,p,g=self._load(unit,sid,actor,True)
            if not consented: raise CqRefused('CQ_USE_WITHDRAWAL_ENDPOINT',422)
            body=digest([revision,manifest_hash,consented,version]);retry=unit.consent_retry(sid,request_id)
            if retry:
                if retry['request_hash']!=body: raise CqRefused('CQ_IDEMPOTENCY_CONFLICT')
                return self._view(unit,s,release,m,p,g)
            self._active(s,revision,manifest_hash,release,False)
            if version!=m['consent_version']: raise CqRefused('CQ_CONSENT_VERSION_INVALID')
            unit.insert_consent(id=uuid4(),session_id=sid,revision=revision+1,request_id=request_id,
                request_hash=body,consented=consented,version=version)
            unit.update_session(sid,revision,consented=consented,consent_version=version,
                state='ACTIVE' if consented else 'WITHDRAWN')
            s.update(revision=revision+1,consented=consented,state='ACTIVE' if consented else 'WITHDRAWN')
            result=self._view(unit,s,release,m,p,g);unit.commit();return result

    def expose(self,sid,actor,*,revision,manifest_hash,kind):
        with self.store.open(actor) as unit:
            s,release,m,p,g=self._load(unit,sid,actor,True)
            self._active(s,revision,manifest_hash,release)
            before=self._view(unit,s,release,m,p,g)
            if before['next_stimulus_kind']!=kind: raise CqRefused('CQ_STIMULUS_NOT_APPLICABLE')
            unit.insert_exposure(id=uuid4(),session_id=sid,revision=revision+1,kind=kind,stimulus_hash=digest(m['stimuli'][kind]))
            unit.update_session(sid,revision);s['revision']+=1
            result=self._view(unit,s,release,m,p,g)
            result['delivered_stimulus']={'kind':kind,'text':m['stimuli'][kind]['text'][s['locale']],
                'version':m['stimuli'][kind]['version'],'hash':digest(m['stimuli'][kind])}
            self._record(unit,s,result['routing']);unit.commit();return result

    def _record(self,unit,s,rows):
        decision=unit.decision(s['id'],s['revision'],rows)
        unit.canonical(s['id'],s['revision'],rows)
        return decision

    def present(self,sid,actor,*,revision,manifest_hash,edit_slot_id=None):
        with self.store.open(actor) as unit:
            s,release,m,p,g=self._load(unit,sid,actor,True)
            self._active(s,revision,manifest_hash,release)
            view=self._view(unit,s,release,m,p,g)
            slot=edit_slot_id or view['next_slot_id']
            row=next((r for r in view['routing'] if r['slot_id']==slot),None)
            if view['next_stimulus_kind'] or row is None or row['verdict']!='SHOWN' or (edit_slot_id and row['event_id'] is None):
                raise CqRefused('CQ_QUESTION_NOT_APPLICABLE')
            decision=self._record(unit,s,view['routing'])
            display=unit.presentation(sid,revision,slot,row['context_digest'],decision['id'])
            question=next(q for q in m['questions'] if q['id']==row['question_id'])
            view['presentation']={'display_id':display['id'],'slot_id':slot,'question_id':question['id'],
                'question_version':question['version'],'context_digest':row['context_digest'],
                'delivered_at':display['created_at']}
            unit.commit();return view

    def answer(self,sid,actor,*,revision,manifest_hash,request_id,display_id,slot_id,value):
        with self.store.open(actor) as unit:
            s,release,m,p,g=self._load(unit,sid,actor,True)
            if not s['consented'] or s['state']!='ACTIVE': raise CqRefused('CQ_SESSION_CLOSED')
            body=digest([revision,manifest_hash,str(display_id),slot_id,value]);retry=unit.answer_retry(sid,request_id)
            if retry:
                if retry['request_hash']!=body: raise CqRefused('CQ_IDEMPOTENCY_CONFLICT')
                return self._view(unit,s,release,m,p,g)
            rejected=unit.rejected_retry(sid,request_id)
            if rejected:
                if rejected['request_hash']!=body: raise CqRefused('CQ_IDEMPOTENCY_CONFLICT')
                raise CqRefused(rejected['reason'],422)
            self._active(s,revision,manifest_hash,release)
            view=self._view(unit,s,release,m,p,g)
            current=next((r for r in view['routing'] if r['slot_id']==slot_id),None)
            bundle=(p.get('confirmed_pool_transitions') or {}) if isinstance(p,dict) else {}
            internal_ids={('DERIVED:'+str(r['fact_id'])) for r in
                          ((bundle.get('design') or {}).get('derived_facts') or [])}
            if current and current.get('question_id') in internal_ids:
                raise CqRefused('CQ_INTERNAL_FACT_NOT_ANSWERABLE',422)
            display=unit.display(display_id)
            if (not display or display['session_id']!=sid or display['slot_id']!=slot_id
                    or display['revision']!=revision or current is None or current['verdict']!='SHOWN'
                    or current['context_digest']!=display['context_digest']):
                raise CqRefused('CQ_CURRENT_PRESENTATION_REQUIRED')
            question=next(q for q in m['questions'] if q['id']==current['question_id'])
            state,reason=classify_answer(question['validation'],value,p['q01_option_state_map'])
            if state=='INVALID' or state=='SKIPPED' and question['required_for_answer']:
                unit.reject_answer(id=uuid4(),session_id=sid,display_id=display_id,revision=revision,
                    request_id=request_id,request_hash=body,slot_id=slot_id,raw_value=value,
                    reason=reason or 'CQ_ANSWER_REQUIRED')
                unit.commit()
                raise CqRefused(reason or 'CQ_ANSWER_REQUIRED',422)
            unit.insert_answer(id=uuid4(),session_id=sid,slot_id=slot_id,revision=revision+1,
                request_id=request_id,request_hash=body,display_id=display_id,state=state,
                value_json=value,context_digest=current['context_digest'])
            unit.update_session(sid,revision);s['revision']+=1
            result=self._view(unit,s,release,m,p,g);self._record(unit,s,result['routing'])
            unit.commit();return result

    def submit(self,sid,actor,*,revision,manifest_hash,request_id):
        with self.store.open(actor) as unit:
            s,release,m,p,g=self._load(unit,sid,actor,True)
            prior=unit.receipt(sid)
            if prior:
                if manifest_hash!=release['manifest_hash']: raise CqRefused('CQ_STALE_MANIFEST')
                if s['state']!='SUBMITTED' or not s['consented']: raise CqRefused('CQ_SESSION_CLOSED')
                if str(prior['request_id'])==str(request_id) and prior['request_hash']!=digest([revision,manifest_hash]):
                    raise CqRefused('CQ_IDEMPOTENCY_CONFLICT')
                if revision not in {prior['revision']-1,prior['revision']}:
                    raise CqRefused('CQ_STALE_REVISION')
                return self._view(unit,s,release,m,p,g)
            self._active(s,revision,manifest_hash,release)
            result=self._view(unit,s,release,m,p,g)
            if not result['can_submit']: raise CqRefused('CQ_SESSION_INCOMPLETE')
            decision=self._record(unit,s,result['routing'])
            payload={'contract_version':'cq-submission-receipt/1','receipt_id':str(uuid4()),
                'session_id':str(sid),'campaign_id':str(s['campaign_id']),'manifest_hash':manifest_hash,
                'answer_revision':revision,'submitted_revision':revision+1,'decision_hash':decision['decision_hash'],
                'disposition':result['screen_disposition'],'effective_answers':result['routing'],
                # CP-07: `disposition` is the production-admission state, which for
                # an ISOLATED_TEST grant is correctly UNRESOLVED. It was being read
                # as if it also described completion, so the two facts are now
                # stated separately. Existing keys are unchanged, so historical
                # receipts keep their exact sealed payload.
                'production_admission':result['screen_disposition'],
                'evidence_disposition':((result.get('adaptive_execution') or {}).get('status')
                    or ('SCREEN_OUT' if result['screen_disposition']=='INELIGIBLE' else 'COMPLETE')),
                'execution_scope':g.scope,'production_fielding_authorized':g.production_fielding_authorized}
            if result.get('adaptive_execution'):
                payload['adaptive_execution']=result['adaptive_execution']
            payload['receipt_hash']=digest(payload)
            unit.insert_receipt(id=UUID(payload['receipt_id']),session_id=sid,request_id=request_id,
                request_hash=digest([revision,manifest_hash]),revision=revision+1,
                receipt_hash=payload['receipt_hash'],payload_json=payload)
            unit.update_session(sid,revision,state='SUBMITTED');s.update(revision=revision+1,state='SUBMITTED')
            result=self._view(unit,s,release,m,p,g);unit.commit();return result

    def history(self,sid,actor):
        with self.store.open(actor) as unit:
            self._load(unit,sid,actor)
            return {'contract_version':'cq-history/1','session_id':sid,'answers':unit.history(sid)}

    def lifecycle(self,sid,actor,*,action,revision,manifest_hash,request_id):
        if action not in {'PAUSE','RESUME'}: raise CqRefused('CQ_LIFECYCLE_ACTION_INVALID',422)
        with self.store.open(actor) as unit:
            s,release,m,p,g=self._load(unit,sid,actor,True)
            body=digest([revision,manifest_hash,action]);retry=unit.lifecycle_retry(sid,request_id)
            if retry:
                if retry['request_hash']!=body: raise CqRefused('CQ_IDEMPOTENCY_CONFLICT')
                return self._view(unit,s,release,m,p,g)
            if manifest_hash!=release['manifest_hash']: raise CqRefused('CQ_STALE_MANIFEST')
            if s['revision']!=revision: raise CqRefused('CQ_STALE_REVISION')
            if s['state']!='ACTIVE' or not s['consented']: raise CqRefused('CQ_SESSION_CLOSED')
            if bool(s.get('_paused'))==(action=='PAUSE'): raise CqRefused('CQ_LIFECYCLE_ALREADY_APPLIED')
            unit.insert_lifecycle(id=uuid4(),session_id=sid,revision=revision+1,
                request_id=request_id,request_hash=body,action=action)
            unit.update_session(sid,revision);s.update(revision=revision+1,_paused=action=='PAUSE')
            result=self._view(unit,s,release,m,p,g);unit.commit();return result

    def rendered(self,sid,actor,*,revision,manifest_hash,display_id):
        with self.store.open(actor) as unit:
            s,release,m,p,g=self._load(unit,sid,actor,True)
            self._active(s,revision,manifest_hash,release)
            d=unit.display(display_id)
            if not d or d['session_id']!=sid or d['revision']!=revision:
                raise CqRefused('CQ_CURRENT_PRESENTATION_REQUIRED')
            view=self._view(unit,s,release,m,p,g)
            row=next((r for r in view['routing'] if r['slot_id']==d['slot_id']),None)
            if row is None or row['verdict']!='SHOWN' or row['context_digest']!=d['context_digest']:
                raise CqRefused('CQ_CURRENT_PRESENTATION_REQUIRED')
            unit.render(id=uuid4(),session_id=sid,display_id=display_id,slot_id=d['slot_id'],revision=revision)
            view['presentation']={'display_id':d['id'],'slot_id':d['slot_id'],'question_id':row['question_id'],
                'question_version':next(q['version'] for q in m['questions'] if q['id']==row['question_id']),
                'context_digest':d['context_digest'],'delivered_at':d['created_at'],'rendered':True}
            unit.commit();return view

    def withdraw(self,sid,actor,*,revision,manifest_hash,request_id):
        # Withdrawal stays available to the owning respondent after authority
        # revocation. It never returns or activates an unapproved instrument.
        with self.store.open(actor) as unit:
            s=unit.owned_session(sid,actor,True)
            if s is None: raise CqRefused('CQ_SESSION_NOT_FOUND',404)
            release=unit.release(s['release_id'])
            if not release or release['manifest_hash']!=manifest_hash: raise CqRefused('CQ_STALE_MANIFEST')
            body=digest([revision,manifest_hash,False]);retry=unit.consent_retry(sid,request_id)
            if retry and retry['request_hash']!=body: raise CqRefused('CQ_IDEMPOTENCY_CONFLICT')
            if not retry:
                if s['revision']!=revision: raise CqRefused('CQ_STALE_REVISION')
                if s['state']!='WITHDRAWN':
                    unit.insert_consent(id=uuid4(),session_id=sid,revision=revision+1,request_id=request_id,
                        request_hash=body,consented=False,version=s['consent_version'] or 'NOT_GIVEN')
                    unit.update_session(sid,revision,consented=False,state='WITHDRAWN')
                    unit.withdraw_effective(sid,revision+1);s.update(revision=revision+1,state='WITHDRAWN')
                    unit.commit()
            return {'contract_version':'cq-withdrawal/1','session_id':sid,'status':'WITHDRAWN','revision':s['revision']}
