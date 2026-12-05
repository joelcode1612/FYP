"""Existing CP-QG-13B preflight, now parameterized and transaction-read-only."""
import argparse
import json
from pathlib import Path
import sys
from uuid import UUID

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND/'src'))
from sqlalchemy import create_engine,text
from sqlalchemy.engine import make_url
from sitewise.core.config import settings
from sitewise.repositories.m2_context_bindings import bind_restricted_principal
from cp_core_readonly_state import core_error

TABLES=('m2_qg_v7_execution_consents','m2_qg_authorizations','m2_restored_v3_justification_decisions')


def main(args):
    result={'status':'STARTED','changes_performed':False,'paid_calls':0,'consents_granted':0}
    e=None
    try:
        u=make_url(settings.database_url)
        if u.host not in ('localhost','127.0.0.1') or u.port!=5432 or u.database!='Final_Location_Analysis':
            raise RuntimeError('CP13B_TARGET_MISMATCH')
        e=create_engine(u,hide_parameters=True,connect_args={'connect_timeout':5,
            'options':'-c default_transaction_read_only=on -c statement_timeout=15000'})
        with e.connect() as c:
            bind_restricted_principal(c,args.owner_id)
            result['identity']=dict(c.execute(text('''SELECT current_database() AS database,
                inet_server_port() AS port,current_user AS effective_role,
                current_setting('transaction_read_only') AS read_only''')).mappings().one())
            a=c.execute(text('SELECT owner_user_id,revision,confirmed_revision FROM public.m2_assessments WHERE id=:a'),
                {'a':args.assessment_id}).mappings().one_or_none()
            if not a or str(a['owner_user_id'])!=str(args.owner_id):
                raise RuntimeError('CP13B_ASSESSMENT_NOT_OWNED')
            result['assessment']={'assessment_id':str(args.assessment_id),**dict(a)}
            for table in TABLES:
                result[table]={}
                for key,query in {
                    'columns':"SELECT column_name,data_type,is_nullable FROM information_schema.columns WHERE table_schema='public' AND table_name=:t ORDER BY ordinal_position",
                    'constraints':'SELECT conname,pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conrelid=to_regclass(:q) OR confrelid=to_regclass(:q)',
                    'triggers':'SELECT tgname,pg_get_triggerdef(oid) AS definition,pg_get_functiondef(tgfoid) AS function_definition FROM pg_trigger WHERE tgrelid=to_regclass(:q) AND NOT tgisinternal',
                    'rls':'SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=to_regclass(:q)',
                }.items():
                    result[table][key]=[dict(x) for x in c.execute(text(query),{'t':table,'q':'public.'+table}).mappings()]
            result['authority_functions']=[dict(x) for x in c.execute(text('''
                SELECT p.proname,pg_get_functiondef(p.oid) AS definition
                FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                WHERE n.nspname='public' AND p.proname IN
                ('cp13b_restored_authority_guard','cp13b_additional_finding_guard')''')).mappings()]
            c.rollback()
            result['status']='READ_COMPLETED'
    except Exception as exc:
        result['status']='BLOCKED';result['error']=core_error(exc)
        if type(exc) is RuntimeError:result['error']['category']=str(exc)
    finally:
        if e is not None:e.dispose()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,default=str,indent=2)+'\n',encoding='utf-8')
    print('Sanitized CP13B preflight:',args.output.resolve())
    return 0 if result['status']=='READ_COMPLETED' else 2


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--assessment-id',type=UUID,required=True)
    p.add_argument('--owner-id',type=UUID,required=True)
    p.add_argument('--output',type=Path,required=True)
    raise SystemExit(main(p.parse_args()))
