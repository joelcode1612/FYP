"""P0 §3 -- why MD-03209 r25 is refused as BCB_CONTEXT_SOURCE_CHANGED.

The builder *succeeded* and produced a different packet_hash. That is either
(a) a source answer that moved after the context was persisted, or
(b) the current 1.2.1 projection no longer reproducing a 1.2.1 packet, i.e.
    silent contract drift.

Rebuilds r25 with the same call retrieve() makes, then diffs the rebuilt packet
against the stored packet_json path by path. Prints only paths and value shapes,
plus the value itself for short scalars so a projection change is recognisable.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
_ASSIGN = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)=(.*)$')
for line in ENV.read_text(encoding='utf-8').splitlines():
    m = _ASSIGN.match(line.strip())
    if m:
        os.environ[m.group(1)] = m.group(2)
sys.path.insert(0, str(ROOT / 'src'))

from sitewise.dependencies import (  # noqa: E402
    get_bcb_bindings_resolver_factory, get_persisted_business_context_service,
)
from sitewise.services.persisted_business_context_service import (  # noqa: E402
    ContextSelection,
)
from sitewise.services.ports.business_context_store_port import ContextActor  # noqa: E402

ACTOR_UUID = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
ACTOR = ContextActor(ACTOR_UUID, 'entrepreneur')

svc = get_persisted_business_context_service(get_bcb_bindings_resolver_factory())

TARGET = UUID('df15adf3-be2c-4751-86aa-78fda663cf93')   # MD-03209
CONTEXT = UUID('343ca288-08b7-54d1-843d-7c58feb29fcf')   # r25, confirmation 20e6865c


def flat(node, prefix=''):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from flat(v, f'{prefix}.{k}' if prefix else k)
    elif isinstance(node, list):
        yield prefix, json.dumps(node, sort_keys=True, default=str)
    else:
        yield prefix, node


with svc.store.open(ACTOR_UUID) as unit:
    row = unit.read_context(CONTEXT, ACTOR_UUID)
    stored = row['packet_json']
    print(f"stored  builder_version={row['builder_version']} hash={row['packet_hash'][:16]} "
          f"rev={row['assessment_revision']} confirmation={row['confirmation_id']}")
    selected = svc._current_objective_id(unit, row, ACTOR)
    print(f"selected objective id = {selected}")
    selection = ContextSelection(TARGET, row['confirmation_id'],
                                 row['assessment_revision'], selected)
    svc._select(unit, selection, ACTOR, initialize_build=False)
    rebuilt = svc._build(unit, selection, ACTOR, row['builder_version'])

print(f"rebuilt builder_version={rebuilt.get('context_version')} "
      f"hash={rebuilt['packet_hash'][:16]}")

a = dict(flat(stored))
b = dict(flat(rebuilt))
only_stored = sorted(set(a) - set(b))
only_rebuilt = sorted(set(b) - set(a))
differ = sorted(k for k in set(a) & set(b) if a[k] != b[k])

print(f"\npaths only in stored  ({len(only_stored)}): {only_stored}")
print(f"paths only in rebuilt ({len(only_rebuilt)}): {only_rebuilt}")
print(f"\ndiffering paths ({len(differ)}):")
for k in differ:
    av, bv = str(a[k])[:140], str(b[k])[:140]
    print(f"  {k}\n      stored : {av}\n      rebuilt: {bv}")
