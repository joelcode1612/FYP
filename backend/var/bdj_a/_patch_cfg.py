from pathlib import Path
p = Path('src/sitewise/core/config.py')
s = p.read_text(encoding='utf-8')
old = '''    project1_rules_m2v2_version: str = ""
    project1_rules_m2v2_sha256: str = ""
    project1_rules_m2v2_adoption_receipt: str = ""
'''
new = old + '''
    # The deterministic catalogue (expanded Approach A). Pinned separately from
    # the M2V2 model-facing trio above: a deterministic evaluation is a different
    # mechanism, so adopting it must not silently change which artefact a
    # RULES_V1 run loads, and a stored finding must be attributable to one set of
    # pins or the other. Empty by default -- an unset pin is simply not adopted.
    project1_rules_m2v2_a_version: str = ""
    project1_rules_m2v2_a_sha256: str = ""
    project1_rules_m2v2_a_adoption_receipt: str = ""
'''
if s.count(old) != 1:
    raise SystemExit(f'anchor count {s.count(old)}')
p.write_text(s.replace(old, new), encoding='utf-8')
print('patched config.py')
