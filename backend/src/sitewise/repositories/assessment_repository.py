import uuid
from typing import Optional

from sqlalchemy import func
from sqlmodel import Session, select

from sitewise.db.models.assessment import Assessment


class AssessmentRepository:
    """Persistence for web assessments, always scoped to one owner."""

    def __init__(self, session: Session):
        self.session = session

    def create(self, assessment: Assessment) -> Assessment:
        self.session.add(assessment)
        self.session.commit()
        self.session.refresh(assessment)
        return assessment

    def save(self, assessment: Assessment) -> Assessment:
        self.session.add(assessment)
        self.session.commit()
        self.session.refresh(assessment)
        return assessment

    def delete(self, assessment: Assessment) -> None:
        """Legacy callers share the same coordinator; no marketplace-only delete."""
        from sitewise.services.assessment_discard_service import AssessmentDiscardService
        AssessmentDiscardService(self.session.get_bind()).discard(
            assessment.assessment_id, assessment.user_id)

    def get_by_id(self, assessment_id: uuid.UUID) -> Optional[Assessment]:
        return self.session.get(Assessment, assessment_id)

    def get_by_user_and_property(
        self, user_id: uuid.UUID, property_id: str
    ) -> Optional[Assessment]:
        return self.session.exec(
            select(Assessment).where(
                Assessment.user_id == user_id,
                Assessment.property_id == property_id,
            )
        ).first()

    def list_by_user(
        self, user_id: uuid.UUID, limit: int = 50, offset: int = 0
    ) -> list[Assessment]:
        statement = (
            select(Assessment)
            .where(Assessment.user_id == user_id)
            .order_by(Assessment.updated_at.desc(), Assessment.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.exec(statement).all())

    def list_by_ids_for_user(
        self, user_id: uuid.UUID, assessment_ids
    ) -> list[Assessment]:
        """One owner-scoped read for a supplementary page of records."""
        ids = list(assessment_ids)
        if not ids:
            return []
        statement = (
            select(Assessment)
            .where(
                Assessment.user_id == user_id,
                Assessment.assessment_id.in_(ids),
            )
            .order_by(Assessment.updated_at.desc(), Assessment.created_at.desc())
        )
        return list(self.session.exec(statement).all())

    def summary_counts_by_user(self, user_id: uuid.UUID) -> dict[str, int]:
        """Replace three separate list-metadata scans with one grouped read."""
        row = self.session.exec(
            select(
                func.count().label('total'),
                func.count().filter(
                    Assessment.report_generated_at.is_not(None)
                ).label('reports_total'),
                func.count().filter(
                    Assessment.property_selected_at.is_not(None)
                ).label('reports_openable_total'),
            ).select_from(Assessment).where(Assessment.user_id == user_id)
        ).one()
        return {
            'total': int(row[0]),
            'reports_total': int(row[1]),
            'reports_openable_total': int(row[2]),
        }

    def count_by_user(self, user_id: uuid.UUID) -> int:
        return int(
            self.session.exec(
                select(func.count()).select_from(Assessment).where(Assessment.user_id == user_id)
            ).one()
        )

    def count_reports_by_user(self, user_id: uuid.UUID) -> int:
        """Count assessments whose report was frozen into a snapshot.

        A frozen snapshot is one fact about a report, not the fact that the
        report exists: the report page composes the document from stored
        evidence on read and never writes ``report_generated_at``, so this
        count is 0 for a workspace whose reports all render. Use
        :meth:`count_openable_reports_by_user` for "can be opened".
        """
        from sqlalchemy import func

        return int(
            self.session.exec(
                select(func.count()).select_from(Assessment).where(
                    Assessment.user_id == user_id,
                    Assessment.report_generated_at.is_not(None),
                )
            ).one()
        )

    def count_openable_reports_by_user(self, user_id: uuid.UUID) -> int:
        """Count assessments whose report page can render.

        The precondition is the report subject: a record with no selected
        property has nothing to report on. This is a rendering fact and says
        nothing about whether the evidence is present, authorized or withheld
        — every section of the composed document states that for itself.
        """
        from sqlalchemy import func

        return int(
            self.session.exec(
                select(func.count()).select_from(Assessment).where(
                    Assessment.user_id == user_id,
                    Assessment.property_selected_at.is_not(None),
                )
            ).one()
        )

    def most_recent(self, user_id: uuid.UUID) -> Optional[Assessment]:
        return self.session.exec(
            select(Assessment)
            .where(Assessment.user_id == user_id)
            .order_by(Assessment.updated_at.desc(), Assessment.created_at.desc())
            .limit(1)
        ).first()
