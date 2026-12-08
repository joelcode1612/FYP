"""Build the confirmed BCB context for the NEW assessment (Stage 3).

Calls PersistedBusinessContextService.construct_and_save through the same
application service the confirm route uses. Deterministic; no provider call.
"""
from __future__ import annotations

import json
import sys
from uuid import UUID

from sitewise.db.m2_session import get_bcb_engine
from sitewise.repositories.business_context_repository import SqlBusinessContextStore
from sitewise.repositories.m2_context_bindings import M2ContextBindings
from sitewise.services.persisted_business_context_service import PersistedBusinessContextService
from sitewise.domain.rbac import canonical_role
from sitewise.services.ports.business_context_store_port import ContextActor, ContextSelection

ROOT = __import__('pathlib').Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CPF_BCB_20261208.json'

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
CID = UUID('448f6990-1b2b-4cf7-8dd4-ca5cd23349ba')
REV = 12


def main() -> int:
    svc = PersistedBusinessContextService(
        SqlBusinessContextStore(get_bcb_engine(), M2ContextBindings))
    built = svc.construct_and_save(
        ContextSelection(AID, CID, REV, None),
        ContextActor(OWNER, canonical_role('entrepreneur')),
        None)
    result = {
        'contract_version': 'cpf-bcb/1',
        'assessment_id': str(AID),
        'confirmation_id': str(CID),
        'revision': REV,
        'context_id': str(built['context_id']),
        'replayed': built.get('replayed'),
        'context_version': (built.get('packet') or {}).get('context_version'),
        'objectives': [(o.get('objective_id') if isinstance(o, dict) else str(o))
                       for o in (built.get('packet') or {}).get('objectives', [])],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
