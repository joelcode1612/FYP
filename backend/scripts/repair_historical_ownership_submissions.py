"""Dry-run-first reconciliation of historical ownership submission state.

Why this exists
---------------
``/request-agent`` now records the Owner's ownership submission (``pending``)
in the same operation. Properties whose Agent request was created BEFORE that
fix have an active ownership document and an accepted assignment but still
carry ``fyp.property_verification.ownership_status = 'not_submitted'``. Their
Agent remains classified as ``await_owner_proof`` forever even though the
document is present.

This script repairs ONLY those historical records, and only when the evidence
supports the transition. It NEVER writes ``verified``, never downgrades a live
review state, never creates an assignment or document, and never deletes data.

Run from ``backend`` (READ ONLY by default):

    .venv/Scripts/python.exe scripts/repair_historical_ownership_submissions.py
    .venv/Scripts/python.exe scripts/repair_historical_ownership_submissions.py --apply

``--apply`` requires the same eligibility checks and is idempotent: it only
updates rows still at ``not_submitted``, so a second run repairs nothing.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "src"))

from sitewise.db.models.property_verification import VerificationAudit
from sitewise.db.session import engine
from sitewise.services import verification_storage

# Read-only diagnostic. Column names verified against fyp models, not assumed.
DIAGNOSTIC_SQL = """
SELECT p.id                                   AS property_id,
       p.name                                 AS property_title,
       p.owner_user_id                        AS owner_user_id,
       a.agent_id                             AS assigned_agent_id,
       a.workflow_status                      AS assignment_status,
       pv.ownership_status                    AS ownership_status,
       doc.document_id                        AS active_document_id,
       doc.storage_key                        AS storage_object_reference,
       doc.original_filename                  AS document_filename,
       doc.uploaded_by                        AS document_uploaded_by,
       a.inspection_data->>'ownership_correction_requested'
                                              AS ownership_correction_requested,
       EXISTS (
           SELECT 1 FROM fyp.verification_audit va
            WHERE va.property_id = p.id
              AND va.verification_type = 'ownership'
              AND va.action = 'evidence_uploaded'
       )                                      AS owner_upload_audited
  FROM fyp.agent_listing_assignment a
  JOIN fyp.rental_properties p ON p.id = a.listing_id
  LEFT JOIN fyp.property_verification pv ON pv.property_id = p.id
  LEFT JOIN LATERAL (
      SELECT document_id, storage_key, original_filename, uploaded_by
        FROM fyp.verification_document d
       WHERE d.property_id = p.id
         AND d.verification_type = 'ownership'
         AND d.status = 'active'
         AND d.storage_key IS NOT NULL AND btrim(d.storage_key) <> ''
       ORDER BY d.uploaded_at DESC
       LIMIT 1
  ) doc ON TRUE
 WHERE a.workflow_status IN ('accepted', 'needs_correction')
   AND (pv.ownership_status IS NULL OR pv.ownership_status = 'not_submitted')
 ORDER BY p.id
"""


def _readable(storage_key: str | None) -> bool:
    """Same authorized storage read the readiness classifier performs."""
    if not storage_key:
        return False
    try:
        path, size = verification_storage.open_document(str(storage_key))
        if size <= 0:
            return False
        with path.open("rb") as stream:
            return bool(stream.read(1))
    except Exception:  # noqa: BLE001 - an unreadable object is not evidence
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true",
        help="Apply the pending repair. Default: dry-run, no writes.",
    )
    args = parser.parse_args(argv)

    with Session(engine) as session:
        rows = [dict(r) for r in session.execute(text(DIAGNOSTIC_SQL)).mappings().all()]
        eligible: list[dict] = []
        skipped: list[dict] = []
        for row in rows:
            rid = int(row["property_id"])
            reasons = []
            if row["active_document_id"] is None:
                reasons.append("no active ownership document")
            if str(row["document_uploaded_by"] or "") != str(row["owner_user_id"] or ""):
                reasons.append("document was not uploaded by the property Owner")
            if not row["owner_upload_audited"]:
                reasons.append("no historical ownership upload audit event")
            if (row["ownership_correction_requested"] or "").strip():
                reasons.append("an ownership correction is outstanding")
            if not _readable(row["storage_object_reference"]):
                reasons.append("storage object is not readable")
            if reasons:
                skipped.append({"property_id": rid, "reasons": reasons})
            else:
                eligible.append(row)

        print(json.dumps({
            "mode": "apply" if args.apply else "dry-run",
            "diagnosed_properties": len(rows),
            "eligible_properties": len(eligible),
            "skipped_properties": len(skipped),
            "eligible": [
                {
                    "property_id": int(r["property_id"]),
                    "property_title": r["property_title"],
                    "owner_user_id": str(r["owner_user_id"]),
                    "assigned_agent_id": r["assigned_agent_id"],
                    "assignment_status": r["assignment_status"],
                    "current_ownership_status": r["ownership_status"],
                    "active_document_id": str(r["active_document_id"]),
                    "storage_object_reference": r["storage_object_reference"],
                    "ownership_correction_requested": None,
                }
                for r in eligible
            ],
            "skipped": skipped,
        }, indent=2, default=str))

        if not args.apply:
            return 0
        if not eligible:
            print(json.dumps({"repaired": 0}))
            return 0

        update = text("""
            UPDATE fyp.property_verification
               SET ownership_status = 'pending',
                   submitted_by = :owner_id,
                   version = coalesce(version, 1) + 1,
                   updated_at = now()
             WHERE property_id = :pid
               AND (ownership_status IS NULL OR ownership_status = 'not_submitted')
        """)
        repaired = 0
        for row in eligible:
            pid = int(row["property_id"])
            result = session.execute(update, {
                "pid": pid,
                "owner_id": str(row["owner_user_id"]),
            })
            if result.rowcount != 1:
                # Another process changed the state; never downgrade it.
                continue
            session.add(VerificationAudit(
                property_id=pid,
                verification_id=session.execute(text(
                    "SELECT verification_id FROM fyp.property_verification "
                    "WHERE property_id=:pid"
                ), {"pid": pid}).scalar(),
                verification_type="ownership",
                previous_status="not_submitted",
                new_status="pending",
                action="ownership_submitted",
                reason="Historical reconciliation: readable active Owner document "
                       "with an accepted Agent request.",
            ))
            repaired += 1
        session.commit()
        print(json.dumps({"repaired": repaired}))
    return 0


if __name__ == "__main__":  # pragma: no cover - manual operational script
    raise SystemExit(main())
