"""Release-bound privacy versions. Policy approval never implies FIELDING."""
import json
from uuid import uuid4
from sqlalchemy import text
from sitewise.domain.cq_runtime import CqRefused
from sitewise.domain.customer_questionnaire import digest

REQUIRED = {'retention_period','retention_unit','retention_start','purpose',
            'withdrawal','deletion','aggregates','access','disclosure'}


def validate(terms):
    if (not isinstance(terms,dict) or not REQUIRED <= terms.keys()
        or type(terms['retention_period']) is not int or terms['retention_period'] <= 0
        or terms['retention_unit'] not in ('DAYS','MONTHS','YEARS')
        or any(not isinstance(terms[k],str) or not terms[k].strip()
               for k in REQUIRED-{'retention_period'})
        or len(json.dumps(terms)) > 12000):
        raise CqRefused('CQ_PRIVACY_POLICY_TERMS_INVALID',422)
    # Collection duration is independently configured; never inferred from retention.
    if 'collection_duration' in terms:
        if (type(terms['collection_duration']) is not int or terms['collection_duration']<=0
            or terms.get('collection_duration_unit') not in ('DAYS','MONTHS')):
            raise CqRefused('CQ_COLLECTION_DURATION_INVALID',422)
    elif 'collection_duration_unit' in terms:
        raise CqRefused('CQ_COLLECTION_DURATION_INVALID',422)


class PrivacyPolicyService:
    def __init__(self,store):self.store=store

    def _binding(self,unit,actor,assessment,campaign):
        c=unit.campaign(campaign)
        if not c or str(c['owner_user_id'])!=str(actor) or str(c['assessment_id'])!=str(assessment):
            raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
        r=unit.release(c['release_id'])
        if not r or digest(r['manifest_json'])!=r['manifest_hash']:
            raise CqRefused('CQ_RELEASE_AUTHORITY_BINDING_INVALID',503)
        if not unit.session.execute(text("SELECT to_regclass('public.cq_privacy_policy_versions') IS NOT NULL")).scalar():
            raise CqRefused('CQ_PRIVACY_POLICY_SCHEMA_REQUIRED',503)
        return c,r

    def read(self,actor,assessment,campaign):
        with self.store.open(actor) as unit:
            self._binding(unit,actor,assessment,campaign)
            rows=unit.session.execute(text('SELECT id,policy_json,policy_hash,state,delegation_id,decision_reference,created_at '
                'FROM cq_privacy_policy_versions WHERE campaign_id=:c ORDER BY event_no DESC'),{'c':campaign}).mappings().all()
            delegations=unit.session.execute(text('SELECT id,delegating_authority,decision_reference,valid_until FROM '
                'cq_privacy_delegations WHERE owner_user_id=:u AND assessment_id=:a AND valid_until>now()'),
                {'u':actor,'a':assessment}).mappings().all()
            return {'versions':[dict(r) for r in rows],'delegations':[dict(d) for d in delegations],
                    'fielding_granted':False}

    def save(self,actor,assessment,campaign,*,terms,state='DRAFT',delegation_id=None,decision_reference=None):
        validate(terms)
        if state not in ('DRAFT','APPROVED'):raise CqRefused('CQ_PRIVACY_POLICY_STATE_INVALID',422)
        with self.store.open(actor) as unit:
            c,r=self._binding(unit,actor,assessment,campaign)
            unit.session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))'),
                {'key':'CQ_PRIVACY:'+str(campaign)})
            if state=='APPROVED':
                if not isinstance(decision_reference,str) or len(decision_reference.strip())<3:
                    raise CqRefused('CQ_PRIVACY_APPROVAL_REFERENCE_REQUIRED',422)
                grant=unit.session.execute(text('SELECT 1 FROM cq_privacy_delegations WHERE id=:d '
                    'AND owner_user_id=:u AND assessment_id=:a AND valid_until>now()'),
                    {'d':delegation_id,'u':actor,'a':assessment}).scalar()
                if not grant:raise CqRefused('CQ_PRIVACY_DELEGATED_AUTHORITY_REQUIRED',403)
            ident=uuid4()
            unit.session.execute(text('INSERT INTO cq_privacy_policy_versions '
                '(id,campaign_id,release_id,assessment_id,owner_user_id,manifest_hash,policy_json,policy_hash,state,delegation_id,decision_reference) '
                'VALUES(:id,:c,:r,:a,:u,:mh,CAST(:p AS jsonb),:ph,:s,:d,:ref)'),
                {'id':ident,'c':campaign,'r':r['id'],'a':assessment,'u':actor,'mh':r['manifest_hash'],
                 'p':json.dumps(terms),'ph':digest(terms),'s':state,
                 'd':delegation_id if state=='APPROVED' else None,
                 'ref':decision_reference if state=='APPROVED' else None})
            unit.commit()
            return {'id':str(ident),'state':state,'policy_hash':digest(terms),
                    'release_id':str(r['id']),'fielding_granted':False}
