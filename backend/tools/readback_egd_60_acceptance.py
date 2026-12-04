"""Read-only final persisted acceptance evidence for the authorized EGD cohort."""
import ast,json
from pathlib import Path
from sqlalchemy import create_engine,text
out=Path('var/egd_24_pool_20261204')
p=json.loads((out/'PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
tree=ast.parse(Path('var/e2e/pg18/synthetic_cohort_20261125.py').read_text(encoding='utf-8'))
dsn=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='OPERATOR_DSN' for t in n.targets))
engine=create_engine(dsn,hide_parameters=True)
with engine.connect() as c:
    result={'target':dict(c.execute(text('select current_database() as database,inet_server_port() as port')).mappings().one())}
    params={'c':p['campaign_id'],'r':p['release_id'],'a':p['assessment_id']}
    result['release']=dict(c.execute(text("select id,manifest_hash,policy_hash,source_class,policy_json#>>'{confirmed_pool_transitions,design,execution_mode}' as execution_mode from cq_manifest_releases where id=:r"),params).mappings().one())
    result['campaign']=dict(c.execute(text('select * from cq_campaigns where id=:c'),params).mappings().one())
    result['assignments']=c.scalar(text('select count(*) from cq_question_assignments where release_id=:r'),params)
    result['session_states']=[dict(r) for r in c.execute(text('select state,count(*),count(distinct respondent_user_id) as distinct_respondents from cq_sessions where campaign_id=:c group by state'),params).mappings()]
    for table in ('cq_presentations','cq_render_events','cq_answer_revisions','cq_effective_answers','cq_submission_receipts','cq_routing_decisions'):
        result[table]=c.scalar(text(f'select count(*) from {table} x join cq_sessions s on s.id=x.session_id where s.campaign_id=:c'),params)
    result['unique_verified_presentations']=c.scalar(text('select count(distinct (x.session_id,x.slot_id)) from cq_render_events x join cq_sessions s on s.id=x.session_id where s.campaign_id=:c'),params)
    result['effective_states']=[dict(r) for r in c.execute(text('select e.state,count(*) from cq_effective_answers e join cq_sessions s on s.id=e.session_id where s.campaign_id=:c group by e.state'),params).mappings()]
    result['cross_release_sessions']=c.scalar(text('select count(*) from cq_sessions where campaign_id=:c and release_id<>:r'),params)
    result['duplicate_completed_respondents']=c.scalar(text("select count(*) from (select respondent_user_id from cq_sessions where campaign_id=:c and state='SUBMITTED' group by respondent_user_id having count(*)>1) d"),params)
    result['non_test_accounts']=c.scalar(text("select count(*) from cq_sessions s join users u on u.user_id=s.respondent_user_id where s.campaign_id=:c and u.email not like '%@example.invalid'"),params)
    result['historical_campaign_sessions']=[dict(r) for r in c.execute(text('select c.id,c.release_id,count(s.id) as sessions from cq_campaigns c left join cq_sessions s on s.campaign_id=c.id where c.assessment_id=:a and c.id<>:c group by c.id,c.release_id'),params).mappings()]
(out/'FINAL_DATABASE_READBACK.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
print(json.dumps(result,default=str))
assert result['session_states']==[{'state':'SUBMITTED','count':60,'distinct_respondents':60}]
assert result['assignments']==24 and result['cq_submission_receipts']==60
assert result['unique_verified_presentations']==1380 and result['cq_effective_answers']==1440
assert next(x['count'] for x in result['effective_states'] if x['state']=='NOT_SHOWN')==60
assert result['release']['execution_mode']=='EGD_CS_READY_SET/1'
assert result['release']['source_class']=='SYNTHETIC_FIXTURE'
assert all(result[k]==0 for k in ('cross_release_sessions','duplicate_completed_respondents','non_test_accounts'))
(out/'FINAL_DATABASE_READBACK.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
print(json.dumps(result,default=str))
