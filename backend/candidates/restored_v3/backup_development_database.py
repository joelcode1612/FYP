"""Owner-authorized recoverable backup; no DDL and no secret output."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
from database_preflight import target

url=target()
folder=Path(r'C:\Users\HP\Documents\SiteWise_Design_Deliverables\database_backups')/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
folder.mkdir(parents=True,exist_ok=False)
archive=folder/'project1_pg18_migrated_tests.dump'
env=dict(os.environ,PGPASSWORD=url.password or '')
bin=Path(r'C:\Program Files\PostgreSQL\18\bin')
args=[str(bin/'pg_dump.exe'),'-h',url.host or '127.0.0.1','-p',str(url.port),'-U',url.username,'-d',url.database,'-Fc','-f',str(archive)]
subprocess.run(args,env=env,check=True,capture_output=True,timeout=180)
toc=subprocess.run([str(bin/'pg_restore.exe'),'--list',str(archive)],check=True,capture_output=True,text=True)
(folder/'restore_contents.txt').write_text(toc.stdout,encoding='utf-8')
# Read/decompress the complete archive without executing it or creating a database.
subprocess.run([str(bin/'pg_restore.exe'),'--file',str(folder/'recoverable.sql'),str(archive)],check=True,capture_output=True,timeout=180)
report={'database':url.database,'port':url.port,'archive':str(archive),'bytes':archive.stat().st_size,
 'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'toc_read':'PASS','full_archive_decode':'PASS',
 'restore_to_database_test':'NOT_RUN: owner forbids creating separate database','migration_executed':False}
(folder/'BACKUP_VERIFICATION.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
