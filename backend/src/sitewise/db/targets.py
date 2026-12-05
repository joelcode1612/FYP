"""Central research database target checks; role credentials remain separate."""
from sqlalchemy.engine import make_url

from sitewise.core.config import settings


def verified_research_url(raw: str):
    """Refuse endpoint drift before opening a connection (no credentials logged)."""
    primary = make_url(settings.database_url)
    candidate = make_url(raw)
    if (candidate.drivername != 'postgresql+psycopg2'
            or not candidate.database
            or candidate.database != settings.m2_expected_database
            or (candidate.host, candidate.port, candidate.database)
            != (primary.host, primary.port, primary.database)):
        raise ValueError('RESEARCH_DATABASE_TARGET_MISMATCH')
    return candidate
