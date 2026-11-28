"""Event mapping for role-specific notifications, persisted in caller transactions."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import text
from sqlmodel import Session

from sitewise.repositories.notification_repository import NotificationRepository

logger = logging.getLogger("sitewise.notifications")


class NotificationService:
    """Maps committed-workflow intents to notifications without changing state."""

    def __init__(self, session: Session):
        self.session = session
        self.repository = NotificationRepository(session)

    def _property(self, property_id: int) -> dict[str, Any] | None:
        row = self.session.execute(text("""
            SELECT p.owner_user_id, p.name, a.agent_id
              FROM fyp.rental_properties p
              LEFT JOIN fyp.agent_listing_assignment a ON a.listing_id=p.id
             WHERE p.id=:id
        """), {"id": property_id}).mappings().first()
        return dict(row) if row else None

    def _agent_user_id(self, agent_id: int | None):
        if agent_id is None:
            return None
        try:
            from sitewise.core.supabase_admin import SupabaseAdminService

            profile = SupabaseAdminService().get_agent_profile_by_id(int(agent_id))
            return (profile or {}).get("user_id")
        except Exception:  # notification delivery must not break a valid workflow
            logger.warning("Could not resolve notification recipient for agent %s", agent_id, exc_info=True)
            return None

    def _admins(self) -> list[Any]:
        return list(self.session.execute(text("""
            SELECT user_id FROM public.users
             WHERE lower(role) IN ('admin','administrator')
               AND account_status='active'
        """)).scalars().all())

    def _create(self, recipient, property_id, event_type, reference, title, message,
                component, action, assignment_id=None):
        if recipient is None:
            return
        self.repository.create(
            recipient_user_id=recipient, property_id=property_id,
            assignment_id=assignment_id, event_type=event_type,
            event_reference=reference, title=title, message=message,
            rejected_component=component, action_type=action,
        )

    @staticmethod
    def _reference(value=None):
        return value or uuid.uuid4()

    def rejected(self, property_id: int, component: str, reason: str,
                 *, event_reference=None, assignment_id=None) -> None:
        info = self._property(property_id)
        if not info:
            return
        reference = self._reference(event_reference)
        name = info.get("name") or f"Property #{property_id}"
        owner, agent = info.get("owner_user_id"), self._agent_user_id(info.get("agent_id"))
        if component == "ownership":
            self._create(owner, property_id, "ownership_rejected", reference,
                         "Ownership Correction Required", reason,
                         component, "resubmit_ownership", assignment_id)
            self._create(agent, property_id, "ownership_correction_wait", reference,
                         "Awaiting Owner Correction",
                         "Your inspection remains submitted. The owner needs to correct the ownership evidence. No action is required from you.",
                         component, "view_property", assignment_id)
            return
        component = component if component in ("property", "inspection", "panorama") else "property"
        title, action = {
            "property": ("Property Details Correction Required", "correct_property_details"),
            "inspection": ("Inspection Correction Required", "correct_inspection"),
            "panorama": ("Panorama Correction Required", "recapture_panorama"),
        }[component]
        event = f"{component}_rejected"
        self._create(agent, property_id, event, reference, title,
                     f"{name}: {reason}", component, action, assignment_id)
        if component == "panorama":
            owner_title = "Awaiting Agent Correction"
            owner_message = "Your Agent is correcting the rejected 360° panorama. No action is required from you."
        else:
            owner_title = "Awaiting Agent Correction"
            owner_message = f"Your Agent is correcting the rejected {component.replace('_', ' ')} information. No action is required from you."
        self._create(owner, property_id, f"{event}_owner_wait", reference,
                     owner_title, owner_message, component, "view_property", assignment_id)

    def approved(self, property_id: int, *, event_reference=None, assignment_id=None) -> None:
        info = self._property(property_id)
        if not info:
            return
        reference = self._reference(event_reference)
        self._create(info.get("owner_user_id"), property_id, "property_approved", reference,
                     "Property Approved", "Your property has been verified and published successfully.",
                     None, "view_property", assignment_id)
        self._create(self._agent_user_id(info.get("agent_id")), property_id,
                     "inspection_approved", reference, "Inspection Approved",
                     "Your property inspection has been approved and the listing is now published.",
                     None, "view_property", assignment_id)

    def resubmitted(self, property_id: int, scope: str, *, submitter_id,
                    listing_status: str, ownership_status: str,
                    event_reference=None, assignment_id=None,
                    is_resubmission: bool = True) -> None:
        info = self._property(property_id)
        if not info:
            return
        reference = self._reference(event_reference)
        outstanding = [
            label for label, status in (("property information", listing_status), ("ownership evidence", ownership_status))
            if status in ("rejected", "information_requested")
        ]
        if not is_resubmission and scope == "ownership":
            title = "Ownership Evidence Submitted"
            message = "An owner submitted ownership evidence for administrator review."
        elif not is_resubmission:
            title = "New Inspection Ready for Review"
            message = "An Agent submitted a property inspection for administrator review."
        elif outstanding:
            title = "Evidence Resubmitted — Corrections Still Outstanding"
            message = "Corrected evidence was submitted. Still awaiting correction: " + ", ".join(outstanding) + "."
        else:
            title = "Corrected Evidence Ready for Review"
            message = "Corrected evidence was resubmitted and is ready for administrator review."
        for admin_id in self._admins():
            self._create(admin_id, property_id, "evidence_resubmitted", reference,
                         title, message, None, "review_property", assignment_id)
        owner = info.get("owner_user_id")
        agent = self._agent_user_id(info.get("agent_id"))
        if not is_resubmission and scope == "ownership":
            recipient = self._agent_user_id(info.get("agent_id"))
            title = "Ownership Evidence Submitted"
            message = "The owner submitted ownership evidence. No action is required from you while it is reviewed."
        elif not is_resubmission:
            recipient = owner
            title = "Inspection Submitted"
            message = "Your Agent submitted the inspection for administrator review."
        elif scope == "ownership":
            recipient = agent if str(submitter_id) == str(owner) else owner
            title = "Ownership Evidence Resubmitted"
            message = "The owner resubmitted ownership evidence."
            if listing_status in ("rejected", "information_requested"):
                message += " Agent corrections remain outstanding."
            else:
                message += " The inspection remains submitted while the administrator reviews the update."
        else:
            recipient = owner if str(submitter_id) != str(owner) else agent
            title = "Agent Inspection Resubmitted"
            message = "The Agent resubmitted corrected inspection evidence."
            if ownership_status in ("rejected", "information_requested"):
                message += " Ownership corrections remain outstanding."
            else:
                message += " The update is awaiting administrator review."
        self._create(recipient, property_id, "participant_resubmission_update", reference,
                     title, message, None, "view_property", assignment_id)

    def assignment_event(self, property_id: int, event: str, *, recipient,
                        title: str, message: str, action: str) -> None:
        self._create(recipient, property_id, event, self._reference(), title,
                     message, None, action, property_id)
