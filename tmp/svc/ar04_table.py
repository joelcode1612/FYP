import json,sys
from pathlib import Path
sys.path.insert(0,str(Path('backend/src').resolve()))
from sqlalchemy import create_engine,text
env={}
for line in Path('backend/.env').read_text(encoding='utf-8').splitlines():
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,_,v=line.partition('='); env[k.strip()]=v.strip().strip('"').strip("'")
e=create_engine(env.get('DATABASE_URL') or env.get('M2_DATABASE_URL'))
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
with e.connect() as c:
    rows=c.execute(text("""select id,question_id,question_version,decision,status,payload,context_digest
        from project1.routing_design_candidates where assessment_id=:a order by question_id"""),
        {'a':aid}).mappings().all()
    print('candidates:',len(rows))
    out=[]
    for r in rows:
        p=r['payload'] if isinstance(r['payload'],dict) else json.loads(r['payload'])
        out.append({'candidate_id':str(r['id']),'question_id':r['question_id'],
            'decision':r['decision'],'status':r['status'],
            'abstention_code':p.get('abstention_code'),
            'source_question_id':p.get('source_question_id') or p.get('depends_on'),
            'conditions':p.get('conditions'),
            'routing_effects':p.get('routing_effects'),
            'justification':(p.get('justification') or '')[:200]})
    Path('tmp/svc/ar04_candidates.json').write_text(json.dumps(out,indent=1),encoding='utf-8')
    for o in out:
        print(f"\n{o['question_id']}  {o['decision']}  {o['status']}  abstain={o['abstention_code']}")
        if o['decision']=='PROPOSE':
            print('  conditions:',json.dumps(o['conditions'])[:300])
            print('  effects   :',json.dumps(o['routing_effects'])[:300])
        print('  why:',o['justification'][:160])
