"""Stage 2 projection of the owner's exact Restored V3 questionnaire.

No instrument activation, answer copying, property fixtures or database writes.
Evidence must be supplied by an authorized server adapter, never request JSON.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

HERE=Path(__file__).parent
DEFINITION=json.loads((HERE/'restored_v3_definition.json').read_text(encoding='utf-8'))
SOURCE_SHA=DEFINITION['source_sha256']
VERSION=DEFINITION['version_tag']

class RestoredV3Unavailable(ValueError):
    pass

def registered_questions():
    """Twelve definition records. Supporting details are not extra questions."""
    rows=[]
    for index,question in enumerate(DEFINITION['fixed']+DEFINITION['adaptive']+[DEFINITION['diagnostic']]):
        rows.append({'item_key':question['id'],'question_text':question['q'],
            'requiredness':'REQUIRED' if question['id'].startswith('F') else 'CONDITIONAL',
            'answer_kind':'MULTI' if question.get('multi') else 'SINGLE',
            'option_values':{'options':[{'code':v,'label':v} for v in question['opts']],
                'rules':{'restored_v3_source':SOURCE_SHA,**({'exclusive':['None yet']} if question['id']=='F5' else {})}},
            'allowed_states':['ANSWERED','NOT_PROVIDED'],'lifecycle':'ACTIVE','sort_order':index+1})
    assert len(rows)==12 and len({r['item_key'] for r in rows})==12
    return rows

def resolve(answers,details,budget,*,property_evidence,peer_evidence):
    """Run original eligibility, ranking, reasons, options and D1 unchanged.

    Missing measurements stay absent. A property/cohort read failure must be
    raised by the adapter rather than disguised as an empty measured cohort.
    """
    if not isinstance(property_evidence,dict) or not isinstance(peer_evidence,list):
        raise RestoredV3Unavailable('Authorized property/evidence projection is required.')
    if set(answers)-{q['item_key'] for q in registered_questions()}:
        raise ValueError('Answers contain a key outside the Restored V3 instrument.')
    node=shutil.which('node')
    if not node: raise RestoredV3Unavailable('Deterministic V3 rule runtime is unavailable.')
    payload={'property':property_evidence,'peers':peer_evidence,'answers':answers,
        'details':details,'budget':budget}
    # The stage-only entry point never constructs BCB, diagnosis, timestamps,
    # simulated coverage or illustrative survey items, including on empty drafts.
    try:
        result=subprocess.run([node,str(HERE/'restored_v3_stage2_engine.cjs')],
            input=json.dumps(payload,allow_nan=False),text=True,encoding='utf-8',
            capture_output=True,timeout=10,check=True)
        result=json.loads(result.stdout)
    except (ValueError,OSError,subprocess.SubprocessError):
        raise RestoredV3Unavailable('Deterministic V3 routing could not be evaluated.') from None
    definitions=registered_questions()
    complete=True
    for item in definitions[:5]:
        value=answers.get(item['item_key'])
        options=[o['code'] for o in item['option_values']['options']]
        valid=(isinstance(value,list) and bool(value) and len(value)==len(set(value))
            and all(v in options for v in value) and not ('None yet' in value and len(value)>1)) if item['answer_kind']=='MULTI' else value in options
        complete=complete and valid
    selected=result['selected'] if complete else []
    diagnostic=result['diagnostic'] if 'A3' in selected else None
    active=set(selected)|{f'F{i}' for i in range(1,6)}|({'D1'} if diagnostic else set())
    dynamic={q['id']:q for q in result['rules']}
    if diagnostic:dynamic['D1']=diagnostic
    rows=[]
    for raw in definitions:
        row=deepcopy(raw);key=row['item_key']
        row.update(applicable=key in active,effective_required=key in active,
            effective_options=[o['code'] for o in row['option_values']['options']],
            option_labels={o['code']:o['label'] for o in row['option_values']['options']})
        if key in dynamic:
            row['question_text']=dynamic[key]['q'];row['selection_reason']=dynamic[key]['why']
        rows.append(row)
    # Fixed first, then rank order; D1 follows A3 exactly as questions() specifies
    # (the original appends D1 after all selected adaptive questions).
    order={key:i for i,key in enumerate([f'F{i}' for i in range(1,6)]+selected+(['D1'] if diagnostic else []))}
    rows.sort(key=lambda q:order.get(q['item_key'],100+q['sort_order']))
    return {'source_sha256':SOURCE_SHA,'instrument_version':VERSION,'definition_count':12,
        'maximum_adaptive_questions':2,'fixed_complete':complete,'selected_adaptive':selected,
        'visible_question_count':len(active),'items':rows,'routing':result['rules'],
        'peer':result['peer'],'diagnostic':diagnostic}

def schema_digest():
    return hashlib.sha256(json.dumps(registered_questions()+supporting_definitions(),sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def supporting_definitions():
    def field(name,label,kind,values=None,**extra):
        return {'name':name,'label':label,'type':kind,**({'values':values} if values is not None else {}),**extra}
    fields=[field('products','Planned product categories','MULTI',DEFINITION['supporting_details']['products']),
        field('services','Planned service formats','MULTI',DEFINITION['supporting_details']['services']),
        field('features','Planned customer-facing features','MULTI',DEFINITION['supporting_details']['features']),
        field('occasion','Intended purchasing occasion','ENUM',['Breakfast','Meal break','Social visit','During a usual journey','Other occasion','Not decided']),
        field('exact','I have decided on a specific priced offer (optional)','ENUM',['YES','NO'],ui_checkbox=True),
        field('product','Product name','TEXT'),field('portion','Quantity / portion','TEXT'),
        field('price','Total price (RM)','TEXT'),field('fulfil','Service format','ENUM',['Dine-in','Takeaway','Delivery']),
        field('charges','Charge condition','ENUM',['All charges included','Additional charges not yet specified','Not decided'])]
    return [{'item_key':key,'question_text':title,'requiredness':'OPTIONAL','answer_kind':'COMPOSITE',
        'option_values':{'options':[],'rules':{'restored_v3_source':SOURCE_SHA,'supplementary':True},
            'value_schema':{'fields':fs}},'allowed_states':['ANSWERED','NOT_PROVIDED'],
        'lifecycle':'ACTIVE','sort_order':sort} for key,title,fs,sort in [
        ('V3_DETAILS','Supporting business details — optional context, not additional diagnostic questions',fields,13),
        ('V3_SETUP','Optional monthly rental limit',[field('budget','Monthly rental limit (RM)','AMOUNT_MYR')],14)]]

def project_registered(items,answers,evidence):
    values={k:v['value_json'] for k,v in answers.items() if v.get('answer_state')=='ANSWERED'}
    details=deepcopy(values.get('V3_DETAILS') or {})
    details['exact']=details.get('exact')=='YES'
    result=resolve({k:v for k,v in values.items() if k in {q['item_key'] for q in registered_questions()}},
        details,(values.get('V3_SETUP') or {}).get('budget',''),
        property_evidence=evidence['property'],peer_evidence=evidence['peers'])
    projections={q['item_key']:q for q in result['items']}
    output=[]
    for raw in items:
        key=raw['item_key'];row=deepcopy(raw)
        if key in projections:
            p=projections[key]
            for name in ['applicable','effective_required','effective_options','option_labels','question_text','selection_reason']:
                if name in p:row[name]=p[name]
            row=project_f2_encoding(row)
        elif key in {'V3_DETAILS','V3_SETUP'}:
            row.update(applicable=key=='V3_SETUP' or values.get('F2') not in {None,'Not decided'},effective_required=False)
            if key=='V3_DETAILS':
                fs=row['option_values']['value_schema']['fields']
                for f in fs:
                    if f['name']=='features' and 'Dine-in' not in details.get('services',[]):
                        f['values']=[v for v in f['values'] if v not in ['Comfortable seating','Workspace / Wi-Fi','Family-friendly facilities']]
                    if f['name']=='fulfil':f['values']=[v for v in details.get('services',[]) if v!='Not decided']
        else:raise RestoredV3Unavailable('Unexpected item in Restored V3 registration.')
        row['restored_v3_resolved']=True
        output.append(row)
    order={q['item_key']:i for i,q in enumerate(result['items'])}
    output.sort(key=lambda q:order.get(q['item_key'],100+q['sort_order']))
    return output,result


def project_f2_encoding(item):
    """Owner-authorized encoding projection; never rewrite frozen evidence.

    Effective options already come from the governing UTF-8 definition. Align
    the duplicate option metadata for the one identified historical F2 version.
    Fingerprint/pin verification continues to read the unchanged stored row.
    """
    if str(item.get('id'))!='129aac29-33be-518e-9435-37430f681249' or item.get('item_key')!='F2':
        return item
    wrong='Caf\u00c3\u00a9';right='Caf\u00e9'
    original=item.get('option_values') or {}
    if (original.get('rules') or {}).get('restored_v3_source')!=SOURCE_SHA:
        raise RestoredV3Unavailable('F2 encoding projection requires the exact registered source.')
    if right != next(q for q in registered_questions() if q['item_key']=='F2')['option_values']['options'][0]['code']:
        raise RestoredV3Unavailable('F2 governing option differs from the authorized encoding correction.')
    row=deepcopy(item);changed=False
    for option in row['option_values'].get('options',[]):
        for field in ('code','label'):
            if option.get(field)==wrong:option[field]=right;changed=True
    if changed:
        row['encoding_projection']={'version':'F2-UTF8-PROJECTION/1',
            'item_version_id':str(item['id']),'source_sha256':SOURCE_SHA,
            'stored_option_values_sha256':hashlib.sha256(json.dumps(original,sort_keys=True,
                separators=(',',':'),ensure_ascii=False).encode('utf-8')).hexdigest(),
            'stored_definition_unchanged':True,'correction':'Caf\u00c3\u00a9 -> Caf\u00e9'}
    return row
