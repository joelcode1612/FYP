import json, hashlib, urllib.request
d = json.load(open('var/e2e/pg18/.owner_session.json'))
tok = json.loads(d['value'])['access_token']
ASM='df15adf3-be2c-4751-86aa-78fda663cf93'; CAMP='de3121ff-8e96-46dc-9330-1cc438b143a5'
URL=f'http://127.0.0.1:8093/api/v1/cq/assessments/{ASM}/campaigns/{CAMP}/chart-previews'
def fetch():
    r=urllib.request.Request(URL, headers={'Authorization':'Bearer '+tok})
    return json.loads(urllib.request.urlopen(r).read().decode())

a, b = fetch(), fetch()
ha = hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest()
hb = hashlib.sha256(json.dumps(b, sort_keys=True).encode()).hexdigest()
print('call1 sha256:', ha)
print('call2 sha256:', hb)
print('REPRODUCIBLE:', ha == hb)

print('\nper-slot identity:')
for s1, s2 in zip(a['slots'], b['slots']):
    spec = s1['spec']
    same = json.dumps(s1, sort_keys=True) == json.dumps(s2, sort_keys=True)
    print(f"  {s1['slot_id']:4} snapshot={s1['snapshot_id'][:8]} cutoff={s1['cutoff']} "
          f"cand={s1['candidates']} stable={same}")
    print(f"       chart_id={spec['chart_id']}")
    print(f"       sections={spec['report_sections']} render_state={spec.get('render_state')} "
          f"admission={spec.get('admission')}")
    print(f"       Q/S/A/V={spec['measurement']['Q']}/{spec['measurement']['S']}/"
          f"{spec['measurement']['A']}/{spec['measurement']['V']}  "
          f"sum(counts)={sum(o['count'] for o in spec['options'])}")
    pcts=[o['percentage'] for o in spec['options'] if o['percentage'] is not None]
    print(f"       percentages={pcts}  null_pct={sum(1 for o in spec['options'] if o['percentage'] is None)}")
    print(f"       provenance={spec['source_provenance']} ctx_hash={spec['evidence_context_hash'][:16]}...")
    print(f"       funnel={s1.get('funnel')}")
