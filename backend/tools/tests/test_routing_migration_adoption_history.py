"""Exercise the proposal's actual CHECK without touching any configured DB.

The isolated in-memory SQL fixture is not PostgreSQL integration evidence.
It verifies SQL boolean/null semantics for the lifecycle/history regression.
"""
from pathlib import Path
import sqlite3

import pytest

SQL = Path(__file__).resolve().parents[2] / 'migrations/proposed/20261129_02_routing_design_candidates.sql'


def constraint():
    source = SQL.read_text(encoding='utf-8')
    start = source.index('CHECK (', source.index('CONSTRAINT rd_candidates_adoption_evidence_chk'))
    i = source.index('(', start)
    depth, end = 0, i
    for end in range(i, len(source)):
        if source[end] == '(':
            depth += 1
        elif source[end] == ')':
            depth -= 1
            if depth == 0:
                break
    return source[start:end+1]


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.create_function('btrim', 1, lambda s: s.strip() if s is not None else None)
    c.execute('CREATE TABLE lifecycle(status TEXT NOT NULL, adopted_by TEXT, '
              'adopted_at TEXT, adoption_receipt TEXT, '+constraint()+')')
    try:
        yield c
    finally:
        c.close()


@pytest.mark.parametrize('retired', ['SUPERSEDED','WITHDRAWN','STALE'])
def test_retiring_adopted_candidate_preserves_complete_history(db, retired):
    db.execute("INSERT INTO lifecycle VALUES('ADOPTED','owner','time','receipt-123')")
    db.execute('UPDATE lifecycle SET status=?', (retired,))
    assert db.execute('SELECT adopted_by,adopted_at,adoption_receipt FROM lifecycle').fetchone() == (
        'owner','time','receipt-123')


@pytest.mark.parametrize('by,at,receipt', [
    (None,None,None), ('owner',None,'receipt-123'),
    (None,'time','receipt-123'), ('owner','time',None), ('owner','time','short'),
])
def test_adopted_candidate_requires_complete_valid_receipt(db, by, at, receipt):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO lifecycle VALUES('ADOPTED',?,?,?)", (by,at,receipt))


@pytest.mark.parametrize('state', ['CANDIDATE','UNDER_REVIEW','REJECTED'])
def test_pre_adoption_state_cannot_assert_adoption_history(db, state):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute('INSERT INTO lifecycle VALUES(?,?,?,?)', (state,'owner','time','receipt-123'))
    db.execute('INSERT INTO lifecycle VALUES(?,NULL,NULL,NULL)', (state,))


def test_incomplete_retired_receipt_is_also_refused(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO lifecycle VALUES('STALE','owner',NULL,'receipt-123')")
