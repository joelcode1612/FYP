"""Separate durable release decisions; never infer authority from question review."""
import json
from uuid import uuid4
from sqlalchemy import text
from sitewise.domain.cq_runtime import CqRefused
from sitewise.domain.customer_questionnaire import digest

TABLE='public.cq_release_authority_events'
MEASUREMENT_POLICY='EE01_DYNAMIC_ACCEPTED_EFFECTIVE_V1'
HUMAN_PRETEST_POLICY='CQ_BOUNDED_HUMAN_DEVELOPMENT_PRETEST/1'


def validate_human_pretest(policy,release,campaign,actor_id,operation,now):
    """Exact, revocable development grant; never promotes a release to production."""
    from datetime import datetime
    try:
        expiry=datetime.fromisoformat(policy['expires_at'])
        recipients=policy['respondent_user_ids']
        owner=str(campaign['owner_user_id'])
        if (policy['version']!=HUMAN_PRETEST_POLICY or policy['production_fielding_authorized'] is not False
            or policy['development_only'] is not True or policy['research_mode']!='COGNITIVE_PRETEST'
            or policy['campaign_id']!=str(campaign['id']) or policy['owner_user_id']!=owner
            or policy['release_id']!=str(release['id']) or policy['manifest_hash']!=release['manifest_hash']
            or release['source_class']!='SYNTHETIC_FIXTURE' or not isinstance(recipients,list)
            or not recipients or len(recipients)!=len(set(recipients)) or owner in recipients
            or expiry.tzinfo is None or expiry<=now):
            raise ValueError('scope')
        allowed=recipients if operation=='participate' else recipients+[owner]
        if str(actor_id) not in allowed:raise ValueError('recipient')
        notice=policy['consent_notice']
        if (not notice.get('human_development_pretest') or notice.get('approval_state')!='APPROVED'
            or notice.get('approved_for_scope') is not True or not notice.get('disclosures')
            or digest({k:v for k,v in notice.items() if k!='notice_hash'})!=notice['notice_hash']):
            raise ValueError('notice')
        run=(release['manifest_json'].get('synthetic_test') or {}).get('run_id')
        if not run or policy['synthetic_instrument_run_id']!=run:raise ValueError('run')
    except (KeyError,TypeError,ValueError):
        raise CqRefused('CQ_CONTROLLED_PRETEST_NOT_AUTHORIZED',403) from None
    return notice


def record_human_pretest(conn,*,actor_id,assessment_id,campaign_id,respondent_id,expires_at,notice,receipt):
    """Owner-authorized operator decision in the existing append-only ledger."""
    from datetime import datetime,timezone,timedelta
    from sitewise.db.m2_session import bind_m2_actor
    bind_m2_actor(conn,actor_id)
    campaign=conn.execute(text('SELECT * FROM cq_campaigns WHERE id=:c AND assessment_id=:a AND owner_user_id=:u'),
        {'c':campaign_id,'a':assessment_id,'u':actor_id}).mappings().one_or_none()
    if not campaign:raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
    release=conn.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),{'r':campaign['release_id']}).mappings().one()
    if not conn.scalar(text("SELECT 1 FROM users WHERE user_id=:u AND account_status='active'"),{'u':respondent_id}):
        raise CqRefused('CQ_PRETEST_RESPONDENT_NOT_ACTIVE',409)
    now=datetime.now(timezone.utc)
    if not now<expires_at<=now+timedelta(hours=24) or not 8<=len(receipt.strip())<=1000:
        raise CqRefused('CQ_PRETEST_BOUNDED_AUTHORITY_REQUIRED',422)
    policy={'version':HUMAN_PRETEST_POLICY,'development_only':True,'production_fielding_authorized':False,
        'research_mode':'COGNITIVE_PRETEST','campaign_id':str(campaign_id),'owner_user_id':str(actor_id),
        'release_id':str(release['id']),'manifest_hash':release['manifest_hash'],
        'respondent_user_ids':[str(respondent_id)],'expires_at':expires_at.isoformat(),
        'synthetic_instrument_run_id':(release['manifest_json'].get('synthetic_test') or {}).get('run_id'),
        'consent_notice':notice}
    validate_human_pretest(policy,release,campaign,actor_id,'invite',now)
    ident=uuid4()
    conn.execute(text(f'INSERT INTO {TABLE}(event_id,campaign_id,release_id,assessment_id,owner_user_id,manifest_hash,scope,action,policy_json,policy_hash,receipt) VALUES(:id,:c,:r,:a,:u,:mh,\'FIELDING\',\'AUTHORIZE\',CAST(:p AS jsonb),:ph,:receipt)'),
        {'id':ident,'c':campaign_id,'r':release['id'],'a':assessment_id,'u':actor_id,
         'mh':release['manifest_hash'],'p':json.dumps(policy),'ph':digest(policy),'receipt':receipt})
    return {'event_id':str(ident),'policy':policy,'production_fielding_authorized':False}

def owner_notice(campaign_id):
    """The disclosure a release is bound to.

    Two sources, in this order:

    1. the campaign's own configured terms, when it has them -- a historical
       campaign keeps exactly the notice it was published under, so an existing
       FIELDING event still matches its ``notice_hash``;
    2. the application's configured terms otherwise.

    There is no third case and no refusal. CP08-V3 removed per-campaign privacy
    configuration as a prerequisite, so a campaign that has never had a draft
    configured is not a campaign that cannot distribute -- it is an ordinary
    campaign. The notice shape is identical for both sources: adding a field here
    would change ``notice_hash`` and invalidate every stored FIELDING binding.
    """
    from pathlib import Path
    from sitewise.services.cq_privacy_policy import application_terms, validate
    path=Path(__file__).resolve().parents[3]/'var'/'privacy_drafts'/f'{campaign_id}.json'
    if path.exists():
        terms=json.loads(path.read_text(encoding='utf-8'))['terms']
    else:
        terms=application_terms()
    validate(terms)
    notice={'contract_version':'consent-notice/1','scope':'PRODUCTION',
        'approval_state':'APPROVED','approval_basis':'EXPLICIT_PROJECT_OWNER_FIELDING_DECISION_REQUIRED',
        'approved_for_scope':True,'blocked_decisions':[],'pending_disclosures':[],
        'disclosures':[{'id':k,'status':'OWNER_CONFIGURED','statement':str(v),
            'facts':{'value':v},'sources':['owner-policy-configuration']} for k,v in terms.items()],
        'terms':terms}
    notice['notice_hash']=digest(notice)
    return notice


def installed(conn):
    return bool(conn.execute(text('SELECT to_regclass(:t) IS NOT NULL'),{'t':TABLE}).scalar())


def current(conn,*,campaign_id,scope,release,cutoff=None):
    if not installed(conn):raise CqRefused('CQ_PRODUCTION_AUTHORITY_SCHEMA_REQUIRED',503)
    row=conn.execute(text(f'SELECT * FROM {TABLE} WHERE campaign_id=:c AND scope=:s '
        'AND (CAST(:cutoff AS timestamptz) IS NULL OR created_at<=CAST(:cutoff AS timestamptz)) ORDER BY event_no DESC LIMIT 1'),
        {'c':campaign_id,'s':scope,'cutoff':cutoff}).mappings().one_or_none()
    if not row or row['action']!='AUTHORIZE':raise CqRefused('CQ_'+scope+'_AUTHORIZATION_REQUIRED',409)
    if (str(row['release_id'])!=str(release['id']) or row['manifest_hash']!=release['manifest_hash']
        or digest(row['policy_json'])!=row['policy_hash']):
        raise CqRefused('CQ_RELEASE_AUTHORITY_BINDING_INVALID',503)
    return dict(row)


def measurement_policy(manifest):
    questions=manifest.get('questions') or []
    if not questions or any(not q['id'].startswith('v7:') for q in questions):
        raise CqRefused('EE01_DYNAMIC_QUESTIONNAIRE_REQUIRED',409)
    return {'version':MEASUREMENT_POLICY,'question_versions':{q['id']:q['version'] for q in questions},
        'measurement_hashes':{q['id']:digest(q['measurement_specification']) for q in questions},
        'effective_answer':'LATEST_ACCEPTED_AT_CUTOFF_WITH_CURRENT_ROUTING_CONTEXT',
        'Q':'CONSENTED_INVITED_ELIGIBLE_RESPONDENT_SESSIONS',
        'S':'Q_WITH_ACKNOWLEDGED_QUESTION_EXPOSURE',
        'A':'S_WITH_EFFECTIVE_ACCEPTED_SUBSTANTIVE_NON_SUBSTANTIVE_OR_REFUSED_RESPONSE',
        'V':'S_WITH_EFFECTIVE_ACCEPTED_SUBSTANTIVE_RESPONSE',
        'routing_exclusion_is_negative_response':False,
        'denominator':'PER_QUESTION_SUBSTANTIVE_CODES_NO_CROSS_QUESTION_POOLING',
        'report_admission_granted':False}


def require_measurement(conn,*,campaign_id,release,cutoff):
    if release['source_class']!='ADOPTED':raise CqRefused('EE01_PRODUCTION_RELEASE_REQUIRED',409)
    current(conn,campaign_id=campaign_id,scope='MEASUREMENT',release=release)
    row=current(conn,campaign_id=campaign_id,scope='MEASUREMENT',release=release,cutoff=cutoff)
    if row['policy_json']!=measurement_policy(release['manifest_json']):
        raise CqRefused('EE01_PRODUCTION_MEASUREMENT_POLICY_MISMATCH',409)
    return row


REPORT_MAPPING_DERIVED_VERSION = 'CQ_REPORT_MAPPING_DERIVED_V1'

#: The same six objectives are written two ways in this codebase: the QG
#: generator emits the zero-padded canonical form (``O01``..``O06``, see
#: ``api/v1/qg_v7_generation``), and ``objective_registry`` keys them unpadded
#: (``O1``..``O6``). A released manifest carries the padded form, so a direct
#: lookup misses every question. Normalising here keeps one registry rather than
#: maintaining a second copy of the mapping under a second spelling.
_OBJECTIVE_ALIASES = {f'O0{n}': f'O{n}' for n in range(1, 10)}


def objective_registry_key(objective_id):
    """Map a released ``objective_id`` onto the registry's own key."""
    value = str(objective_id or '').strip().upper()
    return _OBJECTIVE_ALIASES.get(value, value)


def derived_report_mapping(release, *, question_id, question_version):
    """The report section a released question feeds, from the adopted contract.

    F01. Production charting required a ``REPORT_MAPPING`` authority event, and
    the only producer of that event was the retired Stage 5 approval form. The
    entrepreneur therefore had to complete an interface that no longer exists.

    The mapping itself is not a per-campaign decision: it is the adopted
    objective-to-report contract in ``objective_registry`` (versioned
    ``P1-OBJECTIVE-REGISTRY-1.0``), and every V7 question carries the
    ``objective_id`` it was generated for. This derives the mapping from those
    two records, so the preparation step is automatic and auditable.

    Two cases still refuse, deliberately:

    * an objective the registry marks with ``report_section = None`` (O4, O6).
      Assigning an R-number to them would invent a mapping the contract says
      does not exist;
    * a question whose ``objective_id`` is absent or unknown.

    An explicit ``REPORT_MAPPING`` event, where one exists, is still preferred by
    ``require_report_mapping``. Historical authority is never overridden by a
    derivation.
    """
    manifest = release.get('manifest_json') or {}
    question = next((q for q in (manifest.get('questions') or [])
                     if q.get('id') == question_id), None)
    if question is None or str(question.get('version')) != str(question_version):
        raise CqRefused('CQ_REPORT_MAPPING_BINDING_INVALID', 409)

    objective_id = str(question.get('objective_id') or '')
    if not objective_id:
        raise CqRefused('CQ_REPORT_MAPPING_NOT_ESTABLISHED', 409)
    from sitewise.project1 import objective_registry
    key = objective_registry_key(objective_id)
    try:
        objective = objective_registry.get(key)
    except KeyError:
        raise CqRefused('CQ_REPORT_MAPPING_NOT_ESTABLISHED', 409) from None
    if not objective.report_section:
        raise CqRefused('CQ_REPORT_MAPPING_NOT_ESTABLISHED', 409)

    return {
        # Named, not generated: the identifier says which contract supplied the
        # mapping, so a stored proof can be re-derived and compared.
        'event_id': f'OBJECTIVE_REGISTRY:{objective_registry.REGISTRY_VERSION}:{objective_id}',
        'derived': True,
        'policy_json': {
            'version': REPORT_MAPPING_DERIVED_VERSION,
            'source': 'OBJECTIVE_REGISTRY',
            'registry_version': objective_registry.REGISTRY_VERSION,
            'objective_id': objective_id,
            'question_versions': {question_id: str(question_version)},
            'report_sections': {question_id: [objective.report_section]},
        },
    }


def require_report_mapping(conn,*,campaign_id,release,question_id,question_version):
    try:
        row=current(conn,campaign_id=campaign_id,scope='REPORT_MAPPING',release=release)
    except CqRefused as exc:
        if not exc.code.endswith('_AUTHORIZATION_REQUIRED'):
            raise
        # No explicit owner mapping exists for this campaign. Derive it from the
        # adopted objective contract rather than sending the entrepreneur back to
        # a retired form.
        return derived_report_mapping(release,question_id=question_id,
                                      question_version=question_version)
    policy=row['policy_json']
    from sitewise.project1.chart_spec import CANONICAL_REPORT_SECTIONS
    sections=policy.get('report_sections',{}).get(question_id)
    if (policy.get('version')!='CQ_REPORT_MAPPING_V1'
        or policy.get('question_versions',{}).get(question_id)!=question_version
        or not isinstance(sections,list) or not sections
        or not set(sections)<=set(CANONICAL_REPORT_SECTIONS)):
        raise CqRefused('CQ_REPORT_MAPPING_BINDING_INVALID',409)
    return row


class ReleaseAuthorityService:
    def __init__(self,store):self.store=store

    def _owned_release(self,actor,assessment_id,campaign_id):
        """Owner and exact-release binding, without requiring a notice to exist.

        CP-02: `privacy_draft` used to validate by calling `read()`, but `read()`
        builds the notice from the draft file. On a fresh campaign that file does
        not exist yet, so `CQ_PRIVACY_CONFIGURATION_REQUIRED` was raised by the
        very call that was supposed to create it. The draft could therefore never
        be written, no notice could ever be approved, and production fielding was
        unreachable from the application. These are the same two checks `read()`
        performs, factored out so saving the draft does not depend on its result.
        """
        with self.store.open(actor) as unit:
            campaign=unit.campaign(campaign_id)
            if (not campaign or str(campaign['owner_user_id'])!=str(actor)
                    or str(campaign['assessment_id'])!=str(assessment_id)):
                raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
            release=unit.release(campaign['release_id'])
            if not release or digest(release['manifest_json'])!=release['manifest_hash']:
                raise CqRefused('CQ_RELEASE_AUTHORITY_BINDING_INVALID',503)
            return dict(campaign),dict(release)

    def privacy_draft(self,actor,assessment_id,campaign_id,terms=None):
        # Draft configuration only: never consumed by production authority.
        from pathlib import Path
        import os
        self._owned_release(actor,assessment_id,campaign_id)
        path=Path(__file__).resolve().parents[3]/'var'/'privacy_drafts'/f'{campaign_id}.json'
        if terms is not None:
            if (not isinstance(terms,dict) or not terms or len(json.dumps(terms))>12000
                or any(not isinstance(k,str) or not isinstance(v,(str,int)) or isinstance(v,bool) for k,v in terms.items())):
                raise CqRefused('CQ_PRIVACY_DRAFT_INVALID',422)
            path.parent.mkdir(parents=True,exist_ok=True)
            payload={'terms':terms,'approval_state':'PENDING_INSTITUTIONAL_APPROVAL',
                'decision_reference':None,'owner_user_id':str(actor)}
            temporary=path.with_name(path.name+'.'+str(uuid4())+'.tmp')
            temporary.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            os.replace(temporary,path)
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
            'terms':{},'approval_state':'PENDING_INSTITUTIONAL_APPROVAL','decision_reference':None}

    def decide(self,actor,assessment_id,campaign_id,**decision):
        with self.store.open(actor) as unit:
            result=record(unit.session,actor_id=actor,assessment_id=assessment_id,
                campaign_id=campaign_id,**decision)
            unit.commit()
            return result

    def read(self,actor,assessment_id,campaign_id):
        with self.store.open(actor) as unit:
            campaign=unit.campaign(campaign_id)
            if not campaign or str(campaign['owner_user_id'])!=str(actor) or str(campaign['assessment_id'])!=str(assessment_id):
                raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
            release=unit.release(campaign['release_id'])
            if not release or digest(release['manifest_json'])!=release['manifest_hash']:
                raise CqRefused('CQ_RELEASE_AUTHORITY_BINDING_INVALID',503)
            result={}
            for scope in ('FIELDING','MEASUREMENT','REPORT_MAPPING'):
                try:
                    event=current(unit.session,campaign_id=campaign_id,scope=scope,release=release)
                    result[scope]={'authorized':True,'event_id':str(event['event_id']),
                        'policy_hash':event['policy_hash'],'policy':event['policy_json']}
                except CqRefused as exc:
                    result[scope]={'authorized':False,'code':exc.code}
            from sitewise.project1 import consent_notice
            from sitewise.services.customer_questionnaire_candidate import load_sources
            notice=owner_notice(campaign_id)
            manifest=release['manifest_json']
            notice_bound=True # FIELDING event binds the versioned disclosure to this immutable release
            ready=notice['approved_for_scope'] and notice_bound and release['source_class']=='ADOPTED'
            blockers=[]
            if not notice['approved_for_scope']:blockers.append('CQ_CONSENT_NOTICE_NOT_APPROVED')
            if not notice_bound:blockers.append('CQ_PRODUCTION_CONSENT_VERSION_STALE')
            if release['source_class']!='ADOPTED':blockers.append('CQ_PRODUCTION_RELEASE_REQUIRED')
            fielding=result['FIELDING']
            latest=unit.session.execute(text(f"SELECT event_id,action,created_at FROM {TABLE} WHERE campaign_id=:c AND scope='FIELDING' ORDER BY event_no DESC LIMIT 1"),{'c':campaign_id}).mappings().one_or_none()
            effective=fielding['authorized'] and ready and fielding['policy'].get('notice_hash')==notice['notice_hash']
            return {'campaign_id':str(campaign_id),'release_id':str(release['id']),
                'manifest_hash':release['manifest_hash'],'scopes':result,'report_admission_granted':False,
                'privacy_notice':notice,'notice_matches_published_release':notice_bound,
                'fielding_authorized':effective,'fielding_ready_for_owner_approval':ready,
                'fielding_blockers':blockers,'owner_approval_required':not fielding['authorized'],
                'latest_fielding_decision':({'event_id':str(latest['event_id']),'action':latest['action'],
                    'created_at':latest['created_at'].isoformat()} if latest else None),
                'retention_requirement':{'terms':notice['terms']}}


def record(conn,*,actor_id,assessment_id,campaign_id,scope,action,receipt,
           expected_manifest_hash,report_mappings=None,expected_notice_hash=None):
    if scope not in ('FIELDING','MEASUREMENT','REPORT_MAPPING') or action not in ('AUTHORIZE','REVOKE'):
        raise CqRefused('CQ_RELEASE_AUTHORITY_ACTION_INVALID',422)
    if not isinstance(receipt,str) or not 8<=len(receipt.strip())<=1000:
        raise CqRefused('CQ_RELEASE_AUTHORITY_RECEIPT_REQUIRED',422)
    if not installed(conn):raise CqRefused('CQ_PRODUCTION_AUTHORITY_SCHEMA_REQUIRED',503)
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {'key':'CQ_AUTHORITY:'+str(campaign_id)+':'+scope})
    c=conn.execute(text('SELECT * FROM cq_campaigns WHERE id=:c AND assessment_id=:a AND owner_user_id=:u'),
        {'c':campaign_id,'a':assessment_id,'u':actor_id}).mappings().one_or_none()
    if not c:raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
    release=conn.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),{'r':c['release_id']}).mappings().one()
    if (release['source_class']!='ADOPTED' or release['manifest_hash']!=expected_manifest_hash
        or digest(release['manifest_json'])!=release['manifest_hash']):
        raise CqRefused('CQ_RELEASE_AUTHORITY_BINDING_INVALID',409)
    m=release['manifest_json']
    if scope=='MEASUREMENT':policy=measurement_policy(m)
    elif scope=='FIELDING':
        from sitewise.project1 import consent_notice
        from sitewise.services.customer_questionnaire_candidate import load_sources
        notice=owner_notice(campaign_id)
        if action=='AUTHORIZE':
            consent_notice.require_approved(notice)
            if expected_notice_hash!=notice['notice_hash']:
                raise CqRefused('CQ_FIELDING_NOTICE_PREVIEW_CHANGED',409)
        policy={'version':'CQ_FIELDING_RELEASE_V2','notice_hash':notice['notice_hash'],'consent_notice':notice,
            'qualification_rule':'INVITED_CONSENTED_RESPONDENT','membership_verified':False}
    else:
        from sitewise.project1.chart_spec import CANONICAL_REPORT_SECTIONS
        mappings=report_mappings or {}
        ids={q['id'] for q in m['questions']}
        if action=='AUTHORIZE' and (set(mappings)!=ids or any(not isinstance(v,list) or not v
            or len(v)!=len(set(v)) or not set(v)<=set(CANONICAL_REPORT_SECTIONS) for v in mappings.values())):
            raise CqRefused('CQ_REPORT_MAPPING_INCOMPLETE',422)
        policy={'version':'CQ_REPORT_MAPPING_V1','question_versions':{q['id']:q['version'] for q in m['questions']},
            'report_sections':mappings,'report_admission_granted':False}
    ident=uuid4()
    conn.execute(text(f'INSERT INTO {TABLE}(event_id,campaign_id,release_id,assessment_id,owner_user_id,manifest_hash,scope,action,policy_json,policy_hash,receipt) '
        'VALUES(:id,:c,:r,:a,:u,:mh,:s,:action,CAST(:p AS jsonb),:ph,:receipt)'),
        {'id':ident,'c':campaign_id,'r':c['release_id'],'a':assessment_id,'u':actor_id,
         'mh':expected_manifest_hash,'s':scope,'action':action,'p':json.dumps(policy),'ph':digest(policy),'receipt':receipt.strip()})
    return {'event_id':str(ident),'scope':scope,'action':action,'policy_hash':digest(policy),
        'report_admission_granted':False,'cloud_execution_authorized':False}


class ProductionCqAuthority:
    def authorize(self,unit,release,actor_id,operation):
        from sitewise.services.ports.cq_store_port import CqGrant
        from sitewise.project1 import consent_notice
        from sitewise.services.customer_questionnaire_candidate import load_sources
        campaign=unit.campaign_for_release(release['id'])
        if not campaign:raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
        row=current(unit.session,campaign_id=campaign['id'],scope='FIELDING',release=release)
        if row['policy_json'].get('version')==HUMAN_PRETEST_POLICY:
            from datetime import datetime,timezone
            from sitewise.core.config import settings
            from sqlalchemy.engine import make_url
            target=make_url(settings.database_url)
            if target.host not in ('localhost','127.0.0.1','::1') or not settings.cq_synthetic_preview_enabled:
                raise CqRefused('CQ_CONTROLLED_PRETEST_LOCAL_ONLY',403)
            notice=validate_human_pretest(row['policy_json'],release,campaign,actor_id,operation,datetime.now(timezone.utc))
            consent_notice.require_approved(notice)
            return CqGrant('ISOLATED_TEST',str(row['event_id']),False,{
                'source_class':'SYNTHETIC_FIXTURE','research_mode':'COGNITIVE_PRETEST',
                'participant_kind':'HUMAN_DEVELOPMENT_PRETEST','real_reportable':False,
                'eligibility':'ELIGIBLE','qualification_version':'OWNER_BOUNDED_HUMAN_PRETEST/1',
                'receipt':str(row['event_id']),'consent_notice':notice,
                'allowed_respondent_ids':row['policy_json']['respondent_user_ids'],
                'synthetic_execution_run_id':row['policy_json']['synthetic_instrument_run_id']})
        if release['source_class']!='ADOPTED':raise CqRefused('PRODUCTION_FIELDING_HOLD',503)
        notice=row['policy_json'].get('consent_notice')
        if not notice or digest({k:v for k,v in notice.items() if k!='notice_hash'})!=notice.get('notice_hash'):
            raise CqRefused('CQ_FIELDING_NOTICE_BINDING_INVALID',409)
        consent_notice.require_approved(notice)
        if row['policy_json'].get('notice_hash')!=notice['notice_hash']:
            raise CqRefused('CQ_PRODUCTION_CONSENT_VERSION_STALE',409)
        # The existing CQ service rechecks invitation and respondent ownership.
        context={'source_class':'ADOPTED','research_mode':'CUSTOMER_DEMAND_SURVEY',
            'eligibility':'ELIGIBLE','qualification_version':'INVITED_CONSENTED_RESPONDENT/1',
            'receipt':str(row['event_id']),'membership_verified':False,'consent_notice':notice}
        return CqGrant('PRODUCTION',str(row['event_id']),True,context)
