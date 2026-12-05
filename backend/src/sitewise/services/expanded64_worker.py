"""Background dispatcher and readiness probe for durable enrichment jobs."""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Any

from sqlalchemy import bindparam, text
from sqlmodel import Session

from sitewise.core.config import settings
from sitewise.db.session import engine
from sitewise.services.expanded64_enrichment import VERSION, JOB_KEYS, run_next

logger = logging.getLogger(__name__)

# Process-local lifecycle. ``start()`` is called once from FastAPI's lifespan;
# readiness must be separate from the general health probe because a healthy
# API can still have a dead enrichment thread and never drain a recovery queue.
_lock = threading.Lock()
_stop: threading.Event | None = None
_thread: threading.Thread | None = None
_last_error: str | None = None
_last_success_at: datetime | None = None
_processed = 0


def _work(stop: threading.Event) -> None:
    global _last_error, _last_success_at, _processed
    while not stop.is_set():
        try:
            with Session(engine) as session:
                job = run_next(session)
            if job:
                _processed += 1
                _last_success_at = datetime.now()
                _last_error = None
                continue
        except Exception as exc:  # noqa: BLE001 - one bad tick must not kill the worker
            _last_error = type(exc).__name__
            logger.warning(
                "Expanded64 worker could not process its queue (%s)", type(exc).__name__
            )
            stop.wait(15)
            continue
        stop.wait(2)


def start() -> tuple[threading.Event, threading.Thread]:
    """Start the worker once and return its stop signal and thread."""
    global _stop, _thread
    with _lock:
        if _stop is not None and _thread is not None and _thread.is_alive():
            return _stop, _thread
        _stop = threading.Event()
        _thread = threading.Thread(
            target=_work, args=(_stop,), name="expanded64-enrichment", daemon=True
        )
        _thread.start()
        return _stop, _thread


def is_running() -> bool:
    with _lock:
        return _thread is not None and _thread.is_alive()


def status() -> dict[str, Any]:
    """Readiness derived from the thread, queue schema and queue depth."""
    with _lock:
        alive = _thread is not None and _thread.is_alive()
        snapshot = {
            "running": alive,
            "thread_name": _thread.name if _thread is not None else None,
            "last_error": _last_error,
            "last_success_at": _last_success_at.isoformat() if _last_success_at else None,
            "jobs_processed": _processed,
            "calculation_version": VERSION,
        }
    queue_table = "fyp.property_enrichment_category"
    try:
        with Session(engine) as session:
            present = session.execute(
                text("select to_regclass(:name)"), {"name": queue_table}
            ).scalar()
            snapshot["queue_table"] = queue_table if present else None
            if present:
                snapshot["pending_jobs"] = int(
                    session.execute(
                        text(
                            "select count(*) from fyp.property_enrichment_category "
                            "where category in :categories "
                            "and (status = 'pending' or "
                            "     (status = 'running' and started_at < now() - interval '5 minutes'))"
                        ).bindparams(bindparam("categories", expanding=True)),
                        {"categories": list(JOB_KEYS)},
                    ).scalar_one()
                )
    except Exception as exc:  # noqa: BLE001 - readiness must never 500
        snapshot["queue_error"] = type(exc).__name__
    ready = (
        alive
        and snapshot.get("queue_table") == queue_table
        and not snapshot.get("queue_error")
    )
    snapshot["ready"] = ready
    snapshot["status"] = "running" if ready else "unavailable"
    snapshot["raster_configured"] = bool(settings.sitewise_age_raster_dir)
    return snapshot
