"""Immutable review of source-exact V3 findings; legacy instruments fail closed.

No instrument registration, property facts, confirmations or BCBs are written here.
The input comes exclusively from a verified persisted V3 context and confirmation.
"""
import json
import logging
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4
from sqlalchemy import text
from sitewise.services.business_context_v1 import source_hash
from sitewise.services.persisted_business_context_service import PersistedBusinessContextService
from sitewise.services import restored_v3_explanation as explanations
from sitewise.repositories.m2_context_bindings import bind_restricted_principal

logger = logging.getLogger('sitewise.restored_v3_review')

SOURCE_SHA='06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81'
VERSION='M2V3-RESTORED-'+SOURCE_SHA[:12]
ENGINE=Path(__file__).parents[1]/'modules/decision_engine/domain/restored_v3_engine.cjs'
CATALOGUE=json.loads(ENGINE.with_name('restored_v3_objectives.json').read_text(encoding='utf-8'))
CATALOGUE_VERSION='restored-v3-source/'+SOURCE_SHA

def decision_state(card, old, *, confirmation_id, context_packet_hash, association=None):
    """How an existing decision applies to this review of *this* packet.

    ``unchanged`` is the preservation test: same objective, same rules source,
    same catalogue version and the same justification hash. When it holds, the
    owner's decision stands at the new confirmation and is reported as
    ``REVALIDATED`` (or ``CURRENT`` when it was taken against this very
    projection). When the justification changed, the old decision is retained
    and reported as ``REVALIDATION_REQUIRED``: it no longer describes what was
    approved, but ``decide()`` still refuses every second write on this
    finding. The GET therefore exposes the recorded decision and
    ``can_decide=False`` in that case too, so the UI cannot offer a reversal
    that the POST would answer with ``V3_DECISION_ALREADY_FINAL``.
    """
    unchanged = bool(old and old['rules_source_sha256'] == SOURCE_SHA
                     and old['justification_sha256'] == card['justification_sha256']
                     and old['objective_id'] == card['map']
                     and old['objective_catalogue_version'] == CATALOGUE_VERSION)
    same_projection = bool(unchanged
                           and old['confirmation_id'] == confirmation_id
                           and old['context_packet_hash'] == context_packet_hash)
    if unchanged or (association and association.get('applicable')):
        applicability = 'CURRENT' if same_projection else 'REVALIDATED'
    elif old:
        applicability = 'REVALIDATION_REQUIRED'
    else:
        applicability = 'NO_DECISION'
    return {
        # Every existing receipt is final at the decision route. The recorded
        # decision is shown in all three applicability states; only its
        # applicability decides whether Stage 4 may consume it.
        'decision': old['decision'] if old else 'PENDING',
        'decision_receipt': old,
        'can_decide': bool(card.get('reviewable')) and old is None,
        'decision_applicability': applicability,
        'current_association':association,
    }


class ReviewRefused(Exception):
    def __init__(self, code, status=409): self.code,self.status=code,status

def _attach_explanations(review, *, confirmation_id, context_packet_hash):
    """Attach the presentation layer without ever hiding authoritative data.

    Explanations are additive presentation over the already-authoritative
    review. If explanation generation hits an unexpected defect, the review —
    findings, objectives, decisions, routing — is still returned, with the
    explanation fields emptied and ``explanation_status='UNAVAILABLE'``. No
    substitute diagnosis, recommendation or finding text is generated, and the
    exception is logged with its full traceback.
    """
    try:
        return explanations.attach(review, confirmation_id=confirmation_id,
                                   context_packet_hash=context_packet_hash)
    except Exception:
        logger.exception('Restored V3 explanation generation failed; '
                         'returning the authoritative review without explanations')
        return {**review, 'explanations': {}, 'presentation': {},
                'explanation_status': 'UNAVAILABLE'}


def evaluate_reference(inputs):
    node=shutil.which('node')
    if not node: raise ReviewRefused('V3_RULE_RUNTIME_UNAVAILABLE',503)
    try:
        result=subprocess.run([node,str(ENGINE)],input=json.dumps(inputs,allow_nan=False),
            text=True,encoding='utf-8',capture_output=True,timeout=10,check=True)
        return json.loads(result.stdout)
    except (ValueError,subprocess.SubprocessError,OSError):
        raise ReviewRefused('V3_RULE_EVALUATION_UNAVAILABLE',503) from None

def projection(inputs):
    data=evaluate_reference(inputs)
    objectives={o['id']:{**o,**next(e for e in data['objectives'] if e['id']==o['id'])} for o in data['catalog']}
    cards=[]
    for finding in data['findings']:
        objective=objectives.get(finding.get('map'))
        card={**finding,'objective_definition':objective,'reviewable':bool(objective and objective['id'] in {'AO01','AO02','AO03'})}
        # Bind all wording, evidence and readiness, independently of owner opinion.
        card['justification_sha256']=source_hash(card)
        cards.append(card)
    return {'findings':cards,'objectives':list(objectives.values()),'routing':data['bcb']['routing'],
        'limitations':data['bcb']['limitations'],'rules_source_sha256':SOURCE_SHA}

class RestoredV3Review:
    def __init__(self,session): self.session=session

    def _read(self,assessment_id,actor_id,*,lock=True):
        bind_restricted_principal(self.session,actor_id)
        assessment=self.session.execute(text('SELECT a.*,i.code,i.version_tag,i.approval_state FROM public.m2_assessments a JOIN public.m2_instrument_versions i ON i.id=a.instrument_id WHERE a.id=:id AND a.owner_user_id=:owner'+(' FOR UPDATE OF a' if lock else '')),{'id':assessment_id,'owner':actor_id}).mappings().first()
        if not assessment: raise ReviewRefused('ASSESSMENT_NOT_FOUND',404)
        history=[dict(r) for r in self.session.execute(text('SELECT * FROM public.m2_restored_v3_justification_decisions WHERE assessment_id=:id ORDER BY decided_at,decision_id'),{'id':assessment_id}).mappings()]
        base={'contract_version':'restored-v3-review/1','assessment_id':str(assessment_id),
            'assessment_revision':assessment['revision'],'history':history,'findings':[],
            'objectives':[{**o,'ready':None,'status':'Readiness not verified'} for o in CATALOGUE['objectives']],
            'history_available':True,'qg_execution_authorized':False}
        # Presentation fields are additive. They are attached after the
        # authoritative cards are hashed, so justification_sha256 and every
        # existing decision field remain byte-for-byte unchanged.
        base=_attach_explanations(base,confirmation_id=None,context_packet_hash=None)
        if assessment['code']!='M2V3_RESTORED' or assessment['version_tag']!=VERSION or assessment['approval_state']!='AUTHORIZED':
            return {**base,'status':'HELD','code':'RESTORED_V3_INSTRUMENT_REQUIRED'}
        if assessment['revision']!=assessment['confirmed_revision']:
            return {**base,'status':'HELD','code':'CURRENT_M2_CONFIRMATION_REQUIRED'}
        confirmation=self.session.execute(text('SELECT * FROM public.m2_confirmation_snapshots WHERE assessment_id=:id AND assessment_revision=:rev'),{'id':assessment_id,'rev':assessment['revision']}).mappings().one()
        context=self.session.execute(text("SELECT * FROM public.m2_business_contexts WHERE assessment_id=:id AND owner_user_id=:owner AND confirmation_id=:conf AND assessment_revision=:rev AND lifecycle_status='PERSISTED' ORDER BY created_at DESC NULLS LAST,context_id DESC LIMIT 1"),{'id':assessment_id,'owner':actor_id,'conf':confirmation['id'],'rev':assessment['revision']}).mappings().first()
        if not context: return {**base,'status':'HELD','code':'RESTORED_V3_CONTEXT_REQUIRED'}
        PersistedBusinessContextService._response(dict(context))  # Existing canonical integrity/binding checks.
        packet=context['packet_json']
        if packet.get('restored_v3_source_sha256')!=SOURCE_SHA or not isinstance(packet.get('restored_v3_inputs'),dict):
            return {**base,'status':'HELD','code':'RESTORED_V3_CONTEXT_REQUIRED'}
        inputs=packet['restored_v3_inputs']; snapshot=confirmation['snapshot_json']
        if source_hash(snapshot)!=confirmation['snapshot_digest'] or context['snapshot_digest']!=confirmation['snapshot_digest']:
            raise ReviewRefused('CONFIRMATION_INTEGRITY_INVALID')
        answers={r['item_key']:r['value'] for r in snapshot['answer_revisions'] if r['answer_state']=='ANSWERED' and r['item_key'] not in snapshot.get('inactive_answer_keys',[])}
        expected={k:v for k,v in answers.items() if k.startswith(('F','A')) or k=='D1'}
        details=dict(answers.get('V3_DETAILS') or {});details['exact']=details.get('exact')=='YES'
        if (inputs.get('answers')!=expected or inputs.get('details')!=details
            or inputs.get('budget')!=(answers.get('V3_SETUP') or {}).get('budget','') or inputs.get('revision')!=assessment['revision']):
            raise ReviewRefused('V3_CONTEXT_ANSWER_BINDING_INVALID')
        frozen=snapshot.get('restored_v3') or {}
        if (frozen.get('source_sha256')!=SOURCE_SHA or inputs.get('property')!=(frozen.get('evidence') or {}).get('property')
            or inputs.get('peers')!=(frozen.get('evidence') or {}).get('peers')):
            raise ReviewRefused('V3_CONTEXT_EVIDENCE_BINDING_INVALID')
        result=projection(inputs)
        if source_hash(evaluate_reference(inputs)['findings'])!=source_hash(packet.get('deterministic_findings')):
            raise ReviewRefused('V3_FINDINGS_SOURCE_MISMATCH')
        for card in result['findings']:
            # The newest decision for this finding and objective, at *any*
            # revision. An approval is preserved across a re-confirmation and
            # revalidated against the current packet; it is only demanded again
            # when the justification itself changed (rules, catalogue, wording
            # or evidence), which is the one case where the old decision no
            # longer describes what the owner approved.
            old=next((r for r in reversed(history)
                      if r['finding_key']==card['id'] and r['objective_id']==card['map']),None)
            association=None
            if old and old['objective_id']=='AO03' and old['justification_sha256']!=card['justification_sha256']:
                from sitewise.services.restored_objective_applicability import revalidate_ao03
                association=revalidate_ao03(self.session,old,packet)
            card.update(decision_state(card, old,
                confirmation_id=confirmation['id'],
                context_packet_hash=context['packet_hash'],association=association))
        ready={**base,**result,'status':'READY','confirmation_id':str(confirmation['id']),
            'context_packet_hash':context['packet_hash'],'context_id':str(context['context_id']),
            'confirmed_bcb':packet,'objective_catalogue_version':CATALOGUE_VERSION}
        return _attach_explanations(ready,confirmation_id=str(confirmation['id']),
            context_packet_hash=context['packet_hash'])

    def read(self,assessment_id,actor_id):
        try: return self._read(assessment_id,actor_id)
        finally: self.session.rollback()

    def decide(self,assessment_id,actor_id,finding_key,request):
        try:
            review=self._read(assessment_id,actor_id)
            if review['status']!='READY': raise ReviewRefused(review['code'])
            for key in ['confirmation_id','assessment_revision','context_packet_hash']:
                if str(request[key])!=str(review[key]): raise ReviewRefused('V3_REVIEW_STALE')
            card=next((f for f in review['findings'] if f['id']==finding_key),None)
            if not card or not card['reviewable']: raise ReviewRefused('V3_JUSTIFICATION_NOT_REVIEWABLE')
            if request['justification_sha256']!=card['justification_sha256']: raise ReviewRefused('V3_JUSTIFICATION_STALE')
            old=card['decision_receipt']
            if old:
                if old['decision']!=request['decision'] or card['decision_applicability']!='CURRENT':
                    raise ReviewRefused('V3_DECISION_ALREADY_FINAL')
                return {'receipt':old,'replayed':True}
            row=self.session.execute(text('INSERT INTO public.m2_restored_v3_justification_decisions(decision_id,assessment_id,confirmation_id,assessment_revision,finding_key,objective_id,objective_catalogue_version,context_id,rules_source_sha256,justification_sha256,context_packet_hash,decision,decided_by) VALUES(:decision_id,:assessment_id,:confirmation_id,:assessment_revision,:finding_key,:objective_id,:objective_catalogue_version,:context_id,:rules_source_sha256,:justification_sha256,:context_packet_hash,:decision,:decided_by) RETURNING *'),{
                **request,'decision_id':uuid4(),'assessment_id':assessment_id,'finding_key':finding_key,
                'objective_id':card['map'],'objective_catalogue_version':CATALOGUE_VERSION,'context_id':review['context_id'],
                'rules_source_sha256':SOURCE_SHA,'decided_by':actor_id}).mappings().one()
            receipt=dict(row);self.session.commit()
            return {'receipt':receipt,'replayed':False}
        finally: self.session.rollback()

    def qg_preparation(self,assessment_id,actor_id):
        review=self.read(assessment_id,actor_id)
        return {**review,'approved_justifications':[f for f in review['findings']
                if f.get('decision')=='APPROVED'
                and f.get('decision_applicability') in ('CURRENT','REVALIDATED')],
            'actual_questionnaire_coverage':'NOT_EVALUATED','illustrative_items_are_approved':False,
            'owner_approval_establishes_measurement_readiness':False,'qg_execution_authorized':False}
