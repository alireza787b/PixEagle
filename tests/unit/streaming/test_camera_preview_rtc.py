"""Exercise the camera-only path using its real approval and WebSocket owner."""

from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from classes import mds_camera_integration, webrtc_manager
from classes.camera_preview_rtc import preview_host_candidate, preview_sdp_codec
from classes.gstreamer_webrtc_peer import GStreamerWebRTCPeer
from tests.unit.core_app.test_mds_camera_pairing import pairing  # noqa: F401
from tests.unit.streaming.test_camera_preview_jpeg import (
    CAMERA, CAMERA_SOCKET, CONFIG_PATH, CONTEXT_PATH, _headers, ready_camera,  # noqa: F401
)


RTC = "/ws/webrtc_signaling"
VP8 = "\r\n".join([
    "v=0", "o=- 1234 2 IN IP4 127.0.0.1", "s=-", "t=0 0", "a=group:BUNDLE 0",
    "m=video 9 UDP/TLS/RTP/SAVPF 96", "c=IN IP4 0.0.0.0", "a=rtcp:9 IN IP4 0.0.0.0",
    "a=recvonly", "a=rtcp-mux", "a=rtpmap:96 VP8/90000", "",
])
H264 = VP8.replace("VP8/90000", "H264/90000\r\na=fmtp:96 packetization-mode=1;profile-level-id=42e01f")
OFFER = {"type": "offer", "provider": "gstreamer", "payload": {"type": "offer", "sdp": VP8}}
CHALLENGE = {"type": "frame-challenge", "provider": "gstreamer", "payload": {"token": "a" * 32}}


def test_preview_rtc_codec_qualification_requires_transport_gcc_and_codec(ready_camera, monkeypatch):
    owner, _, _, _, _, _ = ready_camera
    detect = type(owner.webrtc_manager).camera_preview_codecs
    runtime = {"available": True, "missing_elements": {
        "webrtc_transport": [], "congestion_control": [], "h264_association": ["x264enc"],
    }, "available_codecs": ["vp8"]}
    monkeypatch.setattr(webrtc_manager, "_native_runtime", lambda: runtime)
    assert detect(owner.webrtc_manager) == ["vp8"]
    runtime["missing_elements"]["congestion_control"] = ["rtpgccbwe"]
    assert detect(owner.webrtc_manager) == []
    assert owner.webrtc_manager.native_client_capabilities()["available"] is False


@pytest.mark.parametrize("codecs", [[], ["vp8"], ["vp8", "h264"]])
def test_only_filtered_camera_config_advertises_ready_rtc_codecs(ready_camera, monkeypatch, codecs):
    owner, _, token, _, _, _ = ready_camera
    monkeypatch.setattr(owner.webrtc_manager, "camera_preview_codecs", lambda: codecs)
    with TestClient(owner.app, base_url=CAMERA) as http:
        plain = http.get(CONFIG_PATH, headers=_headers(token)).json()
        config = http.get(CONFIG_PATH, headers={**_headers(token), "X-PixEagle-Preview-RTC": "1"}).json()
        context = http.get(CONTEXT_PATH, headers=_headers(token)).json()
        assert set(plain) == {"capability", "instance_id", "runtime_id", "video"}
        assert set(context) == {"capability", "instance_id", "runtime_id"}
        assert set(config) == {"capability", "instance_id", "runtime_id", "video"} | ({"rtc_codecs"} if codecs else set())
        assert plain == {name: value for name, value in config.items() if name != "rtc_codecs"}
        assert config.get("rtc_codecs", []) == codecs


@pytest.mark.parametrize("case", ["unavailable", "unsupported", "bad_offer", "rotation", "cookie", "query"])
def test_preview_rtc_refusal_distinguishes_unavailable_from_policy(ready_camera, monkeypatch, case):
    owner, _, token, store, _, propose = ready_camera
    monkeypatch.setattr(owner.webrtc_manager, "camera_preview_codecs", lambda: [] if case == "unavailable" else ["vp8"])
    allocate = AsyncMock(side_effect=AssertionError("preview peer allocation attempted"))
    monkeypatch.setattr(owner.webrtc_manager, "_create_native_peer", allocate)
    uri, extras = RTC, {}
    if case == "rotation":
        pending, token = propose(kind="rotate", revision=1)
        store.stage(pending)
    elif case == "cookie":
        extras["Cookie"] = "foreign=true"
    elif case == "query":
        uri += "?&&"
    with TestClient(owner.app, base_url=CAMERA) as http:
        with pytest.raises(WebSocketDisconnect) as denied:
            with http.websocket_connect(CAMERA_SOCKET + uri, headers={**_headers(token, origin=True), **extras}) as ws:
                if case == "unsupported":
                    ws.send_json({**OFFER, "payload": {"type": "offer", "sdp": H264}})
                elif case == "bad_offer":
                    ws.send_json({**OFFER, "payload": {"type": "offer", "sdp": VP8.replace("recvonly", "sendrecv")}})
                ws.receive_json()
        assert denied.value.code == (1013 if case in {"unavailable", "unsupported"} else 1008)
    allocate.assert_not_called()


@pytest.mark.parametrize("cause", ["revoke", "expiry", "binding", "source", "candidate", "duplicate_challenge_key",
                                   "timeout", "repeated_challenge"])
def test_preview_rtc_closes_and_releases_idle_media(ready_camera, monkeypatch, cause):
    owner, initial, token, store, now, _ = ready_camera
    manager = owner.webrtc_manager
    monkeypatch.setattr(manager, "camera_preview_codecs", lambda: ["vp8"])
    monkeypatch.setattr(webrtc_manager, "_PREVIEW_CHALLENGE_SECONDS", 0.1 if cause == "timeout" else 3.0)
    stop = Mock()
    close = AsyncMock()
    challenge = Mock()

    async def create(_peer_id, *, preview_source):
        peer = GStreamerWebRTCPeer(owner.frame_publisher, preview_source=(
            preview_source.stream_id, preview_source.stream_epoch, preview_source.source_epoch))
        peer.answer = AsyncMock(return_value={"sdp": VP8.replace("recvonly", "sendonly"),
                                             "media_capabilities": {"provider": "gstreamer", "codec": "vp8"}})
        stop_frames, close_peer = peer.stop_preview_frames, peer.close

        def finish_frames():
            stop()
            stop_frames()

        async def finish_peer():
            await close()
            await close_peer()

        peer.stop_preview_frames = finish_frames
        peer.close = finish_peer
        peer.update_challenge = challenge
        return peer

    monkeypatch.setattr(manager, "_create_native_peer", create)
    with TestClient(owner.app, base_url=CAMERA) as http:
        with http.websocket_connect(CAMERA_SOCKET + RTC, headers=_headers(token, origin=True)) as ws:
            ws.send_json(OFFER)
            assert ws.receive_json()["type"] == "answer"
            ws.send_json(CHALLENGE)
            if cause == "revoke":
                store.revoke(uuid4(), binding=initial.binding, expected_revision=1)
            elif cause == "expiry":
                now[0] = initial.preview_expires_at
            elif cause == "binding":
                monkeypatch.setattr(mds_camera_integration, "_mds_installation", lambda: None)
            elif cause == "source":
                owner.frame_publisher.invalidate_source("different-source")
            elif cause == "candidate":
                ws.send_json({"type": "ice-candidate", "provider": "gstreamer", "payload": {"candidate": "invalid"}})
            elif cause == "duplicate_challenge_key":
                ws.send_text('{"type":"frame-challenge","provider":"gstreamer","payload":{"token":"a","token":"b"}}')
            elif cause == "repeated_challenge":
                ws.send_json(CHALLENGE)
            with pytest.raises(WebSocketDisconnect) as denied:
                ws.receive_json()
            assert denied.value.code == 1008
    stop.assert_called_once()
    close.assert_awaited_once()
    if cause in {"timeout", "repeated_challenge"}:
        challenge.assert_called_once_with(CHALLENGE["payload"]["token"])
    assert manager.peer_connections == {}
    assert owner.frame_publisher.client_count == 0


@pytest.mark.parametrize("line", [
    "a=candidate:1 1 UDP 42 198.18.39.20 20000 typ host",
    "a=REMOTE-CANDIDATES:1 198.18.39.20 20000", "a=end-of-candidates", "a=sendrecv",
    "c=IN IP4 198.18.39.20", "a=rtcp:20000 IN IP4 198.18.39.20", "a=rtpmap:97 rtx/90000",
    "m=application 9 UDP/DTLS/SCTP webrtc-datachannel", "m=audio 9 UDP/TLS/RTP/SAVPF 111",
])
def test_rtc_offer_does_not_create_outbound_ice_or_a_second_track(line):
    with pytest.raises(ValueError):
        preview_sdp_codec(VP8 + line + "\r\n", offer=True)


def test_rtc_retains_only_host_udp_candidates_and_constrained_h264():
    assert preview_sdp_codec(H264, offer=True) == "h264"
    with pytest.raises(ValueError):
        preview_sdp_codec(H264.replace("42e01f", "640c1f"), offer=True)
    valid = "candidate:1 1 UDP 1234 198.18.39.11 31714 typ host"
    assert preview_host_candidate({"candidate": valid, "sdpMLineIndex": 0})
    for candidate in (valid.replace(" UDP ", " TCP "), valid.replace("host", "relay"),
                      valid.replace("198.18.39.11", "camera.local"), valid.replace("31714", "9" * 55)):
        assert not preview_host_candidate({"candidate": candidate, "sdpMLineIndex": 0})
