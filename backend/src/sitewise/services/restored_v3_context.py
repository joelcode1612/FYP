"""Production envelope around exact deterministic Restored V3 rules.

Evidence is frozen by the real confirmation; no current catalogue read changes
the interpretation of an older confirmation, and no DEMO packet is persisted.
"""
import json
from pathlib import Path
import shutil
import subprocess
from sitewise.services.business_context_v1 import source_hash,ContextRefused,json_value
from sitewise.domain.m2_provenance import pins_match
from sitewise.modules.decision_engine.domain.restored_v3_stage2 import SOURCE_SHA,VERSION

CONTEXT_VERSION='BCB-RESTORED-V3/1'
ENGINE=Path(__file__).parents[1]/'modules/decision_engine/domain/restored_v3_engine.cjs'

def evaluate(inputs):
    node=shutil.which('node')
    if not node:raise ContextRefused('V3_RULE_RUNTIME_UNAVAILABLE')
    try:
        process=subprocess.run([node,str(ENGINE)],input=json.dumps(inputs,allow_nan=False),
            text=True,encoding='utf-8',capture_output=True,check=True,timeout=10)
        return json.loads(process.stdout)
    except (ValueError,OSError,subprocess.SubprocessError):
        raise ContextRefused('V3_RULE_EVALUATION_UNAVAILABLE') from None

def build(repo,selection,actor):
    a=repo.get_assessment(selection.assessment_id,actor.user_id)
    c=repo.get_confirmation(selection.confirmation_id,actor.user_id)
    i=repo.get_instrument(a['instrument_id']) if a else None
    if not a or not c or i.get('version_tag')!=VERSION or i.get('approval_state')!='AUTHORIZED':
        raise ContextRefused('V3_CONFIRMATION_BINDING_INVALID')
    if a['revision']!=selection.revision or a['confirmed_revision']!=selection.revision or c['assessment_revision']!=selection.revision:
        raise ContextRefused('V3_CONFIRMATION_STALE')
    snapshot=c['snapshot_json']
    if source_hash(snapshot)!=c['snapshot_digest'] or not pins_match(snapshot,None,
        repo.get_review(selection.assessment_id,selection.revision),[],repo.list_items(a['instrument_id'])):
        raise ContextRefused('V3_CONFIRMATION_INTEGRITY_INVALID')
    frozen=snapshot.get('restored_v3') or {}
    if frozen.get('source_sha256')!=SOURCE_SHA or not isinstance(frozen.get('evidence'),dict):
        raise ContextRefused('V3_CONFIRMED_EVIDENCE_REQUIRED')
    values={r['item_key']:r['value'] for r in snapshot['answer_revisions'] if r['answer_state']=='ANSWERED' and r['item_key'] not in snapshot.get('inactive_answer_keys',[])}
    details=dict(values.get('V3_DETAILS') or {});details['exact']=details.get('exact')=='YES'
    inputs={'answers':{k:v for k,v in values.items() if k.startswith(('F','A')) or k=='D1'},
        'details':details,'budget':(values.get('V3_SETUP') or {}).get('budget',''),
        'property':frozen['evidence']['property'],'peers':frozen['evidence']['peers'],
        'revision':selection.revision,'confirmed_at':c['created_at'].isoformat()}
    result=evaluate(inputs)
    projection={k:v for k,v in result['bcb'].items() if k!='schema'}
    projection['schema']='sitewise-restored-v3-projection/1'
    packet={'schema_version':'sitewise-business-context/1','context_version':CONTEXT_VERSION,
        'identity':{'assessment_id':str(a['id']),'owner_id':str(actor.user_id),'tenant_id':'m2-owner:'+str(actor.user_id)},
        'confirmation':{'id':str(c['id']),'revision':selection.revision,'digest':c['snapshot_digest']},
        'access':{'scope':{'purpose':'EXPLANATION'},'authority':'CONFIRMED_OWNER_DECLARATION_AND_AUTHORIZED_EVIDENCE'},
        'permissions':{'report_admission':False,'report_release':False,'qj_execution':False,'qg_execution':False},
        'concept':{'version':'m2-confirmation:'+str(c['id'])},
        'restored_v3_source_sha256':SOURCE_SHA,'restored_v3_inputs':inputs,
        'restored_v3':projection,'deterministic_findings':result['findings'],
        'objective_definitions':result['catalog'],'measurement_readiness':result['objectives'],
        'source_references':{'confirmation':str(c['id']),'snapshot_digest':c['snapshot_digest'],
            'evidence_digest':source_hash(frozen['evidence']),'instrument_digest':i['schema_digest'],
            'answer_revisions':snapshot['answer_revisions']},
        'coverage_evaluated':False,'qg_execution_authorized':False}
    packet=json_value(packet);packet['packet_hash']=source_hash(packet)
    return packet
