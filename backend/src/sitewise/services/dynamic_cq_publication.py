"""Stage 5 publication dispatch: current dynamic pool or unchanged legacy path.

The class here owns the *transaction*: what is resolved, what is written and what
is reported. The verdict on whether it may be written lives in
``sitewise.services.publication_readiness_v2``, which is derived from the same
resolution this module performs (``resolve_source``) so that the panel and the
write can never disagree about the instrument.
"""
from uuid import UUID
from sqlalchemy import text
from sitewise.domain.cq_runtime import CqRefused
from sitewise.domain.customer_questionnaire import digest
from sitewise.services import cq_release_builder as builder
from sitewise.services.cq_publication_service import PUBLICATION_ROLE


def require_publishable_pool(pool, *, synthetic_run_id=None):
    """Research advisories are reported, never enforced as a publication gate.

    Owner decision 2026-12-10: external online research is disabled in this
    system, so a deferred research review cannot independently block an
    otherwise valid questionnaire. This function used to raise
    ``CQ_DEFERRED_RESEARCH_REVIEW_REQUIRED`` whenever any accepted question
    carried a research advisory, which made the whole pool synthetic-only and
    made every production publication refuse for a reason the owner had already
    decided against.

    What still gates publication is unchanged and lives elsewhere:
    ``confirmed_question_pool.build`` excludes questions with structural,
    compatibility, answerability or routing defects before this point, and the
    routing/EGD adoption requirements remain in
    ``publication_readiness_v2``. Advisories travel with the pool
    (``research_advisories``) so later evidence interpretation can cite them.

    The only thing enforced here is the shape of an explicitly requested
    synthetic run: a malformed run id must not reach a release.
    """
    if synthetic_run_id is not None:
        UUID(str(synthetic_run_id))


def is_dynamic_assessment(aid, actor) -> bool:
    """True when this assessment has a v7 confirmed pool.

    A read, not a resolution: it answers "which path owns this document", so the
    preview can choose the dynamic verifier without first succeeding at resolving
    an instrument that may legitimately be unpublishable.
    """
    from sitewise.db.m2_session import m2_session_for
    with m2_session_for(actor) as session:
        return bool(session.execute(text(
            'SELECT 1 FROM m2_qg_v7_questions '
            'WHERE assessment_id=:a AND owner_user_id=:u LIMIT 1'),
            {'a': str(aid), 'u': str(actor)}).scalar())


def resolve_source(aid, actor, *, synthetic_run_id=None):
    """Resolve the exact instrument ``publish`` would write, without writing it.

    Module-level so the PUB-V2 verification path reuses the *publication*
    resolution instead of deriving a second, parallel one. Two derivations of one
    rule eventually disagree, and then the panel reports "eligible" while the
    write answers "refused".

    Returns ``None`` for a legacy (non-dynamic) document, which the legacy path
    owns; raises ``CqRefused`` with the publication refusal code otherwise.
    """
    from sitewise.db.m2_session import get_m2_engine,m2_session_for
    from sitewise.project1.qg_v7_input import load_confirmed_context
    from sitewise.services.confirmed_question_pool import build
    from sitewise.services.confirmed_routing_policy import assemble
    from sitewise.project1.contracts import WorkflowHeld
    from sitewise.db.routing_session import routing_session_for
    with m2_session_for(actor) as session:
        found=session.execute(text('SELECT 1 FROM m2_qg_v7_questions WHERE assessment_id=:a AND owner_user_id=:u LIMIT 1'),
            {'a':str(aid),'u':str(actor)}).scalar()
    if not found:return None
    try:
        binding=load_confirmed_context(get_m2_engine(),actor_id=actor,assessment_id=aid)
        with m2_session_for(actor) as session:
            pool=build(session=session,actor_id=actor,assessment_id=aid,
                revision=binding['revision'],confirmation_id=binding['confirmation_id'])
        if not pool['questions']:raise CqRefused('CQ_CONFIRMED_POOL_REQUIRED',409)
        require_publishable_pool(pool,synthetic_run_id=synthetic_run_id)
        with routing_session_for(actor) as session:
            routing=assemble(session,get_m2_engine(),actor_id=actor,assessment_id=aid,expected_revision=binding['revision'])
        if not routing['ready']:
            raise CqRefused('CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED',409,blockers=routing['blockers'])
        design=routing['bundle']['design']
        if synthetic_run_id is not None:
            UUID(str(synthetic_run_id))
            if (design.get('execution_mode')!='EGD_CS_READY_SET/1'
                or not routing['bundle'].get('execution_policy_adoption_id')
                or not routing['bundle'].get('evidence_catalogue_adoption_ids')):
                raise CqRefused('CQ_ADOPTED_EGD_SYNTHETIC_POLICY_REQUIRED',409)
        elif (design.get('ready_set_policy') or {}).get('allow_incomplete_submission'):
            raise CqRefused('CQ_SYNTHETIC_ONLY_EGD_POLICY_REQUIRED',409)
    except WorkflowHeld as exc:raise CqRefused(str(exc),503 if str(exc).startswith('ROUTING_') else 409) from None
    from sitewise.project1 import consent_notice
    from sitewise.services.customer_questionnaire_candidate import load_sources
    from sitewise.services.dynamic_cq_release import build as manifest_build
    notice=consent_notice.build_notice(load_sources()[0],scope='PRODUCTION')
    pinned={k:binding[k] for k in ('assessment_id','owner_user_id','revision','confirmation_id','context_id','context_packet_hash')}
    manifest,policy=manifest_build(pool,routing['bundle'],binding=pinned,notice=notice)
    if synthetic_run_id is not None:
        manifest['synthetic_test']={'run_id':str(synthetic_run_id),'origin':'SYNTHETIC_TEST',
            'real_reportable':False,'execution_policy_adoption_id':routing['bundle']['execution_policy_adoption_id']}
        manifest['title']='SYNTHETIC TECHNICAL TEST — EGD-CS questionnaire'
        manifest['consent_text']={'EN':'Simulated nonhuman test consent only. Not human respondent consent or customer demand evidence.'}
        manifest['consent_version']=digest(manifest['consent_text'])
        manifest['consent_notice_hash']=manifest['consent_version']
        from sitewise.services.dynamic_cq_release import verify
        verify(manifest,policy)
    return manifest,policy,binding,notice


class DynamicPublicationService:
    def __init__(self,legacy):self.legacy=legacy;self.store=legacy.store

    def _source(self,aid,actor,*,synthetic_run_id=None):
        return resolve_source(aid,actor,synthetic_run_id=synthetic_run_id)

    def _report(self,source,actor,state='PREVIEW',campaign=None,*,
                assignments=None,already_published=None,requirements=None):
        manifest,policy,binding,_notice=source
        blockers=[];fielding_blockers=[]
        # Distribution is automatic on publication (CP08-V3 CP03). The only thing
        # worth reporting here is the ledger's actual state for a campaign that
        # exists: authorised, revoked, or unreadable. There is deliberately no
        # pre-publication privacy or fielding check -- both were removed as
        # prerequisites, and re-deriving them here would reinstate them as
        # blockers the write path no longer honours.
        fielding_authorized=False
        campaign_id=(campaign or {}).get('id') if isinstance(campaign,dict) else None
        if campaign_id:
            try:
                from sitewise.services import cq_distribution
                status=cq_distribution.read_distribution(
                    assessment_id=binding['assessment_id'],campaign_id=campaign_id,
                    owner_user_id=actor)
                fielding_authorized=status.get('fielding')=='AUTHORIZE'
                if status.get('fielding')=='REVOKE':
                    fielding_blockers.append({'code':'CQ_FIELDING_REVOKED',
                        'message':'Distribution was revoked for this questionnaire.',
                        'blockers':[]})
            except Exception as exc:  # noqa: BLE001 - reporting must not fail a preview
                fielding_blockers.append({'code':'CQ_DISTRIBUTION_STATUS_UNAVAILABLE',
                    'message':type(exc).__name__,'blockers':[]})
        # Publication freezes the instrument; respondent collection has separate controls.
        #
        # ``publication_eligible`` is the seven-requirement verdict and nothing
        # else. It used to be ``not blockers``, where ``blockers`` was always
        # empty on this path -- so the preview claimed eligibility for a document
        # whose write was about to raise. A verdict that cannot be false is not a
        # verdict.
        verdict=requirements or {}
        eligible=(bool(verdict.get('eligible'))
                  if verdict else False)
        return {'contract_version':'cq-publication/1','state':state,'assessment_id':binding['assessment_id'],
            'actor_id':str(actor),'assessment_revision':binding['revision'],
            'binding':{'assessment_revision':binding['revision'],'confirmation_id':binding['confirmation_id'],
                'context_id':binding['context_id'],'context_packet_hash':binding['context_packet_hash']},
            'release_id':str(builder.release_id_for(digest(manifest))),'manifest_hash':digest(manifest),
            'question_count':len(manifest['questions']),'authorized_count':len(manifest['questions']),
            'excluded_count':0,'authorized_question_ids':manifest['authorized_question_ids'],'exclusions':[],
            'manifest':manifest,'publication_eligible':eligible,
            'publication_blockers':verdict.get('blockers',blockers),
            # The seven PUB-V2 requirements, in contract order, each with its own
            # status, reason codes, expected/observed values and corrective action.
            'publication_requirements':verdict.get('requirements') or [],
            'publication_requirement_summary':({
                'satisfied':verdict.get('satisfied_count'),
                'total':verdict.get('total'),
                'verdict':verdict.get('verdict'),
                'outstanding':verdict.get('outstanding') or [],
            } if verdict else None),
            'publication_verification':verdict.get('verification'),
            'source_class':'SYNTHETIC_FIXTURE' if manifest.get('synthetic_test') else 'ADOPTED',
            'fielding_authorized':fielding_authorized,'report_admission_granted':False,
            'fielding_blockers':fielding_blockers,
            # A preview of an unpublished manifest has no committed assignments;
            # a written release must report the count the transaction committed.
            # The web screen verifies a publish receipt from release id, manifest
            # hash and a positive assignment count, so omitting it on the first
            # PUBLISHED response makes a real write look unverified.
            'already_published':(state == 'ALREADY_PUBLISHED'
                                 if already_published is None else already_published),
            'assignments':(len(manifest['questions'])
                           if state == 'ALREADY_PUBLISHED' else None)
                          if assignments is None else assignments,
            'campaign':({'campaign_id':str(campaign['id']),'release_id':str(campaign['release_id']),
                         'release_matches':True} if campaign else None)}

    def preview(self,aid,actor,*,synthetic_run_id=None):
        from sitewise.services import publication_readiness_v2 as readiness
        # The verdict is read first and independently of resolution. A document
        # that cannot be resolved is *not* an HTTP failure: it is a 200 whose
        # requirements say why. Raising here is what made the Stage 5 panel show
        # a single refusal sentence instead of seven rows.
        verdict=readiness.verify(actor_id=actor,assessment_id=aid)
        if not is_dynamic_assessment(aid,actor):
            # CP08-V4 CP01: the legacy C0 path is retired from the active
            # entrepreneur workflow. It is reported, not hidden -- the seven
            # requirements still come back, so Stage 5 shows the real outstanding
            # item instead of a bare refusal.
            return self._verification_only(actor,aid,verdict,
                refusal=CqRefused('CQ_CONFIRMED_POOL_REQUIRED',409))
        try:
            source=self._source(aid,actor,synthetic_run_id=synthetic_run_id)
        except CqRefused as exc:
            return self._verification_only(actor,aid,verdict,refusal=exc)
        if source is None:
            return self._verification_only(actor,aid,verdict,
                refusal=CqRefused('CQ_CONFIRMED_POOL_REQUIRED',409))
        with self.store.open(actor if isinstance(actor,UUID) else UUID(str(actor)),role=PUBLICATION_ROLE) as unit:
            existing=unit.release_by_manifest_hash(digest(source[0]))
            campaign=unit.campaign_for_release(existing['id']) if existing else None
        return self._report(source,actor,'ALREADY_PUBLISHED' if existing else 'PREVIEW',
                            campaign,requirements=verdict)

    def _verification_only(self,actor,aid,verdict,*,refusal=None):
        """A 200 report for a document that cannot be resolved into a release.

        Every field the panel reads is present and explicitly empty where there is
        nothing: no release id, no manifest hash, no question count. What is *not*
        empty is the seven requirements, which is the whole point of the response.
        ``resolution_refusal`` names the code the write would raise, so a consumer
        that only understands the old contract still sees a cause.
        """
        verification=verdict.get('verification') or {}
        return {'contract_version':'cq-publication/1','state':'PREVIEW',
            'assessment_id':str(aid),'actor_id':str(actor),
            'assessment_revision':verification.get('assessment_revision'),
            'binding':{'assessment_revision':verification.get('assessment_revision'),
                'confirmation_id':verification.get('confirmation_id'),
                'context_id':None,'context_packet_hash':None},
            'release_id':None,'manifest_hash':None,
            'question_count':0,'authorized_count':0,'excluded_count':0,
            'authorized_question_ids':[],'exclusions':[],'manifest':None,
            'publication_eligible':False,
            'publication_blockers':verdict.get('blockers') or [],
            'publication_requirements':verdict.get('requirements') or [],
            'publication_requirement_summary':{
                'satisfied':verdict.get('satisfied_count'),
                'total':verdict.get('total'),
                'verdict':verdict.get('verdict'),
                'outstanding':verdict.get('outstanding') or []},
            'publication_verification':verification,
            'resolution_refusal':getattr(refusal,'code',None),
            'source_class':'ADOPTED','fielding_authorized':False,
            'report_admission_granted':False,'fielding_blockers':[],
            'already_published':False,'assignments':None,'campaign':None}

    def publish(self,aid,actor,*,expected_revision=None,expected_manifest_hash=None,synthetic_run_id=None,**options):
        from sitewise.services import publication_readiness_v2 as readiness
        if not is_dynamic_assessment(aid,actor):
            # CP08-V4 CP01: retired, not silently downgraded. The legacy C0 path
            # classified every release as SYNTHETIC_FIXTURE and could therefore
            # never be fielded, so publishing through it produced an instrument
            # the entrepreneur could not distribute. The refusal carries the
            # seven requirements so the owner can see what is actually missing
            # (a confirmed Stage 4 pool) rather than a single opaque code.
            verdict=readiness.verify(actor_id=actor,assessment_id=aid,
                revision=expected_revision,confirmation_id=None)
            raise CqRefused('CQ_CONFIRMED_POOL_REQUIRED',409,
                blockers=verdict['blockers'],
                detail={'requirements':verdict['requirements'],
                        'requirement_summary':{
                            'satisfied':verdict['satisfied_count'],
                            'total':verdict['total'],
                            'verdict':verdict['verdict'],
                            'outstanding':verdict['outstanding']},
                        'verification':verdict['verification']})
        if options:raise CqRefused('CQ_PUBLICATION_OPTIONS_UNAUTHORISED',409)
        # Revalidate the seven requirements *first*, inside the write path, so a
        # client that cached a PREVIEW response cannot publish a document that has
        # since stopped satisfying them. This is also what makes the refusal
        # actionable: one code carrying seven attributed reasons, rather than the
        # first of several single-code refusals discovered one request at a time.
        verdict=readiness.verify(actor_id=actor,assessment_id=aid,
            revision=expected_revision,confirmation_id=None)
        if not verdict['eligible']:
            raise CqRefused('CQ_PUBLICATION_REQUIREMENTS_NOT_SATISFIED',409,
                blockers=verdict['blockers'],
                detail={'requirements':verdict['requirements'],
                        'requirement_summary':{
                            'satisfied':verdict['satisfied_count'],
                            'total':verdict['total'],
                            'verdict':verdict['verdict'],
                            'outstanding':verdict['outstanding']},
                        'verification':verdict['verification']})
        source=self._source(aid,actor,synthetic_run_id=synthetic_run_id)
        if source is None:raise CqRefused('CQ_PUBLICATION_ASSESSMENT_NOT_FOUND',404)
        manifest,policy,binding,notice=source
        if expected_revision!=binding['revision'] or expected_manifest_hash!=digest(manifest):
            raise CqRefused('CQ_PUBLICATION_STALE_PREVIEW',409)
        rows=builder.release_rows(manifest,policy,release_id=builder.release_id_for(digest(manifest)),
            source_class='SYNTHETIC_FIXTURE' if synthetic_run_id is not None else 'ADOPTED')
        committed_assignments=None
        with self.store.open(actor if isinstance(actor,UUID) else UUID(str(actor)),role=PUBLICATION_ROLE) as unit:
            if not unit.assessment_owned(aid):raise CqRefused('CQ_PUBLICATION_ASSESSMENT_NOT_FOUND',404)
            # Re-resolve owner confirmation and adoption before writing a frozen release.
            fresh=self._source(aid,actor,synthetic_run_id=synthetic_run_id)
            if fresh is None or digest(fresh[0])!=digest(manifest):raise CqRefused('CQ_PUBLICATION_STALE_PREVIEW',409)
            existing=unit.release_by_manifest_hash(digest(manifest))
            if existing is None:
                bank=unit.bank(manifest['bank_version'])
                if bank and bank['content_hash']!=rows['bank']['content_hash']:raise CqRefused('CQ_BANK_VERSION_COLLISION')
                if not bank:unit.insert_bank(**rows['bank'])
                unit.insert_release(**rows['release'])
                for row in rows['assignments']:unit.insert_assignment(**row)
                committed_assignments=len(rows['assignments'])
            else:
                # JSON persistence represents TransitionDesign tuples as lists.
                # Compare the canonical wire content, while still checking both
                # stored integrity hashes before accepting an idempotent publish.
                if (digest(existing['manifest_json'])!=existing['manifest_hash']
                    or digest(existing['policy_json'])!=existing['policy_hash']
                    or existing['manifest_json']!=manifest
                    or existing['policy_hash']!=digest(policy)):
                    raise CqRefused('CQ_MANIFEST_INTEGRITY_INVALID',503)
                assignments=unit.assignments(existing['id'])
                if {(r['slot_id'],r['question_version'],r['content_hash']) for r in assignments}!={(r['slot_id'],r['question_version'],r['content_hash']) for r in rows['assignments']}:
                    raise CqRefused('CQ_ASSIGNMENT_VERSION_INVALID',503)
                committed_assignments=len(assignments)
            campaign=self.legacy._bind_campaign(unit,aid,actor,rows['release']['id'])
            unit.commit()
        state='ALREADY_PUBLISHED' if existing else 'PUBLISHED'
        report=self._report(source,actor,state,campaign,
                            assignments=committed_assignments,
                            already_published=existing is not None,
                            requirements=verdict)
        # CP08-V3 CP03: publication and distribution are one workflow. The
        # entrepreneur's publish action authorises distribution of *this*
        # release, so distribution runs here automatically instead of waiting
        # for a separate fielding decision. A failure must not un-publish a
        # release that is already committed, so it is reported, never raised --
        # the owner can repair it from Retry Distribution.
        try:
            from sitewise.services import cq_distribution
            report['distribution']=cq_distribution.run_post_publication(
                assessment_id=aid,campaign=campaign,owner_user_id=actor)
        except Exception as exc:  # noqa: BLE001 - distribution degrades, publish stands
            report['distribution']={'status':'FAILED','code':type(exc).__name__}
        return report
