import psycopg2
A='32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2="postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(M2); c.autocommit=True; k=c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
CONF={'MD-03209 r25':'20e6865c-8606-4f96-a003-83d562dc7ac8','MD-03578 r37':'0ab0327f-8a39-4109-963a-22a52fb9f998'}
for label,cid in CONF.items():
    print(f"\n===== {label} confirmation {cid} =====")
    k.execute("""select u.id, u.created_at, left(u.exact_text,60), u.actor_user_id,
                        (select count(*) from public.m2_research_revisions r where r.parent_id=u.id) as children,
                        (select count(*) from public.m2_research_objective_sources s where s.objective_id=u.id) as src_rows
                   from public.m2_confirmed_uncertainties u where u.confirmation_id=%s
                  order by u.created_at""",(cid,))
    rows=k.fetchall()
    print(f"  uncertainties on this confirmation: {len(rows)}")
    for r in rows: print("   ", r)
    k.execute("""select count(*), min(created_at), max(created_at)
                   from public.m2_confirmed_uncertainties where confirmation_id=%s""",(cid,))
    print("  agg:", k.fetchone())
