"""Persist the admitted candidates from one stored AR result.

This is the same call the HTTP route makes after a pool execution
(``store.record_admitted``), run in process because the :8090 listener is serving
pre-change code. It writes no candidate the provider did not return and adopts
nothing.
"""
import json
import sys

from sitewise.db.routing_session import routing_session_for
from sitewise.project1 import routing_design_store as store
from sitewise.services import routing_pool_integration as integration

OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'


def main(argv):
    authorization_id = argv[0]
    result_path = integration._authorization_path(authorization_id).with_suffix('.result.json')
    record = json.loads(result_path.read_text(encoding='utf-8'))
    with routing_session_for(OWNER, write=True) as session:
        try:
            ids = store.record_admitted(session, record)
        except Exception as exc:
            session.rollback()
            print(json.dumps({'refused': str(exc)}, indent=1))
            return 2
        session.commit()
    print(json.dumps({'authorization_id': authorization_id,
                      'persisted': len(ids), 'row_ids': ids}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
