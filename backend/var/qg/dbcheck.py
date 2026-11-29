import os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
for raw in (ROOT/'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    l=raw.strip()
    if l and not l.startswith('#') and '=' in l:
        k,_,v=l.partition('='); os.environ.setdefault(k.strip(), v.strip())
import psycopg2
url=os.environ['DATABASE_URL'].replace('postgresql+psycopg2://','postgresql://')
out=[]
for i in range(3):
    t=time.time()
    try:
        c=psycopg2.connect(url, connect_timeout=45); c.set_session(readonly=True, autocommit=True)
        cur=c.cursor(); cur.execute("select current_database(), pg_is_in_recovery()")
        db,rec=cur.fetchone()
        cur.execute("select count(*) from public.m2_assessments")
        n=cur.fetchone()[0]
        out.append(f"try{i+1}: OK db={db} in_recovery={rec} assessments={n} {time.time()-t:.1f}s")
        c.close()
    except Exception as e:
        out.append(f"try{i+1}: FAIL {type(e).__name__}: {e} {time.time()-t:.1f}s")
    time.sleep(2)
(ROOT/'var/qg/dbcheck.out').write_text('\n'.join(out), encoding='utf-8')
