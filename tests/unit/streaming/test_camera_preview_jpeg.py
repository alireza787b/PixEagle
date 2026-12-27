"""The station preview credential can open only its own receive-only JPEG feed."""

from dataclasses import replace
import time
from unittest.mock import Mock

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from classes import api_v1_integration, frame_publisher, mds_camera_integration
from classes.api_exposure_policy import APIExposurePolicy
from classes.frame_publisher import CaptureStamp, FramePublisher
from classes.mds_camera_integration import CameraIntegration
from classes.parameters import Parameters
from tests.unit.core_app.test_mds_camera_pairing import pairing  # noqa: F401
from tools.native_integration_fixture import create_app

CAMERA = "https://camera.test"
CAMERA_SOCKET = "wss://camera.test"
CONTEXT_PATH = "/api/v1/integration/context"
CONFIG_PATH = "/api/v1/streams/client-config"
VIDEO_PATH = "/ws/video_feed"
CAPABILITIES = {
    "type": "stream_capabilities", "adaptive_dimensions": True, "latest_frame_ack": True,
    "delivery_token": "fixture-initial-nonce",
}


@pytest.fixture
def ready_camera(pairing, tmp_path, monkeypatch):
    store, now, binding, proposal = pairing
    initial, token = proposal()
    store.stage(initial)
    store.approve(initial.operation_id, administrator="local-admin", accept=True)

    def mds_installed():
        return {"node_uuid": str(binding.node_uuid), "hw_id": binding.hw_id, "runtime_mode": binding.runtime_mode}

    instance = str(binding.instance_id)
    monkeypatch.setattr(mds_camera_integration, "INSTANCE_ID", instance)
    monkeypatch.setattr(mds_camera_integration, "_mds_installation", mds_installed)
    monkeypatch.setattr(mds_camera_integration, "camera_instance_id", lambda: instance)
    monkeypatch.setattr(api_v1_integration, "INSTANCE_ID", instance)
    monkeypatch.setattr(frame_publisher, "INSTANCE_ID", instance)

    app = create_app(port=8091, audit_path=tmp_path / "audit.jsonl", no_aircraft=True)
    owner = app.state.fixture_owner
    owner.exposure_policy = APIExposurePolicy("127.0.0.1", "trusted_lan_legacy", (CAMERA,), ("camera.test",))
    owner.api_auth_runtime = replace(owner.api_auth_runtime, camera_preview=CameraIntegration(CAMERA, store))
    owner.webrtc_manager.exposure_policy = owner.exposure_policy
    owner.webrtc_manager.api_auth_runtime = owner.api_auth_runtime
    monkeypatch.setattr(owner.webrtc_manager, "camera_preview_codecs", lambda: [])
    return owner, initial, token, store, now, proposal


def _headers(token, *, origin=False):
    return {"Authorization": f"Bearer {token}", **({"Origin": CAMERA} if origin else {})}


def _config(http, token):
    response = http.get(CONFIG_PATH, headers=_headers(token))
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    config = response.json()
    assert set(config) == {"capability", "instance_id", "runtime_id", "video"}
    assert config["capability"] == "camera.jpeg.v1"
    assert set(config["video"]) == {"stream_id", "stream_epoch", "source_epoch"}
    assert all(isinstance(value, str) and value for value in config["video"].values())
    return config


def _jpeg(ws, config, challenge):
    metadata = ws.receive_json()
    jpeg = ws.receive_bytes()
    assert metadata["delivery_token"] == challenge
    assert "selection_geometry" not in metadata
    assert jpeg.startswith(b"\xff\xd8") and len(jpeg) == metadata["size"]
    decoded = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape[:2] == (metadata["provenance"]["encoded_height"], metadata["provenance"]["encoded_width"])
    assert metadata["provenance"]["capture_state"] == "fresh"
    for field in ("instance_id", "runtime_id"):
        assert config[field] == metadata["provenance"][field]
    for field, value in config["video"].items():
        assert metadata["provenance"][field] == value
    return metadata


def test_preview_get_is_filtered_and_jpeg_uses_native_provenance(ready_camera):
    owner, _, token, store, _, _ = ready_camera
    owner.frame_publisher.pin_selection_delivery = Mock(side_effect=AssertionError("selection pin attempted"))
    with TestClient(owner.app, base_url=CAMERA) as http:
        config = _config(http, token)
        with http.websocket_connect(CAMERA_SOCKET + VIDEO_PATH, headers=_headers(token, origin=True)) as ws:
            ws.send_json(CAPABILITIES)
            first = _jpeg(ws, config, CAPABILITIES["delivery_token"])
            ws.send_json({
                "type": "frame_ack", "frame_id": first["frame_id"],
                "delivery_token": "another-fixture-nonce", "presentation_status": "drawn",
                "presentation_delay_ms": 1.5, "dropped_frames": 0,
            })
            second = _jpeg(ws, config, "another-fixture-nonce")
            assert second["frame_id"] > first["frame_id"]
    owner.frame_publisher.pin_selection_delivery.assert_not_called()
    assert store.path.is_file()


def test_preview_resize_preserves_the_native_selection_cache():
    publisher = FramePublisher()
    pixels = np.zeros((60, 80, 3), dtype=np.uint8)
    publisher.publish(
        pixels, None, capture=CaptureStamp("source", "1", time.monotonic(), "fresh"),
        analysis_frame=pixels, target_revision=1, selectable_variant="processed_osd",
    )
    stamped = publisher.get_latest()
    original_bytes = publisher._selection_bytes
    reduced = publisher.delivery_variant(stamped, 0.5, retain_selection=False)
    assert reduced.frame.shape[:2] == (30, 40)
    assert reduced.selection_geometry is None
    assert publisher._selection_bytes == original_bytes
    native = publisher.delivery_variant(stamped, 0.5)
    assert native.frame.shape == reduced.frame.shape
    assert publisher.selection_snapshot(native.selection_geometry["token"]) is not None


def test_unavailable_preview_config_fails_with_conflict(ready_camera, monkeypatch):
    owner, _, token, _, _, _ = ready_camera
    monkeypatch.setattr(owner.frame_publisher, "video_context", lambda **_: {"source_epoch": None})
    with TestClient(owner.app, base_url=CAMERA) as http:
        response = http.get(CONFIG_PATH, headers=_headers(token))
        assert response.status_code == 409
        assert "video" not in response.json()


@pytest.mark.parametrize("cause", ["revoke", "expiry", "binding", "source", "rotation"])
def test_idle_preview_closes_on_ending_authority_or_source(ready_camera, monkeypatch, cause):
    owner, initial, token, store, now, propose = ready_camera
    with TestClient(owner.app, base_url=CAMERA) as http:
        config = _config(http, token)
        with http.websocket_connect(CAMERA_SOCKET + VIDEO_PATH, headers=_headers(token, origin=True)) as ws:
            ws.send_json(CAPABILITIES)
            _jpeg(ws, config, CAPABILITIES["delivery_token"])
            if cause == "revoke":
                from uuid import uuid4

                store.revoke(uuid4(), binding=initial.binding, expected_revision=1)
            elif cause == "expiry":
                now[0] = initial.preview_expires_at
            elif cause == "binding":
                monkeypatch.setattr(mds_camera_integration, "_mds_installation", lambda: None)
            elif cause == "source":
                owner.frame_publisher.invalidate_source("different-source")
            else:
                rotation, replacement = propose(kind="rotate", revision=1)
                store.stage(rotation)
                assert http.get(CONTEXT_PATH, headers=_headers(replacement)).status_code == 200
                assert http.get(CONFIG_PATH, headers=_headers(replacement)).status_code == 401
                with pytest.raises(WebSocketDisconnect) as denied:
                    with http.websocket_connect(CAMERA_SOCKET + VIDEO_PATH, headers=_headers(replacement, origin=True)):
                        pass
                assert denied.value.code == 1008
                store.confirm_rotation(rotation.operation_id)
            with pytest.raises(WebSocketDisconnect) as denied:
                ws.receive_json()
            assert denied.value.code == 1008
    assert owner.frame_publisher.client_count == 0


@pytest.mark.parametrize("input_type,opt_in,recording", [
    ("VIDEO_FILE", ["1"], True),
    ("VIDEO_FILE", [], False),
    ("VIDEO_FILE", ["1", "1"], False),
    ("USB_CAMERA", ["1"], False),
])
def test_preview_only_reports_file_input_with_exact_opt_in(ready_camera, monkeypatch, input_type, opt_in, recording):
    owner, _, token, _, _, _ = ready_camera
    monkeypatch.setattr(Parameters, "VIDEO_SOURCE_TYPE", input_type)
    headers = list(_headers(token).items()) + [("X-PixEagle-Preview-Source", value) for value in opt_in]
    with TestClient(owner.app, base_url=CAMERA) as http:
        legacy = _config(http, token)
        response = http.get(CONFIG_PATH, headers=headers)
        assert response.status_code == 200
        assert response.json() == {**legacy, **({"source_kind": "recording"} if recording else {})}
        context = http.get(CONTEXT_PATH, headers=headers)
        assert context.status_code == 200
        assert "source_kind" not in context.json()


@pytest.mark.parametrize("method,path,extra", [
    ("GET", CONFIG_PATH + "?stream=other", {}),
    ("GET", CONFIG_PATH, {"Cookie": "unrelated=example"}),
    ("GET", CONFIG_PATH, {"Origin": CAMERA}),
    ("GET", "/video_feed", {}),
    ("GET", "/api/v1/auth/session", {}),
    ("POST", "/api/v1/integration/connection", {}),
])
def test_preview_http_does_not_expand_its_authority(ready_camera, method, path, extra):
    owner, _, token, _, _, _ = ready_camera
    with TestClient(owner.app, base_url=CAMERA) as http:
        assert http.request(method, path, headers={**_headers(token), **extra}).status_code in {403, 404}


@pytest.mark.parametrize("path,extra", [
    (VIDEO_PATH, {"Origin": "https://unrelated.test"}),
    (VIDEO_PATH, {}),
    (VIDEO_PATH, {"Origin": CAMERA, "Cookie": "unrelated=example"}),
    (VIDEO_PATH + "?quality=high", {"Origin": CAMERA}),
    (VIDEO_PATH + "?&&", {"Origin": CAMERA}),
    ("/ws/webrtc_signaling", {"Origin": "https://unrelated.test"}),
    ("/ws/webrtc_signaling", {"Origin": CAMERA, "Cookie": "unrelated=example"}),
    ("/ws/webrtc_signaling?&&", {"Origin": CAMERA}),
])
def test_preview_ws_requires_camera_origin_and_no_other_inputs(ready_camera, path, extra):
    owner, _, token, _, _, _ = ready_camera
    with TestClient(owner.app, base_url=CAMERA) as http:
        with pytest.raises(WebSocketDisconnect):
            with http.websocket_connect(CAMERA_SOCKET + path, headers={**_headers(token), **extra}):
                pass


@pytest.mark.parametrize("message", [
    {"type": "ping"},
    {"type": "quality", "quality": 95},
    {**CAPABILITIES, "latest_frame_ack": False},
    {**CAPABILITIES, "select_provider": "local"},
    {"type": "frame_ack", "frame_id": 1, "delivery_token": "unexpected-initial-ack"},
])
def test_preview_rejects_noncanonical_controls_before_sending(ready_camera, message):
    owner, _, token, _, _, _ = ready_camera
    with TestClient(owner.app, base_url=CAMERA) as http:
        with http.websocket_connect(CAMERA_SOCKET + VIDEO_PATH, headers=_headers(token, origin=True)) as ws:
            ws.send_json(message)
            with pytest.raises(WebSocketDisconnect) as denied:
                ws.receive_json()
            assert denied.value.code == 1008
