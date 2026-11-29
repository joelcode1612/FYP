"""Print the M2V2 item surface the deterministic catalogue reasons about."""
import json
from pathlib import Path

d = json.loads(Path('src/sitewise/instruments/m2v2_20261122/definition.json').read_text('utf-8'))
for it in d['items']:
    ov = it.get('option_values') or {}
    opts = ov.get('options') or []
    codes = [o['code'] for o in opts if isinstance(o, dict) and 'code' in o]
    fields = ov.get('fields')
    print(f"{it['item_key']:9} {it['answer_kind']:12} {codes}")
    if fields:
        print(f"{'':9} fields: {json.dumps(fields)[:300]}")
