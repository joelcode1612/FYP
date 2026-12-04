"""Prepare a disposable PG18 schema clone; source is read-only, data excluded."""
import os, sys, subprocess, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from dotenv import load_dotenv
load_dotenv('.env')
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sitewise.db.m2_session import get_m2_engine, resolved_m2_database_url

ROOT = Path('var/cp_qg_13b').resolve()
BIN = Path('C:/Program Files/PostgreSQL/18/bin')
DATA = ROOT / 'isolated_pgdata'
def run(name, args, **kw):
    if name == 'pg_ctl':
        return subprocess.run([str(BIN / (name+'.exe')), *args], check=True,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW, **kw)
    return subprocess.run([str(BIN / (name+'.exe')), *args], check=True,
                          capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, **kw)

if __name__ == '__main__':
    if not DATA.exists():
        run('initdb', ['-D', str(DATA), '-U', 'postgres', '-A', 'trust', '--encoding=UTF8', '--locale=C'])
    if subprocess.run([str(BIN/'pg_isready.exe'), '-p', '5549', '-h', '127.0.0.1'], stdout=subprocess.DEVNULL).returncode:
        run('pg_ctl', ['-D', str(DATA), '-l', str(ROOT/'isolated_pg.log'), '-o', '-p 5549 -h 127.0.0.1', '-w', 'start'])
    try:
        url = make_url(resolved_m2_database_url())
        env = dict(os.environ, PGHOST=url.host, PGPORT=str(url.port or 5432),
                   PGDATABASE=url.database, PGUSER=url.username, PGPASSWORD=url.password or '')
        dump = run('pg_dump', ['--schema-only', '--no-owner', '--no-privileges'], env=env).stdout
        (ROOT/'source_schema.sql').write_bytes(dump)
        with get_m2_engine().connect() as conn:
            roles = conn.execute(text("select rolname from pg_roles where rolname not like 'pg_%' and rolname<>'postgres' ")).scalars().all()
        local = dict(os.environ, PGHOST='127.0.0.1', PGPORT='5549', PGUSER='postgres', PGDATABASE='postgres')
        sql = '\n'.join('CREATE ROLE "'+r.replace('"','""')+'";' for r in roles)
        run('psql', ['-X', '-v', 'ON_ERROR_STOP=1'], env=local, input=sql.encode())
        run('createdb', ['project1_pg18_test_cp13b'], env=local)
        local['PGDATABASE']='project1_pg18_test_cp13b'
        result=run('psql', ['-X', '-v', 'ON_ERROR_STOP=1'], env=local, input=dump)
        print('Isolated schema clone ready on 127.0.0.1:5549/project1_pg18_test_cp13b. No source data copied.')
    except Exception as exc:
        if isinstance(exc, subprocess.CalledProcessError):
            print(exc.stderr.decode(errors='replace')[-3000:])
        run('pg_ctl', ['-D', str(DATA), '-m', 'fast', '-w', 'stop'])
        raise SystemExit('Isolated setup failed; source unchanged') from None
