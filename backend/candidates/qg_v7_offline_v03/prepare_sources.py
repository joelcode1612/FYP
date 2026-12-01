"""Reopen source documents; export source-only fixtures without DB/provider I/O."""
import ast
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
SEALED = BACKEND / 'src/sitewise/customer_contracts/reference/CUST_RECOVERY_20261027/CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json'
REGISTRY = BACKEND / 'src/sitewise/project1/data/q01_q13_explanation_registry.json'
HTML = Path(r'C:\Users\HP\Downloads\SiteWise_Adaptive_Assessment_V3_Restored.html')
CATALOGUE = BACKEND / 'var/llm_campaign/runs/r01-live-20261117T132434Z/models_catalogue_mimo-v2.6-flash_free.json'
RECEIPT = BACKEND / 'var/qg_v7_live/20261201T065224Z/receipt.json'
def load(p):
    return json.loads(p.read_text(encoding='utf-8'))
def write(name, value):
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
def fingerprint(p):
    return {'path': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
def main():
    source, registry = load(SEALED), load(REGISTRY)
    if fingerprint(SEALED)['sha256'] != registry['instrument_sha256']:
        raise SystemExit('BLOCKED_SEALED_SOURCE_HASH_DRIFT')
    html = HTML.read_text(encoding='utf-8')
    rows = re.search(r'const catalog=\[(.*?)\n\]\.map', html, re.S).group(1)
    objectives = []
    for row in re.findall(r'^\s*(\[.*\])[,]?$', rows, re.M):
        values = ast.literal_eval(row)
        objectives.append(dict(zip(('id', 'name', 'scope', 'definition', 'overlap', 'references', 'prerequisites', 'boundary'), values)))
    if len(objectives) != 13:
        raise SystemExit('BLOCKED_OBJECTIVE_SOURCE_EXTRACTION')
    write('measurement_definitions.json', {'version': 'qg-measurement-candidate-03',
        'source': fingerprint(HTML), 'approval': 'CANDIDATE_NOT_SCIENTIFICALLY_APPROVED',
        'objectives': objectives,
        'measurement_contract': {
            'O01': ['confirmed concept and location', 'stated visit interest; no demand/actual-visit inference'],
            'O02': ['named planned products', 'interest is distinct from comparative preference; comparison needs explicit alternatives'],
            'O03': ['named product', 'portion/quantity', 'price and currency', 'fulfilment mode', 'all taxes, fees, delivery and service charges explicitly known, including explicit zero'],
            'O04': ['only feasible fulfilment modes', 'single feasible mode is not a comparative preference'],
            'O05': ['defined customer-facing features', 'takeaway does not imply seating/workspace applicability'],
            'O06': ['compatible respondent classifier', 'interest measured for same respondent/concept/location', 'classification alone never sufficient'],
            'AO01': ['current authorization and source decision', 'defined alternatives and occasion', 'respondent alternative-use screen'],
            'AO02': ['current authorization and source decision', 'defined journey/location/offer', 'journey applicability screen before purchase-stop intention'],
            'AO03': ['current authorization and source decision', 'physical visits', 'neutral physical access options including none and cannot judge'],
        }, 'conditional': ['AO01', 'AO02', 'AO03'], 'backlog_not_eligible': ['AO04', 'AO05', 'AO06', 'AO07'],
        'common_rules': ['versioned population and reference period', 'valid shown denominator', 'non-substantive codes excluded from substantive denominator', 'not shown is not negative', 'preserve screen and conditional measurement obligations', 'potential is not approved coverage']})
    write('baseline.source_only.json', {
        'version': 'Q01-Q13-SOURCE-ONLY-03', 'source_class': 'SOURCE_ONLY_SEALED_CUSTOMER_CANDIDATE',
        'fielding_authorized': False, 'report_publication_authorized': False,
        'source': fingerprint(SEALED), 'registry_source': fingerprint(REGISTRY),
        'status': source['status'], 'questions': source['items'],
        'applicability': {q['id']: {k: q[k] for k in ('show_rule', 'eligibility_effect', 'stimulus_dependency', 'stimulus_required', 'gate_dependencies', 'refusal_route') if k in q} for q in source['items']},
        'routing_source': source['routing_model'], 'screening_source': source['screening_architecture_decision'],
        'authority_conflicts': registry['conflicts'],
        'authority_conflict_counts': {'registered':len(registry['conflicts']),
            'source_recorded_resolved':sum(c['resolution'].startswith('RESOLVED') for c in registry['conflicts']),
            'not_recorded_resolved':sum(not c['resolution'].startswith('RESOLVED') for c in registry['conflicts'])},
        'instrument_gates': registry['instrument_gates'], 'objective_mappings_source_only': registry['objectives'],
        'note': 'Original items copied exactly, including stems/codes/types and unresolved source semantics; no M2V2 items. No authority conflict resolved by extraction.'})
    catalogue = load(CATALOGUE)
    models = [m for m in catalogue['data'] if m['id'].startswith(('mimo-', 'deepseek-'))]
    receipt = load(RECEIPT)
    write('provider_evidence.json', {'catalogue': fingerprint(CATALOGUE), 'captured_models': models,
        'historical_receipt': fingerprint(RECEIPT),
        'prior_execution': receipt['execution'],
        'selected_model': 'deepseek-v4.1-flash-1017', 'provider': 'tokenharbor',
        'availability': 'CAPTURED_CATALOGUE_ONLY_CURRENT_AVAILABILITY_UNVERIFIED',
        'selection_reason': 'USER_EXPLICIT selected exact DeepSeek ID for the one actual execution. Previous truncation remains unresolved; no success recommendation inferred. MiMo catalogue availability remains historical evidence only.',
        'diagnosis': 'Provider reported finish_reason=length and completion_tokens=12000 but partial_chars=994. No reasoning-token detail in saved metadata; token allocation/cause unknown. Increasing ceiling alone is not justified.',
        'recommend_deepseek_repeat': False})
    print('Reopened sealed source and Restored V3 HTML; wrote 3 source-only fixtures.')
if __name__ == '__main__':
    main()
