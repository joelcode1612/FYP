"""Apply owner-approved A/B/C only, on the existing Final_Location_Analysis.

No provider calls, consents, evidence writes or publication. Default is read-only
preflight. --apply requires a verified full custom-format database backup first.
Credentials and backup contents are never printed or written to the report.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/src'))
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sitewise.core.config import settings

REPORTS = ROOT / 'backend/reports/cp_report05_20261205'
FILES = {
 'A': (REPORTS/'ROUTING_RUNTIME_ACCESS_PROPOSAL.sql', '426c87417413f81f0bf26a274b8db3b5a3ff327591bf6ef880a5f983d66ba8f8'),
 'B': (ROOT/'backend/migrations/proposed/20261129_02_routing_design_candidates.sql', '259f1bc7a1ce27b087a8a4748ae8039d92c899481ae3177f64e207281cc664f4'),
 'C': (ROOT/'backend/migrations/proposed/20261204_01_additional_qg_execution.sql', '91c5a3d1b32c39a44f2802297a274f800d6984250dba06a40a2c10c3aad91093'),
 'C_ROLLBACK': (ROOT/'backend/migrations/proposed/20261204_01_additional_qg_execution_rollback.sql', '4b675eba94eefd6246971c7196eb7b91513aab42bf2088941ca3874e66ceea91'),
}
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
AID = '5d961aa4-a1af-4425-b21e-7c7b7cbdf60a'
TABLES = ('routing_design_candidates', 'routing_design_rules', 'routing_design_events')
PG = Path(r'C:\Program Files\PostgreSQL\18\bin')


def file_sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def checkpoint(result, operation, state='PROCESSING'):
    result['operation']=operation
    result['operation_state']=state
    result['updated_at_utc']=datetime.now(timezone.utc).isoformat()
    REPORTS.mkdir(exist_ok=True)
    tmp=REPORTS/'ABC_INFRASTRUCTURE_RESULT.tmp'
    tmp.write_text(json.dumps(result,default=str,indent=2)+'\n',encoding='utf-8')
    os.replace(tmp,REPORTS/'ABC_INFRASTRUCTURE_RESULT.json')
    print(f"[{result['updated_at_utc']}] {operation}: {state}",flush=True)


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def check_hashes():
    result = {}
    for key, (p, expected) in FILES.items():
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        require(actual == expected, 'REVIEWED_SQL_HASH_MISMATCH_' + key)
        result[key] = {'file': str(p.relative_to(ROOT)), 'sha256': actual}
    return result


def identity(c):
    row = dict(c.execute(text('SELECT current_database() AS database,inet_server_port() AS port, '
                             'session_user AS login,current_user AS effective_role')).mappings().one())
    require((row['database'], row['port']) == ('Final_Location_Analysis', 5432), 'SERVER_TARGET_MISMATCH')
    return row


def schema_snapshot(c):
    return [dict(r) for r in c.execute(text('''SELECT n.nspname,c.relname,c.relrowsecurity,
        c.relforcerowsecurity,c.relacl::text AS acl FROM pg_class c
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname NOT IN ('pg_catalog','information_schema')
        AND n.nspname NOT LIKE 'pg_toast%' AND c.relkind IN ('r','p')
        ORDER BY n.nspname,c.relname''')).mappings()]


def preflight(c, result, resume_ab=False):
    result['database_identity'] = identity(c)
    require(c.execute(text('SELECT pg_try_advisory_lock(20261205,5432)')).scalar(), 'INFRASTRUCTURE_OPERATION_IN_PROGRESS')
    roles = c.execute(text("SELECT rolname FROM pg_roles WHERE rolname IN ('sitewise_e2e','sitewise_routing_connector')")).scalars().all()
    if resume_ab:
        require(set(roles)=={'sitewise_e2e','sitewise_routing_connector'},'RESUME_ROUTING_ROLES_MISMATCH')
        receipt=c.execute(text("SELECT migration_sha256 FROM project1.rd_schema_migrations WHERE version='20261129_02'")).scalar_one()
        require(receipt==FILES['B'][1],'RESUME_ROUTING_RECEIPT_MISMATCH')
        for table in TABLES:
            require(c.execute(text('SELECT to_regclass(:t) IS NOT NULL'),{'t':'project1.'+table}).scalar(),'RESUME_ROUTING_TABLE_MISSING')
        result['previously_committed_scopes']=['A','B']
    else:
        require(not roles, 'EXISTING_ROUTING_ROLE_REQUIRES_RECEIPT_RECONCILIATION')
        require(not c.execute(text("SELECT EXISTS(SELECT 1 FROM pg_namespace WHERE nspname='project1')")).scalar(),
                'EXISTING_PROJECT1_SCHEMA_REQUIRES_RECONCILIATION')
    require(c.execute(text("SELECT to_regprocedure('gen_random_uuid()') IS NOT NULL")).scalar(), 'GEN_RANDOM_UUID_MISSING')
    baseline = json.loads((REPORTS/'CP13B_CURRENT_SCHEMA.json').read_text(encoding='utf-8'))
    result['cp13b_schema_matches_review'] = {}
    for table in ('m2_qg_v7_execution_consents','m2_qg_authorizations','m2_restored_v3_justification_decisions'):
        rows = [dict(x) for x in c.execute(text('''SELECT conname,pg_get_constraintdef(oid) AS definition
            FROM pg_constraint WHERE conrelid=to_regclass(:q) OR confrelid=to_regclass(:q)'''),
            {'q':'public.'+table}).mappings()]
        key = lambda r:r['conname']
        require(sorted(rows,key=key) == sorted(baseline[table]['constraints'],key=key), 'CP13B_CONSTRAINT_DRIFT_'+table)
        result['cp13b_schema_matches_review'][table] = True
    require(not c.execute(text("SELECT EXISTS(SELECT 1 FROM pg_proc WHERE proname LIKE 'cp13b_%')")).scalar(),
            'CP13B_ALREADY_OR_PARTIALLY_APPLIED')
    # Capture the complete existing trigger source privately in the full backup.
    # Verify the replacement changes only the reviewed version acceptance clauses.
    old = c.execute(text("SELECT pg_get_functiondef('public.m2_qg_v7_authority_guard()'::regprocedure)")).scalar_one()
    sql = FILES['C_ROLLBACK'][0].read_text(encoding='utf-8')
    match = re.search(r'CREATE OR REPLACE FUNCTION public\.m2_qg_v7_authority_guard\(\).*?AS \$\$(.*?)\$\$;', sql, re.S | re.I)
    require(match is not None, 'REPLACEMENT_AUTHORITY_FUNCTION_NOT_FOUND')
    old_body = re.search(r'AS \$[^$]*\$(.*?)\$[^$]*\$', old, re.S).group(1)
    new_body = match.group(1)
    # The separately reviewed rollback contains the exact prior v1 guard.
    result['authority_guard_before_sha256'] = hashlib.sha256(old.encode()).hexdigest()
    result['authority_guard_review_required'] = re.sub(r'\s+', '', old_body) != re.sub(r'\s+', '', new_body)
    require(not result['authority_guard_review_required'], 'LIVE_AUTHORITY_GUARD_DIFFERS_FROM_REVIEWED_REPLACEMENT')
    result['assessment'] = dict(c.execute(text('SELECT id,owner_user_id,revision,confirmed_revision '
        'FROM public.m2_assessments WHERE id=:a'), {'a':AID}).mappings().one())
    require(str(result['assessment']['owner_user_id']) == OWNER, 'OWNER_MISMATCH')
    require(result['assessment']['revision'] == result['assessment']['confirmed_revision'], 'LATEST_REVISION_UNCONFIRMED')
    result['baseline_table_security'] = schema_snapshot(c)
    result['historical_row_counts'] = {table:c.execute(text('SELECT count(*) FROM public.'+table)).scalar()
        for table in ('m2_assessments','m2_qg_authorizations','m2_qg_v7_execution_consents',
                      'm2_restored_v3_justification_decisions')}
    env_lines=(ROOT/'backend/.env').read_text(encoding='utf-8').splitlines()
    for key in ('ROUTING_DATABASE_URL','ROUTING_EXPECTED_DATABASE','ROUTING_EXPECTED_PORT'):
        require(sum(line.split('=',1)[0].strip()==key for line in env_lines)<=1,'DUPLICATE_ROUTING_ENV_KEY')


def backup(u, result):
    envfile = ROOT/'backend/.env'
    require(subprocess.run(['git','check-ignore','--quiet',str(envfile)],cwd=ROOT).returncode == 0, 'ENV_NOT_GIT_IGNORED')
    # Sensitive dump stays beside ignored private configuration, outside reports/Git.
    folder = ROOT/'backend/var/tmp/abc_private_backups'
    folder.mkdir(parents=True,exist_ok=True)
    require(subprocess.run(['git','check-ignore','--quiet',str(folder/'backup.dump')],cwd=ROOT).returncode == 0, 'BACKUP_NOT_GIT_IGNORED')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    dump = folder/(stamp+'.dump')
    env = os.environ.copy()
    env['PGPASSWORD'] = u.password or ''
    env['PGCONNECT_TIMEOUT'] = '5'
    args = ['--host',u.host,'--port','5432','--username',u.username,'--dbname',u.database,'--no-password']
    checkpoint(result,'FULL_DATABASE_BACKUP')
    result['backup_in_progress']={'path':str(dump.relative_to(ROOT)),'bytes':0,'elapsed_seconds':0}
    checkpoint(result,'FULL_DATABASE_BACKUP')
    started=time.monotonic()
    proc = subprocess.Popen([str(PG/'pg_dump.exe'),*args,'--format=custom','--file',str(dump)],env=env,
                            stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        while True:
            try:
                proc.communicate(timeout=15);break
            except subprocess.TimeoutExpired:
                result['backup_in_progress']={'path':str(dump.relative_to(ROOT)),
                    'bytes':dump.stat().st_size if dump.exists() else 0,'elapsed_seconds':round(time.monotonic()-started)}
                checkpoint(result,'FULL_DATABASE_BACKUP')
                if time.monotonic()-started>7200:
                    raise RuntimeError('BACKUP_OPERATION_TIMEOUT')
    except BaseException:
        proc.terminate()
        try:proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.communicate()
        raise
    result['backup_process_exit_code']=proc.returncode
    require(proc.returncode == 0, 'FULL_DATABASE_BACKUP_FAILED')
    checkpoint(result,'BACKUP_TOC_CHECK')
    listing = subprocess.run([str(PG/'pg_restore.exe'),'--list',str(dump)],capture_output=True,timeout=60)
    require(listing.returncode == 0 and b'TABLE DATA' in listing.stdout, 'BACKUP_TOC_VERIFICATION_FAILED')
    with (folder/(stamp+'.env.before')).open('xb') as f:f.write(envfile.read_bytes())
    checkpoint(result,'BACKUP_STREAMING_HASH')
    result['backup'] = {'path':str(dump.relative_to(ROOT)),'sha256':file_sha256(dump),
                        'bytes':dump.stat().st_size,'full_dump_verified_toc':True,'restore_rehearsal_performed':False}
    checkpoint(result,'BACKUP_READY','COMPLETED')


def apply_file(raw, key):
    # psycopg executes the reviewed bytes including their own BEGIN/COMMIT.
    c = raw.cursor()
    try:
        c.execute("SET statement_timeout='60s'")
        if key=='B':
            for name,value in {
                'project1.rd_migration_target':'Final_Location_Analysis',
                'project1.rd_migration_receipt':'owner-approved-A-B-C-20261205',
                'project1.rd_migration_sha256':FILES['B'][1],
            }.items():
                c.execute('SELECT set_config(%s,%s,false)',(name,value))
        c.execute(FILES[key][0].read_text(encoding='utf-8'))
    finally:c.close()


def configure(u, admin, result):
    password = secrets.token_urlsafe(36)
    raw = u.set(username='sitewise_routing_connector',password=password).render_as_string(hide_password=False)
    envfile = ROOT/'backend/.env'
    values = {'ROUTING_DATABASE_URL':raw,'ROUTING_EXPECTED_DATABASE':'Final_Location_Analysis','ROUTING_EXPECTED_PORT':'5432'}
    lines = envfile.read_text(encoding='utf-8').splitlines()
    found = set()
    for i,line in enumerate(lines):
        key = line.split('=',1)[0].strip()
        if key in values:
            require(key not in found,'DUPLICATE_ROUTING_ENV_KEY')
            lines[i] = key+'='+values[key];found.add(key)
    lines += [k+'='+v for k,v in values.items() if k not in found]
    temp = envfile.with_suffix('.env.abc.tmp')
    # Save secret before enabling login; never leave an enabled unknown password.
    with temp.open('x',encoding='utf-8') as f:
        f.write('\n'.join(lines)+'\n');f.flush();os.fsync(f.fileno())
    with admin.begin() as c:
        c.exec_driver_sql('ALTER ROLE sitewise_routing_connector PASSWORD %s', (password,))
    os.replace(temp,envfile)
    with admin.begin() as c:c.exec_driver_sql('ALTER ROLE sitewise_routing_connector LOGIN')
    settings.routing_database_url = type(settings.routing_database_url)(raw)
    settings.routing_expected_database = 'Final_Location_Analysis'
    settings.routing_expected_port = 5432
    result['private_configuration_written'] = True


def verify(result):
    from sitewise.db.routing_session import get_routing_engine,routing_session_for
    e = get_routing_engine()
    with routing_session_for(OWNER,write=True) as s:
        identity(s)
        row = s.execute(text("SELECT session_user,current_user,current_setting('project1.actor_id'),pg_backend_pid()" )).one()
        require(row[:3] == ('sitewise_routing_connector','sitewise_e2e',OWNER),'SCOPED_IDENTITY_MISMATCH')
        result['restricted_identity'] = {'login':row[0],'role':row[1],'actor':row[2]}
        result['routing_principal_attributes']=[dict(x) for x in s.execute(text('''SELECT rolname,
            rolcanlogin,rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolinherit,rolreplication
            FROM pg_roles WHERE rolname IN ('sitewise_e2e','sitewise_routing_connector') ORDER BY rolname''')).mappings()]
        result['routing_table_security']=[]
        for table in TABLES:
            security=dict(s.execute(text('''SELECT relrowsecurity,relforcerowsecurity,
                has_table_privilege(current_user,oid,'SELECT') AS can_select,
                has_table_privilege(current_user,oid,'INSERT') AS can_insert,
                has_table_privilege(current_user,oid,'DELETE') AS can_delete,
                has_table_privilege(current_user,oid,'TRUNCATE') AS can_truncate
                FROM pg_class WHERE oid=to_regclass(:t)'''),{'t':'project1.'+table}).mappings().one())
            require(security['relrowsecurity'] and security['can_select'] and security['can_insert']
                and not security['can_delete'] and not security['can_truncate'],'ROUTING_TABLE_PERMISSION_MISMATCH')
            result['routing_table_security'].append({'table':table,**security})
        result['routing_rows'] = {t:s.execute(text('SELECT count(*) FROM project1.'+t)).scalar() for t in TABLES}
        s.commit()
        require(s.execute(text("SELECT current_user,current_setting('project1.actor_id')")).one() == ('sitewise_e2e',OWNER), 'TRANSACTION_REBIND_FAILED')
        s.rollback()
    with e.connect() as c:
        reset = c.execute(text("SELECT session_user,current_user,current_setting('project1.actor_id',true),pg_backend_pid()" )).one()
        require(reset[0] == reset[1] == 'sitewise_routing_connector' and reset[2] in ('',None),'POOL_IDENTITY_RESET_FAILED')
        require(reset[3]==row[3],'POOL_REUSE_NOT_VERIFIED')
    result['transaction_rebind_and_pool_reset'] = 'PASS'
    from sitewise.services.qg_v7_execution import execution_contract_blockers
    from sitewise.repositories.m2_context_bindings import bind_restricted_principal
    engine = create_engine(settings.database_url,hide_parameters=True)
    try:
        with engine.connect() as c:
            bind_restricted_principal(c,OWNER)
            result['consent_v2_blockers'] = execution_contract_blockers(c)
            require(not result['consent_v2_blockers'],'CONSENT_V2_STILL_BLOCKED')
    finally:engine.dispose()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true')
    p.add_argument('--skip-backup',action='store_true',help='Owner-authorized omission of a new database backup')
    p.add_argument('--resume-after-ab',action='store_true',help='Verify existing A/B receipt and apply C only')
    args=p.parse_args()
    result={'status':'STARTED','paid_requests':0,'applied_scopes':[],'private_configuration_written':False}
    engine=None
    try:
        checkpoint(result,'REVIEWED_HASH_CHECK')
        result['reviewed_files']=check_hashes()
        u=make_url(settings.database_url)
        require(u.host in ('localhost','127.0.0.1') and u.port==5432 and u.database=='Final_Location_Analysis','CONFIGURED_TARGET_MISMATCH')
        engine=create_engine(u,hide_parameters=True,connect_args={'connect_timeout':5})
        checkpoint(result,'LIVE_PREFLIGHT')
        with engine.connect() as c:
            preflight(c,result,resume_ab=args.resume_after_ab)
            # SELECT preflight locks otherwise self-block ALTER TABLE on the
            # separate migration connection. Session advisory lock survives.
            c.rollback()
            if not args.apply:
                result['status']='PREFLIGHT_PASSED';return result
            if args.skip_backup:
                result['backup']={'status':'SKIPPED_BY_EXPLICIT_OWNER_DIRECTION','new_backup_created':False,
                    'full_database_backup_recovery_available':False}
                checkpoint(result,'BACKUP','SKIPPED_BY_OWNER')
            else:
                backup(u,result)
            raw=engine.raw_connection()
            try:
                raw.driver_connection.autocommit=True
                for key in (('C',) if args.resume_after_ab else ('A','B','C')):
                    checkpoint(result,'APPLY_'+key)
                    apply_file(raw,key);result['applied_scopes'].append(key)
                    checkpoint(result,'APPLY_'+key,'COMMITTED')
            finally:
                # Explicit BEGIN inside a reviewed file must never remain open
                # when its COMMIT was not reached; keep the pool's mode intact.
                try:
                    with raw.cursor() as cleanup:cleanup.execute('ROLLBACK')
                    raw.driver_connection.autocommit=False
                finally:raw.close()
            checkpoint(result,'PRIVATE_CONNECTOR_CONFIGURATION')
            configure(u,engine,result)
            after=schema_snapshot(c)
            old={(r['nspname'],r['relname']):r for r in result['baseline_table_security']}
            require(all(r==old[(r['nspname'],r['relname'])] for r in after if (r['nspname'],r['relname']) in old),'EXISTING_RLS_OR_ACL_CHANGED')
            result['existing_table_rls_and_acl_preserved']=True
            result['historical_row_counts_after']={table:c.execute(text('SELECT count(*) FROM public.'+table)).scalar()
                for table in result['historical_row_counts']}
            require(result['historical_row_counts_after']==result['historical_row_counts'], 'HISTORICAL_ROW_COUNTS_CHANGED_REQUIRES_REVIEW')
        checkpoint(result,'RESTRICTED_DATABASE_VERIFICATION')
        verify(result)
        result['status']='DATABASE_APPLIED_AND_RESTRICTED_CHECKS_PASSED'
        result['integrated_http_acceptance']='PENDING_EXISTING_BACKEND_RELOAD_AND_AUTHENTICATED_READS'
    except (Exception,KeyboardInterrupt) as exc:
        orig=getattr(exc,'orig',None) or exc
        result['status']='BLOCKED'
        if isinstance(exc,KeyboardInterrupt):result['status']='INTERRUPTED_OUTCOME_REQUIRES_READONLY_RECONCILIATION'
        result['error']={'type':type(exc).__name__,'sqlstate':getattr(orig,'pgcode',None)}
        result['error']['stack_frames']=[{'file':Path(f.filename).name,'line':f.lineno,'function':f.name}
            for f in traceback.extract_tb(exc.__traceback__)]
        diag=getattr(orig,'diag',None)
        if diag is not None:
            result['error']['object']={k:getattr(diag,k,None) for k in ('schema_name','table_name','constraint_name')}
        if type(exc) is RuntimeError:result['error']['reason']=str(exc)
        elif orig is not None:
            # Exception strings may contain connection credentials; disclose only a socket code.
            if '10013' in str(orig):result['error']['reason']='HOST_SOCKET_ACCESS_DENIED_10013'
    finally:
        if engine is not None:
            try:engine.dispose()
            except Exception as cleanup:
                result['cleanup_error']={'type':type(cleanup).__name__}
        REPORTS.mkdir(exist_ok=True)
        try:checkpoint(result,result.get('operation','STARTUP'),'FAILED' if result['status']=='BLOCKED' else result['status'])
        except Exception as reporting:
            print('Result-file write failed:',type(reporting).__name__,'Operation:',result.get('operation'),
                  'Status:',result['status'],flush=True)
    return result


if __name__=='__main__':
    result=main()
    print('Sanitized result: backend/reports/cp_report05_20261205/ABC_INFRASTRUCTURE_RESULT.json')
    print('Status:',result['status'])
    raise SystemExit(0 if result['status'] in ('PREFLIGHT_PASSED','DATABASE_APPLIED_AND_RESTRICTED_CHECKS_PASSED') else 2)
