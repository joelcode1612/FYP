"""Read-only dry run for one property's 360° panorama lifecycle.

Prints every authoritative record that could support a recovery, then states
whether anything is recoverable. It NEVER writes: a repair is a separate,
explicit step.

Usage (from backend/, with the project venv):

    PYTHONPATH=src ./.venv/Scripts/python.exe tools/panorama_recovery_dry_run.py 11992
"""

from __future__ import annotations

import sys

from sqlalchemy import create_engine, text
from sqlmodel import Session


def _rows(session: Session, sql: str, params: dict) -> list[dict]:
    return [dict(r) for r in session.execute(text(sql), params).mappings().all()]


def main(property_id: str) -> int:
    line = next(
        l.strip()
        for l in open('.env', encoding='utf-8')
        if l.startswith('DATABASE_URL=')
    )
    engine = create_engine(line.split('=', 1)[1].strip().strip('"').strip("'"))
    with Session(engine) as session:
        print(f'=== dry run: property {property_id} ===')

        rental = _rows(
            session,
            'SELECT id, name, verification_status, is_published '
            'FROM fyp.rental_properties WHERE id = :p',
            {'p': int(property_id)},
        )
        print('rental:', rental or 'MISSING')
        if not rental:
            print('verdict: property does not exist — nothing to recover')
            return 2

        assignment = _rows(
            session,
            'SELECT agent_id, workflow_status, panorama_id, panorama_job_id, '
            'panorama_uploaded_at FROM fyp.agent_listing_assignment '
            'WHERE listing_id = :p',
            {'p': int(property_id)},
        )
        print('assignment:', assignment or 'none')

        sessions = _rows(
            session,
            'SELECT id, owner_id, status, expected_frames, capture_mode, '
            'capture_plan_version, created_at FROM fyp.capture_sessions '
            'WHERE property_id = :p ORDER BY created_at DESC',
            {'p': str(property_id)},
        )
        print(f'sessions: {len(sessions)}')
        for row in sessions:
            frames = session.execute(
                text('SELECT count(*) FROM fyp.capture_frames WHERE session_id = :s'),
                {'s': row['id']},
            ).scalar()
            jobs = _rows(
                session,
                'SELECT id, status, output_storage_path, error_message '
                'FROM fyp.panorama_jobs WHERE session_id = :s ORDER BY created_at DESC',
                {'s': row['id']},
            )
            panos = _rows(
                session,
                'SELECT panorama_id, storage_path, verification_status, published_at '
                'FROM fyp.panoramas WHERE session_id = :s ORDER BY created_at DESC',
                {'s': row['id']},
            )
            print(f"  session {row['id']} status={row['status']} frames={frames}")
            print(f"    jobs: {jobs or 'none'}")
            print(f"    panoramas: {panos or 'none'}")

        print('verdict:', _verdict(sessions, assignment))
    return 0


def _verdict(sessions: list[dict], assignment: list[dict]) -> str:
    if not sessions:
        return (
            'no capture session exists for this property — there is no stored '
            'panorama, frame set or failed job to recover. A new capture is '
            'required; no historical repair is possible.'
        )
    return (
        'capture records exist — inspect the per-session output above before '
        'any repair.'
    )


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
