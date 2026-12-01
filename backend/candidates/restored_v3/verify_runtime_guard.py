"""Actual development runtime principal and real DB; no fixture writes.

Legacy refusal is an expected guard, not positive V3 workflow acceptance.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID,uuid4

if '--runtime' in sys.argv:
    sys.path.insert(0,str(Path(__file__).parents[2]/'tools'))
    import serve_profile
    serve_profile.load_environment(serve_profile.PROFILE_DIR/'app_pg18.env')
    from sitewise.db.m2_session import m2_session_for
    from sitewise.services.restored_v3_review import RestoredV3Review,ReviewRefused
    fixture=json.load(sys.stdin)
    aid,owner=UUID(fixture['assessment_id']),UUID(fixture['owner_id'])
    with m2_session_for(owner) as session:
        service=RestoredV3Review(session)
        review=service.read(aid,owner)
        assert review['status']=='HELD' and review['code']=='RESTORED_V3_INSTRUMENT_REQUIRED'
        try:
            service.decide(aid,owner,'BP03',{'decision':'APPROVED'})
        except ReviewRefused as refused:
            assert refused.code=='RESTORED_V3_INSTRUMENT_REQUIRED'
        else: raise AssertionError('Legacy approval was not refused')
        prep=service.qg_preparation(aid,owner)
        assert prep['approved_justifications']==[] and not prep['qg_execution_authorized']
    with m2_session_for(uuid4()) as session:
        try:RestoredV3Review(session).read(aid,uuid4())
        except ReviewRefused as refused:assert refused.status==404
        else:raise AssertionError('Cross-owner read was not refused')
    print(json.dumps({'status':'PASS','checks':['legacy V3 projection held','legacy approval refused','QG preparation has no invented approvals','cross-owner read refused'],
        'scope':'Actual runtime database principal and real legacy assessment; no positive V3 review or browser persistence claim.'},indent=2))
else:
    from sqlalchemy import create_engine,text
    from database_preflight import target
    with create_engine(target()).connect() as c:
        row=c.execute(text('SELECT id,owner_user_id FROM public.m2_assessments LIMIT 1')).one()
        fixture={'assessment_id':str(row.id),'owner_id':str(row.owner_user_id)}
    result=subprocess.run([sys.executable,__file__,'--runtime'],input=json.dumps(fixture),capture_output=True,text=True,encoding='utf-8',check=True,timeout=60)
    (Path(__file__).parent/'RUNTIME_GUARD_RESULTS.json').write_text(result.stdout,encoding='utf-8')
    print(result.stdout)
