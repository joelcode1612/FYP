"""Cutoff-bound immutable measurement diagnostics over committed CQ evidence.

No adopted A/revision policy or scientific claim adapter has been verified.
Both named diagnostic interpretations are supported; official percentages and
report findings are withheld. A diagnostic job is never run on a mobile tap.
"""
import json
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import text
from sitewise.domain.customer_questionnaire import digest
from sitewise.domain.cq_runtime import CqRefused
from sitewise.services.ee01_measurement_metadata import derive_authority


def plain(value):
    return json.loads(json.dumps(value, default=str))


class Ee01Service:
    RULES = {'CUST03_CURRENT_ATTEMPT_DIAGNOSTIC', 'ACCEPTED_EFFECTIVE_DIAGNOSTIC',
             'EE01_DYNAMIC_ACCEPTED_EFFECTIVE_V1'}

    def __init__(self, engine, synthetic_preview=None, *, transaction=None):
        self.engine = engine
        self.synthetic_preview = synthetic_preview
        self.transaction = transaction
        if transaction is not None and synthetic_preview is None:
            raise CqRefused('SYNTHETIC_PREVIEW_AUTHORIZATION_REQUIRED',403)

    @contextmanager
    def connection(self, actor):
        with (nullcontext(self.transaction) if self.transaction is not None else self.engine.begin()) as c:
            if self.transaction is None:
                c.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'))
            elif c.get_isolation_level()!='REPEATABLE READ':
                raise CqRefused('EE01_TRANSACTION_ISOLATION_REQUIRED',503)
            from sitewise.db.research_reader_scope import bind_research_reader
            bind_research_reader(c, 'p1_ee01_runtime')
            c.execute(text("SELECT set_config('project1.actor_id',:actor,true)"), {'actor': str(actor)})
            yield c

    def build_diagnostic(self, actor, assessment_id, campaign_id, slot, cutoff, rule):
        if rule not in self.RULES or cutoff.tzinfo is None or cutoff > datetime.now(timezone.utc):
            raise CqRefused('EE01_CUTOFF_OR_RULE_INVALID', 422)
        cutoff = cutoff.astimezone(timezone.utc)
        with self.connection(actor) as c:
            campaign = c.execute(text('SELECT * FROM cq_campaigns WHERE id=:cid AND assessment_id=:aid'),
                                 {'cid': campaign_id, 'aid': assessment_id}).mappings().first()
            if not campaign:
                raise CqRefused('EE01_CAMPAIGN_NOT_FOUND', 404)
            from sitewise.services.synthetic_preview_boundary import boundary_run
            synthetic=boundary_run(c,'cq_campaigns',{'id':str(campaign_id)},self.synthetic_preview)
            release = c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:id'), {'id': campaign['release_id']}).mappings().one()
            m = release['manifest_json']
            if digest(m) != release['manifest_hash'] or digest(release['policy_json']) != release['policy_hash']:
                raise CqRefused('EE01_SOURCE_INTEGRITY_INVALID', 503)
            production=release['source_class']=='ADOPTED'
            measurement_authority=None
            if production:
                from sitewise.services.cq_production_authority import require_measurement,MEASUREMENT_POLICY
                from sitewise.services.dynamic_cq_release import verify
                if synthetic or rule!=MEASUREMENT_POLICY:raise CqRefused('EE01_PRODUCTION_MEASUREMENT_POLICY_REQUIRED',409)
                verify(m,release['policy_json'])
                measurement_authority=require_measurement(c,campaign_id=campaign_id,release=release,cutoff=cutoff)
            elif release['source_class']!='SYNTHETIC_FIXTURE' or rule=='EE01_DYNAMIC_ACCEPTED_EFFECTIVE_V1':
                raise CqRefused('EE01_MEASUREMENT_AUTHORITY_UNVERIFIED',503)
            q = question_for_slot(m,slot)
            assignment = c.execute(text('SELECT * FROM cq_question_assignments WHERE release_id=:rid AND slot_id=:slot'),
                                   {'rid': release['id'], 'slot': slot}).mappings().first()
            bank = c.execute(text('SELECT * FROM cq_bank_versions WHERE version=:v'), {'v': m['bank_version']}).mappings().one()
            if not q or not assignment or assignment['content_hash'] != digest(q) or bank['content_hash'] != digest(m['questions']):
                raise CqRefused('EE01_ITEM_BINDING_INVALID', 503)
            units = []
            expected_stimuli = {k:digest(m['stimuli'][k]) for k in q['stimulus_dependencies'] if k in m['stimuli']}
            params = {'cid': campaign_id, 'cutoff': cutoff, 'slot': slot}
            sessions = c.execute(text('SELECT * FROM cq_sessions WHERE campaign_id=:cid AND created_at<=:cutoff ORDER BY id'), params).mappings()
            for s in sessions:
                p = {**params, 'sid': s['id']}
                control = c.execute(text('SELECT * FROM cq_session_controls WHERE session_id=:sid AND created_at<=:cutoff'), p).mappings().first()
                consent = c.execute(text('SELECT * FROM cq_consent_events WHERE session_id=:sid AND created_at<=:cutoff ORDER BY revision DESC LIMIT 1'), p).mappings().first()
                render = c.execute(text('SELECT r.*,p.context_digest FROM cq_render_events r JOIN cq_presentations p ON p.id=r.display_id '
                                        'WHERE r.session_id=:sid AND r.slot_id=:slot AND r.created_at<=:cutoff ORDER BY r.created_at DESC,r.id LIMIT 1'), p).mappings().first()
                accepted = c.execute(text('SELECT * FROM cq_answer_revisions WHERE session_id=:sid AND slot_id=:slot AND created_at<=:cutoff ORDER BY revision DESC LIMIT 1'), p).mappings().first()
                rejected = c.execute(text('SELECT * FROM cq_rejected_answer_events WHERE session_id=:sid AND slot_id=:slot AND created_at<=:cutoff ORDER BY created_at DESC,id LIMIT 1'), p).mappings().first()
                exposures = list(c.execute(text('SELECT kind,stimulus_hash FROM cq_stimulus_deliveries WHERE session_id=:sid AND created_at<=:cutoff ORDER BY kind'), p).mappings())
                from sitewise.domain.cq_runtime import route
                from sitewise.services.customer_questionnaire_candidate import load_sources
                history = c.execute(text('SELECT * FROM cq_answer_revisions WHERE session_id=:sid AND created_at<=:cutoff ORDER BY revision'), p).mappings()
                latest = {a['slot_id']: dict(a) for a in history}
                if production or (synthetic and m.get('contract_version')=='cq-dynamic-manifest/1'):
                    from sitewise.services.dynamic_cq_release import seed_route
                    from sitewise.services.cq_production_authority import current
                    from sitewise.services.customer_questionnaire_service import CustomerQuestionnaireService
                    from sitewise.services.ports.cq_store_port import CqGrant
                    routing,effective_answers=seed_route(m)
                    if control:
                        if production:
                            fielding=current(c,campaign_id=campaign_id,scope='FIELDING',release=release,cutoff=s['created_at'])
                            if control['source_json'].get('receipt')!=str(fielding['event_id']):
                                raise CqRefused('EE01_FIELDING_SOURCE_BINDING_INVALID',503)
                            replay_grant=CqGrant('PRODUCTION',str(fielding['event_id']),True)
                        else:
                            replay_grant=CqGrant('ISOLATED_TEST','VERIFIED_SYNTHETIC_MEASUREMENT_REPLAY',False,
                                {'synthetic_execution_run_id':str(synthetic['run_id'])})
                        routing,_=CustomerQuestionnaireService._transition_route(release,m,release['policy_json'],
                            replay_grant,latest,routing,effective_answers)
                    else:routing=[]
                else:
                    routing, _ = route(m, release['policy_json'], latest, {e['kind']: e['stimulus_hash'] for e in exposures}, load_sources()[2])
                effective = next((r for r in routing if r['slot_id'] == slot), None)
                source_ok = bool(control and digest(control['source_json']) == control['source_hash'])
                if source_ok:
                    expected = {'assessment_id': str(assessment_id), 'campaign_id': str(campaign_id),
                                'session_id': str(s['id']), 'owner_user_id': str(actor),
                                'respondent_user_id': str(s['respondent_user_id']), 'manifest_hash': release['manifest_hash'],
                                'bank_version': m['bank_version'], 'consent_version': m['consent_version']}
                    source_ok = all(control['source_json'].get(k) == v for k, v in expected.items())
                    if production:
                        source_ok=source_ok and all(control['source_json'].get(k)==v for k,v in {
                            'instrument_version':m['version'],'routing_version':m['policy_version'],
                            'consent_hash':digest(m['consent_text'][s['locale']]),
                            'qualification_version':'INVITED_CONSENTED_RESPONDENT/1'}.items())
                if control and (not source_ok or control['source_json'].get('source_class') != release['source_class']):
                    raise CqRefused('EE01_QUALIFICATION_INTEGRITY_INVALID', 503)
                accepted_versions = _accepted_consent_versions(
                    m, control['source_json'] if control else None)
                qualified = bool(source_ok and control['eligibility'] == 'ELIGIBLE'
                                 and control['research_mode'] == ('DEVELOPER_PREVIEW' if synthetic else 'CUSTOMER_DEMAND_SURVEY')
                                 and consent and consent['consented']
                                 and consent['version'] in accepted_versions)
                state = 'NOT_SHOWN' if not render else 'SHOWN_NO_ANSWER'
                selected = accepted
                # Accepted revisions advance the locked root; rejected attempts
                # retain its current revision. Transaction-start timestamps can
                # precede lock acquisition, so use revision causality here.
                is_rejected = bool(rejected and (not accepted or rejected['revision'] >= accepted['revision']))
                if rule == 'CUST03_CURRENT_ATTEMPT_DIAGNOSTIC' and is_rejected:
                    selected = rejected
                else:
                    is_rejected = False
                # Prepared delivery alone is never evidence of an actual display.
                if render and selected:
                    selected_render = c.execute(text('SELECT id FROM cq_render_events WHERE display_id=:pid AND session_id=:sid AND created_at<=:cutoff'),
                                                {**p, 'pid': selected['display_id']}).scalar_one_or_none()
                    if selected_render:
                        render_id = selected_render
                        state = 'INVALID' if is_rejected else selected['state']
                        if not effective or effective['verdict'] != 'SHOWN' or (
                            not is_rejected and effective['event_id'] != str(selected['id'])):
                            state = 'SHOWN_NO_ANSWER'
                            selected = None
                    else:
                        selected = None
                        render_id = render['id']
                else:
                    render_id = render['id'] if render else None
                    selected = None
                # Missing/mismatched required stimuli invalidate quantitative use.
                expected_stimuli = {k: digest(m['stimuli'][k]) for k in q['stimulus_dependencies'] if k in m['stimuli']}
                stimulus_ok = len(expected_stimuli) == len(q['stimulus_dependencies']) and all(
                    any(e['kind'] == k and e['stimulus_hash'] == h for e in exposures) for k, h in expected_stimuli.items())
                unit = {'session_id': str(s['id']), 'qualified': qualified, 'shown': bool(render),
                        'state': state, 'value': None if selected is None else selected.get('raw_value', selected.get('value_json')),
                        'render_id': str(render_id) if render_id else None,
                        'answer_id': str(selected['id']) if selected and not is_rejected else None,
                        'rejected_id': str(selected['id']) if selected and is_rejected else None,
                        'selected_revision': selected['revision'] if selected else None,
                        'control': plain(dict(control)) if control else None,
                        'consent_id': str(consent['id']) if consent else None, 'stimulus_ok': stimulus_ok,
                        'exposures': [dict(e) for e in exposures]}
                if not stimulus_ok and unit['state'] == 'ANSWERED_SUBSTANTIVE':
                    unit['state'] = 'INVALID'
                units.append(unit)
            counted = [u for u in units if u['qualified']]
            funnel=aggregate_effective_units(units)
            counts=funnel['counts'];Q=funnel['Q'];S=funnel['S'];A=funnel['A'];V=funnel['V']
            status = 'NOT_SHOWN' if not S else 'NOT_ESTIMABLE' if not V else 'WITHHELD_NOT_AUTHORIZED'
            metadata = {'manifest_hash': release['manifest_hash'], 'instrument_version': m['version'],
                        'bank_version': m['bank_version'], 'routing_version': m['policy_version'],
                        'consent_version': m['consent_version'], 'stimulus_hash': digest(expected_stimuli),
                        'qualification_versions': sorted({u['control']['qualification_version'] for u in units if u['control']}),
                        'research_mode': 'DEVELOPER_PREVIEW' if synthetic else 'CUSTOMER_DEMAND_SURVEY', 'rule': rule,
                        'selection': 'LATEST_ATTEMPT' if rule.startswith('CUST03') else 'LATEST_ACCEPTED',
                        'cutoff_basis': 'COMMITTED_BUILD_SNAPSHOT_WITH_EVENT_TIME_CUTOFF'}
            # Authority is derived from this snapshot's own evidence, never
            # asserted. ``measurement_authority`` is set below, before the
            # derivation runs, so the production branch and the synthetic branch
            # are described by one rule instead of two constants.
            if production:
                metadata['measurement_authority'] = 'AUTHORIZED'
            authority_state = derive_authority(
                scope='PRODUCTION' if production else 'ISOLATED_TEST',
                origin='SYNTHETIC_TEST' if synthetic else None,
                measurement_authority=metadata.get('measurement_authority'),
                counts=(Q, S, A, V))
            metadata['authority'] = authority_state['authority']
            metadata['scientific_gaps'] = authority_state['gaps']
            metadata['real_reportable'] = authority_state['reportable']
            metadata.update(question_id=q['id'],question_version=q['version'],
                question_content_hash=digest(q),measurement_specification=q.get('measurement_specification'),
                transition_design_digest=(release['policy_json'].get('confirmed_pool_transitions') or {}).get('design_digest'))
            if production:
                # The event identity is recorded; the authority verdict was
                # already derived above and is not restated as a constant here.
                metadata.update(measurement_policy=rule,
                    measurement_authority_event_id=str(measurement_authority['event_id']),
                    measurement_authority_policy_hash=measurement_authority['policy_hash'],
                    qualification='INVITED_CONSENTED_RESPONDENT_NOT_VERIFIED_POPULATION_MEMBERSHIP',
                    report_admission_granted=False)
            if q.get('measurement_specification'):
                # Preserve separately reported codes such as NONE and
                # PREFER_NOT_TO_SAY without assigning them V-based percentages.
                mapping=q['validation'].get('option_to_state_map') or {}
                separate=[code for code in q['codes'] if mapping.get(code) in
                          ('ANSWERED_NON_SUBSTANTIVE','REFUSED')]
                metadata['separately_reported_response_counts']={code:sum(
                    u['qualified'] and u['shown'] and u['state']==mapping[code]
                    and code in (u['value'] if isinstance(u['value'],list) else [u['value']])
                    for u in units) for code in separate}
                metadata['separate_response_percentage']='UNAVAILABLE_NO_APPROVED_OVERALL_DENOMINATOR'
            if synthetic:
                metadata.update(origin='SYNTHETIC_TEST',synthetic_run_id=str(synthetic['run_id']),
                    consent_semantics='SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT',real_reportable=False,
                    diagnostic_qualification='TEST_ONLY_REPLAY_OF_FROZEN_FIXTURE_PREDICATES')
            rules_hash = digest(metadata)
            scope = 'ISOLATED_TEST' if release['source_class'] == 'SYNTHETIC_FIXTURE' else 'PRODUCTION'
            source_hash = digest(units)
            fp = digest([str(actor), str(assessment_id), str(campaign_id), slot, q['version'], cutoff.isoformat(), rules_hash, source_hash])
            prior = c.execute(text('SELECT id FROM ee01_measurement_snapshots WHERE fingerprint=:fp'), {'fp': fp}).scalar_one_or_none()
            if prior:
                return self._read(c, prior, assessment_id, campaign_id)
            sid = uuid4()
            c.execute(text('INSERT INTO ee01_measurement_snapshots(id,owner_user_id,assessment_id,campaign_id,release_id,slot_id,question_version,cutoff,fingerprint,rules_hash,source_hash,scope,status,q,s,a,v,metadata_json,counts_json) '
                           'VALUES(:id,:owner,:aid,:cid,:rid,:slot,:qv,:cutoff,:fp,:rh,:sh,:scope,:status,:q,:s,:a,:v,CAST(:meta AS jsonb),CAST(:counts AS jsonb))'),
                      {'id': sid, 'owner': actor, 'aid': assessment_id, 'cid': campaign_id, 'rid': release['id'], 'slot': slot,
                       'qv': q['version'], 'cutoff': cutoff, 'fp': fp, 'rh': rules_hash, 'sh': source_hash, 'scope': scope,
                       'status': status, 'q': Q, 's': S, 'a': A, 'v': V, 'meta': json.dumps(metadata), 'counts': json.dumps(counts)})
            for u in units:
                c.execute(text('INSERT INTO ee01_source_units(snapshot_id,session_id,render_id,answer_id,rejected_id,source_json,source_hash) '
                               'VALUES(:id,:session_id,:render_id,:answer_id,:rejected_id,CAST(:source AS jsonb),:hash)'),
                          {'id': sid, **u, 'source': json.dumps(u), 'hash': digest(u)})
            categories = {code: [code] for code in q['validation']['substantive_codes']}
            if q['id'] == 'Q05' and {'PROB_YES', 'DEF_YES'} <= set(categories):
                categories['TOP_TWO_STATED_INTEREST'] = ['PROB_YES', 'DEF_YES']
            for code, codes in categories.items():
                x = sum(u['qualified'] and u['shown'] and u['state'] == 'ANSWERED_SUBSTANTIVE'
                        and bool(set(u['value'] if isinstance(u['value'], list) else [u['value']]) & set(codes)) for u in units)
                # Diagnostic percentages are never returned through a final report.
                diagnostic = Decimal(100)*Decimal(x)/Decimal(V) if V and scope == 'ISOLATED_TEST' else None
                c.execute(text('INSERT INTO ee01_category_cells(snapshot_id,code,x,v,percentage,diagnostic_percentage,status) VALUES(:id,:code,:x,:v,NULL,:pct,:status)'),
                          {'id': sid, 'code': code, 'x': x, 'v': V, 'pct': diagnostic, 'status': status})
            result = self._read(c, sid, assessment_id, campaign_id)
            self._store_held_context(c, result)
            return result

    @staticmethod
    def _read(c, snapshot_id, assessment_id, campaign_id):
        row = c.execute(text('SELECT * FROM ee01_measurement_snapshots WHERE id=:id AND assessment_id=:aid AND campaign_id=:cid'),
                        {'id': snapshot_id, 'aid': assessment_id, 'cid': campaign_id}).mappings().first()
        if not row:
            raise CqRefused('EE01_SNAPSHOT_NOT_FOUND', 404)
        sources = list(c.execute(text('SELECT source_json,source_hash FROM ee01_source_units WHERE snapshot_id=:id ORDER BY session_id'), {'id': snapshot_id}).mappings())
        if (digest(row['metadata_json']) != row['rules_hash'] or
                any(digest(u['source_json']) != u['source_hash'] for u in sources) or
                digest([u['source_json'] for u in sources]) != row['source_hash']):
            raise CqRefused('EE01_SNAPSHOT_INTEGRITY_INVALID', 503)
        cells = list(c.execute(text('SELECT code,x,v,percentage,diagnostic_percentage,status FROM ee01_category_cells WHERE snapshot_id=:id ORDER BY code'), {'id': snapshot_id}).mappings())
        return plain({'contract_version': 'ee01-diagnostic/1', **dict(row), 'cells': [dict(x) for x in cells]})

    def read(self, actor, assessment_id, campaign_id, snapshot_id, synthetic_preview=None):
        with self.connection(actor) as c:
            from sitewise.services.synthetic_preview_boundary import boundary_run
            # ``synthetic_preview`` is a per-call override because the capability
            # is bound to the caller, not to the service instance: a service
            # built once per request by a dependency cannot know the run until
            # the record naming it is read. DD-126.
            boundary_run(c,'ee01_measurement_snapshots',{'id':str(snapshot_id)},
                         synthetic_preview if synthetic_preview is not None else self.synthetic_preview)
            return self._read(c, snapshot_id, assessment_id, campaign_id)

    def dynamic_question_registry(self,actor,assessment_id,campaign_id,snapshot_id):
        """Resolve immutable dynamic question sources, without granting findings.

        Snapshot -> published assignment -> original question-version digest is
        checked server-side. No model/client rule or current draft can stand in
        for the version actually presented by the release.
        """
        from sitewise.project1.qg_v7_store import read as read_questions
        from sitewise.db.m2_session import get_m2_engine
        from sitewise.project1.contracts import digest as question_digest
        from sitewise.project1.dynamic_question_registry import build_dynamic_registry
        with self.connection(actor) as c:
            snapshot=self._read(c,snapshot_id,assessment_id,campaign_id)
            qid=str(snapshot.get('slot_id') or '')
            if not qid.startswith('v7:'):raise CqRefused('EXPLANATION_DYNAMIC_ID_REQUIRED',409)
            release=c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),
                {'r':snapshot['release_id']}).mappings().one_or_none()
            if not release:
                raise CqRefused('EXPLANATION_DYNAMIC_RELEASE_NOT_ADOPTED',409)
            synthetic_release=release['source_class']=='SYNTHETIC_FIXTURE'
            if synthetic_release:
                # Reuse the existing per-run preview grant. This grants registry
                # resolution for technical evaluation, never production findings.
                from sitewise.services.synthetic_preview_boundary import boundary_run
                run=boundary_run(c,'ee01_measurement_snapshots',{'id':str(snapshot_id)},self.synthetic_preview)
                if not run:raise CqRefused('SYNTHETIC_PREVIEW_AUTHORIZATION_REQUIRED',403)
            elif release['source_class']!='ADOPTED':
                raise CqRefused('EXPLANATION_DYNAMIC_RELEASE_NOT_ADOPTED',409)
            manifest=release['manifest_json']
            if digest(manifest)!=release['manifest_hash'] or digest(release['policy_json'])!=release['policy_hash']:
                raise CqRefused('EXPLANATION_DYNAMIC_RELEASE_INTEGRITY_INVALID',503)
            bank=c.execute(text('SELECT content_hash,questions_json FROM cq_bank_versions WHERE version=:v'),
                {'v':manifest['bank_version']}).mappings().one_or_none()
            if not bank or bank['questions_json']!=manifest['questions'] or bank['content_hash']!=digest(manifest['questions']):
                raise CqRefused('EXPLANATION_DYNAMIC_BANK_INTEGRITY_INVALID',503)
            question=next((q for q in manifest['questions'] if q['id']==qid),None)
            assignment=c.execute(text('SELECT * FROM cq_question_assignments WHERE release_id=:r AND slot_id=:q'),
                {'r':release['id'],'q':qid}).mappings().one_or_none()
            if (not question or not assignment or assignment['content_hash']!=digest(question)
                or assignment['question_version']!=snapshot['question_version']
                or question['version']!=snapshot['question_version']):
                raise CqRefused('EXPLANATION_DYNAMIC_QUESTION_VERSION_MISMATCH',409)
            from sitewise.project1.dynamic_question_registry import ServerReleaseProof
            from sitewise.services.cq_production_authority import require_measurement,require_report_mapping
            proof=None
            try:
                if synthetic_release:
                    raise CqRefused('EE01_MEASUREMENT_AUTHORIZATION_REQUIRED',409)
                measurement=require_measurement(c,campaign_id=campaign_id,release=release,
                    cutoff=datetime.fromisoformat(str(snapshot['cutoff'])))
                mapping=require_report_mapping(c,campaign_id=campaign_id,release=release,
                    question_id=qid,question_version=snapshot['question_version'])
                bundle=release['policy_json'].get('confirmed_pool_transitions') or {}
                proof=ServerReleaseProof(str(release['id']),release['manifest_hash'],qid,
                    snapshot['question_version'],manifest['bank_version'],release['manifest_hash'],'PRODUCTION',
                    True,str(measurement['event_id']),digest(bundle.get('adoption_ids') or []),
                    None,str(mapping['event_id']),tuple(mapping['policy_json']['report_sections'][qid]))
            except CqRefused as exc:
                if not exc.code.endswith('_AUTHORIZATION_REQUIRED'):raise
        originals=read_questions(get_m2_engine(),actor_id=actor,assessment_id=assessment_id)['questions']
        row=next((q for q in originals if 'v7:'+str(q['question_row_id'])==qid),None)
        if (not row or question_digest(row['question_json'])!=snapshot['question_version']
            or row['question_sha256']!=snapshot['question_version']):
            raise CqRefused('EXPLANATION_DYNAMIC_SOURCE_DIGEST_MISMATCH',409)
        body=row['question_json'];expected_spec=(body.get('legacy_candidate') or {}).get('fixed_measurement') or body['measurement_rules']
        if (question.get('wording',{}).get('EN')!=body['stem']
            or question.get('codes')!=[o['code'] for o in body['options']]
            or question.get('labels',{}).get('EN')!={o['code']:o['label'] for o in body['options']}
            or question.get('measurement_specification')!=expected_spec):
            raise CqRefused('EXPLANATION_DYNAMIC_PRESENTED_SOURCE_MISMATCH',409)
        # Measurement/mapping receipts never imply scientific claim admission.
        return build_dynamic_registry(question_id=qid,question_version=snapshot['question_version'],
            question_body=row['question_json'],instrument_version=manifest['bank_version'],
            instrument_sha256=release['manifest_hash'],release_proof=proof)

    def dynamic_chart(self,actor,assessment_id,campaign_id,snapshot_id):
        """Existing ChartSpec renderer, durable scope receipts, admission held."""
        from sitewise.services.cq_production_authority import require_measurement,require_report_mapping
        from sitewise.project1.chart_spec import from_ee01,ProductionMeasurementProof
        with self.connection(actor) as c:
            snapshot=self._read(c,snapshot_id,assessment_id,campaign_id)
            release=c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),
                {'r':snapshot['release_id']}).mappings().one()
            if digest(release['manifest_json'])!=release['manifest_hash'] or digest(release['policy_json'])!=release['policy_hash']:
                raise CqRefused('EE01_SOURCE_INTEGRITY_INVALID',503)
            if release['source_class']=='SYNTHETIC_FIXTURE':
                from sitewise.services.synthetic_preview_boundary import boundary_run
                run=boundary_run(c,'ee01_measurement_snapshots',{'id':str(snapshot_id)},self.synthetic_preview)
                if not run:raise CqRefused('SYNTHETIC_PREVIEW_AUTHORIZATION_REQUIRED',403)
                q=question_for_slot(release['manifest_json'],snapshot['slot_id'])
                assignment=c.execute(text('SELECT content_hash FROM cq_question_assignments WHERE release_id=:r AND slot_id=:q'),
                    {'r':release['id'],'q':snapshot['slot_id']}).scalar_one_or_none()
                if not q or assignment!=digest(q) or q['version']!=snapshot['question_version']:
                    raise CqRefused('EE01_ITEM_BINDING_INVALID',503)
                # Technical preview placement, never production report mapping.
                source={'id':q['id'],'stem':q['wording']['EN'],'codes':q['codes'],
                    'construct':'V7_MEASUREMENT_'+digest(q['measurement_specification'])[:24],
                    'type':q['validation']['type'],'substantive_codes':q['validation']['substantive_codes'],
                    'report_sections':['R12'],'display_order':q['codes'],
                    'coverage_limitation':'SYNTHETIC TECHNICAL TEST ONLY. R12 preview placement grants no production mapping; simulated preferences do not establish customer demand or objective-level feasibility.'}
                spec=from_ee01(snapshot,self._report_context(c,snapshot_id),source,title=q['wording']['EN'],
                    labels=q['labels']['EN'],render_state_override=('SYNTHETIC_PREVIEW_ONLY' if int(snapshot['v']) else None))
                return {'snapshot':snapshot,'spec':spec.model_dump(mode='json'),'admission':spec.admission.model_dump(mode='json'),
                    'state':'MEASURED_HELD','reason_code':'SYNTHETIC_TECHNICAL_PREVIEW_NOT_REPORTABLE'}
            measurement=require_measurement(c,campaign_id=campaign_id,release=release,
                cutoff=datetime.fromisoformat(str(snapshot['cutoff'])))
            qid=snapshot['slot_id'];version=snapshot['question_version']
            mapping=require_report_mapping(c,campaign_id=campaign_id,release=release,question_id=qid,question_version=version)
            q=question_for_slot(release['manifest_json'],qid)
            assignment=c.execute(text('SELECT * FROM cq_question_assignments WHERE release_id=:r AND slot_id=:q'),
                {'r':release['id'],'q':qid}).mappings().one_or_none()
            if not q or not assignment or q['version']!=version or assignment['content_hash']!=digest(q):
                raise CqRefused('EE01_ITEM_BINDING_INVALID',503)
            sections=tuple(mapping['policy_json']['report_sections'][qid])
            source={'id':qid,'stem':q['wording']['EN'],'codes':q['codes'],
                'construct':snapshot['metadata_json'].get('construct_id') or 'V7_MEASUREMENT_'+digest(q['validation']['measurement_rules'])[:24],
                'type':q['validation']['type'],'validation':q['validation'],
                'substantive_codes':q['validation']['substantive_codes'],
                'report_sections':list(sections),'coverage_limitation':q['validation'].get('limitations') or 'Question-level stated responses; no population prediction.'}
            proof=ProductionMeasurementProof(str(snapshot['id']),snapshot['fingerprint'],qid,version,
                str(measurement['event_id']),str(mapping['event_id']),sections)
            readback=self._report_context(c,snapshot_id)
            spec=from_ee01(snapshot,readback,source,title=q['wording']['EN'],labels=q['labels']['EN'],production_proof=proof)
            return {'snapshot':snapshot,'spec':spec.model_dump(mode='json'),'admission':spec.admission.model_dump(mode='json'),
                'state':'MEASURED_HELD','reason_code':'REPORT_ADMISSION_REQUIRED'}

    #: How the campaign behind an assessment's measurement chain is chosen.
    #:
    #: One assessment can own several campaigns: every release that fielded the
    #: instrument creates its own row, and a re-release does not move the
    #: snapshots an earlier campaign already froze. The chain a reader needs is
    #: therefore the one that *carries* the snapshots, so evidence decides the
    #: campaign and recency only breaks ties. Ordering by ``created_at`` alone
    #: would name a campaign that never measured anything and report the
    #: assessment as unmeasured while its frozen snapshots were still attached
    #: to an older campaign.
    CAMPAIGN_SELECTION_POLICY = 'LATEST_SNAPSHOT_THEN_CAMPAIGN_CREATED_AT/1'

    def explanation_binding(self, actor, assessment_id):
        """Resolve the authoritative campaign/snapshot chain for an assessment.

        The client must never guess a campaign or snapshot id. This read returns
        only rows owned by the authenticated actor and bound to the requested
        assessment, with the server-held context hash needed for an explanation
        read. No finding or measurement value is disclosed here.
        """
        with self.connection(actor) as c:
            campaigns = list(c.execute(text(
                'SELECT c.id,c.release_id,c.created_at,'
                '  (SELECT max(s.created_at) FROM ee01_measurement_snapshots s '
                '    WHERE s.campaign_id=c.id AND s.assessment_id=c.assessment_id '
                '      AND s.owner_user_id=:actor) AS last_snapshot '
                'FROM cq_campaigns c '
                'WHERE c.assessment_id=:aid AND c.owner_user_id=:actor '
                'ORDER BY last_snapshot DESC NULLS LAST,'
                '         c.created_at DESC,c.id DESC'),
                {'aid': assessment_id, 'actor': actor}).mappings())
            if not campaigns:
                raise CqRefused('EXPLANATION_BINDING_NOT_FOUND', 404)
            campaign = campaigns[0]
            rows = c.execute(text(
                'SELECT id,slot_id,question_version,fingerprint,cutoff,created_at '
                'FROM ee01_measurement_snapshots '
                'WHERE assessment_id=:aid AND campaign_id=:cid AND owner_user_id=:actor '
                'ORDER BY created_at DESC,id DESC'),
                {'aid': assessment_id, 'cid': campaign['id'],
                 'actor': actor}).mappings()
            snapshots = []
            for row in rows:
                context = self._report_context(c, row['id'])
                snapshots.append({
                    'snapshot_id': str(row['id']),
                    'slot_id': row['slot_id'],
                    'question_version': row['question_version'],
                    'fingerprint': row['fingerprint'],
                    # ``cutoff`` is identity, not a measurement: a report that
                    # names a snapshot without its cutoff cannot say which frozen
                    # cohort it describes, and two cutoffs of one slot are two
                    # cohorts rather than two revisions of one finding. Additive
                    # to ``ee01-explanation-binding/1`` — no existing key moved.
                    'cutoff': row['cutoff'],
                    'context_hash': context['context_hash'],
                    'admission_state': context['status'],
                })
            return plain({
                'contract_version': 'ee01-explanation-binding/1',
                'assessment_id': str(assessment_id),
                'campaign_id': str(campaign['id']),
                'release_id': str(campaign['release_id']),
                # Which campaign this chain belongs to is identity, not a
                # measurement: an assessment that has been released more than
                # once owns more than one campaign, and a reader who is not told
                # how the chain was picked cannot tell a re-release from a
                # second, competing measurement. Additive to
                # ``ee01-explanation-binding/1`` — no existing key moved.
                'campaign_created_at': campaign['created_at'],
                'campaigns_considered': len(campaigns),
                'campaign_selection': self.CAMPAIGN_SELECTION_POLICY,
                'snapshots': snapshots,
            })

    @staticmethod
    def _store_held_context(c, row):
        """Record the explanation engine's held context for this snapshot.

        ``authority`` stays ``AUTHORITY_UNVERIFIED`` on purpose. This context is
        the *explanation* admission artifact, and the explanation engine refuses
        any other value: ``prepare()`` raises ``EXPLANATION_ADAPTER_UNVERIFIED``
        and the read service raises ``EXPLANATION_SOURCE_BINDING_INVALID`` for a
        context that claims an adopted authority, because V1.0 has no disclosure
        gate for that path.

        The measurement's own authority is derived separately and stored on the
        snapshot metadata (``derive_authority``). Report access reads that
        derivation; it does not read this context. Keeping the two apart is what
        stops a verified measurement from silently changing the governance
        position of the explanation engine.
        """
        context = {'snapshot_id': row['id'], 'fingerprint': row['fingerprint'],
                   'assessment_id': row['assessment_id'], 'campaign_id': row['campaign_id'],
                   'source_hash': row['source_hash'], 'rules_hash': row['rules_hash'],
                   'authority': 'AUTHORITY_UNVERIFIED', 'findings': [],
                   'gates': ['EXPLANATION_TEMPLATE_AUTHORITY_UNVERIFIED', 'A10_ADAPTER_UNVERIFIED', 'REPORT_ADMISSION_REQUIRED']}
        if row['metadata_json'].get('origin')=='SYNTHETIC_TEST':
            context.update(origin='SYNTHETIC_TEST',synthetic_run_id=row['metadata_json']['synthetic_run_id'],real_reportable=False)
            context['gates'].append('SYNTHETIC_DATA_NOT_REPORTABLE')
        ch = digest(context)
        c.execute(text('INSERT INTO ee01_report_readbacks(id,snapshot_id,context_hash,context_json,status) VALUES(:id,:sid,:hash,CAST(:ctx AS jsonb),:status) ON CONFLICT DO NOTHING'),
                  {'id': uuid4(), 'sid': row['id'], 'hash': ch, 'ctx': json.dumps(context),
                   'status': 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE'})

    def report_readback(self, actor, assessment_id, campaign_id, snapshot_id, synthetic_preview=None):
        with self.connection(actor) as c:
            from sitewise.services.synthetic_preview_boundary import boundary_run
            boundary_run(c,'ee01_measurement_snapshots',{'id':str(snapshot_id)},
                         synthetic_preview if synthetic_preview is not None else self.synthetic_preview)
            self._read(c, snapshot_id, assessment_id, campaign_id)
            return self._report_context(c,snapshot_id)

    @staticmethod
    def _report_context(c,snapshot_id):
        row = c.execute(text('SELECT context_hash,context_json,status FROM ee01_report_readbacks WHERE snapshot_id=:id'),
                        {'id': snapshot_id}).mappings().one_or_none()
        if not row or digest(row['context_json']) != row['context_hash']:
            raise CqRefused('EE01_CONTEXT_UNAVAILABLE', 503)
        return {'contract_version': 'ee01-report-readback/1', 'status': row['status'],
                'context_hash': row['context_hash'], 'context': row['context_json'], 'findings': []}


def _accepted_consent_versions(manifest, control_source):
    """Consent versions that may be bound to this frozen manifest.

    Current sessions record the manifest's ``consent_version``. Earlier
    production sessions recorded the separately hashed privacy notice because
    the view and consent route used the notice hash as their version. Accept
    that historical value only when the notice itself still hashes to the
    recorded value; a changed notice never qualifies a historical session.
    """
    versions = {manifest.get('consent_version')}
    notice = (control_source or {}).get('consent_notice')
    if not isinstance(notice, dict):
        return versions
    notice_hash = notice.get('notice_hash')
    if not isinstance(notice_hash, str) or not notice_hash:
        return versions
    body = {key: value for key, value in notice.items() if key != 'notice_hash'}
    if digest(body) == notice_hash:
        versions.add(notice_hash)
    return versions


def question_for_slot(manifest,slot):
    """Full identities win; only governed matrix slots have a suffix."""
    exact=next((q for q in manifest['questions'] if q['id']==slot),None)
    if exact is not None: return exact
    return next((q for q in manifest['questions'] if q['id']=='Q10' and
                 slot in ['Q10:'+f for f in q.get('feature_ids',[])]),None)


def aggregate_effective_units(units):
    """Existing EE-01 definitions, reusable for any pinned item/version.

    Callers supply one effective unit per session at the snapshot cutoff. A
    routing eligibility verdict alone must never be passed as actual shown.
    """
    counted=[u for u in units if u['qualified']]
    counts={k:sum(bool(u['shown']) and u['state']==k for u in counted) for k in
        ('ANSWERED_SUBSTANTIVE','ANSWERED_NON_SUBSTANTIVE','REFUSED','INVALID','SKIPPED','SHOWN_NO_ANSWER')}
    counts.update(not_shown=sum(not u['shown'] for u in counted),excluded=len(units)-len(counted))
    Q=len(counted);S=sum(bool(u['shown']) for u in counted);V=counts['ANSWERED_SUBSTANTIVE']
    A=sum(counts[k] for k in ('ANSWERED_SUBSTANTIVE','ANSWERED_NON_SUBSTANTIVE','REFUSED','INVALID'))
    return {'Q':Q,'S':S,'A':A,'V':V,'counts':counts}
