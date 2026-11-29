from pathlib import Path

p = Path('src/sitewise/project1/model_assisted.py')
s = p.read_text(encoding='utf-8')

def sub(text, old, new, label):
    n = text.count(old)
    if n != 1:
        raise SystemExit(f'{label}: expected 1 occurrence, found {n}')
    return text.replace(old, new)

s = sub(s, 'from typing import Callable\nfrom uuid import UUID\n',
        'import hashlib\nfrom typing import Callable\nfrom uuid import UUID\n',
        'hashlib import')
s = sub(s, 'from sitewise.project1.contracts import WorkflowHeld, no_authority',
        'from sitewise.project1.contracts import WorkflowHeld, canonical, no_authority',
        'canonical import')

block = Path('var/bdj_a/_deterministic_block.py').read_text(encoding='utf-8')
marker = '\ndef run_deterministic('
if marker in s:
    raise SystemExit('run_deterministic already present; refusing to duplicate')

s = s.rstrip('\n') + '\n\n\n' + block.rstrip('\n') + '\n'
p.write_text(s, encoding='utf-8')
print('patched model_assisted.py, now', len(s.splitlines()), 'lines')
