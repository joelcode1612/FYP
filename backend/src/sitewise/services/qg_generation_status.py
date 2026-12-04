"""Read-only reconciliation of consumed attempts with immutable generation runs."""
from datetime import datetime,timezone
from sqlalchemy import text
from sitewise.project1.contracts import WorkflowHeld
from sitewise.services.qg_v7_generation import _bind


def read(engine,*,actor_id,assessment_id,confirmation_id,context_id):
    with engine.connect() as c:
        _bind(c,actor_id)
        owner=c.execute(text('SELECT 1 FROM m2_assessments WHERE id=:a AND owner_user_id=:u'),
            {'a':str(assessment_id),'u':str(actor_id)}).scalar()
        if not owner:raise WorkflowHeld('QG_V7_ASSESSMENT_NOT_FOUND')
        rows=c.execute(text('''SELECT a.authorization_id,a.objective_id,a.issued_at,a.consumed_at,
            r.run_id,r.receipt_json->>'validation_result' result,r.receipt_json->>'reason' reason,
            (SELECT count(*) FROM m2_qg_v7_questions q WHERE q.run_id=r.run_id) question_count
            FROM m2_qg_authorizations a JOIN m2_qg_v7_execution_consents g ON g.consent_id=a.v7_consent_id
            LEFT JOIN m2_qg_v7_runs r ON r.qg_authorization_id=a.authorization_id
            WHERE a.assessment_id=:a AND a.issued_by=:u AND a.confirmation_id=:cf AND a.context_id=:ctx
            AND (r.run_id IS NULL OR g.granted_at=(SELECT max(granted_at) FROM m2_qg_v7_execution_consents
              WHERE assessment_id=:a AND owner_user_id=:u AND confirmation_id=:cf AND context_id=:ctx))
            ORDER BY a.issued_at,a.authorization_id'''),
            {'a':str(assessment_id),'u':str(actor_id),'cf':str(confirmation_id),'ctx':str(context_id)}).mappings().all()
        pending=[r for r in rows if not r['run_id']]
        status='NOT_STARTED'
        if pending:
            age=max((datetime.now(timezone.utc)-r['issued_at']).total_seconds() for r in pending)
            status='GENERATING' if age<120 else 'UNKNOWN'
        elif rows:status='COMPLETED_WITH_ERRORS' if any(r['result']!='VALID' for r in rows) else 'COMPLETED'
        result={'status':status,'unresolved':bool(pending),'reserved_attempts':len(rows),
            'processing_confirmed':False,'status_basis':'RESERVATIONS_AND_PERSISTED_TERMINAL_RUNS',
            'persisted_questions':sum(r['question_count'] for r in rows),
            'attempts':[{k:str(v) if k in ('authorization_id','run_id','issued_at','consumed_at') and v is not None else v
                         for k,v in r.items()} for r in rows],
            'automatic_retry_allowed':False}
        campaign=_campaign(c,assessment_id,actor_id,confirmation_id,context_id,rows)
        if campaign:
            result.update(campaign)
            account=campaign['accounting']
            if account['terminal_executable']==account['planned_executable'] and not pending:
                result['status']='COMPLETED_WITH_ERRORS' if account['shortfall'] else 'COMPLETED'
        return result


def _campaign(conn,assessment_id,actor_id,confirmation_id,context_id,rows):
    """Artifacts supply plan dimensions; owner-bound DB rows prove saved IDs."""
    import json
    from pathlib import Path
    from sitewise.services.legacy_qg_generation import campaign_accounting
    root=Path(__file__).resolve().parents[3]/'var/legacy_qg_individual'/str(assessment_id)
    if not root.exists() or not rows:return None
    latest=max(rows,key=lambda r:r['issued_at'])['authorization_id']
    authorized={str(r['authorization_id']) for r in rows}
    for folder in sorted(root.iterdir(),key=lambda p:p.stat().st_mtime,reverse=True):
        if not folder.is_dir():continue
        try:
            summary=json.loads((folder/'summary.json').read_text(encoding='utf-8')) if (folder/'summary.json').exists() else None
            plan=json.loads((folder/'plan.json').read_text(encoding='utf-8')) if (folder/'plan.json').exists() else None
            results=[json.loads(p.read_text(encoding='utf-8')) for p in folder.glob('*/result.json')]
            ids={str(r.get('authorization_id')) for r in results+(plan or {}).get('requests',[])}
            if str(latest) not in ids or not ids<=authorized:continue
            requested=(summary or plan)['requested_count']
            held=(summary or {}).get('held_objectives',(plan or {}).get('held',[]))
            db={str(r['authorization_id']):r for r in rows}
            for r in results:
                row=db[str(r['authorization_id'])]
                actual=conn.execute(text('SELECT question_row_id FROM m2_qg_v7_questions WHERE run_id=:r'),{'r':row['run_id']}).scalars().all() if row['run_id'] else []
                r['persisted_question_ids']=[str(q) for q in actual]
                if r.get('run_id') and not row['run_id']:r['persistence_error']='RUN_NOT_COMMITTED'
            planned=(plan or {}).get('requests',[])
            started={int(json.loads(p.read_text(encoding='utf-8'))['request_number']):json.loads(p.read_text(encoding='utf-8')) for p in folder.glob('*/started.json')}
            planned=[{**r,**({'started_at':started[r['request_number']]['started_at']} if r['request_number'] in started else {})} for r in planned]
            account=campaign_accounting(requested,held,results,planned,finished=bool(summary))
            return {'campaign_id':folder.name,'accounting':account,'status_basis':'OWNER_BOUND_CAMPAIGN_AND_COMMITTED_ROWS'}
        except (OSError,ValueError,KeyError,TypeError):continue
    return None
