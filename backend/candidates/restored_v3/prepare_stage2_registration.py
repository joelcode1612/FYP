"""Produce review-only additive SQL; never connects to a database."""
from pathlib import Path
import json
from uuid import NAMESPACE_URL,uuid5
from sitewise.modules.decision_engine.domain.restored_v3_stage2 import VERSION,SOURCE_SHA,registered_questions,supporting_definitions,schema_digest

def literal(value):return "'"+str(value).replace("'","''")+"'"
instrument_id=uuid5(NAMESPACE_URL,'sitewise:'+VERSION)
definitions=registered_questions()+supporting_definitions()
lines=['-- REVIEW ONLY. Not executed. No activation, defaults, links or historical changes.',
    '-- Source SHA-256: '+SOURCE_SHA,'BEGIN;',
    'INSERT INTO public.m2_instrument_versions(id,code,version_tag,approval_state,schema_digest) VALUES('+','.join(map(literal,[instrument_id,'M2V3_RESTORED',VERSION,'PROPOSED_NOT_AUTHORIZED',schema_digest()]))+');']
for item in definitions:
    values=[uuid5(instrument_id,item['item_key']),instrument_id,item['item_key'],item['question_text'],item['requiredness'],item['answer_kind'],json.dumps(item['option_values'],ensure_ascii=False),json.dumps(item['allowed_states']),'ACTIVE',item['sort_order']]
    lines.append('INSERT INTO public.m2_item_versions(id,instrument_id,item_key,question_text,requiredness,answer_kind,option_values,allowed_states,lifecycle,sort_order) VALUES('+','.join(map(literal,values))+');')
lines.append('ROLLBACK;')
out=Path(__file__).parent
(out/'STAGE2_REGISTRATION_REVIEW.sql').write_text('\n'.join(lines)+'\n',encoding='utf-8')
(out/'STAGE2_DEFINITIONS_REVIEW.json').write_text(json.dumps({'version':VERSION,'source_sha256':SOURCE_SHA,'schema_digest':schema_digest(),'state':'PROPOSED_NOT_AUTHORIZED','items':definitions,'activation_executed':False,'existing_assessment_transition':'REQUIRES_OWNER_APPROVED_VERSIONED_TRANSITION; do not update existing instrument_id or delete/rebind history.'},ensure_ascii=False,indent=2),encoding='utf-8')
print('Prepared 12 exact source definitions. No SQL executed.')
