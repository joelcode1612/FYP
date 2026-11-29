"""Owner decision 5 — Stage 4 assessment-to-workspace binding, isolated probe.

The Owner's instruction was "Repair the Stage 4 assessment-to-workspace binding:
Approve isolated implementation". This script is the *diagnosis* half: it calls
the real ``AssessmentLinkService`` against the real DSNs the application uses
(loaded from the ``pg18`` profile env, not from ``backend/.env``) and reports
which marketplace assessments resolve to a workspace that actually owns a QG
candidate.

Why the profile env and not the default settings
------------------------------------------------
``backend/.env`` points ``DATABASE_URL`` at ``localhost:5432/Final_Location_Analysis``
— the retired cluster. ``sitewise.db.session.engine`` therefore connects to a
different database than the running API unless the profile is loaded first. An
earlier probe read the wrong cluster and reported every assessment as
``ASSESSMENT_NOT_FOUND``; that was an artefact of the environment, not a product
defect, and the distinction is exactly what this script makes explicit by
printing both targets.

It writes nothing: every call uses ``create_if_missing=False`` and every
connection is rolled back.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
PSQL = r'C:/Program Files/PostgreSQL/16/bin/psql.exe'
DB = 'project1_pg18_migrated_tests'


def _load_profile() -> dict[str, str]:
    """Load the application's own env file before importing sitewise.

    Every key is loaded, not just the DSNs: ``sitewise.db.m2_session`` refuses to
    build an engine unless ``M2_EXPECTED_DATABASE`` matches the URL's database, so
    a partial load produces ``M2_DATABASE_TARGET_UNVERIFIED`` rather than a
    misleading success. This mirrors how the launcher starts the app.
    """
    loaded: dict[str, str] = {}
    if not PROFILE.exists():
        return loaded
    for line in PROFILE.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip()
        if not key or not key.isupper():
            continue
        os.environ[key] = value.strip()
        if key.endswith('DATABASE_URL') or key.endswith('EXPECTED_DATABASE'):
            loaded[key] = value.strip()
    return loaded


def _psql_rows(sql: str) -> list[list[str]]:
    proc = subprocess.run(
        [PSQL, '-U', 'postgres', '-h', '127.0.0.1', '-p', '5544', '-d', DB,
         '-tA', '-F', '\x1f', '-c', sql],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise SystemExit('psql failed: ' + proc.stderr.strip())
    return [line.split('\x1f') for line in proc.stdout.strip().split('\n') if line]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    loaded = _load_profile()
    sys.path.insert(0, str(ROOT / 'src'))

    from sitewise.db.m2_session import get_m2_engine
    from sitewise.db.session import engine as marketplace_engine
    from sitewise.services.assessment_link_service import (
        AssessmentLinkError, AssessmentLinkService)

    mu, qu = marketplace_engine.url, get_m2_engine().url
    dsn = {
        'marketplace': {'user': mu.username, 'host': mu.host, 'port': mu.port,
                        'database': mu.database},
        'm2': {'user': qu.username, 'host': qu.host, 'port': qu.port,
               'database': qu.database},
        'profile_loaded': sorted(loaded),
    }

    # -- the links that actually exist, and whether they own candidates ------
    rows = _psql_rows(
        "select l.marketplace_assessment_id::text, l.m2_assessment_id::text, "
        "l.user_id::text, coalesce(c.n, 0)::text "
        "from m2_assessment_links l "
        "left join (select assessment_id, count(*) n from m2_qg_candidates "
        "           group by 1) c on c.assessment_id = l.m2_assessment_id "
        "where l.revoked_at is null order by coalesce(c.n,0) desc")

    service = AssessmentLinkService(marketplace_engine=marketplace_engine,
                                    m2_engine=get_m2_engine())

    probes = []
    for mp_id, m2_id, owner, candidates in rows:
        entry = {
            'marketplace_assessment_id': mp_id,
            'expected_m2_assessment_id': m2_id,
            'owner_user_id': owner,
            'qg_candidates_on_m2': int(candidates),
        }
        try:
            result = service.resolve(
                marketplace_assessment_id=UUID(mp_id),
                user_id=UUID(owner),
                create_if_missing=False)
            entry.update({
                'resolved': True,
                'm2_assessment_id': str(result.m2_assessment_id),
                'ids_match': str(result.m2_assessment_id) == m2_id,
                'created': result.created,
                'stage4_reachable': (str(result.m2_assessment_id) == m2_id
                                     and int(candidates) > 0),
            })
        except AssessmentLinkError as exc:
            entry.update({'resolved': False, 'error_code': exc.code,
                          'status_code': exc.status_code,
                          'stage4_reachable': False})
        probes.append(entry)

    # -- the inverse direction: candidate-owning m2 assessments with no link -
    linked_m2 = {p['expected_m2_assessment_id'] for p in probes}
    orphan_rows = _psql_rows(
        "select distinct c.assessment_id::text, count(*)::text "
        "from m2_qg_candidates c group by 1")
    orphans = [{'m2_assessment_id': m2, 'qg_candidates': int(n),
                'has_marketplace_link': m2 in linked_m2}
               for m2, n in orphan_rows]

    reachable = [p for p in probes if p['stage4_reachable']]
    report = {
        'report': 'p1_5-stage4-binding-probe/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'owner_decision': 'decision 5 — isolated implementation',
        'dsn': dsn,
        'probes': probes,
        'candidate_owning_m2_assessments': orphans,
        'summary': {
            'links_checked': len(probes),
            'resolved': sum(1 for p in probes if p['resolved']),
            'stage4_reachable': len(reachable),
            'reachable_marketplace_ids': [p['marketplace_assessment_id']
                                          for p in reachable],
            'm2_assessments_owning_candidates': len(orphans),
            'candidate_owning_m2_without_link': sum(
                1 for o in orphans if not o['has_marketplace_link']),
        },
        'provider_calls': 0,
        'writes': 0,
    }

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2), encoding='utf-8')

    print('marketplace engine : ' + str(dsn['marketplace']))
    print('m2 engine          : ' + str(dsn['m2']))
    print()
    for p in probes:
        mark = 'REACHABLE' if p['stage4_reachable'] else (
            'resolved,no-candidates' if p['resolved'] else 'ERROR ' + p['error_code'])
        print('  ' + p['marketplace_assessment_id'][:8] + ' -> ' +
              p['expected_m2_assessment_id'][:8] +
              '  candidates=' + str(p['qg_candidates_on_m2']) +
              '  ids_match=' + str(p.get('ids_match')) + '  ' + mark)
    print()
    print('candidate-owning m2 assessments: ' +
          str(report['summary']['m2_assessments_owning_candidates']) +
          ', without a marketplace link: ' +
          str(report['summary']['candidate_owning_m2_without_link']))
    print('stage-4 reachable workspaces: ' + str(len(reachable)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
