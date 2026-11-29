from pathlib import Path

p = Path('var/e2e/pg18/app_pg18.env')
s = p.read_text(encoding='utf-8')

old = 'PROJECT1_BDJ_POLICY=APPROACH_B'
if s.count(old) != 1:
    raise SystemExit(f'policy anchor count {s.count(old)}')
s = s.replace(old, '''# Replaced on explicit owner direction 2026-11-27: expanded deterministic
# Approach A supersedes Approach B. APPROACH_B is retained above in history and
# in the policy registry -- this line selects which one runs, it does not delete
# the other, and the Approach B evidence stays readable.
PROJECT1_BDJ_POLICY=EXPANDED_A

# The deterministic catalogue, pinned separately from the model-facing trio
# above. Adopting this artefact does not change what a RULES_V1 run loads.
PROJECT1_RULES_M2V2_A_VERSION=BDJ-M2V2-A-2.0
PROJECT1_RULES_M2V2_A_SHA256=9b570cd571b162fe469ea7b43d9e57902eee0d81febe840eab48586078e4725b
PROJECT1_RULES_M2V2_A_ADOPTION_RECEIPT=Owner directed 2026-11-27 that Approach B be replaced by expanded deterministic Approach A, recorded as APPROVED_FOR_IMPLEMENTATION for BDJ-M2V2-A-2.0 (sha256 9b570cd5...) on instrument M2V2-20261122-1 only. Deterministic evaluation only: no provider is dispatched, so no model identity, token usage or provider receipt is recorded. Every finding remains candidate-only.''')

p.write_text(s, encoding='utf-8')
print('patched app_pg18.env')
