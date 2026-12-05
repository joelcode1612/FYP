"""Read-only deployed preflight. Never grants consent or dispatches a model."""
import json, sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/'.env')
from sqlalchemy import event, text
from fastapi import Response
from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.qg_v7_input import build_input,load_confirmed_context
from sitewise.services.qg_v7_generation import _bind
from sitewise.services.qg_v7_execution import prepare
from sitewise.services.legacy_qg_generation import prepare_requests
from sitewise.api.v1.qg_v7_generation import objectives

OWNER=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
ASSESSMENT=UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119')
OUT=Path('var/cp_qg_13b')
engine=get_m2_engine()
@event.listens_for(engine,'before_cursor_execute')
def readonly(conn,cursor,statement,parameters,context,executemany):
    # The production reproduction guard takes SELECT ... FOR UPDATE locks.
    # PostgreSQL READ ONLY disallows those too. Deny all DML/DDL instead while
    # retaining that guard; locks do not change assessment or approval records.
    if statement.lstrip().split(None,1)[0].upper() not in ('SELECT','SET','SHOW','SAVEPOINT','RELEASE','ROLLBACK'):
        raise RuntimeError('CP13B_PREFLIGHT_WRITE_REFUSED')

def history():
    with engine.connect() as c:
        _bind(c,OWNER)
        result={}
        for table,key in [('m2_qg_v7_questions','question_row_id'),
                          ('m2_restored_v3_justification_decisions','decision_id')]:
            result[table]=dict(c.execute(text(f"SELECT count(*) AS count, md5(string_agg(to_jsonb(t)::text,'' ORDER BY {key})) AS digest FROM public.{table} t WHERE assessment_id=:a"),{'a':str(ASSESSMENT)}).mappings().one())
        return result

before=history()
context=load_confirmed_context(engine,actor_id=OWNER,assessment_id=ASSESSMENT)
source,provenance=build_input(engine,actor_id=OWNER,assessment_id=ASSESSMENT,bank='customer')
kwargs=dict(actor_id=OWNER,assessment_id=ASSESSMENT,objective_ids=['AO03'],quantity=4,
            request_purposes={'AO03':['VALIDATION','EXPLORATION','VALIDATION','EXPLORATION']})
requests,held=prepare_requests(engine,**kwargs)
preview=prepare(engine,**kwargs)
api=objectives(ASSESSMENT,UUID(context['confirmation_id']),UUID(context['context_id']),
    SimpleNamespace(user_id=OWNER),engine,Response())
with engine.connect() as c:
    _bind(c,OWNER)
    target=dict(c.execute(text('select current_database() as database,inet_server_port() as port,current_user as role')).mappings().one())
after=history()
assert before==after
result={'target':target,'assessment_id':str(ASSESSMENT),'revision':provenance['revision'],
    'confirmation_id':context['confirmation_id'],'context_id':context['context_id'],
    'canonical_objectives':api,'planned_requests':[info for _,_,info in requests],
    'planning_holds':held,'execution_preview':preview,'history_before':before,'history_after':after,
    'history_unchanged':True,'source_dml_and_ddl_denied':True,'production_read_locks_preserved':True,
    'paid_calls':0,'consents_granted':0,'migration_applied_to_source':False}
(OUT/'current_readback.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
print(json.dumps({'target':target,'revision':provenance['revision'],'requests':[i for _,_,i in requests],
    'held':preview['manifest']['held'],'history_unchanged':True},default=str))
