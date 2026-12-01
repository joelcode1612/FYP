"""In-process wake signals for the durable job loop (§7).

The panorama worker polls the durable queue every few seconds, which adds up
to one poll interval of dead latency to every capture-to-panorama request.
A wake event removes the *wait*, not the durability: the job still lives in
PostgreSQL, is still claimed with ``FOR UPDATE SKIP LOCKED``, and a missed or
spurious wake changes nothing except how soon the next poll happens.

This module deliberately imports nothing from the application. Any module in
the request path can notify without creating an import cycle, and a second
poll loop (the cloud-sync sweeper) can wait on its own event without
interacting with the job loop's.
"""

from __future__ import annotations

import threading

_JOBS_WAKE = threading.Event()
_CLOUD_SYNC_WAKE = threading.Event()


def notify_job_ready() -> None:
    """Wake the panorama job loop. Call *after* the DB commit lands."""
    _JOBS_WAKE.set()


def notify_cloud_sync_ready() -> None:
    """Wake the cloud-sync sweeper. Call *after* the DB commit lands."""
    _CLOUD_SYNC_WAKE.set()


def wait_for_jobs(timeout: float) -> None:
    """Block until a job wake or [timeout] elapses; clears the signal."""
    _JOBS_WAKE.wait(timeout)
    _JOBS_WAKE.clear()


def wait_for_cloud_sync(timeout: float) -> None:
    """Block until a cloud-sync wake or [timeout] elapses; clears the signal."""
    _CLOUD_SYNC_WAKE.wait(timeout)
    _CLOUD_SYNC_WAKE.clear()


__all__ = [
    "notify_cloud_sync_ready",
    "notify_job_ready",
    "wait_for_cloud_sync",
    "wait_for_jobs",
]
