"""Owner-approved additive V3 registration; preserves all historical records."""
import hashlib
import json
from pathlib import Path
from sqlalchemy import create_engine,text
from database_preflight import target
from sitewise.modules.decision_engine.domain.restored_v3_stage2 import VERSION,schema_digest

root=Path(__file__).parent
backup=Path(r'C:\Users\HP\Documents\SiteWise_Design_Deliverables\database_backups\20261201T073215Z')
receipt=json.loads((backup/'BACKUP_VERIFICATION.json').read_text(encoding='utf-8'))
assert hashlib.sha256(Path(receipt['archive']).read_bytes()).hexdigest()==receipt['sha256']
assert receipt['full_archive_decode']=='PASS'
sql=(root/'STAGE2_REGISTRATION_REVIEW.sql').read_text(encoding='utf-8')
sql=sql.replace('BEGIN;','',1).rsplit('ROLLBACK;',1)[0].replace("'PROPOSED_NOT_AUTHORIZED'","'AUTHORIZED'")
with create_engine(target(),hide_parameters=True).begin() as c:
    identity=c.execute(text('SELECT current_database(),inet_server_port()')).one()
    assert identity==('project1_pg18_migrated_tests',5544)
    old={n:c.execute(text('SELECT count(*) FROM public.'+n)).scalar_one() for n in ['m2_assessments','m2_answer_revisions','m2_confirmation_snapshots','m2_bdj_objective_proposals','m2_bdj_objective_decisions']}
    exists=c.execute(text("SELECT schema_digest FROM public.m2_instrument_versions WHERE code='M2V3_RESTORED' AND version_tag=:v"),{'v':VERSION}).scalar_one_or_none()
    if exists is not None:raise RuntimeError('V3 is already registered; refuse to overwrite it.')
    c.execute(text("SET LOCAL lock_timeout='3s'"))
    c.exec_driver_sql(sql)
    row=c.execute(text("SELECT id,code,version_tag,schema_digest,approval_state FROM public.m2_instrument_versions WHERE code='M2V3_RESTORED' AND version_tag=:v"),{'v':VERSION}).mappings().one()
    assert row['schema_digest']==schema_digest()
    count=c.execute(text('SELECT count(*) FROM public.m2_item_versions WHERE instrument_id=:id'),{'id':row['id']}).scalar_one()
    assert count==14
    assert old=={n:c.execute(text('SELECT count(*) FROM public.'+n)).scalar_one() for n in old}
report={'status':'REGISTERED_OWNER_AUTHORIZED','database':identity[0],'port':identity[1],
    'instrument':{k:str(v) for k,v in row.items()},'diagnostic_question_bank':12,'optional_supporting_storage_items':2,
    'legacy_counts_unchanged':old,'default_instrument_changed':False,'existing_assessment_switched':False,
    'backup':receipt['archive'],'authorization':'Owner approved V3 registration and explicit versioned switch in this chat.'}
(root/'STAGE2_REGISTRATION_RESULTS.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
