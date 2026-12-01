"""Read-only PG18 census. Never emits credentials or assessment/person data."""
import json
import os
from pathlib import Path

from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[2]
profile = {}
for line in (ROOT / 'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    if '=' in line and not line.strip().startswith('#'):
        k, v = line.split('=', 1)
        profile[k.strip()] = v.strip().strip('"').strip("'")
engine = create_engine(profile['DATABASE_URL'])
result = {'profile_prompt_key': profile.get('SITEWISE_QG_PROMPT_KEY', 'DEFAULT_NOT_PROCESS_VERIFIED')}
with engine.connect() as conn:
    tx = conn.begin()
    conn.execute(text('SET TRANSACTION READ ONLY'))
    result['database'] = dict(conn.execute(text('SELECT current_database() AS name, inet_server_port() AS port, version() AS version')).mappings().one())
    tables = conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND (table_name LIKE 'cq_%' OR table_name LIKE 'm2_%') ORDER BY table_name")).scalars().all()
    result['tables'] = tables
    result['columns'] = [dict(r) for r in conn.execute(text("SELECT table_name,column_name,data_type FROM information_schema.columns WHERE table_schema='public' AND table_name IN ('cq_bank_versions','cq_question_assignments','cq_manifest_releases','m2_instrument_versions','m2_qg_candidates','m2_bdj_objective_decisions') ORDER BY table_name,ordinal_position")).mappings()]
    result['candidate_indexes'] = conn.execute(text("SELECT indexdef FROM pg_indexes WHERE schemaname='public' AND tablename='m2_qg_candidates'")).scalars().all()
    result['banks'] = [dict(r) for r in conn.execute(text("SELECT version, content_hash, questions_json FROM cq_bank_versions ORDER BY version")).mappings()]
    result['m2_instruments'] = [dict(r) for r in conn.execute(text("SELECT code,version_tag,approval_state,schema_digest FROM m2_instrument_versions ORDER BY code,version_tag")).mappings()]
    result['releases'] = [dict(r) for r in conn.execute(text("SELECT id,manifest_hash,policy_hash,source_class FROM cq_manifest_releases ORDER BY created_at DESC LIMIT 10")).mappings()]
    tx.rollback()
print(json.dumps(result, indent=2, default=str))
