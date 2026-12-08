"""Owner requests -> Agent accepts -> site inspection -> Agent submits for Admin.

Built on existing fyp.rental_properties + fyp.agent_listing_assignment.
Never trusts client-supplied account roles, owner ids or inspection status.
The DB migration in sql/01_agent_only_360_workflow.sql is required.
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlmodel import Session

from sitewise.core.supabase_admin import SupabaseAdminService
from sitewise.db.models.property_verification import VerificationAudit
from sitewise.db.session import get_db
from sitewise.dependencies import AuthenticatedUser, require_agent_mfa, require_property_owner
from sitewise.domain import rbac
from sitewise.repositories.fyp_property_repository import FypPropertyRepository
from sitewise.services.agent_inspection_policy import (
    OWNERSHIP_EVIDENCE_KEYS,
    REQUIRED_INSPECTION,
    agent_assignment,
    require_ready_for_admin,
    guard_enrichment_before_submit,
    agent_submission_readiness,
    completed_agent_panorama,
    ownership_proof_state,
    active_ownership_document,
    ownership_evidence_state,
    require_current_ownership_confirmation,
    require_submitted_ownership_proof,
)
from sitewise.services.notification_service import NotificationService
from sitewise.services.property_verification_service import (
    PropertyVerificationService,
    listing_completeness_errors,
    rental_listing,
)

router = APIRouter()
Db = Annotated[Session, Depends(get_db)]
Provider = Annotated[AuthenticatedUser, Depends(require_property_owner)]
Agent = Annotated[AuthenticatedUser, Depends(require_agent_mfa)]


class AgentRequest(BaseModel):
    agent_user_id: uuid.UUID


class AgentDecline(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


class AgentInspectionSubmission(BaseModel):
    panorama_id: uuid.UUID | None = None
    acknowledge_unavailable_population: bool = False


class InspectionInput(BaseModel):
    floor_area_verified: bool = False
    condition_verified: bool = False
    parking_verified: bool = False
    accessibility_verified: bool = False
    observed_floor_area_sqft: float | None = Field(default=None, gt=0, le=10_000_000)
    condition_notes: str = Field(default="", max_length=2000)
    parking_notes: str = Field(default="", max_length=2000)
    accessibility_notes: str = Field(default="", max_length=2000)


def _owner_property(
    session: Session, property_id: int, user: AuthenticatedUser, *, for_update: bool = False,
) -> dict:
    if rbac.canonical_role(user.role) != rbac.ROLE_OWNER:
        raise HTTPException(status_code=403, detail="Only Property Owners may request an Agent.")
    repo = FypPropertyRepository(session)
    row = repo.owner_listing(property_id)
    if row is None or str(row["owner_user_id"]) != str(user.user_id):
        raise HTTPException(status_code=404, detail="Owned property not found.")
    if for_update:
        row = repo.owner_listing(property_id, for_update=True)
        if row is None or str(row["owner_user_id"]) != str(user.user_id):
            raise HTTPException(status_code=404, detail="Owned property not found.")
    return row


def _agent_profile(session: Session, user_id: uuid.UUID) -> dict:
    # Require active role in authoritative local profile as well as the
    # Supabase agent profile. No direct client-supplied agent_id is accepted.
    local = session.execute(text("""
       SELECT user_id, full_name FROM public.users
        WHERE user_id=:uid AND role='agent' AND account_status='active'
    """), {"uid": str(user_id)}).mappings().first()
    if local is None:
        raise HTTPException(status_code=422, detail="Selected Agent is not an active Agent account.")
    try:
        profile = SupabaseAdminService().get_agent_profile(user_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Agent directory temporarily unavailable.") from exc
    if not profile or profile.get('agent_id') is None:
        raise HTTPException(status_code=422, detail="Selected Agent is not registered.")
    return {"agent_id": int(profile['agent_id']),
            "agent_user_id": str(user_id),
            "display_name": (profile.get('agent_name') or local['full_name'] or 'Property Agent')}


@router.get('/agents')
def available_agents(session: Db, user: Provider) -> dict:
    if rbac.canonical_role(user.role) != rbac.ROLE_OWNER:
        raise HTTPException(status_code=403, detail="Only owners may browse Agents for assignment.")
    try:
        profiles = SupabaseAdminService().list_agent_profiles()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Agent directory temporarily unavailable.") from exc
    result = []
    for profile in profiles:
        uid = profile.get('user_id')
        if not uid:
            continue
        row = session.execute(text("""
            SELECT full_name FROM public.users
             WHERE user_id=:uid AND role='agent' AND account_status='active'
        """), {"uid": str(uid)}).mappings().first()
        if row and profile.get('agent_id') is not None:
            result.append({'user_id': str(uid),
                           'name': profile.get('agent_name') or row['full_name'] or 'Property Agent'})
    return {'data': result}


@router.get('/properties/{property_id}/assignment')
def owner_assignment(property_id: int, session: Db, user: Provider) -> dict:
    listing = _owner_property(session, property_id, user)
    missing = listing_completeness_errors(listing, require_availability=False)
    row = session.execute(text("""
        SELECT agent_id, workflow_status, requested_at, responded_at, submitted_at,
               panorama_uploaded_at, inspection_updated_at, decline_reason, inspection_data
          FROM fyp.agent_listing_assignment WHERE listing_id=:pid
    """), {'pid': property_id}).mappings().first()
    proof_status = session.execute(text("""
        SELECT status FROM fyp.verification_document
         WHERE property_id=:pid AND verification_type='ownership' AND document_type='ownership_proof'
         ORDER BY uploaded_at DESC LIMIT 1
    """), {'pid': property_id}).scalar()
    ownership_status = session.execute(text("""
        SELECT ownership_status FROM fyp.property_verification WHERE property_id=:pid
    """), {'pid': property_id}).scalar()
    available, count = ownership_proof_state(session, property_id)
    if available:
        proof_status = 'active'
    elif count or proof_status == 'active':
        proof_status = 'missing_file'
    agent_evidence = ownership_evidence_state(
        session, {'inspection_data': (dict(row or {}).get('inspection_data') or {})}, property_id
    )
    summary = {
        'missing_required_fields': missing,
        'ownership_proof_status': proof_status,
        'ownership_review_status': ownership_status or 'not_submitted',
        'ownership_correction_requested': agent_evidence['correction_requested'],
        'ownership_confirmed': agent_evidence['confirmed'],
    }
    if row is None:
        return {'data': None, **summary}
    data = dict(row)
    for key in ('requested_at','responded_at','submitted_at',
                'panorama_uploaded_at','inspection_updated_at'):
        if data.get(key) is not None:
            data[key] = data[key].isoformat()
    try:
        profile = SupabaseAdminService().get_agent_profile_by_id(int(data['agent_id']))
        data['agent_name'] = (profile or {}).get('agent_name')
        data['agent_user_id'] = (profile or {}).get('user_id')
    except Exception:
        data['agent_name'] = None
        data['agent_user_id'] = None
    return {'data': data, **summary}


def _require_requestable_listing(prop: dict) -> None:
    if prop['is_published'] or prop['verification_status'] not in ('draft','rejected'):
        raise HTTPException(status_code=409, detail="This property cannot be reassigned while in review or published.")
    # The Agent's assignment is explicitly the opportunity to collect missing
    # information. The completeness gate remains mandatory at Admin submit.


def _submit_ownership_for_agent_request(
    session: Session, property_id: int, user: Provider,
) -> None:
    """Record the Owner's ownership submission alongside the Agent request.

    The Owner sends proof and the Agent request in ONE operation. Uploading a
    readable document used to satisfy ``require_submitted_ownership_proof``
    while leaving ``property_verification.ownership_status`` at
    ``not_submitted``. The Agent's authoritative readiness classifier then
    reported ``await_owner_proof`` forever, even though the document was
    present and the assignment had been accepted.

    This writes only the SUBMISSION state ("pending", never "verified"). The
    assigned Agent still reviews and confirms the current document, and the
    Administrator keeps the existing approval step.
    """
    existing = session.execute(text("""
        SELECT ownership_status FROM fyp.property_verification
         WHERE property_id=:pid
    """), {'pid': int(property_id)}).scalar()
    if existing is None:
        session.execute(text("""
            INSERT INTO fyp.property_verification
              (verification_id, property_id, listing_status, ownership_status,
               submitted_by, publication_eligible, version, created_at, updated_at)
            VALUES (:vid, :pid, 'not_submitted', 'pending',
                    :uid, FALSE, 1, now(), now())
        """), {
            'vid': uuid.uuid4(),
            'pid': int(property_id),
            'uid': str(user.user_id),
        })
    elif existing in ('not_submitted', 'rejected', 'information_requested'):
        session.execute(text("""
            UPDATE fyp.property_verification
               SET ownership_status='pending', submitted_by=:uid,
                   version=coalesce(version, 1) + 1, updated_at=now()
             WHERE property_id=:pid
        """), {'pid': int(property_id), 'uid': str(user.user_id)})
    else:
        # A live review or verified state is never downgraded by a repeat
        # Agent request.
        return
    session.add(VerificationAudit(
        property_id=int(property_id),
        verification_id=_ownership_verification_id(session, property_id),
        verification_type='ownership',
        previous_status=existing or 'not_submitted',
        new_status='pending',
        action='ownership_submitted',
        reason='Ownership proof submitted with the Agent request.',
    ))


@router.post('/properties/{property_id}/request-agent')
def request_agent(property_id: int, payload: AgentRequest, session: Db, user: Provider) -> dict:
    _require_requestable_listing(_owner_property(session, property_id, user))
    agent = _agent_profile(session, payload.agent_user_id)
    # Lock the listing before checking the assignment, matching the owner edit path.
    _require_requestable_listing(_owner_property(session, property_id, user, for_update=True))
    require_submitted_ownership_proof(session, property_id)
    _submit_ownership_for_agent_request(session, property_id, user)
    primary_photo = session.execute(text("""
        SELECT 1
          FROM fyp.property_photos
         WHERE property_id = :pid
           AND is_primary IS TRUE
           AND NULLIF(BTRIM(url), '') IS NOT NULL
         LIMIT 1
    """), {'pid': property_id}).first()
    if primary_photo is None:
        raise HTTPException(
            status_code=422,
            detail='Upload a property photo before requesting an Agent.',
        )
    current = session.execute(text("""
        SELECT workflow_status, agent_id FROM fyp.agent_listing_assignment
         WHERE listing_id=:pid FOR UPDATE
    """), {'pid': property_id}).mappings().first()
    if current and current['workflow_status'] == 'requested':
        if int(current['agent_id']) == int(agent['agent_id']):
            return {'data': {'property_id': property_id, 'assignment_status': 'requested',
                             'agent_name': agent['display_name'], 'already_requested': True}}
        raise HTTPException(status_code=409, detail="A different Agent request is already active for this property.")
    if current and current['workflow_status'] in ('accepted', 'submitted'):
        raise HTTPException(status_code=409, detail="A live Agent request already exists for this property.")
    if current and current['workflow_status'] == 'needs_correction':
        raise HTTPException(status_code=409, detail="The assigned Agent must complete the open correction.")
    # Existing assignment row is updated in place; never invent another listing.
    session.execute(text("""
        INSERT INTO fyp.agent_listing_assignment
          (listing_id,agent_id,assigned_by_user_id,created_at,updated_at,
           workflow_status,requested_at,responded_at,inspection_data,
           inspection_updated_at,panorama_tour_id,panorama_uploaded_at,
           submitted_at,decline_reason)
        VALUES (:pid,:aid,:uid,now(),now(),'requested',now(),NULL,'{}'::jsonb,
                NULL,NULL,NULL,NULL,NULL)
        ON CONFLICT (listing_id) DO UPDATE SET
          agent_id=excluded.agent_id, assigned_by_user_id=excluded.assigned_by_user_id,
          workflow_status='requested',requested_at=now(),responded_at=NULL,
          -- Preserve compatible evidence for a repeat request to the same Agent.
          inspection_data=CASE
            WHEN fyp.agent_listing_assignment.agent_id=excluded.agent_id
            THEN fyp.agent_listing_assignment.inspection_data
            ELSE '{}'::jsonb END,
          inspection_updated_at=CASE
            WHEN fyp.agent_listing_assignment.agent_id=excluded.agent_id
            THEN fyp.agent_listing_assignment.inspection_updated_at
            ELSE NULL END,
          panorama_tour_id=CASE
            WHEN fyp.agent_listing_assignment.agent_id=excluded.agent_id
            THEN fyp.agent_listing_assignment.panorama_tour_id
            ELSE NULL END,
          panorama_uploaded_at=CASE
            WHEN fyp.agent_listing_assignment.agent_id=excluded.agent_id
            THEN fyp.agent_listing_assignment.panorama_uploaded_at
            ELSE NULL END,
          submitted_at=NULL,decline_reason=NULL,updated_at=now()
    """), {'pid':property_id,'aid':agent['agent_id'],'uid':str(user.user_id)})
    NotificationService(session).assignment_event(
        property_id, "inspection_requested", recipient=agent.get("agent_user_id"),
        title="New Inspection Request",
        message=f"You have been assigned to inspect {(_owner_property(session, property_id, user).get('name') or f'Property #{property_id}') }.",
        action="view_property",
    )
    session.commit()
    return {'data': {'property_id': property_id, 'assignment_status':'requested',
                     'agent_name': agent['display_name']}}



# SITEWISE_AGENT_DETAILS_COMPLETION_V1
# Owner-supplied values are immutable in this completion route. Corrections of
# existing facts continue through the separate Agent proposal / Admin review.
class AgentMissingDetails(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    property_type: str | None = Field(default=None, max_length=60)
    address: str | None = Field(default=None, min_length=3, max_length=300)
    city: str | None = Field(default=None, min_length=2, max_length=80)
    state: str | None = Field(default=None, min_length=2, max_length=80)
    postcode: str | None = Field(default=None, pattern=r"^\d{5}$")
    rental_price: float | None = Field(default=None, gt=0, le=10_000_000)
    size_sqft: float | None = Field(default=None, gt=0, le=10_000_000)


def _agent_missing_detail_view(session: Session, property_id: int, agent) -> dict:
    row = agent_assignment(session, property_id, agent)
    listing = rental_listing(session, property_id)
    if listing is None:
        raise HTTPException(status_code=404, detail='Property not found.')
    fields = {key: listing.get(key) for key in AgentMissingDetails.model_fields}
    from sitewise.services.agent_inspection_policy import owner_evidence_edit_block
    # The read model must not advertise an edit the write path now refuses.
    # An Owner-created listing stays read-only until the Owner's readable
    # ownership proof has been submitted; an Agent-created listing (no owner)
    # keeps its existing rules.
    owner_block = (
        owner_evidence_edit_block(session, property_id)
        if listing.get('owner_user_id') is not None else None
    )
    return {'data': {
        'property_id': property_id,
        'fields': fields,
        'missing_required_fields': listing_completeness_errors(
            listing, require_availability=False),
        'editable': row['workflow_status'] in ('accepted', 'needs_correction')
                    and not row['is_published']
                    and row['verification_status'] in (
                        'draft', 'rejected', 'information_requested')
                    and owner_block is None,
        'read_only_reason': owner_block,
    }}


@router.get('/properties/{property_id}/details')
def agent_missing_details(property_id: int, session: Db, agent: Agent) -> dict:
    # Authorized assignment lookup happens on every read, not in the client.
    return _agent_missing_detail_view(session, property_id, agent)


@router.patch('/properties/{property_id}/details')
def complete_agent_missing_details(
    property_id: int, payload: AgentMissingDetails, session: Db, agent: Agent,
) -> dict:
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail='Provide at least one property detail to update.')
    # Keep this compatibility route on the canonical listing update path. It
    # applies the same field validation, assignment authorization, audit,
    # location refresh and inspection-evidence invalidation as the full form.
    from sitewise.api.v1.properties import OwnerDraftRequest, update_own_listing

    return update_own_listing(
        property_id, OwnerDraftRequest(**updates), session, agent
    )

def _respond(property_id: int, session: Session, user: AuthenticatedUser,
             *, accept: bool, reason: str | None = None) -> dict:
    row = agent_assignment(session, property_id, user)
    if row['workflow_status'] != 'requested':
        raise HTTPException(status_code=409, detail="Only new or legacy Agent requests can be answered.")
    status = 'accepted' if accept else 'declined'
    session.execute(text("""
        UPDATE fyp.agent_listing_assignment
           SET workflow_status=:status, responded_at=now(), updated_at=now(),
               decline_reason=:reason
         WHERE listing_id=:pid AND agent_id=:aid
           AND workflow_status = 'requested'
    """), {'status': status, 'reason': reason, 'pid': property_id, 'aid':row['agent_id']})
    owner_id = session.execute(text(
        "SELECT owner_user_id FROM fyp.rental_properties WHERE id=:pid"
    ), {"pid": property_id}).scalar_one_or_none()
    NotificationService(session).assignment_event(
        property_id, "inspection_accepted" if accept else "inspection_request_declined",
        recipient=owner_id,
        title="Agent Accepted Request" if accept else "Agent Declined Request",
        message=("Your Agent accepted the property verification request."
                 if accept else f"Your Agent declined the verification request. {reason or ''}".strip()),
        action="view_property",
    )
    session.commit()
    return {'data': {'property_id': property_id, 'assignment_status':status}}


@router.post('/properties/{property_id}/accept')
def accept_request(property_id: int, session: Db, agent: Agent) -> dict:
    return _respond(property_id, session, agent, accept=True)


@router.post('/properties/{property_id}/decline')
def decline_request(property_id: int, payload: AgentDecline, session: Db, agent: Agent) -> dict:
    return _respond(property_id, session, agent, accept=False, reason=payload.reason)


# SITEWISE_READINESS_V1
# Read-only preview of the SAME requirements enforced by the final submit path.
# Never create/modify property, assignment, verification or panorama rows here.
@router.get('/properties/{property_id}/inspection')
def inspection_status(property_id: int, session: Db, agent: Agent) -> dict:
    row = agent_assignment(session, property_id, agent)
    listing = rental_listing(session, property_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Assigned property not found.")
    panorama_id = completed_agent_panorama(session, property_id, agent)
    population = session.execute(text(
        "SELECT status FROM fyp.property_enrichment_category "
        "WHERE property_id=:pid AND category='population'"
    ), {"pid": property_id}).scalar()
    readiness = agent_submission_readiness(
        session, property_id, row, listing, panorama_id
    )
    # Read real active ownership evidence; never synthesize a verification.
    ownership_proof = bool(session.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM fyp.verification_document
             WHERE property_id=:pid AND verification_type='ownership'
               AND status='active'
        )
    """), {'pid': property_id}).scalar())
    ownership_documents = session.execute(text("""
        SELECT document_id, original_filename, mime_type, file_size, uploaded_at
          FROM fyp.verification_document
         WHERE property_id=:pid AND verification_type='ownership'
           AND status='active'
         ORDER BY uploaded_at DESC
    """), {'pid': property_id}).mappings().all() if row['workflow_status'] in (
        'requested', 'accepted', 'needs_correction', 'submitted'
    ) else []
    return {'data': {
      'ownership_proof_available': ownership_proof,
      'ownership_evidence': ownership_evidence_state(session, row, property_id),
      'ownership_documents': [
          {**dict(document), 'document_id': str(document['document_id']),
           'uploaded_at': document['uploaded_at'].isoformat()
               if document.get('uploaded_at') else None}
          for document in ownership_documents
      ],
      'assignment_status': row['workflow_status'],
      'submission_readiness': readiness,
      'checklist': row['inspection_data'] or {},
      'missing_required_fields': listing_completeness_errors(listing, require_availability=False),
      'panorama_uploaded': panorama_id is not None,
      'panorama_id': panorama_id,
      'panorama_requires_recapture': False,
      'population_requires_acknowledgement': readiness['population_acknowledgement_required'],
      'can_capture': row['workflow_status'] in ('accepted','needs_correction')
                     and not row['is_published'] and row['verification_status'] not in ('pending','approved','under_review'),
    }}


@router.patch('/properties/{property_id}/inspection')
def save_inspection(property_id: int, payload: InspectionInput, session: Db, agent: Agent) -> dict:
    row = agent_assignment(session, property_id, agent, writable=True)
    evidence = payload.model_dump()
    # Ownership review state belongs to the server. Merge it back so saving
    # the four on-site checks can never erase a confirmation or correction.
    previous = row.get('inspection_data') or {}
    for key in OWNERSHIP_EVIDENCE_KEYS:
        if key in previous:
            evidence[key] = previous[key]
    result = session.execute(text("""
        UPDATE fyp.agent_listing_assignment
           SET inspection_data=CAST(:data AS jsonb),inspection_updated_at=now(),updated_at=now()
         WHERE listing_id=:pid AND agent_id=:aid
    """), {'pid':property_id,'aid':row['agent_id'],'data':json.dumps(evidence)})
    if result.rowcount != 1:
        raise HTTPException(status_code=409, detail="Assignment changed during inspection; refresh.")
    session.commit()
    return {'data': {'checklist':evidence,'saved':True}}


# ---------------------------------------------------------------------------
# Preliminary ownership-evidence review by the ASSIGNED Agent.
# This is not Admin verification. It is tied to the exact document id, so a
# replacement automatically invalidates it. No schema change: the current
# marker lives in the assignment's existing inspection_data JSON and every
# transition is recorded in fyp.verification_audit.
# ---------------------------------------------------------------------------


class OwnershipEvidenceDecision(BaseModel):
    document_id: uuid.UUID
    note: str | None = Field(default=None, max_length=2000)


class OwnershipCorrectionRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


def _ownership_verification_id(session: Session, property_id: int):
    return session.execute(text(
        "SELECT verification_id FROM fyp.property_verification WHERE property_id=:pid"
    ), {'pid': int(property_id)}).scalar()


def _store_ownership_evidence(
    session: Session, property_id: int, agent_id: int, data: dict,
    action: str, reason: str | None,
) -> None:
    result = session.execute(text("""
        UPDATE fyp.agent_listing_assignment
           SET inspection_data=CAST(:data AS jsonb), inspection_updated_at=now(), updated_at=now()
         WHERE listing_id=:pid AND agent_id=:aid
    """), {'pid': int(property_id), 'aid': int(agent_id), 'data': json.dumps(data)})
    if result.rowcount != 1:
        raise HTTPException(status_code=409, detail='Assignment changed during ownership review; refresh.')
    session.add(VerificationAudit(
        property_id=int(property_id),
        verification_id=_ownership_verification_id(session, property_id),
        verification_type='ownership',
        action=action,
        reason=reason,
    ))


def _agent_ownership_data(assignment: dict) -> dict:
    data = dict(assignment.get('inspection_data') or {})
    for key in OWNERSHIP_EVIDENCE_KEYS:
        data.pop(key, None)
    return data


@router.post('/properties/{property_id}/ownership/confirm')
def confirm_ownership_evidence(
    property_id: int, payload: OwnershipEvidenceDecision, session: Db, agent: Agent,
) -> dict:
    assignment = agent_assignment(session, property_id, agent, writable=True)
    document = active_ownership_document(session, property_id)
    if document is None or str(document['document_id']) != str(payload.document_id):
        raise HTTPException(
            status_code=409,
            detail='This ownership document is no longer the active version; refresh and review the current file.',
        )
    readable, _ = ownership_proof_state(session, property_id)
    if not readable:
        raise HTTPException(status_code=409, detail='The ownership proof file cannot be opened on this server.')
    data = _agent_ownership_data(assignment)
    confirmed_at = datetime.now(UTC).isoformat()
    data.update({
        'ownership_confirmed_document_id': str(payload.document_id),
        'ownership_confirmed_at': confirmed_at,
        'ownership_confirmed_by': str(agent.user_id),
    })
    reason = f"document={payload.document_id}; agent={agent.user_id}"
    if payload.note:
        reason += f"; note={payload.note.strip()}"
    _store_ownership_evidence(session, property_id, assignment['agent_id'], data,
                             'ownership_evidence_confirmed', reason[:2000])
    session.commit()
    return {'data': {'ownership_evidence': ownership_evidence_state(
        session, {**assignment, 'inspection_data': data}, property_id
    )}}


@router.post('/properties/{property_id}/ownership/request-correction')
def request_ownership_correction(
    property_id: int, payload: OwnershipCorrectionRequest, session: Db, agent: Agent,
) -> dict:
    assignment = agent_assignment(session, property_id, agent, writable=True)
    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail='Enter the ownership correction reason.')
    data = _agent_ownership_data(assignment)
    data['ownership_correction_requested'] = reason
    data['ownership_correction_requested_at'] = datetime.now(UTC).isoformat()
    _store_ownership_evidence(session, property_id, assignment['agent_id'], data,
                             'ownership_correction_requested_by_agent', reason)
    info = session.execute(text(
        'SELECT name, owner_user_id FROM fyp.rental_properties WHERE id=:pid'
    ), {'pid': int(property_id)}).mappings().first()
    title = 'Ownership Evidence Correction Required'
    message = f"{(info or {}).get('name') or f'Property #{property_id}'}: {reason}"
    NotificationService(session).assignment_event(
        property_id, 'ownership_correction_requested',
        recipient=(info or {}).get('owner_user_id'), title=title, message=message,
        action='update_ownership_proof',
    )
    session.commit()
    return {'data': {'ownership_evidence': ownership_evidence_state(
        session, {**assignment, 'inspection_data': data}, property_id
    )}}


@router.post('/properties/{property_id}/ownership/send-to-agent')
def send_updated_ownership_to_agent(
    property_id: int, session: Db, user: Provider,
) -> dict:
    """Owner hands a replacement proof to the assigned Agent — never to Admin."""
    _owner_property(session, property_id, user)
    readable, _ = ownership_proof_state(session, property_id)
    if not readable:
        raise HTTPException(status_code=409, detail='Upload a readable ownership proof first.')
    row = session.execute(text("""
        SELECT agent_id, workflow_status, inspection_data
          FROM fyp.agent_listing_assignment WHERE listing_id=:pid FOR UPDATE
    """), {'pid': int(property_id)}).mappings().first()
    if row is None or row['agent_id'] is None:
        raise HTTPException(status_code=409, detail='No assigned Agent is available to review updated proof.')
    if row['workflow_status'] not in ('accepted', 'needs_correction', 'submitted'):
        raise HTTPException(status_code=409, detail='The Agent assignment is not active.')
    data = dict(row['inspection_data'] or {})
    if not data.get('ownership_correction_requested'):
        raise HTTPException(status_code=409, detail='There is no outstanding ownership correction to send.')
    note = str(data['ownership_correction_requested'])
    for key in OWNERSHIP_EVIDENCE_KEYS:
        data.pop(key, None)
    # Keep the assignment open so the Agent reviews the replacement and can
    # resubmit without repeating the physical inspection or panorama.
    status = 'accepted' if row['workflow_status'] == 'needs_correction' else row['workflow_status']
    result = session.execute(text("""
        UPDATE fyp.agent_listing_assignment
           SET inspection_data=CAST(:data AS jsonb), workflow_status=:status,
               inspection_updated_at=now(), updated_at=now()
         WHERE listing_id=:pid AND agent_id=:aid
    """), {'pid': int(property_id), 'aid': int(row['agent_id']),
           'data': json.dumps(data), 'status': status})
    if result.rowcount != 1:
        raise HTTPException(status_code=409, detail='Assignment changed while sending proof; refresh.')
    session.add(VerificationAudit(
        property_id=int(property_id),
        verification_id=_ownership_verification_id(session, property_id),
        verification_type='ownership',
        action='ownership_proof_sent_to_agent',
        reason=note[:2000],
    ))
    info = session.execute(text(
        'SELECT name FROM fyp.rental_properties WHERE id=:pid'
    ), {'pid': int(property_id)}).scalar()
    try:
        profile = SupabaseAdminService().get_agent_profile_by_id(int(row['agent_id'])) or {}
        agent_user_id = profile.get('user_id')
    except Exception:
        agent_user_id = None
    NotificationService(session).assignment_event(
        property_id, 'ownership_proof_sent_to_agent',
        recipient=agent_user_id,
        title='Updated Ownership Proof Ready for Review',
        message=f"{(info or f'Property #{property_id}')}: the Owner uploaded replacement ownership evidence.",
        action='review_ownership_proof',
    )
    session.commit()
    return {'data': {'assignment_status': status, 'ownership_evidence': ownership_evidence_state(
        session, {'inspection_data': data}, property_id
    )}}


@router.post('/properties/{property_id}/submit')
def submit_verified_property(
    property_id: int, session: Db, agent: Agent, payload: AgentInspectionSubmission | None = None
) -> dict:
    payload = payload or AgentInspectionSubmission()
    # Preflight lists every actionable gap instead of failing only after capture.
    assignment = agent_assignment(session, property_id, agent)
    listing = rental_listing(session, property_id)
    if listing is None:
        raise HTTPException(status_code=404, detail='Assigned property not found.')
    panorama_id = completed_agent_panorama(
        session, property_id, agent,
        str(payload.panorama_id) if payload.panorama_id else None,
    )
    readiness = agent_submission_readiness(
        session, property_id, assignment, listing, panorama_id,
    )
    if not readiness['ready']:
        raise HTTPException(
            status_code=409,
            detail={'code': 'agent_submission_not_ready',
                    'blockers': readiness['blockers']},
        )
    evidence = require_ready_for_admin(
        session, property_id, agent, str(payload.panorama_id) if payload.panorama_id else None
    )
    guard_enrichment_before_submit(
        session, property_id, acknowledged=payload.acknowledge_unavailable_population
    )
    # One complete package: ownership evidence (confirmed by this Agent) and
    # the listing inspection move to pending in the same transaction.
    result = PropertyVerificationService(session).submit(
        property_id, agent.user_id, scope='full', role=agent.role,
        panorama_id=evidence['completed_panorama_id'],
    )
    return {'data': result, 'stage': 'pending_admin_review'}
