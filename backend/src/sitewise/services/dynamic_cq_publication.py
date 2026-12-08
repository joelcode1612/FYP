"""Stage 5 publication dispatch: current dynamic pool or unchanged legacy path."""
from uuid import UUID
from sqlalchemy import text
from sitewise.domain.cq_runtime import CqRefused
from sitewise.domain.customer_questionnaire import digest
from sitewise.services import cq_release_builder as builder
from sitewise.services.cq_publication_service import PUBLICATION_ROLE


def require_publishable_pool(pool, *, synthetic_run_id=None):
    # A reviewed development pool may be frozen into the existing isolated
    # synthetic release. It remains ineligible for a production release; the
    # exact adopted EGD policy and per-run execution grants are checked below
    # and again by the respondent runtime.
    if synthetic_run_id is not None:
        UUID(str(synthetic_run_id))
    if pool.get('development_only') and synthetic_run_id is None:
        raise CqRefused('CQ_DEFERRED_RESEARCH_REVIEW_REQUIRED',409,blockers=pool.get('deferred_research_review',[]))


class DynamicPublicationService:
    def __init__(self,legacy):self.legacy=legacy;self.store=legacy.store

    def _source(self,aid,actor,*,synthetic_run_id=None):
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

    def _report(self,source,actor,state='PREVIEW',campaign=None,*,
                assignments=None,already_published=None):
        manifest,policy,binding,notice=source
        blockers=[];fielding_blockers=[]
        from sitewise.project1.consent_notice import require_approved
        try:require_approved(notice)
        except CqRefused as exc:fielding_blockers.append({'code':exc.code,'message':str(exc),'blockers':[]})
        # Publication freezes the instrument; respondent collection has separate controls.
        return {'contract_version':'cq-publication/1','state':state,'assessment_id':binding['assessment_id'],
            'actor_id':str(actor),'assessment_revision':binding['revision'],
            'binding':{'assessment_revision':binding['revision'],'confirmation_id':binding['confirmation_id'],
                'context_id':binding['context_id'],'context_packet_hash':binding['context_packet_hash']},
            'release_id':str(builder.release_id_for(digest(manifest))),'manifest_hash':digest(manifest),
            'question_count':len(manifest['questions']),'authorized_count':len(manifest['questions']),
            'excluded_count':0,'authorized_question_ids':manifest['authorized_question_ids'],'exclusions':[],
            'manifest':manifest,'publication_eligible':not blockers,'publication_blockers':blockers,
            'source_class':'SYNTHETIC_FIXTURE' if manifest.get('synthetic_test') else 'ADOPTED',
            'fielding_authorized':False,'report_admission_granted':False,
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
        source=self._source(aid,actor,synthetic_run_id=synthetic_run_id)
        if source is None:return self.legacy.preview(aid,actor)
        with self.store.open(actor if isinstance(actor,UUID) else UUID(str(actor)),role=PUBLICATION_ROLE) as unit:
            existing=unit.release_by_manifest_hash(digest(source[0]))
            campaign=unit.campaign_for_release(existing['id']) if existing else None
        return self._report(source,actor,'ALREADY_PUBLISHED' if existing else 'PREVIEW',campaign)

    def publish(self,aid,actor,*,expected_revision=None,expected_manifest_hash=None,synthetic_run_id=None,**options):
        source=self._source(aid,actor,synthetic_run_id=synthetic_run_id)
        if source is None:return self.legacy.publish(aid,actor,expected_revision=expected_revision,
            expected_manifest_hash=expected_manifest_hash,**options)
        manifest,policy,binding,notice=source
        if expected_revision!=binding['revision'] or expected_manifest_hash!=digest(manifest):
            raise CqRefused('CQ_PUBLICATION_STALE_PREVIEW',409)
        if options:raise CqRefused('CQ_PUBLICATION_OPTIONS_UNAUTHORISED',409)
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
        return self._report(source,actor,state,campaign,
                            assignments=committed_assignments,
                            already_published=existing is not None)
