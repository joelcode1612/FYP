"""Reconcile A/B/C without migrations, role changes, grants or evidence writes."""
import json
import subprocess
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend/src'))
from sqlalchemy import create_engine,text
from sqlalchemy.engine import make_url
from sitewise.core.config import settings
from cp_abc_infrastructure import REPORTS,FILES,PG,TABLES,check_hashes


def safe_error(exc):
    orig=getattr(exc,'orig',None)
    out={'type':type(exc).__name__,'sqlstate':getattr(orig,'pgcode',None)}
    if orig is not None and '10013' in str(orig):out['reason']='HOST_SOCKET_ACCESS_DENIED_10013'
    if type(exc) is RuntimeError:out['reason']=str(exc)
    return out


def main():
    result={'mode':'READ_ONLY','created_at_utc':datetime.now(timezone.utc).isoformat(),
        'database_changes':False,'paid_requests':0,'status':'STARTED'}
    report=REPORTS/'ABC_INFRASTRUCTURE_RESULT.json'
    if report.exists():
        result['prior_application_report']={'mtime_utc':datetime.fromtimestamp(report.stat().st_mtime,timezone.utc).isoformat(),
            'contents':json.loads(report.read_text(encoding='utf-8'))}
    result['reviewed_files']=check_hashes()
    print('Reviewed SQL hashes match. Inspecting backup metadata (no restore).',flush=True)
    result['backup_files']=[]
    for p in sorted((ROOT/'backend/var/tmp/abc_private_backups').glob('*.dump')):
        item={'name':p.name,'bytes':p.stat().st_size,'mtime_utc':datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat(),
              'completion':'UNKNOWN_WITHOUT_SUCCESSFUL_PG_DUMP_EXIT_RECEIPT',
              'private_configuration_copy_present':p.with_suffix('.env.before').exists()}
        try:
            proc=subprocess.run([str(PG/'pg_restore.exe'),'--list',str(p)],capture_output=True,timeout=45)
            item['toc_exit_code']=proc.returncode
            item['toc_readable']=proc.returncode==0
            item['note']='Readable TOC does not verify every data block or prove dump completion.'
        except Exception as exc:item['toc_error']=safe_error(exc)
        result['backup_files'].append(item)
    raw=settings.routing_database_url.get_secret_value()
    result['routing_configuration']={'dsn_present':bool(raw),'expected_database':settings.routing_expected_database,
        'expected_port':settings.routing_expected_port}
    if raw:
        try:
            u=make_url(raw)
            result['routing_configuration'].update(driver=u.drivername,host=u.host,port=u.port,
                database=u.database,username=u.username,password_present=bool(u.password))
        except Exception:result['routing_configuration']['parse_status']='INVALID'
    engine=None
    try:
        u=make_url(settings.database_url)
        if (u.host not in ('localhost','127.0.0.1') or u.port!=5432 or u.database!='Final_Location_Analysis'):
            raise RuntimeError('CONFIGURED_TARGET_MISMATCH')
        print('Reading database roles, routing receipt and consent schema.',flush=True)
        engine=create_engine(u,hide_parameters=True,connect_args={'connect_timeout':5,
            'options':'-c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=3000'})
        with engine.connect() as c:
            result['database_identity']=dict(c.execute(text('''SELECT current_database() AS database,
                inet_server_port() AS port,current_setting('transaction_read_only') AS read_only''')).mappings().one())
            if (result['database_identity']['database'],result['database_identity']['port'])!=('Final_Location_Analysis',5432):
                raise RuntimeError('SERVER_TARGET_MISMATCH')
            result['A_roles']=[dict(x) for x in c.execute(text('''SELECT rolname,rolcanlogin,rolsuper,rolbypassrls,
                rolcreatedb,rolcreaterole,rolinherit,rolreplication FROM pg_roles
                WHERE rolname IN ('sitewise_e2e','sitewise_routing_connector') ORDER BY rolname''')).mappings()]
            result['A_memberships']=[dict(x) for x in c.execute(text('''SELECT r.rolname AS role,m.rolname AS member,
                a.admin_option FROM pg_auth_members a JOIN pg_roles r ON r.oid=a.roleid
                JOIN pg_roles m ON m.oid=a.member WHERE m.rolname='sitewise_routing_connector' ''')).mappings()]
            result['B_tables']=[]
            for t in (*TABLES,'rd_schema_migrations'):
                row=c.execute(text('''SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,
                    pg_get_userbyid(c.relowner) AS owner FROM pg_class c WHERE c.oid=to_regclass(:t)'''),
                    {'t':'project1.'+t}).mappings().one_or_none()
                result['B_tables'].append({'table':t,'exists':row is not None,**(dict(row) if row else {})})
            if result['B_tables'][-1]['exists']:
                result['B_receipts']=[dict(x) for x in c.execute(text('SELECT * FROM project1.rd_schema_migrations')).mappings()]
            from sitewise.services.qg_v7_execution import execution_contract_blockers
            result['C_contract_blockers']=execution_contract_blockers(c)
            result['C_constraints']=[dict(x) for x in c.execute(text('''SELECT conname,pg_get_constraintdef(oid) AS definition
                FROM pg_constraint WHERE conrelid IN (to_regclass('public.m2_qg_v7_execution_consents'),
                to_regclass('public.m2_qg_authorizations')) ORDER BY conname''')).mappings()]
            result['C_restored_decision_columns']=[dict(x) for x in c.execute(text('''SELECT table_name,column_name
                FROM information_schema.columns WHERE table_schema='public' AND column_name='restored_decision_id'
                AND table_name IN ('m2_qg_v7_execution_consents','m2_qg_authorizations')''')).mappings()]
            result['C_functions']=[x for x in c.execute(text("SELECT proname FROM pg_proc WHERE proname LIKE 'cp13b_%' ORDER BY proname")).scalars()]
            c.rollback()
        result['status']='DATABASE_READ_COMPLETED_REQUIRES_RECONCILIATION'
    except Exception as exc:
        result['status']='DATABASE_READ_BLOCKED';result['error']=safe_error(exc)
    finally:
        if engine is not None:engine.dispose()
        for item in result['backup_files']:
            p=ROOT/'backend/var/tmp/abc_private_backups'/item['name']
            item['bytes_at_end_of_check']=p.stat().st_size
            item['growth_during_check']=item['bytes_at_end_of_check']-item['bytes']
            item['writer_activity']='OBSERVED_GROWTH' if item['growth_during_check']>0 else 'NO_GROWTH_OBSERVED_NOT_PROOF_OF_COMPLETION'
        REPORTS.mkdir(exist_ok=True)
        target=REPORTS/'ABC_READONLY_VERIFICATION.json'
        target.write_text(json.dumps(result,default=str,indent=2)+'\n',encoding='utf-8')
        print('Sanitized report:',target,flush=True)
        print('Status:',result['status'],flush=True)
    return 0 if result['status']=='DATABASE_READ_COMPLETED_REQUIRES_RECONCILIATION' else 2


if __name__=='__main__':raise SystemExit(main())
