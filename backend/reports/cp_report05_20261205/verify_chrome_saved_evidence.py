"""Compare captured Chrome DOM with existing saved EE01 specs; no network or DB."""
import json
import re
from pathlib import Path

root = Path(__file__).parent
dom = (root / 'CHROME_RENDERED_REPORT_DOM_20261206.txt').read_text(encoding='utf-8')
charts = json.loads((root / 'CURRENT_EE01_CHARTS.json').read_text(encoding='utf-8'))
parts = re.split(r'  - generic: Question (\d+)\n', dom)
cards = {int(parts[i]): parts[i+1] for i in range(1, len(parts), 2)}
results = []
for n, saved in enumerate(charts, 1):
    spec = saved['spec']
    card = cards[n]
    funnel = spec['measurement']
    denominator = 'Q {Q} · S {S} · A {A} · V {V}'.format(**funnel)
    options = []
    for option in spec['options']:
        label = option['label']
        pct = option['percentage'].rstrip('0').rstrip('.') if '.' in option['percentage'] else option['percentage']
        row = f"{label} {'— ' if spec['response_kind'] == 'ORDINAL' else ''}{option['count']} {pct}%"
        options.append(dict(option, chrome_row_matches=row in card))
    results.append({'number': n, 'question_id': spec['question_id'], 'denominator': funnel,
                    'binding_matches': spec['question_id'] in card and spec['question_version'] in card,
                    'denominator_matches': denominator in card, 'options': options,
                    'pass': denominator in card and all(o['chrome_row_matches'] for o in options)})
out = {'source': 'Actual Chrome rendered DOM compared with existing CURRENT_EE01_CHARTS.json; no fresh DB read',
       'all_11_pass': len(results) == 11 and all(x['pass'] for x in results), 'questions': results}
(root / 'CHROME_EE01_VALUE_COMPARISON_20261206.json').write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding='utf-8')
print(json.dumps({'charts':len(results), 'all_pass':out['all_11_pass'], 'failed':[x['number'] for x in results if not x['pass']]}))
