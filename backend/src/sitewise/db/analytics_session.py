"""Analytics pool; defaults to DATABASE_URL via Settings.

ANALYTICS_DATABASE_URL remains an optional independently deployed analytics
source. The pool is separate so application ORM provisioning never acts on it.
"""

from sqlmodel import Session, create_engine

from sitewise.core.config import settings
from sitewise.db.pooling import engine_timeouts

analytics_engine = create_engine(
    settings.analytics_database_url,
    pool_pre_ping=True,
    echo=False,
    **engine_timeouts(settings.analytics_database_url),
)


def get_analytics_db():
    with Session(analytics_engine) as session:
        yield session
