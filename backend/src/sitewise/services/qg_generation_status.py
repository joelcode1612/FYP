"""Read-only reconciliation of consumed attempts with immutable generation runs."""
from datetime import datetime,timezone
from sqlalchemy import text
from sitewise.project1.contracts import WorkflowHeld
from sitewise.services.qg_v7_generation import _bind

IMPLEMENTATION = 'QG-RECONCILIATION-UNKNOWN-OUTCOME/6'


def runtime_implementation():
    """Non-sensitive evidence from the loaded implementation, not file timestamps."""
    from sitewise.services.qg_recovery import Budget, MAX_RECOVERY_ROUNDS
    from sitewise.services.legacy_qg_generation import generate
    return {'generation_status': IMPLEMENTATION,
            'active_generator': generate.__module__ + '.' + generate.__name__,
            'maximum_recovery_rounds': MAX_RECOVERY_ROUNDS,
            'cumulative_scope_ceiling_policy':'EXECUTABLE_REQUESTS_TIMES_ONE_PLUS_MAX_RECOVERY_ROUNDS',
            'unknown_outcome_guard_loaded': 'unknown' in read.__code__.co_varnames
                and 'classify' in read.__code__.co_names,
            'budget_reservations_loaded': callable(getattr(Budget, 'reserve', None))
                and callable(getattr(Budget, 'reconcile', None))}


def recorded_dispatch_accounting(rows):
    """Reconstruct reservations from durable rows, not historical success counters."""
    unique = {str(r['authorization_id']): r for r in rows}
    usage_totals = dict(prompt_tokens=0, completion_tokens=0, total_tokens=0)
    consumed = attempted = missing_usage = unknown_output = output_reserved = 0
    for row in unique.values():
        execution = row.get('execution') or {}
        consumed += row.get('consumed_at') is not None
        did_attempt = execution.get('dispatch_attempted') is True
        attempted += did_attempt
        usage = execution.get('usage') or {}
        known = {k:v for k,v in usage.items() if k in usage_totals and type(v) is int and v >= 0}
        for key, value in known.items(): usage_totals[key] += value
        missing_usage += did_attempt and not known
        actual = known.get('completion_tokens')
        ceiling = execution.get('max_tokens')
        if actual is not None: output_reserved += actual
        elif type(ceiling) is int and ceiling >= 0: output_reserved += ceiling
        else: unknown_output += 1
    return {'scope':'ALL_OWNER_REVISION_CONTEXT_AUTHORIZATIONS',
            'reserved_dispatches':len(unique), 'consumed_reservations':consumed,
            'confirmed_attempted_dispatches':attempted,
            'attempted_dispatches_without_usage':missing_usage,
            'known_usage':usage_totals, 'known_or_reserved_output_tokens':output_reserved,
            'reservations_without_known_output_ceiling':unknown_output,
            'usage_complete':missing_usage==0 and unknown_output==0,
            'remaining_dispatch_authority':None,
            'authority_note':'Reservation counts do not grant another campaign or refund failed attempts.'}


def read(engine,*,actor_id,assessment_id,confirmation_id,context_id):
    with engine.connect() as c:
        _bind(c,actor_id)
        owner=c.execute(text('SELECT 1 FROM m2_assessments WHERE id=:a AND owner_user_id=:u'),
            {'a':str(assessment_id),'u':str(actor_id)}).scalar()
        if not owner:raise WorkflowHeld('QG_V7_ASSESSMENT_NOT_FOUND')
        all_rows=c.execute(text('''SELECT a.authorization_id,a.objective_id,a.issued_at,a.consumed_at,
            r.receipt_json->'execution' AS execution,
            g.granted_at=(SELECT max(granted_at) FROM m2_qg_v7_execution_consents
              WHERE assessment_id=:a AND owner_user_id=:u AND confirmation_id=:cf AND context_id=:ctx) AS is_latest,
            r.run_id,r.receipt_json->>'validation_result' result,r.receipt_json->>'reason' reason,
            (SELECT count(*) FROM m2_qg_v7_questions q WHERE q.run_id=r.run_id) question_count
            FROM m2_qg_authorizations a JOIN m2_qg_v7_execution_consents g ON g.consent_id=a.v7_consent_id
            LEFT JOIN m2_qg_v7_runs r ON r.qg_authorization_id=a.authorization_id
            WHERE a.assessment_id=:a AND a.issued_by=:u AND a.confirmation_id=:cf AND a.context_id=:ctx
            ORDER BY a.issued_at,a.authorization_id'''),
            {'a':str(assessment_id),'u':str(actor_id),'cf':str(confirmation_id),'ctx':str(context_id)}).mappings().all()
        from sitewise.services.qg_recovery import classify, RECONCILE_FIRST
        rows=[r for r in all_rows if not r['run_id'] or r.get('is_latest', True)
              or classify('PROVIDER_EXECUTION_FAILED',r['reason'])['disposition']==RECONCILE_FIRST]
        pending=[r for r in rows if not r['run_id']]
        unknown=[r for r in rows if r['run_id'] and classify(
            'PROVIDER_EXECUTION_FAILED', r['reason'])['disposition']==RECONCILE_FIRST]
        acknowledged=set()
        active_acknowledgement=None
        grants=c.execute(text('''SELECT consent_block,consent_digest FROM public.m2_qg_v7_execution_consents
            WHERE owner_user_id=:u AND assessment_id=:a AND confirmation_id=:cf AND context_id=:ctx
            AND revoked_at IS NULL ORDER BY granted_at DESC'''),
            {'u':str(actor_id),'a':str(assessment_id),'cf':str(confirmation_id),'ctx':str(context_id)}).mappings().all()
        from sitewise.project1.ai_processing_consent import consent_digest
        for grant in grants:
            block=grant.get('consent_block') or {}
            ack=block.get('recovery_acknowledgement') or {}
            if (block.get('granted_by')==str(actor_id) and block.get('granted') is True
                and grant.get('consent_digest')==consent_digest(block)
                and ack.get('decision')=='ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY'
                and ack.get('owner_user_id')==str(actor_id) and ack.get('assessment_id')==str(assessment_id)
                and ack.get('confirmation_id')==str(confirmation_id) and ack.get('context_id')==str(context_id)):
                acknowledged.update(ack.get('authorization_ids') or [])
                if active_acknowledgement is None:active_acknowledgement=ack
        # An approved, guarded revalidation resolves captured content without
        # rewriting the original unknown receipt or claiming known billing.
        recovered=set()
        from sitewise.services.live_question_revision import adopted as revisions_adopted
        if revisions_adopted(c):
            recovered={str(value) for value in c.execute(text('''
                SELECT r.qg_authorization_id FROM public.m2_qg_live_question_revisions l
                JOIN public.m2_qg_v7_questions q ON q.question_row_id=l.child_question_id
                JOIN public.m2_qg_v7_runs r ON r.run_id=q.run_id
                WHERE l.assessment_id=:a AND l.owner_user_id=:u
                  AND l.correction_kind='CAPTURED_REVALIDATION'
                  AND q.state='APPROVED' AND q.confirmation_id=:cf
                  AND r.context_id=:ctx AND l.validation_json->>'result'='VALID'
            '''),{'a':str(assessment_id),'u':str(actor_id),'cf':str(confirmation_id),
                  'ctx':str(context_id)}).scalars()}
        blocking_unknown=[r for r in unknown if str(r['authorization_id']) not in acknowledged|recovered]
        status='NOT_STARTED'
        if blocking_unknown:
            status='UNKNOWN'
        elif pending:
            age=max((datetime.now(timezone.utc)-r['issued_at']).total_seconds() for r in pending)
            status='GENERATING' if age<120 else 'UNKNOWN'
        elif unknown and len(acknowledged)>=len(unknown):status='ACKNOWLEDGED_UNAVAILABLE_OUTPUTS'
        elif rows:status='COMPLETED_WITH_ERRORS' if any(r['result']!='VALID' for r in rows) else 'COMPLETED'
        result={'status':status,'unresolved':bool(pending or blocking_unknown),'reserved_attempts':len(rows),
            'implementation':IMPLEMENTATION,
            # Named ids, not only counts. A recovery acknowledgement has to state
            # exactly which dispatches it abandons, so the caller must be able to
            # read that scope instead of reconstructing it from ``attempts``
            # (which also contains already-acknowledged and revalidated rows).
            'pending_authorization_ids':sorted(str(r['authorization_id']) for r in pending),
            'blocking_unknown_authorization_ids':sorted(str(r['authorization_id']) for r in blocking_unknown),
            'dispatch_accounting':recorded_dispatch_accounting(all_rows),
            'active_recovery_acknowledgement':active_acknowledgement,
            'unknown_provider_outcomes':len(unknown),
            'acknowledged_unavailable_outputs':sum(str(r['authorization_id']) in acknowledged for r in unknown),
            'revalidated_captured_outputs':sum(str(r['authorization_id']) in recovered for r in unknown),
            'blocking_unknown_provider_outcomes':len(blocking_unknown),
            'processing_confirmed':False,'status_basis':'RESERVATIONS_AND_PERSISTED_TERMINAL_RUNS',
            'persisted_questions':sum(r['question_count'] for r in rows),
            'attempts':[{k:str(v) if k in ('authorization_id','run_id','issued_at','consumed_at') and v is not None else v
                         for k,v in r.items()} for r in rows],
            'automatic_retry_allowed':False}
        # One cumulative, backend-owned scope across the initial campaign,
        # automatic recovery rounds and manual recovery campaigns. This is the
        # authority for the dashboard's requested/saved/outstanding counts and
        # for the retry scope; the per-campaign report above remains the receipt
        # for the currently tracked execution.
        from sitewise.services.qg_generation_scope import read as read_scope
        scope=read_scope(c,actor_id=actor_id,assessment_id=assessment_id,
            confirmation_id=confirmation_id,context_id=context_id,rows=all_rows,
            acknowledged_authorizations=acknowledged)
        if scope:result['generation_scope']=scope
        # ``persisted_questions`` above is a *per-execution* measurement: it sums
        # only the attempts this receipt tracks (the latest consent grant), which
        # is what the approved counting policy calls "newly saved questions".
        # It is not the size of the active generation, and reading it as one made
        # Stage 4 show 5 questions for an assessment holding 11.
        #
        # So the active count is reported separately, and the basis is named so
        # the two can never be confused again:
        #
        # * with campaign artifacts, the cumulative scope already proved which
        #   question ids the active generation persisted — that is authoritative;
        # * without them the scope is *unknown*, not empty, so the count falls
        #   back to what the persisted binding proves: every question any
        #   owner-issued authorization for this confirmation/context saved.
        #   Nothing is invented, and the label says the generation is unproven
        #   rather than silently treating every historical row as current.
        if scope:
            result['active_question_count']=len(scope.get('persisted_question_ids') or [])
            result['question_count_basis']='ACTIVE_GENERATION_SCOPE'
        else:
            result['active_question_count']=sum(int(r['question_count'] or 0)
                                                for r in all_rows)
            result['question_count_basis']='PERSISTED_PROVENANCE_NO_CAMPAIGN_ARTIFACTS'
        campaign=_campaign(c,assessment_id,actor_id,confirmation_id,context_id,rows)
        if campaign:
            result.update(campaign)
            account=campaign['accounting']
            result['automatic_recovery_rounds']=campaign.get('maximum_recovery_rounds',account.get('maximum_recovery_rounds',0))
            result['recovery_rounds_used']=campaign.get('recovery_rounds_used',account.get('recovery_rounds_used',0))
            result['yield']=campaign.get('yield') or account.get('yield')
            if account['terminal_executable']==account['planned_executable'] and not result['unresolved'] and status!='ACKNOWLEDGED_UNAVAILABLE_OUTPUTS':
                result['status']='COMPLETED_WITH_ERRORS' if account['shortfall'] else 'COMPLETED'
        return result


def _campaign(conn,assessment_id,actor_id,confirmation_id,context_id,rows):
    """Artifacts supply plan dimensions; owner-bound DB rows prove saved IDs.

    A campaign can span several rounds. Each round numbers its requests from 1,
    so the accounting is computed per round and then merged: keying one pass by
    request number across rounds would silently collapse round 1 slot 1 onto
    round 0 slot 1 and report a shortfall that does not exist.
    """
    import json
    from pathlib import Path
    from sitewise.services.legacy_qg_generation import campaign_accounting, campaign_totals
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
            by_round={}
            for r in results:by_round.setdefault(int(r.get('round',0)),[]).append(r)
            plan_by_round={}
            for r in planned:plan_by_round.setdefault(int(r.get('round',0)),[]).append(r)
            round_reports=[]
            for index in sorted(set(by_round)|set(plan_by_round)|{0}):
                res=by_round.get(index,[]);rows_in=plan_by_round.get(index,[])
                res=[{**r,**({'started_at':started[r['request_number']]['started_at']}
                             if index==0 and r['request_number'] in started else {})} for r in res]
                count=len(rows_in) or len(res)
                round_reports.append({'round':index,
                    'label':('Initial' if index==0 else f'Recovery {index}'),
                    'dispatched':sum(1 for r in res if r.get('cloud_attempted')),
                    'accounting':campaign_accounting(count,held if index==0 else [],res,rows_in,
                                                     finished=bool(summary))})
            totals=campaign_totals(requested,round_reports,held)
            # Keep each round's own terminal evidence. The activity panel must
            # not infer success from the presence of a round, and a retry must
            # still see the server's recoverable verdicts after a browser
            # refresh. This carries the campaign's existing fields through the
            # status read; it does not recompute or change any verdict.
            totals['rounds']=[{'round':r['round'],'label':r['label'],'dispatched':r['dispatched'],
                               'persisted':r['accounting']['persisted_count'],
                               'requested':r['accounting']['requested_count'],
                               'held':len(r.get('held') or []),
                               'verdicts':r.get('verdicts') or [],
                               'outcome_counts':r['accounting']['outcome_counts'],
                               'stopped_because':r.get('stopped_because'),
                               'detail':r.get('detail'),
                               'refused_because':r.get('refused_because'),
                               'remaining_after':r.get('remaining_after') or {}}
                              for r in round_reports]
            totals['maximum_recovery_rounds']=(summary or {}).get('maximum_recovery_rounds',0)
            totals['recovery_rounds_used']=max(0,len(round_reports)-1)
            totals['yield']=(summary or {}).get('yield')
            return {'campaign_id':folder.name,'accounting':totals,
                    'status_basis':'OWNER_BOUND_CAMPAIGN_AND_COMMITTED_ROWS'}
        except (OSError,ValueError,KeyError,TypeError):continue
    return None
