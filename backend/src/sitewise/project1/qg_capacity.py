"""Governed capacity reconciliation for the Direct-QG five-attempt ceiling.

Why this exists
---------------
``qg_authorization._count_attempts`` counts **issued** authorizations, and that
choice is deliberate: an attempt that reached the provider and then failed
validation, persistence or with an unknown outcome leaves an issued row and no
``consumed_at``, so counting consumption would hand the same failure budget back
every time and let the ceiling be exceeded without bound.

The cost of that rule is a row that was issued and never executed but still
counts. Usually that is a rare wasted attempt and the fail-closed trade is
correct. It stops being correct when the *system* failed before the execution
reservation existed: the owner then loses capacity to an attempt that provably
never left the building.

This module does not relax the rule. It adds one narrow, explicit, owner-signed
exclusion so that a specific authorization which is **conclusively established
as not dispatched** stops consuming capacity. Everything about the exclusion is
auditable:

* it names authorization ids, never a count or a wildcard;
* it carries the evidence that the attempt never reached the provider;
* it is scoped to one assessment and one objective;
* it is read, never written, by the application — changing it is an owner act
  performed by editing the file, exactly like ``budget_state.json``;
* a missing, unreadable or malformed file excludes **nothing** (fail-closed).

What "conclusively not dispatched" means
----------------------------------------
``provider.complete`` is reachable only after ``ensure_qg_run`` has created the
run and after ``PostgresAttemptLedger.reserve`` has committed the attempt row,
both of which precede the provider call in the call chain. Therefore:

* no run for the attempt  => ``provider.complete`` was never reached;
* a run but no attempt row => ``provider.complete`` was never reached.

Either state is proof that no dispatch occurred. A missing receipt alone is
**not** proof, and is never used as such here.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

CONTRACT_VERSION = 'qg-capacity-reconciliation/1'

#: Decisions an entry may carry. Only ``NOT_DISPATCHED`` restores capacity;
#: anything else is recorded and ignored, so an entry cannot accidentally widen
#: the exclusion by being mis-typed.
NOT_DISPATCHED = 'NOT_DISPATCHED'

#: The only authority that may exclude. An entry carrying any other value is
#: ignored, so a draft reconciliation cannot silently take effect.
OWNER_APPROVED = 'OWNER_APPROVED'

_DEFAULT_PATH = Path(__file__).resolve().parents[3] / 'var' / 'e2e' / 'pg18' \
    / 'qg_capacity_reconciliation.json'

logger = logging.getLogger('sitewise')


def reconciliation_path() -> Path:
    override = os.environ.get('SITEWISE_QG_CAPACITY_RECONCILIATION')
    return Path(override) if override else _DEFAULT_PATH


def load(path: Path | str | None = None) -> dict:
    """Read the reconciliation artifact. Never raises; malformed means empty."""
    target = Path(path) if path is not None else reconciliation_path()
    try:
        raw = target.read_text(encoding='utf-8')
    except FileNotFoundError:
        return {'contract_version': CONTRACT_VERSION, 'entries': []}
    except OSError as exc:
        logger.warning('qg-capacity reconciliation unreadable: %s', type(exc).__name__)
        return {'contract_version': CONTRACT_VERSION, 'entries': []}
    try:
        parsed = json.loads(raw)
    except ValueError:
        logger.warning('qg-capacity reconciliation is not valid JSON; excluding nothing')
        return {'contract_version': CONTRACT_VERSION, 'entries': []}
    if not isinstance(parsed, dict) or parsed.get('contract_version') != CONTRACT_VERSION:
        logger.warning('qg-capacity reconciliation has an unexpected contract; excluding nothing')
        return {'contract_version': CONTRACT_VERSION, 'entries': []}
    entries = parsed.get('entries')
    if not isinstance(entries, list):
        return {'contract_version': CONTRACT_VERSION, 'entries': []}
    return parsed


def not_dispatched_ids(*, assessment_id, objective_id, path=None) -> frozenset[str]:
    """Authorization ids proven not to have been dispatched, for this scope.

    Scoped by assessment **and** objective: an exclusion written for one
    objective can never restore capacity on another.
    """
    artifact = load(path)
    # Authority is carried once for the whole reconciliation, because one owner
    # signature covers the decision. An entry may still override it, which is
    # how a later, separately-approved entry can be added without re-signing the
    # original ones.
    top_authority = artifact.get('authority') or {}
    scope = (str(assessment_id), str(objective_id))
    ids: set[str] = set()
    for entry in artifact.get('entries', []):
        if not isinstance(entry, dict):
            continue
        if entry.get('decision') != NOT_DISPATCHED:
            continue
        authority = entry.get('authority') or top_authority
        if authority.get('decision') != OWNER_APPROVED:
            continue
        if (str(entry.get('assessment_id')), str(entry.get('objective_id'))) != scope:
            continue
        authorization_id = entry.get('authorization_id')
        if isinstance(authorization_id, str) and authorization_id:
            ids.add(authorization_id)
    return frozenset(ids)


__all__ = ['CONTRACT_VERSION', 'NOT_DISPATCHED', 'OWNER_APPROVED',
           'load', 'not_dispatched_ids', 'reconciliation_path']
