"""Export inspectable schemas/prompt and synthetic examples; no model calls."""
import json
from pathlib import Path

from sitewise.project1.qg_v7 import Input, Output, PROMPT_KEY
from sitewise.project1.prompts import PROMPTS, QG_PRODUCTION_PROMPT_KEY, QG_PRODUCTION_PROMPT_KEY_DEFAULT
from test_qg_v7 import fixture, draft, evaluate

root = Path(__file__).resolve().parent
raw, output = fixture()
output['generated_questions'] = [draft(), draft('TMP_B', 'Synthetic service preference?', 'Service preference')]
receipt = evaluate(raw, output)
for name, body in [('input.schema.json', Input.model_json_schema()), ('output.schema.json', Output.model_json_schema()),
                   ('synthetic.input.json', raw), ('synthetic.output.json', output), ('synthetic.receipt.json', receipt),
                   ('prompt.manifest.json', {'key':PROMPT_KEY,'version':PROMPTS[PROMPT_KEY].version,
                    'fingerprint':PROMPTS[PROMPT_KEY].fingerprint,'default_key':QG_PRODUCTION_PROMPT_KEY_DEFAULT,
                    'effective_key_in_export_process_only':QG_PRODUCTION_PROMPT_KEY,'live_process_key':'NOT_VERIFIED'})]:
    (root / name).write_text(json.dumps(body, indent=2, ensure_ascii=False), encoding='utf-8')
(root / 'QG_V7_DRAFT_02.txt').write_text(PROMPTS[PROMPT_KEY].role + '\n\n' + PROMPTS[PROMPT_KEY].instruction, encoding='utf-8')
bank = json.loads((root.parents[1] / 'src/sitewise/cq_successor/data/governed_q01_q13_preview.json').read_text())
(root / 'fixed_catalogue_evidence.json').write_text(json.dumps(bank, indent=2, ensure_ascii=False), encoding='utf-8')
print('Exported schemas, candidate prompt, synthetic examples and preview-only fixed catalogue evidence.')
