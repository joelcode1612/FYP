import uuid
from datetime import UTC, datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class AiExplanation(SQLModel, table=True):
    """The assessment-scoped stored explanation.

    The schema is ``public``, and that is a correction rather than a preference.
    This model previously declared ``schema="fyp"``, which resolves to
    ``fyp.ai_explanation`` — a relation that **no database in this project has
    ever contained**. Checked on both clusters on 2026-11-27:

    * ``project1_pg18_migrated_tests`` on 5544: ``public.ai_explanation`` exists,
      ``fyp.ai_explanations`` (plural, recommendation-scoped) exists,
      ``fyp.ai_explanation`` does not.
    * ``project1_disposable_app`` on 5433: the same three facts.

    ``fyp.ai_explanations`` is a different table for a different feature
    (recommendation summaries: ``recommendation_id``, ``overall_summary``,
    ``strengths``, ``weaknesses``, ``contribution_order``), so the schema move
    never applied to this table. The PG18 baseline
    (``migrations/pg18/20261123_05_fyp_sitewise_schema.sql``) reproduces that
    plural table and does not reproduce this one, which is what a schema dump
    that never knew about this table would look like.

    The consequence of the wrong schema was silent: every read failed, and the
    service reported the failure as "nothing stored". Pointing at the table that
    exists reuses the existing store instead of creating a second one for a
    query to read.
    """

    __tablename__ = "ai_explanation"
    __table_args__ = {"schema": "public", "info": {"externally_managed": True}}

    explanation_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    property_id: Optional[int] = Field(default=None)  # legacy FK to public.property retired by migration 0005
    user_id: Optional[uuid.UUID] = Field(default=None, foreign_key="public.users.user_id")
    content: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
