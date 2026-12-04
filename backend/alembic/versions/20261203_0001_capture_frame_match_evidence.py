"""360° capture: complete geometric matching evidence on capture_frame_matches.

Revision ID: 0022_capture_match_evidence
Revises: 0021_capture_frame_images

Additive and non-destructive. Column set and types are copied verbatim from the
authoritative definition in ``backend/migrations/sql/
20261201_0100_capture_frame_match_evidence.sql`` — no type is invented here.

* ``relative_rotation``  JSONB            — [x, y, z, w] of the measured
                                            R_b⁻¹ R_a; NULL for a refused pair.
* ``detector``           VARCHAR(8)       — which cascade detector decided.
* ``rotation_disagreement_deg`` DOUBLE PRECISION.
* ``a/b_checksum_sha256`` VARCHAR(64)     — the exact photograph bytes the
                                            verdict describes; a recaptured
                                            photograph invalidates the row.
* ``a/b_geometry_sha256`` VARCHAR(64)     — camera geometry digest at match time.
* ``match_config_sha256`` VARCHAR(64)     — cascade version + thresholds.
* ``plan_geometry_sha256`` VARCHAR(64)    — the session's stored capture plan.

Existing rows keep their statistics columns and read as "statistics only": the
loader treats missing evidence as NOT reusable, never as an error. No row is
rewritten, no NOT NULL is introduced, and primary key / foreign keys are
untouched. Guarded and safe to re-run.

Missing on ``Final_Location_Analysis`` until this revision ran, which is what
produced ``UndefinedColumn: column "relative_rotation" does not exist`` during
pair-evidence persistence.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0022_capture_match_evidence"
down_revision = "0021_capture_frame_images"
branch_labels = None
depends_on = None

TABLE = "capture_frame_matches"
SCHEMA = "fyp"

# (column, type) copied from migrations/sql/20261201_0100_*.sql.
COLUMNS: tuple[tuple[str, str], ...] = (
    ("relative_rotation", "JSONB"),
    ("detector", "VARCHAR(8)"),
    ("rotation_disagreement_deg", "DOUBLE PRECISION"),
    ("a_checksum_sha256", "VARCHAR(64)"),
    ("b_checksum_sha256", "VARCHAR(64)"),
    ("a_geometry_sha256", "VARCHAR(64)"),
    ("b_geometry_sha256", "VARCHAR(64)"),
    ("match_config_sha256", "VARCHAR(64)"),
    ("plan_geometry_sha256", "VARCHAR(64)"),
)


def _existing_columns(bind) -> set[str]:
    inspector = sa.inspect(bind)
    return {
        column["name"]
        for column in inspector.get_columns(TABLE, schema=SCHEMA)
    }


def upgrade() -> None:
    bind = op.get_bind()
    present = _existing_columns(bind)
    for name, column_type in COLUMNS:
        if name in present:
            continue
        # ADD COLUMN IF NOT EXISTS is the authoritative form; the guard keeps
        # the no-op explicit and makes partial applications convergent.
        op.execute(
            f"ALTER TABLE {SCHEMA}.{TABLE} "
            f"ADD COLUMN IF NOT EXISTS {name} {column_type}"
        )


def downgrade() -> None:
    bind = op.get_bind()
    present = _existing_columns(bind)
    for name, _column_type in reversed(COLUMNS):
        if name in present:
            op.execute(
                f"ALTER TABLE {SCHEMA}.{TABLE} DROP COLUMN IF EXISTS {name}"
            )
