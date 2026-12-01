import uuid
from datetime import UTC, datetime

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class FavouriteProperty(SQLModel, table=True):
    """One saved catalogue property for one account.

    ``property_id`` holds the CATALOGUE text id (``EP-01051``, ``MD-01755``) --
    the primary key of ``fyp.catalogue_properties.id``. It is deliberately NOT
    ``fyp.rental_properties.id``: that is a ``bigint`` operational id and the
    two id spaces are not interchangeable. The reference is soft, validated at
    write time against the live catalogue, and a saved id that later leaves the
    catalogue is reported as ``unresolved`` on read rather than silently
    dropped. The database therefore enforces no foreign key into the catalogue.
    """

    __tablename__ = "favorite_property"
    __table_args__ = (
        UniqueConstraint("user_id", "property_id", name="uq_favorite_property_user_property"),
        # ``fyp``, not ``public``. Measured on 2026-12-01 against the database
        # ``backend/.env`` actually points at (``Final_Location_Analysis`` on
        # localhost:5432):
        #
        #   * ``to_regclass('fyp.favorite_property')``   -> fyp.favorite_property
        #   * ``to_regclass('public.favorite_property')`` -> NULL
        #   * 7 rows, 4 distinct users
        #   * ``favorite_id`` uuid PK, ``user_id`` uuid, ``property_id`` text,
        #     ``created_at`` timestamptz, UNIQUE (user_id, property_id)
        #
        # This pin has been flipped to ``public`` twice (commits 3954d927 and
        # 5cee5c07), each time on the strength of an older inventory. The
        # ``public`` table those commits describe was the pre-standardization
        # copy recorded in ``database_standardization/audit/local_inventory.json``
        # (3 rows, FK to users); the canonical-``fyp`` standardization moved the
        # records into ``fyp`` and dropped the ``public`` copy, so every read
        # raised ``UndefinedError: relation "public.favorite_property" does not
        # exist`` and ``GET /api/v1/saved-properties/me`` answered 500.
        #
        # Do NOT recreate ``public.favorite_property`` and do not substitute the
        # legacy ``favourite_properties`` table: that bigint-id table no longer
        # exists in this database either (``to_regclass`` returns NULL), and it
        # held a different shape.
        #
        # The PG18 test cluster (``project1_pg18_*`` on port 5544) carries its
        # own copy of this table under whatever schema its baseline defines;
        # tests never point at this database (see ``tests/conftest.py``).
        {"schema": "fyp", "info": {"externally_managed": True}},
    )

    favorite_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="public.users.user_id")
    property_id: str = Field(nullable=False, max_length=64)
    # Timezone-aware: the column is ``timestamptz``. A naive ``utcnow()`` was
    # written as local wall-clock time by the driver and shifted new rows by the
    # server's UTC offset (the stored rows are +08:00).
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
