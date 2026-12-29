import hashlib
import secrets
from types import SimpleNamespace
from uuid import uuid4

import pytest

from classes import mds_camera_integration
from classes.mds_camera_pairing import (
    CameraBinding, CameraPairingConflict, CameraPairingStore, CameraProposal, PREVIEW_PREFIX,
)
from classes.api_auth_runtime import APIAuthRuntime, authorize_http_request, authorize_websocket_request
from classes.api_exposure_policy import APIExposurePolicy


def test_standalone_camera_does_not_start_the_mds_integration(tmp_path, monkeypatch):
    controller = SimpleNamespace(camera_only=True)
    exposure = SimpleNamespace(bind_host="127.0.0.1", cors_allowed_origins=("https://camera.test",),
                               allowed_hosts=("camera.test",))
    auth = SimpleNamespace(browser_sessions_enabled=True, session_cookie_secure=True,
                           allow_unauthenticated_media_streaming=False,
                           user_store=SimpleNamespace(path=tmp_path / "users.json"))
    instance = str(uuid4())
    monkeypatch.setattr(mds_camera_integration, "INSTANCE_ID", instance)
    monkeypatch.setattr(mds_camera_integration, "camera_instance_id", lambda: instance)
    monkeypatch.setattr(mds_camera_integration, "mds_installed", lambda: False)
    assert mds_camera_integration.CameraIntegration.from_runtime(controller, exposure, auth) is None

    monkeypatch.setattr(mds_camera_integration, "mds_installed", lambda: True)
    assert mds_camera_integration.CameraIntegration.from_runtime(controller, exposure, auth) is not None


@pytest.fixture
def pairing(tmp_path):
    now = [1_800_000_000]
    store = CameraPairingStore(tmp_path / "camera-pairing.json", clock=lambda: now[0])
    binding = CameraBinding(
        pairing_id=uuid4(),
        station_id=uuid4(), station_origin="https://station.test", project_id="project",
        node_uuid=uuid4(), runtime_mode="sitl", hw_id=1,
        instance_id=uuid4(), camera_origin="https://camera.test",
    )

    def request(kind="connect", revision=0, **updates):
        bearer = PREVIEW_PREFIX + secrets.token_urlsafe(32)
        proposal = CameraProposal(**{
            "operation_id": uuid4(), "kind": kind, "expected_revision": revision,
            "binding": binding, "expires_at": now[0] + 240,
            "preview_expires_at": now[0] + 86400,
            "verifier": hashlib.sha256(bearer.encode()).hexdigest(), **updates,
        })
        return proposal, bearer

    return store, now, binding, request


def test_approval_is_local_explicit_and_survives_reload(pairing):
    store, _, _, request = pairing
    proposal, bearer = request()
    assert store.stage(proposal) == store.stage(proposal)
    assert store.authenticate(bearer) is None
    consent = store.pending_consent()
    assert consent["comparison"] == proposal.operation_id.hex[:6].upper()
    assert proposal.verifier not in str(consent)
    result = store.approve(proposal.operation_id, administrator="local-admin", accept=True)
    loaded = CameraPairingStore(store.path, clock=store.clock)
    assert loaded.stage(proposal) == result
    assert loaded.authenticate(bearer) == proposal
    assert bearer not in store.path.read_text()
    assert store.path.stat().st_mode & 0o777 == 0o600


def test_decline_and_revoke_win_over_delayed_operations(pairing):
    store, _, binding, request = pairing
    first, first_token = request()
    store.stage(first)
    declined = store.approve(first.operation_id, administrator="local-admin", accept=False)
    assert store.stage(first) == declined
    assert store.authenticate(first_token) is None

    next_proposal, next_token = request(revision=1)
    store.stage(next_proposal)
    store.approve(next_proposal.operation_id, administrator="local-admin", accept=True)
    rotation, rotating_token = request("rotate", revision=2)
    store.stage(rotation)
    assert store.authenticate(next_token) == next_proposal
    assert store.authenticate(rotating_token) == rotation
    revoked = store.revoke(uuid4(), binding=binding, expected_revision=1)
    assert revoked["state"] == "revoked"
    assert store.authenticate(next_token) is None
    assert store.authenticate(rotating_token) is None
    with pytest.raises(CameraPairingConflict):
        store.confirm_rotation(rotation.operation_id)
    assert store.stage(rotation) == {
        "operation_id": str(rotation.operation_id), "state": "approval_required", "revision": revoked["revision"],
    }


def test_missing_local_grant_requests_approval_without_writing(pairing):
    store, _, _, request = pairing
    proposal, bearer = request(kind="rotate", revision=7)
    receipt = {"operation_id": str(proposal.operation_id), "state": "approval_required", "revision": 0}
    assert store.stage(proposal) == store.stage(proposal) == receipt
    assert not store.path.exists()
    assert store.authenticate(bearer) is None


def test_disconnect_after_total_local_store_loss_confirms_absence_once(pairing):
    store, _, binding, request = pairing
    operation = uuid4()
    absent = {"operation_id": str(operation), "state": "approval_absent", "revision": 8}
    assert store.revoke(operation, binding=binding, expected_revision=7) == absent
    assert CameraPairingStore(store.path).revoke(operation, binding=binding, expected_revision=7) == absent

    with pytest.raises(CameraPairingConflict):
        store.stage(request(revision=7)[0])
    proposal, bearer = request(revision=8)
    store.stage(proposal)
    with pytest.raises(CameraPairingConflict):
        store.revoke(uuid4(), binding=binding, expected_revision=10)
    store.approve(proposal.operation_id, administrator="local-admin", accept=True)
    with pytest.raises(CameraPairingConflict):
        store.revoke(uuid4(), binding=binding, expected_revision=10)
    assert store.authenticate(bearer) == proposal


def test_retained_approval_still_allows_rotation_after_preview_expiry(pairing):
    store, now, _, request = pairing
    approved, old = request()
    store.stage(approved)
    store.approve(approved.operation_id, administrator="local-admin", accept=True)
    now[0] = approved.preview_expires_at
    rotation, new = request(kind="rotate", revision=1)
    assert store.stage(rotation)["state"] == "pending"
    assert store.authenticate(old) is None
    assert store.authenticate(new) == rotation
    assert store.authenticate(new, committed_only=True) is None


def test_rotation_requires_current_binding_and_has_bounded_overlap(pairing):
    store, now, binding, request = pairing
    proposal, bearer = request()
    store.stage(proposal)
    store.approve(proposal.operation_id, administrator="local-admin", accept=True)
    other, _ = request("rotate", revision=1, binding=binding.model_copy(update={"project_id": "other"}))
    with pytest.raises(CameraPairingConflict):
        store.stage(other)
    rotation, rotating_token = request("rotate", revision=1)
    store.stage(rotation)
    now[0] = rotation.expires_at
    assert store.authenticate(rotating_token) is None
    assert store.authenticate(bearer) == proposal
    replacement, replacement_token = request("rotate", revision=1)
    store.stage(replacement)
    result = store.confirm_rotation(replacement.operation_id)
    assert store.confirm_rotation(replacement.operation_id) == result
    assert store.authenticate(bearer) is None
    assert store.authenticate(replacement_token) == replacement


def test_expired_pending_proposal_cannot_be_approved(pairing):
    store, now, _, request = pairing
    proposal, bearer = request()
    store.stage(proposal)
    now[0] = proposal.expires_at
    assert store.pending_consent() is None
    assert store.status(proposal.operation_id)["state"] == "expired"
    assert store.authenticate(bearer) is None
    with pytest.raises(CameraPairingConflict):
        store.approve(proposal.operation_id, administrator="local-admin", accept=True)


def test_a_declined_proposal_can_be_cancelled_before_its_station_gets_the_receipt(pairing):
    store, _, binding, request = pairing
    proposal, _ = request()
    store.stage(proposal)
    store.approve(proposal.operation_id, administrator="local-admin", accept=False)
    cancelled = store.revoke(uuid4(), binding=binding, expected_revision=0)
    assert cancelled["state"] == "revoked"
    other, token = request(revision=2, binding=binding.model_copy(update={"pairing_id": uuid4()}))
    store.stage(other)
    store.approve(other.operation_id, administrator="local-admin", accept=True)
    # A late withdrawal can acknowledge absence without touching the new grant.
    original = store.path.read_bytes()
    assert store.revoke(uuid4(), binding=binding, expected_revision=0)["state"] == "approval_absent"
    assert store.path.read_bytes() == original
    assert store.authenticate(token) == other


def test_preview_bearer_is_rejected_on_every_non_context_surface(pairing):
    store, _, _, request = pairing
    proposal, token = request()
    store.stage(proposal)
    store.approve(proposal.operation_id, administrator="local-admin", accept=True)
    runtime = APIAuthRuntime(mode="local_compat", camera_preview=SimpleNamespace(
        origin="https://camera.test",
        authenticate=lambda bearer, host, **options: (
            store.authenticate(bearer, **options) if host == "camera.test" else None
        ),
    ))
    exposure = APIExposurePolicy("127.0.0.1", "trusted_lan_legacy", ("https://camera.test",), ("camera.test",))
    options = dict(runtime=runtime, headers={"Authorization": "Bearer " + token},
                   host_header="camera.test", client_host="192.0.2.123", exposure_policy=exposure)
    assert authorize_http_request(method="GET", path="/api/v1/integration/context", **options).allowed
    for method, path in (("GET", "/api/v1/auth/session"), ("GET", "/video_feed"),
                         ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/integration/connection")):
        assert not authorize_http_request(method=method, path=path, **options).allowed
    assert not authorize_websocket_request(path="/ws/video_feed", **options).allowed
    assert not authorize_websocket_request(path="/ws/webrtc_signaling", **options).allowed


def test_other_station_cannot_displace_a_renewable_approval(pairing):
    store, now, binding, propose = pairing
    first, token = propose(preview_expires_at=now[0] + 241)
    store.stage(first)
    approved = store.approve(first.operation_id, administrator="admin", accept=True)
    other = binding.model_copy(update={"station_id": uuid4(), "pairing_id": uuid4(),
                                       "station_origin": "https://new.test"})
    now[0] += 5
    request, second_token = propose(binding=other, revision=1)
    original = store.path.read_bytes()
    rejection = {"state": "station_in_use", "operation_id": str(request.operation_id), "revision": 1}
    assert store.stage(request) == rejection
    assert store.authenticate(token) == first
    revoke = uuid4()
    absent = {"state": "approval_absent", "operation_id": str(revoke), "revision": 1}
    assert store.revoke(revoke, binding=other, expected_revision=1) == absent
    now[0] = first.preview_expires_at
    assert store.stage(request) == rejection
    assert store.pending_consent() is None
    assert store.status(first.operation_id) == approved
    assert store.path.read_bytes() == original
    store.revoke(uuid4(), binding=binding, expected_revision=1)
    with pytest.raises(CameraPairingConflict):
        store.stage(request)
    assert store.authenticate(second_token) is None
    fresh, _ = propose(binding=other, revision=2)
    assert store.stage(fresh)["state"] == "pending"


def test_rejected_connect_and_absence_require_exact_installation_and_distinct_pairing(pairing):
    store, _, binding, propose = pairing
    first, _ = propose()
    store.stage(first)
    store.approve(first.operation_id, administrator="admin", accept=True)
    for change in ({"station_id": uuid4()}, {"instance_id": uuid4(), "pairing_id": uuid4()}):
        wrong = binding.model_copy(update=change)
        with pytest.raises(CameraPairingConflict):
            store.stage(propose(binding=wrong, revision=1)[0])
        with pytest.raises(CameraPairingConflict):
            store.revoke(uuid4(), binding=wrong, expected_revision=1)
    another = binding.model_copy(update={"pairing_id": uuid4()})
    with pytest.raises(CameraPairingConflict):
        store.revoke(uuid4(), binding=another, expected_revision=2)
    rotation, _ = propose("rotate", revision=1)
    store.stage(rotation)
    original = store.path.read_bytes()
    assert store.revoke(uuid4(), binding=another, expected_revision=1)["state"] == "approval_absent"
    assert store.path.read_bytes() == original
    assert store.confirm_rotation(rotation.operation_id)["state"] == "approved"


def test_withdrawal_cannot_clear_or_replay_an_unrelated_pending_proposal(pairing):
    store, now, binding, propose = pairing
    other = binding.model_copy(update={"pairing_id": uuid4()})
    pending, _ = propose()
    store.stage(pending)
    with pytest.raises(CameraPairingConflict):
        store.revoke(uuid4(), binding=other, expected_revision=0)
    assert store.pending_consent()["operation_id"] == str(pending.operation_id)
    now[0] = pending.expires_at
    delayed, _ = propose(binding=other)
    assert store.revoke(uuid4(), binding=other, expected_revision=0)["state"] == "approval_absent"
    with pytest.raises(CameraPairingConflict):
        store.stage(delayed)


def test_receipts_require_the_original_installation_on_the_verified_transport(pairing, monkeypatch):
    store, _, binding, propose = pairing
    initial, _ = propose()
    store.stage(initial)
    store.approve(initial.operation_id, administrator="admin", accept=True)
    camera = mds_camera_integration.CameraIntegration(binding.camera_origin, store)
    enrollment = {"node_uuid": str(binding.node_uuid), "hw_id": 1, "runtime_mode": "sitl"}
    monkeypatch.setattr(camera, "_installed", lambda: (str(binding.instance_id), enrollment))
    other = binding.model_copy(update={"station_id": uuid4(), "pairing_id": uuid4()})
    candidate, _ = propose(revision=1, binding=other)
    stage = {"version": 1, "operation": "stage", "proposal": candidate.model_dump(mode="json")}
    revoke = {"version": 1, "operation": "revoke", "operation_id": str(uuid4()),
              "expected_revision": 1, "binding": other.model_dump(mode="json")}
    assert camera.local_request(stage)["state"] == "station_in_use"
    assert camera.local_request(revoke)["state"] == "approval_absent"
    for field in ("node_uuid", "instance_id"):
        for request in (stage, revoke):
            data = request.get("proposal", request)["binding"]
            data[field] = str(uuid4())
            with pytest.raises(ValueError, match="another installation"):
                camera.local_request(request)
            data[field] = str(getattr(other, field))


def test_local_removal_rechecks_the_exact_grant_and_cancels_pending_renewal(pairing):
    store, _, binding, propose = pairing
    initial, _ = propose()
    store.stage(initial)
    store.approve(initial.operation_id, administrator="admin", accept=True)
    stale = store.approval_review()
    rotation, token = propose("rotate", revision=1)
    store.stage(rotation)
    store.confirm_rotation(rotation.operation_id)
    current = store.approval_review()
    other = binding.model_copy(update={"station_id": uuid4(), "pairing_id": uuid4()})
    for review in (stale, current.model_copy(update={"binding": other}),
                   current.model_copy(update={"operation_id": uuid4()})):
        with pytest.raises(CameraPairingConflict):
            store.remove_approval(review)
    pending, next_token = propose("rotate", revision=2)
    store.stage(pending)
    assert store.authenticate(token) and store.authenticate(next_token)
    assert store.remove_approval(current)["state"] == "revoked"
    assert not store.authenticate(token) and not store.authenticate(next_token)
    with pytest.raises(CameraPairingConflict):
        store.confirm_rotation(pending.operation_id)
    fresh, fresh_token = propose(revision=3, binding=other)
    store.stage(fresh)
    store.approve(fresh.operation_id, administrator="admin", accept=True)
    with pytest.raises(CameraPairingConflict):
        store.remove_approval(current)
    assert store.authenticate(fresh_token) == fresh
