import os
from sqlalchemy import create_engine, text
eng = create_engine(os.environ['M2_DATABASE_URL'])
checks = {
 'indexes': "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname='public' AND indexname IN ('m2_qg_candidates_one_unresolved_additional','m2_qg_active_question_candidate_idx','m2_qg_active_question_supersedes_key') ORDER BY indexname",
 'triggers': "SELECT tgname, tgrelid::regclass::text AS tbl FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('m2_qg_active_question_one_live','m2_qg_active_question_append_only','m2_qg_candidates_append_only') ORDER BY tgname",
 'checks': "SELECT conname, conrelid::regclass::text AS tbl, pg_get_constraintdef(oid) AS def FROM pg_constraint WHERE conrelid IN ('public.m2_qg_candidates'::regclass,'public.m2_qg_active_question'::regclass,'public.m2_qg_authorizations'::regclass,'public.m2_assessments'::regclass) AND contype='c' ORDER BY conname",
 'unique': "SELECT conname, conrelid::regclass::text AS tbl, pg_get_constraintdef(oid) AS def FROM pg_constraint WHERE conrelid IN ('public.m2_qg_authorizations'::regclass,'public.m2_qg_active_question'::regclass) AND contype IN ('u','p') ORDER BY conname",
}
with eng.connect() as c:
    print('DATABASE:', c.execute(text('SELECT current_database()')).scalar())
    for name, sql in checks.items():
        print('\n==', name, '==')
        for row in c.execute(text(sql)).mappings():
            print(dict(row))
