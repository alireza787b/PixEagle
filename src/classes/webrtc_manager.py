# src/classes/webrtc_manager.py
"""
WebRTC peer connection manager with signaling over WebSocket.

Uses FramePublisher for thread-safe frame access (instead of direct
video_handler.get_frame() which bypassed OSD/resize and competed
with the main capture loop).
"""

from aiortc import (
    RTCConfiguration,
    RTCIceServer,
    RTCPeerConnection,
    RTCRtpCodecCapability,
    RTCRtpSender,
    RTCSessionDescription,
    VideoStreamTrack,
)
from aiortc.sdp import candidate_from_sdp
from av import VideoFrame
from fastapi import WebSocket, WebSocketDisconnect
import asyncio
import ipaddress
import json
import logging
import fractions
import secrets
import socket
import time
from collections import deque
from functools import lru_cache
from typing import Any, Dict

from classes.api_auth_runtime import APIAuthRuntime, authorize_websocket_request
from classes.api_exposure_policy import is_websocket_request_allowed
from classes.api_security_audit import APISecurityAuditError, audit_failure_must_block
from classes.api_security_types import (
    APIAuditPolicy,
    APIPrincipal,
    APIPrincipalKind,
    APISensitivity,
)
from classes.camera_preview_rtc import preview_host_candidate, preview_sdp_codec, receive_preview_signaling
from classes.mds_camera_integration import CameraJpegVideo, jpeg_video_identity
from classes.parameters import Parameters
from classes.gstreamer_frame_association import gstreamer_capabilities
from classes.gstreamer_webrtc_peer import GStreamerWebRTCPeer
from classes.video_delivery_budget import VideoDeliveryBudget

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
_PREVIEW_CHALLENGE_SECONDS = 3.0


@lru_cache(maxsize=1)
def _native_runtime():
    # Runtime plugins change through installation/restart, not per status poll.
    return gstreamer_capabilities()


class VideoStreamTrackCustom(VideoStreamTrack):
    """
    A video stream track that pulls frames from FramePublisher.

    Fixes from original:
    - Uses FramePublisher instead of video_handler.get_frame() (no capture device contention)
    - PTS is monotonic milliseconds from stream start (not Unix timestamp)
    - Reads OSD-composited, stream-resolution frames
    """

    RTP_CLOCK_RATE = 90_000

    def __init__(self, frame_publisher, frame_rate=20):
        super().__init__()
        self.frame_publisher = frame_publisher
        self.frame_rate = max(1, int(frame_rate))
        self.frame_interval = 1.0 / self.frame_rate
        self._start_time = time.monotonic()
        self._next_frame_at = self._start_time
        self._last_frame_id = -1
        self._last_pts = -1

    async def recv(self):
        """Return fresh publisher frames at no more than the configured rate."""
        while True:
            now = time.monotonic()
            if now < self._next_frame_at:
                await asyncio.sleep(self._next_frame_at - now)

            stamped = self.frame_publisher.get_latest(
                prefer_osd=bool(getattr(Parameters, "STREAM_PROCESSED_OSD", True))
            )
            if stamped is not None:
                if stamped.frame_id == self._last_frame_id:
                    await asyncio.sleep(min(0.01, self.frame_interval))
                    continue

                frame = stamped.frame
                # Validate frame format
                if frame.dtype != 'uint8' or len(frame.shape) != 3 or frame.shape[2] != 3:
                    logger.error("Invalid frame format. Expected uint8 with 3 channels (BGR).")
                    await asyncio.sleep(0.01)
                    continue

                try:
                    video_frame = VideoFrame.from_ndarray(frame, format="bgr24")
                    emitted_at = time.monotonic()
                    pts = int(
                        (emitted_at - self._start_time) * self.RTP_CLOCK_RATE
                    )
                    pts = max(self._last_pts + 1, pts)
                    video_frame.pts = pts
                    video_frame.time_base = fractions.Fraction(
                        1,
                        self.RTP_CLOCK_RATE,
                    )
                    self._last_pts = pts
                    self._last_frame_id = stamped.frame_id
                    self._next_frame_at = emitted_at + self.frame_interval
                    return video_frame
                except Exception as e:
                    logger.error(f"Error converting frame to VideoFrame: {e}")
                    await asyncio.sleep(0.01)
            else:
                await asyncio.sleep(0.01)


class WebRTCManager:
    """
    Manages WebRTC peer connections and signaling.

    Accepts a FramePublisher instead of VideoHandler for thread-safe
    frame access. Enforces connection limits via WEBRTC_MAX_CONNECTIONS.
    """

    def __init__(
        self,
        frame_publisher,
        exposure_policy,
        api_auth_runtime=None,
        security_audit_logger=None,
        *, video_budget: VideoDeliveryBudget | None = None,
    ):
        """
        Initialize the WebRTCManager.

        Args:
            frame_publisher: A FramePublisher instance for thread-safe frame access.
            exposure_policy: Validated HTTP/WebSocket exposure policy.
            api_auth_runtime: Shared API authentication runtime.
            security_audit_logger: Durable security audit logger.
        """
        self.frame_publisher = frame_publisher
        self.exposure_policy = exposure_policy
        self.api_auth_runtime: APIAuthRuntime | None = api_auth_runtime
        self.security_audit_logger = security_audit_logger
        self.video_budget = video_budget if video_budget is not None else VideoDeliveryBudget(
            getattr(Parameters, "STREAM_MAX_BITRATE_KBPS", 8000))
        self.logger = logging.getLogger(self.__class__.__name__)
        self.logger.setLevel(logging.INFO)
        self.peer_connections: Dict[str, RTCPeerConnection | GStreamerWebRTCPeer] = {}
        self._peer_created_at: Dict[str, float] = {}
        self.max_connections = getattr(Parameters, 'WEBRTC_MAX_CONNECTIONS', 3)
        self.server_has_direct_public_ipv4 = self._default_route_has_public_ipv4()
        (
            rtc_ice_servers,
            self.ice_server_summary,
            self.browser_ice_servers,
        ) = self._build_ice_server_records(
            server_has_direct_public_ipv4=self.server_has_direct_public_ipv4,
        )
        self.rtc_configuration = RTCConfiguration(iceServers=rtc_ice_servers)
        self._signaling_capacity_lock = asyncio.Lock()
        self._active_signaling_sessions = 0
        self._pending_native_cleanup: Dict[str, asyncio.Task] = {}
        if (
            self.server_has_direct_public_ipv4
            and str(getattr(Parameters, "WEBRTC_STUN_SERVER", "") or "").strip()
        ):
            self.logger.info(
                "Direct public IPv4 route detected; browser STUN remains enabled "
                "while redundant server-side STUN gathering is skipped"
            )

    @staticmethod
    def _default_route_has_public_ipv4() -> bool:
        """Return whether the default IPv4 route already owns a public address.

        A UDP connect selects a route and source address without sending a
        datagram. Failure or a private/CGNAT source conservatively retains STUN.
        """
        route_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            route_socket.connect(("192.0.2.1", 9))
            source_address = route_socket.getsockname()[0]
            return ipaddress.ip_address(source_address).is_global
        except (OSError, ValueError):
            return False
        finally:
            route_socket.close()

    @staticmethod
    def _build_ice_server_records(
        *,
        server_has_direct_public_ipv4: bool | None = None,
    ) -> tuple[
        list[RTCIceServer],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        """Build validated server and authorized-browser ICE records."""
        if server_has_direct_public_ipv4 is None:
            server_has_direct_public_ipv4 = (
                WebRTCManager._default_route_has_public_ipv4()
            )
        ice_servers = []
        summary = []
        browser_servers = []

        stun_url = str(getattr(Parameters, "WEBRTC_STUN_SERVER", "") or "").strip()
        if stun_url:
            if stun_url.lower().startswith(("stun:", "stuns:")):
                server_configured = not server_has_direct_public_ipv4
                if server_configured:
                    ice_servers.append(RTCIceServer(urls=stun_url))
                summary.append(
                    {
                        "kind": "stun",
                        "url": stun_url,
                        "configured": True,
                        "browser_configured": True,
                        "server_configured": server_configured,
                    }
                )
                browser_servers.append({"urls": stun_url})
            else:
                logger.error("Ignoring WEBRTC_STUN_SERVER with unsupported scheme")
                summary.append(
                    {
                        "kind": "stun",
                        "url": None,
                        "configured": False,
                        "browser_configured": False,
                        "server_configured": False,
                    }
                )

        turn_url = str(getattr(Parameters, "WEBRTC_TURN_SERVER", "") or "").strip()
        turn_username = str(
            getattr(Parameters, "WEBRTC_TURN_USERNAME", "") or ""
        ).strip()
        turn_credential = str(
            getattr(Parameters, "WEBRTC_TURN_CREDENTIAL", "") or ""
        )
        if turn_url:
            valid_scheme = turn_url.lower().startswith(("turn:", "turns:"))
            complete_credentials = bool(turn_username) == bool(turn_credential)
            if valid_scheme and complete_credentials:
                ice_servers.append(
                    RTCIceServer(
                        urls=turn_url,
                        username=turn_username or None,
                        credential=turn_credential or None,
                    )
                )
                browser_server = {"urls": turn_url}
                if turn_username:
                    browser_server.update(
                        {
                            "username": turn_username,
                            "credential": turn_credential,
                        }
                    )
                browser_servers.append(browser_server)
                summary.append(
                    {
                        "kind": "turn",
                        "url": turn_url,
                        "configured": True,
                        "credentials_configured": bool(turn_username),
                    }
                )
            else:
                logger.error(
                    "Ignoring invalid WEBRTC_TURN_SERVER configuration: "
                    "require a turn:/turns: URL and both or neither credential fields"
                )
                summary.append(
                    {
                        "kind": "turn",
                        "url": None,
                        "configured": False,
                        "credentials_configured": False,
                    }
                )

        return ice_servers, summary, browser_servers

    @staticmethod
    def _build_rtc_configuration(
        *,
        server_has_direct_public_ipv4: bool | None = None,
    ) -> tuple[RTCConfiguration, list[dict[str, Any]]]:
        """Build server-side ICE configuration without exposing TURN secrets."""
        ice_servers, summary, _ = WebRTCManager._build_ice_server_records(
            server_has_direct_public_ipv4=server_has_direct_public_ipv4,
        )
        return RTCConfiguration(iceServers=ice_servers), summary

    def get_browser_ice_servers(self) -> list[dict[str, Any]]:
        """Return ICE records required by an authorized browser peer."""
        return [dict(server) for server in self.browser_ice_servers]

    def delivery_diagnostics(self) -> Dict[str, Any]:
        """Bounded local observations without SDP, credentials or candidate addresses."""
        native = [peer for peer in self.peer_connections.values() if isinstance(peer, GStreamerWebRTCPeer)]
        return {"payload_allocation": self.video_budget.snapshot(),
                "native_peers": [peer.snapshot() for peer in native[:16]],
                "native_peers_omitted": max(0, len(native) - 16),
                "browser_peers_outside_allocation": len(self.peer_connections) - len(native)}

    @staticmethod
    def native_client_capabilities() -> Dict[str, Any]:
        """Keep native-client selection disabled until runtime and provenance qualify."""
        runtime = _native_runtime()
        missing = sorted({
            element
            for group, elements in (runtime.get("missing_elements") or {}).items()
            if group in {"webrtc_transport", "congestion_control"} or not runtime.get("available_codecs")
            for element in elements
        })
        if not runtime.get("available"):
            missing.append("gstreamer_python_introspection")
        elif not runtime.get("available_codecs") and not missing:
            missing.append("video_encoder")
        runtime_ready = bool(runtime.get("available")) and not missing
        return {
            "available": False,
            "provider": "gstreamer" if runtime.get("available") else "none",
            "frame_association": "unavailable",
            "runtime_ready": runtime_ready,
            "missing_components": missing,
            "reason": "native_sender_not_qualified" if runtime_ready else "runtime_missing_components",
        }

    @staticmethod
    def preferred_video_codecs() -> list[RTCRtpCodecCapability]:
        """Prefer H.264, then VP8, retaining RTX and other local capabilities."""
        codecs = RTCRtpSender.getCapabilities("video").codecs
        priority = {"video/h264": 0, "video/vp8": 1}
        return sorted(codecs, key=lambda codec: priority.get(codec.mimeType.lower(), 2))

    @classmethod
    def media_capabilities(cls) -> Dict[str, Any]:
        """Describe negotiation support, not decoded or presented-frame proof."""
        codecs = cls.preferred_video_codecs()
        return {
            "provider": "aiortc",
            "codec_preferences": list(
                dict.fromkeys(
                    codec.mimeType for codec in codecs
                    if codec.mimeType.lower() != "video/rtx"
                )
            ),
            "native_frame_association": False,
            "interactive_native_transport": "websocket_jpeg",
            "presentation_verified": False,
        }

    @classmethod
    def _prefer_video_codecs(cls, pc: RTCPeerConnection) -> None:
        """Apply preferences through the supported transceiver API."""
        get_transceivers = getattr(pc, "getTransceivers", None)
        if not callable(get_transceivers):
            return
        codecs = cls.preferred_video_codecs()
        if not codecs:
            return
        for transceiver in get_transceivers():
            if transceiver.kind == "video":
                transceiver.setCodecPreferences(codecs)

    def _create_peer_connection(self) -> RTCPeerConnection:
        """Create a peer using configured ICE servers when initialized normally."""
        configuration = getattr(self, "rtc_configuration", None)
        if configuration is None:
            return RTCPeerConnection()
        return RTCPeerConnection(configuration=configuration)

    def _record_security_audit_event(
        self,
        *,
        event_type,
        outcome,
        reason,
        websocket,
        status_code,
        principal,
        audit_policy,
        sensitivity,
        missing_scopes=(),
    ) -> bool:
        audit_logger = getattr(self, "security_audit_logger", None)
        if audit_logger is None:
            return True
        try:
            recorded = audit_logger.record_event(
                event_type=event_type,
                outcome=outcome,
                reason=reason,
                transport="websocket",
                method="WEBSOCKET",
                path="/ws/webrtc_signaling",
                status_code=status_code,
                principal=principal,
                audit_policy=audit_policy,
                sensitivity=sensitivity,
                client_host=getattr(getattr(websocket, "client", None), "host", None),
                host_header=websocket.headers.get("host"),
                origin=websocket.headers.get("origin"),
                missing_scopes=missing_scopes,
            )
            if recorded:
                return True
            return not audit_failure_must_block(
                audit_policy=audit_policy,
                outcome=outcome,
            )
        except APISecurityAuditError as exc:
            self.logger.error("API security audit write failed: %s", exc)
            return not audit_failure_must_block(
                audit_policy=audit_policy,
                outcome=outcome,
            )

    def native_rate_limits(self) -> tuple[int, int]:
        """Bound each encoder while retaining one share for JPEG fallback."""
        budget = getattr(self, "video_budget", None)
        aggregate = int(budget.bitrate_bps) if budget is not None else int(
            getattr(Parameters, "STREAM_MAX_BITRATE_KBPS", 8000)) * 1000
        peers = max(1, min(int(self.max_connections), 16))
        maximum = min(4_000_000, aggregate // (peers + 1))
        if maximum < 64_000:
            raise ValueError("Configured payload budget cannot admit native video with JPEG fallback")
        initial = min(1_000_000, maximum)
        return initial, maximum

    def camera_preview_codecs(self) -> list[str]:
        runtime = _native_runtime()
        missing = runtime.get("missing_elements", {})
        if not runtime.get("available") or missing.get("webrtc_transport") or missing.get("congestion_control"):
            return []
        try:
            self.native_rate_limits()
        except ValueError:
            return []
        return [codec for codec in ("vp8", "h264") if codec in runtime.get("available_codecs", ())]

    async def _create_native_peer(self, peer_id: str, *, preview_source: CameraJpegVideo | None = None
                                  ) -> GStreamerWebRTCPeer:
        initial, maximum = self.native_rate_limits()
        delay = self.video_budget.reserve_encoded(peer_id, maximum)
        if delay is None:
            raise ValueError("Native payload capacity is unavailable")
        try:
            if delay:
                await asyncio.sleep(delay)
            return GStreamerWebRTCPeer(
                self.frame_publisher,
                fps=max(1, min(60, int(getattr(Parameters, "STREAM_FPS", 20)))),
                bitrate_bps=initial, maximum_bitrate_bps=maximum,
                maximum_width=int(getattr(Parameters, "STREAM_WIDTH", 1280)),
                maximum_height=int(getattr(Parameters, "STREAM_HEIGHT", 720)),
                prefer_osd=bool(getattr(Parameters, "STREAM_PROCESSED_OSD", True)),
                ice_servers=self.get_browser_ice_servers() if preview_source is None else None,
                preview_source=(preview_source.stream_id, preview_source.stream_epoch, preview_source.source_epoch)
                if preview_source is not None else None)
        except BaseException:
            self.video_budget.release_encoded(peer_id)
            raise

    async def signaling_handler(self, websocket: WebSocket):
        """
        Handle incoming signaling messages over WebSocket.

        One peer connection per WebSocket session. A server-owned peer_id is
        assigned on the first message and reused for all subsequent messages
        on the same connection.
        """
        if not getattr(Parameters, "ENABLE_STREAMING", True):
            await websocket.close(code=1008, reason="Streaming is disabled")
            return

        if not is_websocket_request_allowed(
            host=websocket.headers.get("host"),
            origin=websocket.headers.get("origin"),
            client_host=getattr(getattr(websocket, "client", None), "host", None),
            policy=self.exposure_policy,
        ):
            self._record_security_audit_event(
                event_type="api.websocket.origin",
                outcome="denied",
                reason="websocket_origin_not_allowed",
                websocket=websocket,
                status_code=1008,
                principal=APIPrincipal.anonymous(),
                audit_policy=APIAuditPolicy.SECURITY_CRITICAL,
                sensitivity=APISensitivity.MEDIA,
            )
            await websocket.close(code=1008, reason="WebSocket Host or Origin not allowed")
            return
        auth_runtime = getattr(self, "api_auth_runtime", None)
        connection_principal = APIPrincipal.anonymous()
        if auth_runtime is not None:
            auth_result = authorize_websocket_request(
                runtime=auth_runtime,
                path="/ws/webrtc_signaling",
                headers=websocket.headers,
                client_host=getattr(getattr(websocket, "client", None), "host", None),
                host_header=websocket.headers.get("host"),
                exposure_policy=self.exposure_policy,
                query_string=getattr(getattr(websocket, "url", None), "query", ""),
            )
            audit_ok = self._record_security_audit_event(
                event_type="api.websocket.authorization",
                outcome="allowed" if auth_result.allowed else "denied",
                reason=auth_result.reason,
                websocket=websocket,
                status_code=101 if auth_result.allowed else 1008,
                principal=auth_result.principal,
                audit_policy=auth_result.audit_policy,
                sensitivity=auth_result.sensitivity,
                missing_scopes=auth_result.missing_scopes,
            )
            if not audit_ok:
                await websocket.close(code=1011, reason="Security audit unavailable")
                return
            if not auth_result.allowed:
                await websocket.close(code=1008, reason="WebSocket API request not authorized")
                return
            connection_principal = auth_result.principal
        preview = connection_principal.kind == APIPrincipalKind.CAMERA_PREVIEW
        await websocket.accept()
        if not await self._reserve_signaling_slot():
            if preview:
                await websocket.close(code=1013, reason="Camera WebRTC capacity unavailable")
                return
            await websocket.send_text(json.dumps({
                "type": "error",
                "message": f"Max WebRTC connections ({self.max_connections}) reached"
            }))
            await websocket.close(code=1008, reason="Max connections reached")
            return

        try:
            if preview:
                await self._serve_camera_preview(websocket, connection_principal)
                return
            state = {
                "peer_id": None,
                "registered": False,
                "pending_ice_candidates": [],
                "native_events_task": None,
            }
            session_monitor = asyncio.create_task(
                self._monitor_session(websocket, connection_principal)
            )
            message_task = asyncio.create_task(
                self._consume_signaling_messages(websocket, state)
            )
            try:
                done, pending = await asyncio.wait(
                    {message_task, session_monitor},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                results = await asyncio.gather(
                    *done,
                    *pending,
                    return_exceptions=True,
                )
                for result in results:
                    if isinstance(result, WebSocketDisconnect):
                        self.logger.info(
                            "WebRTC signaling WebSocket disconnected: %s",
                            state["peer_id"],
                        )
                    elif isinstance(result, Exception) and not isinstance(
                        result,
                        asyncio.CancelledError,
                    ):
                        self.logger.error("Error in signaling_handler: %s", result)
            finally:
                for task in (message_task, session_monitor):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(
                    message_task,
                    session_monitor,
                    return_exceptions=True,
                )
                peer_id = state["peer_id"]
                native_events = state["native_events_task"]
                if native_events is not None:
                    native_events.cancel()
                    await asyncio.gather(native_events, return_exceptions=True)
                if peer_id:
                    await self._cleanup_peer(peer_id)
                elif state["registered"]:
                    # Edge case: registered but peer_id somehow lost
                    self.frame_publisher.unregister_client()
        finally:
            await self._release_signaling_slot()

    async def _serve_camera_preview(self, websocket, principal):
        state = {}
        close_code = 1008
        tasks = set()
        try:
            source = jpeg_video_identity(self.frame_publisher, prefer_osd=Parameters.STREAM_PROCESSED_OSD)
            if not await self._preview_is_current(principal, source):
                return
            codecs = await asyncio.to_thread(self.camera_preview_codecs)
            if not codecs:
                close_code = 1013
                return
            # Start authorization monitoring before waiting for a client offer or a native answer.
            monitor = asyncio.create_task(self._monitor_camera_preview(principal, source))
            signaling = asyncio.create_task(self._negotiate_camera_preview(websocket, principal, codecs, source, state))
            tasks = {monitor, signaling}
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if monitor in done:
                return
            refusal = signaling.result()
            if refusal is not None:
                close_code = refusal
                return
            peer_id, peer = state["peer_id"], state["peer"]
            controls = asyncio.create_task(self._receive_camera_challenges(websocket, peer))
            events = asyncio.create_task(self._send_camera_events(websocket, peer_id, peer, source))
            tasks.update({controls, events})
            done, _ = await asyncio.wait({monitor, controls, events}, return_when=asyncio.FIRST_COMPLETED)
            if monitor in done:
                close_code = 1008
            elif controls in done:
                close_code = controls.result()
            else:
                close_code = events.result()
        except ValueError:
            close_code = 1008
        finally:
            peer = state.get("peer")
            if peer is not None:
                peer.stop_preview_frames()
            for task in tasks:
                task.cancel()
            try:
                await asyncio.wait_for(websocket.close(
                    code=close_code, reason="Camera WebRTC unavailable" if close_code == 1013
                    else "Camera access or source changed" if close_code == 1008 else "Camera preview closed",
                ), timeout=0.5)
            except (RuntimeError, OSError, asyncio.TimeoutError):
                pass
            await asyncio.gather(*tasks, return_exceptions=True)
            if peer is not None:
                await self._cleanup_peer(state["peer_id"])

    async def _negotiate_camera_preview(self, websocket, principal, codecs, source, state):
        try:
            request = await asyncio.wait_for(receive_preview_signaling(websocket, offer=True), timeout=4)
        except (ValueError, RecursionError, asyncio.TimeoutError):
            return 1008
        if request is None:
            return 1000
        sdp, codec = request
        if codec not in codecs:
            return 1013
        peer_id = self._new_peer_id()
        try:
            peer = await self._create_native_peer(peer_id, preview_source=source)
        except (ValueError, ImportError, OSError):
            return 1013
        self.peer_connections[peer_id] = peer
        self.frame_publisher.register_client()
        self._peer_created_at[peer_id] = time.monotonic()
        state.update(peer_id=peer_id, peer=peer)
        try:
            answer = await asyncio.wait_for(peer.answer(sdp), timeout=4)
            if preview_sdp_codec(answer["sdp"], offer=False) != codec:
                raise ValueError("Unexpected negotiated video encoding")
            if not await self._preview_is_current(principal, source):
                return 1008
            sent = await asyncio.wait_for(self._send_signaling_message(
                websocket, {"type": "answer", "peer_id": peer_id,
                            "payload": {"type": "answer", "sdp": answer["sdp"]},
                            "media_capabilities": answer["media_capabilities"]},
                peer_id=peer_id, phase="camera preview answer"), timeout=0.5)
        except (ValueError, RuntimeError, asyncio.TimeoutError):
            return 1013
        return None if sent else 1000

    async def _preview_is_current(self, principal, source):
        integration = getattr(self.api_auth_runtime, "camera_preview", None)
        if not getattr(Parameters, "ENABLE_STREAMING", True) or integration is None:
            return False
        if not await asyncio.to_thread(integration.media_generation_is_active, principal.credential_id,
                                       principal.subject):
            return False
        try:
            return jpeg_video_identity(self.frame_publisher, prefer_osd=Parameters.STREAM_PROCESSED_OSD) == source
        except ValueError:
            return False

    async def _monitor_camera_preview(self, principal, source):
        while await self._preview_is_current(principal, source):
            await asyncio.sleep(0.25)

    @staticmethod
    async def _receive_camera_challenges(websocket, peer):
        recent = deque(maxlen=32)
        try:
            while True:
                payload = await asyncio.wait_for(receive_preview_signaling(websocket, offer=False),
                                                 timeout=_PREVIEW_CHALLENGE_SECONDS)
                if payload is None:
                    return 1000
                token = payload["token"]
                if token in recent:
                    return 1008
                recent.append(token)
                peer.update_challenge(token)
                if "presentation" in payload:
                    peer.update_presentation(payload["presentation"])
        except (ValueError, RecursionError, asyncio.TimeoutError):
            return 1008

    async def _send_camera_events(self, websocket, peer_id, peer, source):
        expected = source.model_dump()
        while True:
            for event in peer.drain_events():
                kind = event["type"]
                if kind == "error":
                    return 1008 if event["stage"] in {"source_changed", "source_ended"} else 1013
                if kind == "ice-candidate" and not preview_host_candidate(event["payload"]):
                    continue
                if kind == "connection-state" and event["state"] not in {"connecting", "connected"}:
                    continue
                if kind == "frame-context":
                    context = event["payload"]["context"]
                    if any(context.get(field) != value for field, value in expected.items()):
                        return 1008
                    if context.get("capture_state") != "fresh" or not context.get("age_bound_token"):
                        continue
                try:
                    if not await asyncio.wait_for(self._send_signaling_message(
                        websocket, {**event, "peer_id": peer_id}, peer_id=peer_id, phase="camera preview media event"),
                        timeout=0.5,
                    ):
                        return 1000
                except asyncio.TimeoutError:
                    return 1013
            await asyncio.sleep(0.01)

    async def _reserve_signaling_slot(self) -> bool:
        """Atomically reserve capacity for one accepted signaling session."""
        lock = getattr(self, "_signaling_capacity_lock", None)
        if lock is None:
            lock = asyncio.Lock()
            self._signaling_capacity_lock = lock
        async with lock:
            active = getattr(self, "_active_signaling_sessions", 0)
            if active + len(getattr(self, "_pending_native_cleanup", {})) >= self.max_connections:
                return False
            self._active_signaling_sessions = active + 1
            return True

    async def _release_signaling_slot(self) -> None:
        """Release a signaling-session capacity reservation."""
        lock = getattr(self, "_signaling_capacity_lock", None)
        if lock is None:
            self._active_signaling_sessions = 0
            return
        async with lock:
            active = getattr(self, "_active_signaling_sessions", 0)
            self._active_signaling_sessions = max(0, active - 1)

    async def _consume_signaling_messages(
        self,
        websocket: WebSocket,
        state: Dict[str, Any],
    ) -> None:
        """Consume signaling messages until disconnect or task cancellation."""
        async for message in websocket.iter_text():
            if len(message.encode()) > 131_072:
                await websocket.close(code=1009, reason="Signaling message too large")
                return
            data = json.loads(message)
            if not isinstance(data, dict):
                await websocket.close(code=1008, reason="Invalid signaling message")
                return
            msg_type = data.get("type")
            payload = data.get("payload")

            peer_id = state["peer_id"]
            if peer_id is None:
                native = data.get("provider") == "gstreamer"
                if native and (msg_type != "offer" or not self.native_client_capabilities()["available"]):
                    await self._send_signaling_message(
                        websocket, {"type": "error", "stage": "native_provider_unavailable"},
                        peer_id="unallocated", phase="native capability refusal")
                    await websocket.close(code=1008, reason="Native provider is not qualified")
                    return
                peer_id = self._new_peer_id()
                state["peer_id"] = peer_id
                if native:
                    try:
                        self.peer_connections[peer_id] = await self._create_native_peer(peer_id)
                    except ValueError:
                        await self._send_signaling_message(
                            websocket, {"type": "error", "stage": "native_media_capacity"},
                            peer_id=peer_id, phase="native budget refusal")
                        return
                else:
                    self.peer_connections[peer_id] = self._create_peer_connection()
                if not hasattr(self, "_peer_created_at"):
                    self._peer_created_at = {}
                self._peer_created_at[peer_id] = time.monotonic()
                self.frame_publisher.register_client()
                state["registered"] = True
                self.logger.info(f"Created RTCPeerConnection for {peer_id}")

                if native:
                    state["native_events_task"] = asyncio.create_task(
                        self._forward_native_events(websocket, peer_id, self.peer_connections[peer_id]))

            pc = self.peer_connections.get(peer_id)
            if data.get("provider") == "gstreamer" and not isinstance(pc, GStreamerWebRTCPeer):
                await self._send_signaling_message(
                    websocket, {"type": "error", "stage": "provider_changed"},
                    peer_id=peer_id, phase="provider identity refusal")
                return
            if isinstance(pc, GStreamerWebRTCPeer):
                if not await self._handle_native_message(pc, data, websocket, peer_id):
                    return
                continue

            if pc is not None and state["registered"] and not state.get("callbacks_registered"):
                state["callbacks_registered"] = True

                @pc.on("icecandidate")
                async def on_icecandidate(event, _peer_id=peer_id):
                    if event.candidate:
                        try:
                            await websocket.send_text(json.dumps({
                                "type": "ice-candidate",
                                "peer_id": _peer_id,
                                "payload": {
                                    "candidate": event.candidate.to_json()
                                }
                            }))
                            self.logger.debug(f"Sent ICE candidate to {_peer_id}")
                        except Exception:
                            pass

                @pc.on("connectionstatechange")
                async def on_connectionstatechange(_peer_id=peer_id):
                    pc = self.peer_connections.get(_peer_id)
                    if pc:
                        connection_state = pc.connectionState
                        self.logger.info(
                            "Connection state for %s: %s",
                            _peer_id,
                            connection_state,
                        )
                        if connection_state in ("failed", "closed"):
                            await self._cleanup_peer(_peer_id)

            pc = self.peer_connections.get(peer_id)
            if not pc:
                self.logger.error(f"No RTCPeerConnection found for peer_id: {peer_id}")
                await websocket.send_text(json.dumps({
                    "type": "error",
                    "message": "Invalid peer_id"
                }))
                continue

            if msg_type == "offer":
                if not await self.handle_offer(pc, payload, websocket, peer_id):
                    return
                pending_candidates = state["pending_ice_candidates"]
                while pending_candidates:
                    await self.handle_ice_candidate(
                        pc,
                        pending_candidates.pop(0),
                        websocket,
                        peer_id,
                    )
            elif msg_type == "answer":
                await self.handle_answer(pc, payload, websocket, peer_id)
            elif msg_type == "ice-candidate":
                if pc.remoteDescription is None:
                    if len(state["pending_ice_candidates"]) >= 64:
                        await websocket.close(code=1008, reason="Too many pending ICE candidates")
                        return
                    state["pending_ice_candidates"].append(payload)
                else:
                    await self.handle_ice_candidate(pc, payload, websocket, peer_id)
            else:
                self.logger.warning(f"Unknown message type: {msg_type}")

    async def _handle_native_message(self, peer, data, websocket, peer_id) -> bool:
        payload = data.get("payload")
        try:
            if not isinstance(payload, dict):
                raise ValueError("Invalid native signaling payload")
            if data["type"] == "offer":
                answer = await peer.answer(payload.get("sdp"))
                return await self._send_signaling_message(
                    websocket, {"type": "answer", "peer_id": peer_id,
                                "payload": {"type": "answer", "sdp": answer["sdp"]},
                                "media_capabilities": answer["media_capabilities"]},
                    peer_id=peer_id, phase="native answer")
            if data["type"] == "ice-candidate":
                await peer.add_ice_candidate(payload.get("candidate"), payload.get("sdpMLineIndex"))
            elif data["type"] == "frame-challenge":
                peer.update_challenge(payload.get("token"))
                if "presentation" in payload:
                    peer.update_presentation(payload["presentation"])
            else:
                raise ValueError("Unsupported native signaling message")
        except (ValueError, RuntimeError, TimeoutError):
            await self._send_signaling_message(
                websocket, {"type": "error", "stage": "native_negotiation_failed"},
                peer_id=peer_id, phase="native negotiation refusal")
            return False
        return True

    async def _forward_native_events(self, websocket, peer_id, peer):
        try:
            while True:
                for event in peer.drain_events():
                    event["peer_id"] = peer_id
                    if not await asyncio.wait_for(self._send_signaling_message(
                            websocket, event, peer_id=peer_id, phase="native media event"), timeout=2):
                        return
                    if event["type"] == "error":
                        return
                await asyncio.sleep(0.01)
        finally:
            # Closing wakes the receive loop so auth/capacity cleanup also runs.
            try:
                await asyncio.wait_for(websocket.close(code=1011, reason="Media signaling ended"), timeout=1)
            except (RuntimeError, OSError, asyncio.TimeoutError):
                pass

    def _new_peer_id(self) -> str:
        """Return a server-owned peer ID that cannot overwrite another peer."""
        for _ in range(10):
            peer_id = f"peer_{secrets.token_urlsafe(12)}"
            if (peer_id not in self.peer_connections
                    and peer_id not in getattr(self, "_pending_native_cleanup", {})):
                return peer_id
        raise RuntimeError("Unable to allocate a unique WebRTC peer ID")

    async def _monitor_session(
        self,
        websocket: WebSocket,
        principal: APIPrincipal,
    ) -> None:
        """Close signaling and its peer after browser-session logout or expiry."""
        if principal.kind != APIPrincipalKind.SESSION:
            await asyncio.Future()
            return
        runtime = self.api_auth_runtime
        while True:
            if runtime is None or not runtime.principal_session_is_active(principal):
                self._record_security_audit_event(
                    event_type="api.media.session",
                    outcome="denied",
                    reason="session_expired_or_revoked",
                    websocket=websocket,
                    status_code=1008,
                    principal=principal,
                    audit_policy=APIAuditPolicy.SENSITIVE_READ,
                    sensitivity=APISensitivity.MEDIA,
                )
                await websocket.close(
                    code=1008,
                    reason="Browser session expired or revoked",
                )
                return
            await asyncio.sleep(0.25)

    async def _close_peer_connection(self, peer_id: str, pc: RTCPeerConnection) -> None:
        """Close one peer connection with a bounded wait."""
        close_timeout = float(getattr(Parameters, "WEBRTC_CLOSE_TIMEOUT_SECONDS", 5.0))
        close_task = asyncio.create_task(pc.close())

        def _consume_close_result(task: asyncio.Task) -> None:
            try:
                task.result()
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                self.logger.debug("RTCPeerConnection close task failed for %s: %s", peer_id, exc)
            else:
                getattr(self, "_pending_native_cleanup", {}).pop(peer_id, None)
                budget = getattr(self, "video_budget", None)
                if isinstance(pc, GStreamerWebRTCPeer) and budget is not None:
                    budget.release_encoded(peer_id)

        close_task.add_done_callback(_consume_close_result)

        try:
            await asyncio.wait_for(asyncio.shield(close_task), timeout=close_timeout)
        except asyncio.CancelledError:
            if isinstance(pc, GStreamerWebRTCPeer) and not close_task.done():
                if not hasattr(self, "_pending_native_cleanup"):
                    self._pending_native_cleanup = {}
                self._pending_native_cleanup[peer_id] = close_task
            raise
        except asyncio.TimeoutError:
            if isinstance(pc, GStreamerWebRTCPeer):
                if not hasattr(self, "_pending_native_cleanup"):
                    self._pending_native_cleanup = {}
                if not close_task.done():
                    # A blocked native teardown still owns encoder/ICE resources.
                    self._pending_native_cleanup[peer_id] = close_task
            else:
                close_task.cancel()
            self.logger.warning(
                "Timed out closing RTCPeerConnection for %s after %.1fs",
                peer_id,
                close_timeout,
            )
        except Exception as exc:
            if isinstance(pc, GStreamerWebRTCPeer):
                if not hasattr(self, "_pending_native_cleanup"):
                    self._pending_native_cleanup = {}
                self._pending_native_cleanup[peer_id] = close_task
            self.logger.debug("RTCPeerConnection close ignored for %s: %s", peer_id, exc)

    async def _cleanup_peer(self, peer_id: str):
        """Close and remove a peer connection, unregister from FramePublisher."""
        pc = self.peer_connections.pop(peer_id, None)
        if pc is not None:
            created_at = getattr(self, "_peer_created_at", {}).pop(peer_id, None)
            diagnostic = await self._peer_diagnostic_summary(pc)
            if created_at is not None and diagnostic.get("stats_available"):
                elapsed = time.monotonic() - created_at
                if elapsed > 0:
                    diagnostic["session_duration_seconds"] = elapsed
                    diagnostic["session_average_video_payload_bps"] = (
                        diagnostic["video_bytes_sent"] * 8 / elapsed
                    )
                    # This includes negotiation/idle time, excludes packet overhead,
                    # and does not establish reception or presentation by the client.
                    diagnostic["measurement_scope"] = "sender_payload_session_average"
            try:
                await self._close_peer_connection(peer_id, pc)
            finally:
                self.frame_publisher.unregister_client()
                self.logger.info(
                    "Cleaned up RTCPeerConnection for %s: %s",
                    peer_id,
                    json.dumps(diagnostic, sort_keys=True),
                )

    @staticmethod
    async def _peer_diagnostic_summary(pc: RTCPeerConnection) -> Dict[str, Any]:
        """Return bounded transport counters without candidate addresses."""
        if isinstance(pc, GStreamerWebRTCPeer):
            return pc.snapshot()
        summary: Dict[str, Any] = {
            "connection_state": str(getattr(pc, "connectionState", "unknown")),
            "ice_connection_state": str(
                getattr(pc, "iceConnectionState", "unknown")
            ),
            "ice_gathering_state": str(getattr(pc, "iceGatheringState", "unknown")),
            "signaling_state": str(getattr(pc, "signalingState", "unknown")),
            "video_bytes_sent": 0,
            "video_packets_sent": 0,
        }
        get_stats = getattr(pc, "getStats", None)
        if not callable(get_stats):
            return summary
        try:
            report = await asyncio.wait_for(get_stats(), timeout=0.25)
            for stat in report.values():
                if (
                    getattr(stat, "type", None) == "outbound-rtp"
                    and getattr(stat, "kind", None) == "video"
                ):
                    summary["video_bytes_sent"] += max(
                        0,
                        int(getattr(stat, "bytesSent", 0) or 0),
                    )
                    summary["video_packets_sent"] += max(
                        0,
                        int(getattr(stat, "packetsSent", 0) or 0),
                    )
        except (asyncio.TimeoutError, TypeError, ValueError):
            summary["stats_available"] = False
        except Exception:
            summary["stats_available"] = False
        else:
            summary["stats_available"] = True
        return summary

    async def shutdown(self) -> int:
        """Close all active peer connections owned by this manager."""
        peer_ids = list(self.peer_connections.keys())
        if not peer_ids:
            return 0

        results = await asyncio.gather(
            *(self._cleanup_peer(peer_id) for peer_id in peer_ids),
            return_exceptions=True,
        )
        closed = 0
        for peer_id, result in zip(peer_ids, results):
            if isinstance(result, Exception):
                self.logger.warning("Error cleaning up RTCPeerConnection %s: %s", peer_id, result)
            else:
                closed += 1
        return closed

    async def _send_signaling_message(
        self,
        websocket: WebSocket,
        payload: Dict[str, Any],
        *,
        peer_id: str,
        phase: str,
    ) -> bool:
        """Send one signaling message without treating a closed client as a server fault."""
        try:
            await websocket.send_text(json.dumps(payload))
            return True
        except (WebSocketDisconnect, OSError, RuntimeError):
            self.logger.info(
                "WebRTC signaling client disconnected before %s for %s",
                phase,
                peer_id,
            )
            return False

    async def handle_offer(
        self,
        pc: RTCPeerConnection,
        offer: Dict,
        websocket: WebSocket,
        peer_id: str,
    ) -> bool:
        """Handle WebRTC offer from the client."""
        try:
            # Set local codec preferences before aiortc intersects the remote offer.
            video_track = VideoStreamTrackCustom(
                self.frame_publisher,
                frame_rate=getattr(Parameters, 'STREAM_FPS', 20),
            )
            pc.addTrack(video_track)
            self._prefer_video_codecs(pc)
            self.logger.info(f"Added VideoStreamTrack to {peer_id}")
            await pc.setRemoteDescription(RTCSessionDescription(sdp=offer["sdp"], type=offer["type"]))
            self.logger.info(f"Set remote description for {peer_id}")

            # Create answer
            answer = await pc.createAnswer()
            await pc.setLocalDescription(answer)
        except Exception as exc:
            self.logger.error("Error negotiating offer for %s: %s", peer_id, exc)
            await self._send_signaling_message(
                websocket,
                {
                    "type": "error",
                    "message": "Failed to handle offer",
                },
                peer_id=peer_id,
                phase="offer error response",
            )
            return False

        sent = await self._send_signaling_message(
            websocket,
            {
                "type": pc.localDescription.type,
                "payload": {
                    "sdp": pc.localDescription.sdp,
                    "type": pc.localDescription.type
                },
                "peer_id": peer_id,
                "media_capabilities": self.media_capabilities(),
            },
            peer_id=peer_id,
            phase="answer delivery",
        )
        if sent:
            self.logger.info(f"Sent answer to {peer_id}")
        return sent

    async def handle_answer(self, pc: RTCPeerConnection, answer: Dict, websocket: WebSocket, peer_id: str):
        """Handle WebRTC answer from the client."""
        try:
            await pc.setRemoteDescription(RTCSessionDescription(sdp=answer["sdp"], type=answer["type"]))
            self.logger.info(f"Set remote description (answer) for {peer_id}")
        except Exception as e:
            self.logger.error(f"Error handling answer for {peer_id}: {e}")
            await websocket.send_text(json.dumps({
                "type": "error",
                "message": "Failed to handle answer"
            }))

    async def handle_ice_candidate(self, pc: RTCPeerConnection, candidate: Dict, websocket: WebSocket, peer_id: str):
        """Handle ICE candidate from the client."""
        try:
            if candidate:
                ice_candidate_str = candidate.get("candidate")
                sdp_mid = candidate.get("sdpMid")
                sdp_m_line_index = candidate.get("sdpMLineIndex")
                if ice_candidate_str and sdp_mid and sdp_m_line_index is not None:
                    rtc_candidate = candidate_from_sdp(ice_candidate_str)
                    rtc_candidate.sdpMid = sdp_mid
                    rtc_candidate.sdpMLineIndex = sdp_m_line_index
                    await pc.addIceCandidate(rtc_candidate)
                    self.logger.info(f"Added ICE candidate for {peer_id}")
        except Exception as e:
            self.logger.error(f"Error handling ICE candidate for {peer_id}: {e}")
            await websocket.send_text(json.dumps({
                "type": "error",
                "message": "Failed to handle ICE candidate"
            }))
