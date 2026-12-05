"""Drive existing persisted nonhuman cases; no cloud calls or fixture release creation.

Requires a reviewed, exact-release plan for all five behaviours. Without --execute
only validates the plan. Does not bypass case grants or change research authority.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/src'))
BEHAVIOURS = {'screen_out', 'conditional_branch', 'question_skip', 'early_completion', 'normal_completion'}
OPERATIONS = {'read','history','consent','expose','present','rendered','answer','submit','pause','resume'}
MAX_DISTINCT_QUESTIONS = 15


def validate_plan(plan):
    if plan.get('origin') != 'SYNTHETIC_TEST' or plan.get('real_reportable') is not False:
        raise ValueError('SYNTHETIC_PROVENANCE_REQUIRED')
    for name in ('actor_id','run_id','release_id'):
        UUID(plan[name])
    if not isinstance(plan.get('manifest_hash'), str) or not re.fullmatch(r'[a-f0-9]{64}',plan['manifest_hash']):
        raise ValueError('EXACT_MANIFEST_HASH_REQUIRED')
    cases = plan.get('cases', [])
    if {c['behaviour'] for c in cases} != BEHAVIOURS:
        raise ValueError('ALL_FIVE_BEHAVIOURS_REQUIRED')
    if len(cases) != len(BEHAVIOURS):
        raise ValueError('ONE_INDEPENDENT_CASE_PER_BEHAVIOUR_REQUIRED')
    if len({c['session_id'] for c in cases}) != len(cases):
        raise ValueError('INDEPENDENT_PERSISTED_CASES_REQUIRED')
    for case in cases:
        UUID(case['session_id'])
        if (not case.get('steps') or not case.get('expected_final')
            or type(case.get('expected_history_min')) is not int or case['expected_history_min'] < 1):
            raise ValueError('ACTUAL_PATH_AND_PERSISTENCE_EXPECTATIONS_REQUIRED')
        for step in case['steps']:
            if step.get('operation') not in OPERATIONS or not step.get('expect'):
                raise ValueError('SUPPORTED_OPERATION_AND_ASSERTIONS_REQUIRED')
    return plan


def expect(actual, expected):
    for path, value in expected.items():
        observed = actual
        for key in path.split('.'):
            observed = observed[int(key)] if isinstance(observed,list) else observed[key]
        if observed != value:
            raise AssertionError(f'{path}: expected {value!r}; observed {observed!r}')


def execute(plan, service):
    actor, run = UUID(plan['actor_id']), UUID(plan['run_id'])
    available = {str(c['session_id']) for c in service.cases(actor,run)['cases']}
    if not {c['session_id'] for c in plan['cases']} <= available:
        raise ValueError('EXISTING_AUTHORIZED_CASES_REQUIRED')
    results=[]
    for case in plan['cases']:
        sid=UUID(case['session_id'])
        current=service.execute(actor,run,sid,'read')
        if str(current['release_id']) != plan['release_id'] or current['manifest_hash'] != plan['manifest_hash']:
            raise ValueError('EXACT_RELEASE_BINDING_REQUIRED')
        trace=[]
        presented=set()
        for step in case['steps']:
            operation=step['operation']
            body=dict(step.get('body',{}))
            if operation not in ('read','history'):
                body.update(revision=current['revision'], manifest_hash=plan['manifest_hash'])
                if operation in ('answer','submit','consent','pause','resume'):
                    body.setdefault('request_id',uuid4())
                if operation in ('answer','rendered'):
                    body.setdefault('display_id',current['presentation']['display_id'])
            result=service.execute(actor,run,sid,operation,**body)
            expect(result,step['expect'])
            if operation=='present':
                presented.add(result['presentation']['question_id'])
                if len(presented)>MAX_DISTINCT_QUESTIONS:
                    raise AssertionError('MAXIMUM_15_DISTINCT_QUESTIONS_EXCEEDED')
            trace.append({'operation':operation,'result':result})
            if result.get('contract_version')=='cq-session/1':current=result
        restored=service.execute(actor,run,sid,'read')
        expect(restored,case['expected_final'])
        # Reopen via a fresh service/store on every execute; history proves writes.
        history=service.execute(actor,run,sid,'history')
        if len(history['answers']) < case['expected_history_min']:
            raise AssertionError('PERSISTED_ANSWER_HISTORY_MISSING')
        if len({answer['slot_id'] for answer in history['answers']})>MAX_DISTINCT_QUESTIONS:
            raise AssertionError('MAXIMUM_15_DISTINCT_ANSWERED_QUESTIONS_EXCEEDED')
        replayed=service.execute(actor,run,sid,'read')
        for field in ('revision','next_slot_id','can_submit','status'):
            if replayed.get(field)!=restored.get(field):raise AssertionError('PERSISTED_REPLAY_DRIFT:'+field)
        results.append({'behaviour':case['behaviour'],'session_id':str(sid),
                        'trace':trace,'restored':restored,'history':history,
                        'distinct_presented_questions':len(presented),
                        'maximum_distinct_questions':MAX_DISTINCT_QUESTIONS,'passed':True})
    return {'origin':'SYNTHETIC_TEST','real_reportable':False,'cloud_calls':0,
            'acceptance_status':'IMPLEMENTATION_VERIFIED','owner_accepted':False,'cases':results}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan',type=Path)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    plan=validate_plan(json.loads(args.plan.read_text(encoding='utf-8')))
    if not args.execute:
        result={'status':'PLAN_VALIDATED_NOT_EXECUTED','cloud_calls':0,'synthetic_writes':0}
    else:
        from dotenv import load_dotenv
        load_dotenv(ROOT/'backend/.env')
        from sitewise.core.config import settings
        from sitewise.db.targets import verified_research_url
        from sqlalchemy import create_engine
        from sitewise.services.synthetic_execution_service import SyntheticExecutionService
        raw=settings.ee01_database_url.get_secret_value()
        verified_research_url(raw)
        result=execute(plan,SyntheticExecutionService(create_engine(raw,hide_parameters=True)))
    args.output.write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
