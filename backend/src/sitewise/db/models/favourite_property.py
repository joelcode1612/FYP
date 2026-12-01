import uuid
from datetime import datetime

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class FavouriteProperty(SQLModel, table=True):
    """One saved catalogue property for one account.

    ``property_id`` holds the catalogue's text id (``EP-01051``, ...). It is a
    soft reference validated at write time — the catalogue schema belongs to
    the import pipeline, so the database does not enforce a foreign key into
    it — and a saved id that later leaves the catalogue is reported as
    unresolved on read rather than silently dropped.
    """

    __tablename__ = "favorite_property"
    __table_args__ = (
        UniqueConstraint("user_id", "property_id", name="uq_favorite_property_user_property"),
        # ``public``, not ``fyp``. The live table in the deployed application
        # database is ``public.favorite_property``: 477 rows, ``favorite_id``
        # uuid primary key, ``property_id`` varchar, and a foreign key to
        # ``users.user_id`` -- exactly this model's shape.
        #
        # This was pinned to ``fyp``, where no such table exists, so every read
        # raised ``UndefinedTable`` and ``GET /saved-properties/me`` answered
        # 500. Because starting a *new* assessment requires the property to be
        # on the caller's shortlist, that 500 also made "Create assessment"
        # impossible for any property not already saved.
        #
        # ``fyp.favourite_properties`` is a different legacy table (bigint
        # ``id``, 0 rows) and must not be substituted.
        {"schema": "public", "info": {"externally_managed": True}},
    )

    favorite_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="public.users.user_id")
    property_id: str = Field(nullable=False, max_length=64)
    created_at: datetime = Field(default_factory=datetime.utcnow)
