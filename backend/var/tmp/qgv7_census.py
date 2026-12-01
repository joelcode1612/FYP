"""Read-only census for QG V7 integration. No writes, no DDL."""
import json
import os

import psycopg2

url = None
for line in open(os.path.join(os.path.dirname(__file__), '..', '..', '.env'), encoding='utf-8'):
    if line.startswith('DATABASE_URL='):
        url = line.split('=', 1)[1].strip()
url = url.replace('postgresql+psycopg2://', 'postgresql://')

OUT = {}


def q(cur, sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchall()


conn = psycopg2.connect(url)
conn.set_session(readonly=True, autocommit=False)
cur = conn.cursor()

OUT['server'] = q(cur, "select version(), current_database(), current_user, inet_server_port()")[0]

OUT['assessments'] = q(cur, """
    select a.id::text, a.owner_user_id::text, a.instrument_id::text, a.revision,
           a.confirmed_revision, a.created_at::text
    from m2_assessments a order by a.created_at desc nulls last limit 40""")

OUT['instrument_versions'] = q(cur, """
    select id::text, code, version_tag, approval_state, schema_digest
    from m2_instrument_versions order by code, version_tag""")

OUT['item_counts'] = q(cur, """
    select instrument_id::text, lifecycle, count(*) from m2_item_versions
    group by 1,2 order by 1,2""")

OUT['business_contexts'] = q(cur, """
    select context_id::text, assessment_id::text, owner_user_id::text, confirmation_id::text,
           assessment_revision, schema_version, builder_version, purpose, lifecycle_status,
           snapshot_digest, packet_hash, created_at::text
    from m2_business_contexts order by created_at desc nulls last limit 20""")

for t in ('m2_bdj_objective_proposals', 'm2_bdj_objective_decisions',
          'm2_qg_candidates', 'm2_qg_authorizations', 'm2_qg_consent_grants',
          'm2_qg_active_question_current', 'm2_restored_v3_justification_decisions',
          'm2_confirmation_snapshots', 'm2_business_contexts', 'm2_item_versions'):
    try:
        OUT['count_' + t] = q(cur, f'select count(*) from public.{t}')[0][0]
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        OUT['count_' + t] = 'ERR: ' + str(exc).splitlines()[0]

OUT['qg_indexes'] = q(cur, """
    select indexname, indexdef from pg_indexes
    where schemaname='public' and tablename like 'm2_qg%%' order by indexname""")

OUT['proposal_states'] = q(cur, """
    select review_state, recommendation_status, count(*) from m2_bdj_objective_proposals
    group by 1,2 order by 3 desc""")

OUT['decisions'] = q(cur, """
    select d.decision, count(*) from m2_bdj_objective_decisions d group by 1""")

conn.rollback()
cur.close()
conn.close()
print(json.dumps(OUT, indent=1, default=str))
