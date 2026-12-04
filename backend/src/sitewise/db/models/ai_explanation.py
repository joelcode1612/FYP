import uuid
from datetime import UTC, datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class AiExplanation(SQLModel, table=True):
    """The assessment-scoped stored explanation.

    The schema is ``fyp``. ``fyp.ai_explanation`` is the canonical table in the
    authoritative local database (``Final_Location_Analysis``) and in the
    canonical contract (``database_standardization/TABLE_MAPPING.csv``):
    ``explanation_id`` uuid primary key, integer ``property_id``,
    ``user_id`` uuid, ``content`` text, ``created_at`` timestamptz.

    An earlier revision pointed this model at ``public`` after auditing a
    *different* cluster (``project1_pg18_migrated_tests`` on 5544), where the
    table lives in ``public``. In the authoritative database there is no
    ``public.ai_explanation``, so every read raised ``UndefinedTable`` and the
    service reported the failure as "nothing stored".

    ``fyp.ai_explanations`` (plural) is a different, retired table for
    recommendation summaries and must not be substituted.
    """

    __tablename__ = "ai_explanation"
    __table_args__ = {"schema": "fyp", "info": {"externally_managed": True}}

    explanation_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    property_id: Optional[int] = Field(default=None)  # legacy FK to public.property retired by migration 0005
    user_id: Optional[uuid.UUID] = Field(default=None, foreign_key="public.users.user_id")
    content: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
