"""Append-only audit records for QG explanations.

What this records, and what it refuses to record
------------------------------------------------
A QG explanation is a pure function of a persisted candidate, so "generated" and
"served" are facts about a read that already happened — they are columns on the
audit row, not events. "Displayed" and "owner reviewed" are different: neither
can be inferred from the other, and neither can be inferred from an API response.
They are separate rows in ``qg_explanation_audit_events``.

This module therefore has exactly two write paths:

* :func:`record_explanation` — one row per explanation actually derived, carrying
  ``outcome``, ``validation_status`` and whether it was served.
* :func:`record_event` — one row per ``DISPLAYED`` / ``OWNER_REVIEWED`` event.

It never writes authority or admission. The schema's
``qg_explanation_audit_never_authoritative`` CHECK would refuse it, and the
explanation is candidate evidence: the report layer decides admission, not this
table.

Why it is a no-op until the migration is installed
--------------------------------------------------
The secured migration is a review candidate, not an applied one. A writer that
assumed its tables would turn every explanation read into a 500 on a database
that has not installed it. :func:`record_explanation` therefore feature-detects
its target and reports ``installed=False`` instead of raising. The same shape is
used by ``project1/objective_disposition.py``.

The one thing it must not do is fail silently in a way that looks like success.
Every call returns a record whose ``recorded`` flag says what happened and whose
``reason`` names why not, so a caller can surface "the audit trail is not
installed" rather than print a green tick.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

#: Contract this module implements. Distinct from the readback contract: the
#: audit row describes the *producing* side of the same explanation.
AUDIT_CONTRACT = 'qg-explanation-audit/1'

#: The renderer carries no version of its own; the output schema is the only
#: identifier the code emits, and it is the one an auditor can resolve to source.
RENDERER_VERSION = 'qg-explanation/1'

ORIGIN_DETERMINISTIC = 'DETERMINISTIC_TEMPLATE'
EXECUTION_DETERMINISTIC = 'DETERMINISTIC_ONLY'

EVENT_DISPLAYED = 'DISPLAYED'
EVENT_OWNER_REVIEWED = 'OWNER_REVIEWED'

#: Reasons a write did not happen. Named so a caller can distinguish "nothing to
#: record" from "the trail is not installed" from "the write was refused".
NOT_INSTALLED = 'QG_AUDIT_TABLES_NOT_INSTALLED'
TARGET_UNDECLARED = 'QG_AUDIT_TARGET_UNDECLARED'
NOTHING_TO_RECORD = 'QG_AUDIT_NOTHING_TO_RECORD'
WRITE_REFUSED = 'QG_AUDIT_WRITE_REFUSED'

_TABLES = ('project1_ai.qg_explanation_audit', 'project1_ai.qg_explanation_audit_events')


@dataclass(frozen=True)
class AuditRecord:
    """The result of an audit write attempt.

    ``recorded`` is True only when a row was actually written. Everything else is
    a refusal with a named reason — never a silent success.
    """

    recorded: bool
    audit_id: str | None = None
    event_id: str | None = None
    reason: str | None = None
    detail: str | None = None

    def as_dict(self) -> dict:
        return {
            'contract_version': AUDIT_CONTRACT,
            'recorded': self.recorded,
            'audit_id': self.audit_id,
            'event_id': self.event_id,
            'reason': self.reason,
            'detail': self.detail,
        }


def _canonical(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)


@lru_cache(maxsize=2)
def _engine_cached(raw_url: str):
    return create_engine(raw_url, hide_parameters=True, pool_pre_ping=True)


def engine_from_settings():
    """The audit store, or ``None`` when this deployment has not declared one.

    The audit tables live in the same governed database as the explanation
    results, so the declared explanation-store target is what this DSN is checked
    against. A writer that silently pointed at another database would record
    evidence where nobody audits it, which is worse than recording none: the
    absence would look like "nothing happened" instead of "wrong target".
    """
    from sitewise.core.config import settings

    raw = settings.project1_audit_database_url.get_secret_value()
    if not raw:
        return None
    url = make_url(raw)
    if (url.drivername != 'postgresql+psycopg2'
            or url.host not in ('127.0.0.1', 'localhost')
            or url.port != settings.explanation_store_expected_port
            or url.database != settings.explanation_store_expected_database):
        return None
    return _engine_cached(raw)


def idempotency_key(*, explanation_id: str, candidate_digest: str, source_fingerprint: str,
                    context_hash: str | None, outcome: str, refusal_code: str | None) -> str:
    """A digest of everything that makes this explanation *this* explanation.

    Deliberately excludes timestamps and the actor: re-serving the same
    explanation to the same owner is the same fact, and recording it twice would
    inflate a count that an auditor reads as "how many explanations were made".
    A changed digest, source or outcome *is* a different fact and gets its own row.
    """
    return hashlib.sha256(_canonical({
        'contract': AUDIT_CONTRACT,
        'explanation_id': explanation_id,
        'candidate_digest': candidate_digest,
        'source_fingerprint': source_fingerprint,
        'context_hash': context_hash,
        'renderer_version': RENDERER_VERSION,
        'outcome': outcome,
        'refusal_code': refusal_code,
    }).encode('utf-8')).hexdigest()


def installed(engine) -> bool:
    """True when both audit tables exist. Cheap, and never raises."""
    try:
        with engine.connect() as conn:
            found = conn.execute(text(
                'select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace '
                "where n.nspname || '.' || c.relname = any(:names)"), {'names': list(_TABLES)}).scalar()
        return int(found or 0) == len(_TABLES)
    except Exception:  # noqa: BLE001 - an unreachable target is "not installed"
        return False


def _bind(conn, actor_id) -> None:
    conn.execute(text("select set_config('project1.actor_id', :actor, false)"),
                 {'actor': str(actor_id)})


def _classification(result: dict) -> tuple[str, str, str | None]:
    """Map a readback result onto the audit table's (outcome, status, refusal).

    The three states the readback can be in are not the same question:

    * ``RENDERED`` — prose was produced and every grounding check passed;
    * ``REFUSED`` — prose was produced and a grounding check failed, so it is
      withheld and the failing code is the reason;
    * ``WITHHELD`` — no prose was produced at all (no packet, no facts, no
      candidate), so nothing was validated. Calling that ``invalid`` would claim
      a validation ran that did not.
    """
    state = result.get('explanation_state')
    code = result.get('refusal_code')
    if state == 'RENDERED':
        return 'RENDERED', 'valid', None
    if state == 'REFUSED':
        return 'WITHHELD', 'invalid', code
    return 'WITHHELD', 'not_validated', code


def _candidate_digest(result: dict, provenance: dict) -> str:
    """The digest of the body that was *actually explained*.

    Not necessarily the one the candidate row declares. The two agree on every
    candidate the generation path produced, but they are not guaranteed to: five
    stored candidates carry a placeholder ``output_sha256`` of 64 'a's.
    Preferring the column would let the audit attest to a body nobody explained,
    and the idempotency key would then stay stable across a change to the
    candidate — the one thing that key exists to detect.

    Falls back to the column only where no explanation object exists, which is
    the withheld case: nothing was rendered, so the readback carries no digest of
    its own.
    """
    rendered = (result.get('explanation') or {}).get('output_sha256')
    return str(rendered or provenance.get('output_sha256') or '')


def record_explanation(engine, *, actor_id, result: dict, provenance: dict) -> AuditRecord:
    """Record one derived explanation. Owner-scoped, append-only, idempotent.

    ``provenance`` is the persisted candidate's own identity — the fields the
    explanation was computed *from*, not the fields describing the candidate's
    generation. In particular the candidate's ``model_returned`` is **not**
    copied: no model produced this explanation, and the schema pairs a model
    identity with ``origin = 'AI_MODEL'``. The candidate row keeps its own model
    provenance; ``candidate_id`` is the reference to it.
    """
    if not result or result.get('candidate_id') is None:
        return AuditRecord(False, reason=NOTHING_TO_RECORD)

    outcome, status, refusal = _classification(result)
    explanation_id = f"qg:{result['candidate_id']}"
    digest = _candidate_digest(result, provenance)
    source_fingerprint = str(provenance.get('source_fingerprint') or '')
    context_hash = provenance.get('context_packet_hash')
    if not digest or not source_fingerprint:
        # Without the two digests the row cannot be attributed to a source, and a
        # row that cannot be attributed is worse than no row.
        return AuditRecord(False, reason=NOTHING_TO_RECORD,
                           detail='candidate digest or source fingerprint missing')

    key = idempotency_key(
        explanation_id=explanation_id, candidate_digest=digest,
        source_fingerprint=source_fingerprint, context_hash=context_hash,
        outcome=outcome, refusal_code=refusal)

    findings = result.get('grounding') or []
    try:
        with engine.begin() as conn:
            _bind(conn, actor_id)
            if not conn.execute(text(
                    "select to_regclass('project1_ai.qg_explanation_audit')")).scalar():
                return AuditRecord(False, reason=NOT_INSTALLED)
            row = conn.execute(text("""
                INSERT INTO project1_ai.qg_explanation_audit (
                    explanation_id, idempotency_key, assessment_id, candidate_id,
                    owner_user_id, candidate_revision, source_fingerprint, context_hash,
                    candidate_digest, renderer_version, origin, execution_kind,
                    validation_status, validation_findings, outcome, refusal_code,
                    authority, admitted, served)
                VALUES (
                    :explanation_id, :idempotency_key, :assessment_id, :candidate_id,
                    :owner_user_id, :candidate_revision, :source_fingerprint, :context_hash,
                    :candidate_digest, :renderer_version, :origin, :execution_kind,
                    :validation_status, CAST(:validation_findings AS jsonb), :outcome,
                    :refusal_code, 'NONE', false, :served)
                ON CONFLICT (idempotency_key) DO NOTHING
                RETURNING audit_id
            """), {
                'explanation_id': explanation_id,
                'idempotency_key': key,
                'assessment_id': str(result['assessment_id']),
                'candidate_id': str(result['candidate_id']),
                'owner_user_id': str(actor_id),
                'candidate_revision': provenance.get('assessment_revision'),
                'source_fingerprint': source_fingerprint,
                'context_hash': context_hash,
                'candidate_digest': digest,
                'renderer_version': RENDERER_VERSION,
                'origin': ORIGIN_DETERMINISTIC,
                'execution_kind': EXECUTION_DETERMINISTIC,
                'validation_status': status,
                'validation_findings': _canonical(findings),
                'outcome': outcome,
                'refusal_code': refusal,
                # The schema refuses served on a withheld row, so this is derived
                # rather than passed in: only rendered prose can have been served.
                'served': outcome == 'RENDERED',
            }).mappings().first()

            if row is None:
                existing = conn.execute(text(
                    'select audit_id from project1_ai.qg_explanation_audit '
                    'where idempotency_key = :k'), {'k': key}).scalar()
                return AuditRecord(True, audit_id=str(existing) if existing else None,
                                   detail='already recorded (idempotent)')
            return AuditRecord(True, audit_id=str(row['audit_id']))
    except Exception as exc:  # noqa: BLE001 - an audit write must not break a read
        return AuditRecord(False, reason=WRITE_REFUSED, detail=type(exc).__name__)


def record_event(engine, *, actor_id, audit_id, event_kind: str,
                 detail: dict | None = None) -> AuditRecord:
    """Record ``DISPLAYED`` or ``OWNER_REVIEWED`` for an existing audit row.

    The parent row must belong to the same owner: the schema's composite foreign
    key enforces it, so this cannot create an event on somebody else's evidence
    even if the caller passes a foreign ``audit_id``.
    """
    if event_kind not in (EVENT_DISPLAYED, EVENT_OWNER_REVIEWED):
        return AuditRecord(False, reason=WRITE_REFUSED,
                           detail=f'event kind {event_kind!r} is not recordable')
    if not audit_id:
        return AuditRecord(False, reason=NOTHING_TO_RECORD, detail='no audit id')
    try:
        with engine.begin() as conn:
            _bind(conn, actor_id)
            if not conn.execute(text(
                    "select to_regclass('project1_ai.qg_explanation_audit_events')")).scalar():
                return AuditRecord(False, reason=NOT_INSTALLED)
            row = conn.execute(text("""
                INSERT INTO project1_ai.qg_explanation_audit_events (
                    audit_id, event_kind, actor_user_id, owner_user_id, detail)
                VALUES (:audit_id, :event_kind, :actor, :actor,
                        CAST(:detail AS jsonb))
                ON CONFLICT (audit_id, event_kind, actor_user_id) DO NOTHING
                RETURNING event_id
            """), {'audit_id': str(audit_id), 'event_kind': event_kind,
                   'actor': str(actor_id), 'detail': _canonical(detail or {})}
            ).mappings().first()
            if row is None:
                return AuditRecord(True, audit_id=str(audit_id),
                                   detail='already recorded (idempotent)')
            return AuditRecord(True, audit_id=str(audit_id), event_id=str(row['event_id']))
    except Exception as exc:  # noqa: BLE001
        return AuditRecord(False, reason=WRITE_REFUSED, detail=type(exc).__name__)


def latest_audit_id(engine, *, actor_id, candidate_id) -> str | None:
    """The most recent audit row for one candidate, for this owner only.

    Used by the review route, which records ``OWNER_REVIEWED`` against the
    explanation the owner was looking at. Returns ``None`` when no row exists —
    including when the tables are not installed — so the caller records nothing
    rather than inventing a parent.
    """
    try:
        with engine.connect() as conn:
            _bind(conn, actor_id)
            return conn.execute(text(
                'select audit_id from project1_ai.qg_explanation_audit '
                'where candidate_id = :c and owner_user_id = :o '
                'order by recorded_at desc limit 1'),
                {'c': str(candidate_id), 'o': str(actor_id)}).scalar()
    except Exception:  # noqa: BLE001
        return None


def view_state(engine, *, actor_id, audit_id) -> dict:
    """The generated/served/displayed/reviewed state for one audit row.

    The authoritative answer is ``qg_explanation_view_state``, but that view is
    granted to the audit and owner roles only — deliberately, so the runtime
    writer cannot read across owners through it. This helper therefore falls back
    to the two tables the writer *is* granted, and reports which path answered in
    ``source``. It never returns a bare ``None``: an unreadable state is a fact
    the caller must be able to see, not an absence.
    """
    try:
        with engine.connect() as conn:
            _bind(conn, actor_id)
            row = conn.execute(text(
                'select * from project1_ai.qg_explanation_view_state where audit_id = :a'),
                {'a': str(audit_id)}).mappings().first()
        if row:
            return {**dict(row), 'readable': True, 'found': True, 'source': 'view'}
        return {'readable': True, 'found': False, 'source': 'view'}
    except Exception:  # noqa: BLE001 - the writer role is not granted the view
        pass

    try:
        with engine.connect() as conn:
            _bind(conn, actor_id)
            row = conn.execute(text(
                'select outcome, served from project1_ai.qg_explanation_audit '
                'where audit_id = :a'), {'a': str(audit_id)}).mappings().first()
            if row is None:
                return {'readable': True, 'found': False, 'source': 'tables'}
            kinds = {r[0] for r in conn.execute(text(
                'select event_kind from project1_ai.qg_explanation_audit_events '
                'where audit_id = :a'), {'a': str(audit_id)})}
        displayed = 'DISPLAYED' in kinds
        return {
            'readable': True, 'found': True, 'source': 'tables',
            'outcome': row['outcome'], 'served': row['served'],
            'displayed': displayed, 'owner_reviewed': 'OWNER_REVIEWED' in kinds,
            # Same three states the view defines, in the same precedence: display
            # is proof of viewing, and no amount of serving becomes one.
            'view_state': ('VIEWED' if displayed
                           else ('SERVED_NOT_VIEWED' if row['served']
                                 else 'GENERATED_NOT_SERVED')),
        }
    except Exception as exc:  # noqa: BLE001
        return {'readable': False, 'found': False, 'reason': type(exc).__name__}
