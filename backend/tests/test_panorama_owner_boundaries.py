"""Regression checks for panorama image seams and candidate access boundaries."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import numpy as np
import pytest
from fastapi import HTTPException

from sitewise.api.v1 import capture_360 as api
from sitewise.core.exceptions import NotFoundError
from sitewise.db.models.capture_360 import CaptureSession, Panorama
from sitewise.panorama.seam_blend import _output_delta, composite_seams
from sitewise.services import provider_scope


def test_uniform_owner_has_no_seam():
    width, height = 16, 8
    size = width * height
    colors = np.zeros(size * 3, dtype=np.uint8)
    owners = np.zeros(size, dtype=np.int16)
    stats = composite_seams(
        output=colors.copy(),
        width=width,
        height=height,
        best_colour=colors,
        second_colour=colors,
        best_weight=np.ones(size, dtype=np.float32),
        second_weight=np.full(size, 0.1, dtype=np.float32),
        best_frame=owners,
        second_frame=owners + 1,
        channel_gains=[1.0] * 6,
        min_weight=0.0001,
    )
    assert stats.seam_pixels == 0


def test_rgb_difference_is_symmetric():
    pixels = np.array([0, 0, 0, 4, 8, 12], dtype=np.uint8)
    first, second = np.array([0]), np.array([1])
    assert _output_delta(pixels, first, second)[0] == 8
    assert _output_delta(pixels, second, first)[0] == 8


@pytest.fixture
def candidate(monkeypatch):
    capture = CaptureSession(property_id="42", owner_id=uuid4(), status="completed")
    panorama = Panorama(
        session_id=capture.id, property_id="42", storage_path="candidate.jpg",
        width=1024, height=512,
    )
    db = Mock()
    agent = SimpleNamespace(user_id=capture.owner_id, role="agent")
    active_id = uuid4()
    db.execute.return_value.mappings.return_value.first.return_value = {
        "agent_id": 7, "workflow_status": "accepted",
        "panorama_id": active_id, "verification_status": "draft", "is_published": False,
    }
    db.execute.return_value.first.return_value = (active_id,)
    monkeypatch.setattr(provider_scope, "agent_id_for_user", lambda _: 7)
    monkeypatch.setattr(api.svc, "ensure_property_access", Mock())
    monkeypatch.setattr(api.svc, "get_capture_session", Mock(return_value=capture))
    monkeypatch.setattr(api.svc, "get_panorama", Mock(return_value=panorama))
    return db, agent, capture, panorama, active_id


def test_lookup_uses_read_permission_and_returns_active_reference(monkeypatch, candidate):
    db, agent, _, panorama, active_id = candidate
    assignment = db.execute.return_value.mappings.return_value.first.return_value
    assignment["workflow_status"] = "submitted"
    pending = Mock(return_value=panorama)
    monkeypatch.setattr(api.svc, "pending_agent_panorama", pending)

    result = api.property_panorama(42, db, agent, pending_candidate=True)

    assert result["panoramaId"] == str(panorama.panorama_id)
    assert result["activePanoramaId"] == str(active_id)
    pending.assert_called_once_with(
        db, property_id=42, user_id=agent.user_id, active_panorama_id=active_id,
    )


@pytest.mark.parametrize("access", ["owner", "other_agent", "wrong_property", "cancelled"])
def test_candidate_view_never_signs_an_unauthorized_preview(monkeypatch, candidate, access):
    db, agent, capture, panorama, _ = candidate
    sign = Mock()
    monkeypatch.setattr(api.capture_storage, "signed_view_url", sign)
    monkeypatch.setattr(api, "require_owner_published_view", Mock())
    if access == "owner":
        agent.role = "owner"
    elif access == "other_agent":
        agent.user_id = uuid4()
    elif access == "wrong_property":
        capture.property_id = "43"
    else:
        capture.status = "cancelled"

    with pytest.raises((HTTPException, NotFoundError)):
        api.view_panorama(panorama.panorama_id, db, agent)

    sign.assert_not_called()


@pytest.mark.parametrize("operation", ["accept", "cancel"])
def test_reassigned_agent_cannot_mutate_previous_agents_candidate(monkeypatch, candidate, operation):
    db, agent, capture, panorama, _ = candidate
    agent.user_id = uuid4()
    monkeypatch.setattr(api.svc, "require_mutable_capture_session", Mock(return_value=capture))
    accept = Mock()
    cancel = Mock()
    monkeypatch.setattr(api.svc, "accept_panorama_candidate", accept)
    monkeypatch.setattr(api.svc, "cancel_capture_session", cancel)

    with pytest.raises(NotFoundError):
        if operation == "accept":
            api.accept_panorama_candidate(
                capture.id, panorama.panorama_id, api.PanoramaAcceptRequest(), db, agent,
            )
        else:
            api.cancel_capture(capture.id, db, agent)

    accept.assert_not_called()
    cancel.assert_not_called()
