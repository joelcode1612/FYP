from sqlalchemy import text
from sqlmodel import Session

from sitewise.core.exceptions import ModelUnavailableError, NotFoundError
from sitewise.ml.pu_expanded import expanded_prediction


class SuitabilityService:
    def __init__(self, session: Session, analytics: Session | None = None):
        self.session = session
        self.analytics = analytics or session

    def assess(self, property_id: int, user_preferences: dict | None = None) -> dict:
        """Return the same general association score as the catalogue."""
        row = self.session.execute(text("""
            SELECT catalogue_id, is_published, verification_status
            FROM fyp.rental_properties WHERE id = :id
        """), {"id": property_id}).mappings().one_or_none()
        if not row or not row["is_published"] or row["verification_status"] != "approved":
            raise NotFoundError("Published property not found")
        try:
            prediction = expanded_prediction(self.analytics, str(row["catalogue_id"] or property_id))
        except ModelUnavailableError as exc:
            prediction = {"available": False, "score": None, "reason": str(exc)}
        return {**prediction, "property_id": property_id, "components": {}, "prerequisites": []}
