"""Read-only current development input and schema inspection; no dispatch."""
import json
from pathlib import Path
import sys
from sqlalchemy import create_engine, text

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
sys.path.insert(0, str(BACKEND / 'src'))
from sitewise.project1.qg_v7_input import load_confirmed_context, offer_from_packet, confirmed_facts, _bind, _decisions, _admissions, objectives_for
from sitewise.project1.contracts import digest

ASSESSMENT = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
def engine():
    for line in (BACKEND / '.env').read_text(encoding='utf-8').splitlines():
        if line.startswith('DATABASE_URL='):
            return create_engine(line.split('=', 1)[1].strip().strip('\"\''))
    raise RuntimeError('DATABASE_URL_MISSING')
def build():
    db = engine()
    with db.connect() as conn:
        target = dict(conn.execute(text('SELECT current_database() AS database, inet_server_port() AS port')).mappings().one())
        if target != {'database': 'project1_pg18_migrated_tests', 'port': 5544}:
            raise RuntimeError('WRONG_DEVELOPMENT_DB')
    context = load_confirmed_context(db, actor_id=ACTOR, assessment_id=ASSESSMENT)
    offer, refs, offer_facts = offer_from_packet(context['packet'])
    facts = confirmed_facts(context['packet'], offer_refs=refs)
    with db.connect() as conn:
        _bind(conn, ACTOR)
        decisions = _decisions(conn, assessment_id=ASSESSMENT, confirmation_id=context['confirmation_id'], revision=context['revision'])
        admissions = _admissions(conn, assessment_id=ASSESSMENT, confirmation_id=context['confirmation_id'], revision=context['revision'])
        objs, extra = objectives_for(packet=context['packet'], offer=offer, admissions=admissions, decisions=decisions)
        schema = [dict(r) for r in conn.execute(text("SELECT tablename, indexdef FROM pg_indexes WHERE schemaname='public' AND tablename IN ('m2_qg_v7_runs','m2_qg_v7_questions')")).mappings()]
        constraints = [dict(r) for r in conn.execute(text("SELECT conname, pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conrelid IN ('public.m2_qg_v7_runs'::regclass,'public.m2_qg_v7_questions'::regclass)")).mappings()]
        counts = dict(conn.execute(text('SELECT (SELECT count(*) FROM public.m2_qg_v7_runs) AS runs, (SELECT count(*) FROM public.m2_qg_v7_questions) AS questions')).mappings().one())
    bank = json.loads((HERE / 'baseline.source_only.json').read_text(encoding='utf-8'))
    body = {
        'version': 'qg-v7-offline-03-candidate', 'source_kind': 'ACTUAL_CONFIRMED_BCB',
        'binding': {k: str(context[k]) for k in ('assessment_id', 'confirmation_id', 'revision', 'context_id', 'context_packet_hash')},
        'bank': {'version': bank['version'], 'sha256': digest(bank), 'source_sha256': bank['source']['sha256']},
        'confirmed_facts': [f.model_dump() for f in facts + offer_facts],
        'offer': offer.model_dump(), 'offer_missing': offer.missing(),
        'objectives': [o.model_dump(by_alias=True) for o in objs],
        'stage3_decisions': decisions, 'stage3_diagnostics': extra,
        'baseline_questions': [{k:q[k] for k in ('id','stem','type','codes','class','construct','gate_dependencies') if k in q} | {'source_ref': 'sealed:'+q['id'], 'applicability': bank['applicability'][q['id']]} for q in bank['questions']],
        'authority_conflicts': bank['authority_conflicts'],
        'authority_conflict_counts': bank['authority_conflict_counts'],
        'fielding_authorized': False,
    }
    (HERE / 'actual.input.json').write_text(json.dumps(body, indent=2, ensure_ascii=False, default=str)+'\n', encoding='utf-8')
    summary = {'target': target, 'binding': body['binding'], 'input_sha256': digest(body), 'baseline_count': len(body['baseline_questions']), 'authority_conflict_counts': body['authority_conflict_counts'], 'offer_missing': body['offer_missing'], 'eligible_objectives_existing_adapter': [o.objective_id for o in objs if o.eligible()], 'decisions_count': len(decisions), 'counts_before': counts, 'constraints':constraints,'indexes':schema}
    (HERE / 'actual.preflight.json').write_text(json.dumps(summary, indent=2, default=str)+'\n', encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('constraints','indexes')}, indent=2))
    return body, context, db
if __name__ == '__main__':
    build()
