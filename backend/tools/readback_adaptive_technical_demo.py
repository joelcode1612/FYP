"""Read-only exact-release audit and comparison of persisted demonstration."""
import json
from sqlalchemy import text
from adaptive_delivery_preflight import ROOT
from prepare_adaptive_technical_demo import OUT, RUN, AID, CID, IDS, DEFINITIONS
from sitewise.db.m2_session import get_m2_engine
from sitewise.domain.customer_questionnaire import digest
from sitewise.services.dynamic_cq_release import verify


def readback():
    plan=json.loads((OUT/'PERSISTED_DEMO_REGISTRATION.json').read_text())
    with get_m2_engine().connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))
        assert c.execute(text('SELECT current_database(),inet_server_port()')).one()==('Final_Location_Analysis',5432)
        release=dict(c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),{'r':plan['release_id']}).mappings().one())
        assert release['manifest_json']==plan['manifest'] and release['policy_json']==plan['policy']
        assert digest(release['manifest_json'])==release['manifest_hash'] and digest(release['policy_json'])==release['policy_hash']
        verify(release['manifest_json'],release['policy_json'])
        assignments=[dict(x) for x in c.execute(text('SELECT * FROM cq_question_assignments WHERE release_id=:r ORDER BY slot_id'),{'r':plan['release_id']}).mappings()]
        assert len(assignments)==6
        byid={q['id']:q for q in plan['manifest']['questions']}
        for a in assignments:
            assert a['question_version']==byid[a['question_id']]['version'] and a['content_hash']==digest(byid[a['question_id']])
        sessions=[]
        for case in plan['cases']:
            sid=case['session_id']
            s=dict(c.execute(text('SELECT * FROM cq_sessions WHERE id=:s'),{'s':sid}).mappings().one())
            data={'case':case,'session':s}
            for name,table in [('answers','cq_answer_revisions'),('effective','cq_effective_answers'),
                               ('presentations','cq_presentations'),('renders','cq_render_events'),
                               ('receipts','cq_submission_receipts'),('decisions','cq_routing_decisions'),
                               ('execution_events','cq_synthetic_execution_events')]:
                data[name]=[dict(x) for x in c.execute(text('SELECT * FROM '+table+' WHERE session_id=:s'),{'s':sid}).mappings()]
            for receipt in data['receipts']:
                payload=dict(receipt['payload_json'])
                assert payload.pop('receipt_hash')==receipt['receipt_hash']==digest(payload)
            data['counts']={k:len(data[k]) for k in ('answers','effective','presentations','renders','receipts','decisions','execution_events')}
            if case['profile']=='DEVELOPER_MANUAL_RESERVED':
                assert s['revision']==0 and not s['consented'] and not data['answers']
            else:
                expected=case['profile']!='NONRESPONSE'
                assert (s['state']=='SUBMITTED')==expected
                assert len(data['receipts'])==(1 if expected else 0)
            sessions.append(data)
        original=c.execute(text('SELECT manifest_hash FROM cq_manifest_releases WHERE id=:r'),{'r':'889cb1ae-4628-5365-b968-6db9aa35f96d'}).scalar_one()
        assert original=='13529c91a64fb63c18dc9fca90871017c87bb490af5bf20f8e6a8c26ffc0e85a'
        c.rollback()
    result={'source':'READ_ONLY_DATABASE_READBACK','release_id':plan['release_id'],'run_id':str(RUN),
            'manifest_hash':release['manifest_hash'],'assignments':assignments,'sessions':sessions,
            'original_kota_manifest_unchanged':True,'policy':plan['policy'],'cloud_requests':0}
    (OUT/'DATABASE_READBACK.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    print(json.dumps({'release_id':plan['release_id'],'sessions':[{'profile':s['case']['profile'],**s['counts']} for s in sessions]},indent=2))
    return result


if __name__=='__main__':readback()
