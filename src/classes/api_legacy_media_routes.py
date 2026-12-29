"""Legacy media route helpers."""

from __future__ import annotations

import asyncio
import json
import time
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from fastapi import HTTPException, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse

from classes.api_auth_runtime import authorize_websocket_request
from classes.api_exposure_policy import (
    is_http_host_allowed,
    is_websocket_origin_allowed,
    is_websocket_request_allowed,
)
from classes.api_security_types import (
    APIAuditPolicy,
    APIPrincipal,
    APIPrincipalKind,
    APISensitivity,
)
from classes.parameters import Parameters
from classes.frame_publisher import StampedFrame
from classes.mds_camera_integration import CameraJpegVideo, jpeg_video_identity


_DELIVERY_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,128}")


@dataclass
class ClientConnection:
    """Track legacy video WebSocket client connection state."""

    id: str
    connected_at: float
    last_frame_time: float
    quality: int
    frame_drops: int
    bandwidth_estimate: float
    frame_queue: deque[Any]
    websocket: Any = None
    principal: APIPrincipal | None = None
    preview_source: CameraJpegVideo | None = None
    preview_closed: bool = False
    latest_frame_ack_enabled: bool = False
    frame_in_flight_id: int | None = None
    last_acknowledged_frame_id: int = -1
    delivery_token: str | None = None
    frame_delivery_started: float | None = None
    frame_delivery_bytes: int = 0
    frame_encoding_seconds: float | None = None
    frame_write_seconds: float = 0.0
    frame_budget_seconds: float | None = None
    frame_ack_timeout_seconds: float = field(default_factory=lambda: float(
        getattr(Parameters, "WS_FRAME_ACK_TIMEOUT_SECONDS", 2.0)))
    delivery_fps: float | None = None
    adaptive_dimensions: bool = False
    delivery_scale: float = 1.0
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    frame_ack_event: asyncio.Event = field(
        default_factory=asyncio.Event,
        repr=False,
    )

    def accept_delivery_token(self, value) -> None:
        """Bounded correlation nonce, never an authentication credential."""
        if isinstance(value, str) and _DELIVERY_TOKEN.fullmatch(value):
            self.delivery_token = value


def _unique_message_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate preview message field")
    return fields


async def receive_preview_message(websocket, client):
    """Validate the station's one negotiation and exact outstanding frame ACK."""
    try:
        text = await websocket.receive_text()
        if not isinstance(text, str) or len(text) > 1024:
            return None
        message = json.loads(text, object_pairs_hook=_unique_message_fields)
    except (KeyError, ValueError, RecursionError):
        return None
    if not isinstance(message, dict):
        return None
    token = message.get("delivery_token")
    if not isinstance(token, str) or not _DELIVERY_TOKEN.fullmatch(token) or token == client.delivery_token:
        return None
    if message.get("type") == "stream_capabilities":
        if (set(message) == {"type", "adaptive_dimensions", "latest_frame_ack", "delivery_token"}
                and message["adaptive_dimensions"] is True and message["latest_frame_ack"] is True
                and not client.latest_frame_ack_enabled):
            return message
        return None
    if message.get("type") != "frame_ack" or set(message) - {
            "type", "frame_id", "delivery_token", "presentation_delay_ms", "presentation_status", "dropped_frames",
    }:
        return None
    frame_id = message.get("frame_id")
    delay = message.get("presentation_delay_ms", 0)
    dropped = message.get("dropped_frames", 0)
    outcome = message.get("presentation_status", "drawn")
    if (client.latest_frame_ack_enabled and type(frame_id) is int and frame_id == client.frame_in_flight_id
            and type(delay) in (int, float) and 0 <= delay <= 10000 and type(dropped) is int and dropped in (0, 1)
            and outcome in ("drawn", "superseded", "decode_failed")):
        return message
    return None


class SessionBoundStreamingResponse(StreamingResponse):
    """Streaming response that terminates when its browser session is revoked."""

    def __init__(
        self,
        content: Any,
        *,
        session_is_active: Callable[[], bool],
        on_session_revoked: Callable[[], None],
        poll_interval: float = 0.1,
        **kwargs: Any,
    ) -> None:
        super().__init__(content, **kwargs)
        self._session_is_active = session_is_active
        self._on_session_revoked = on_session_revoked
        self._session_poll_interval = max(0.01, float(poll_interval))

    async def _wait_for_session_revocation(self) -> None:
        while self._session_is_active():
            await asyncio.sleep(self._session_poll_interval)
        self._on_session_revoked()

    @staticmethod
    async def _cancel_task_bounded(task: asyncio.Future[Any]) -> None:
        if task.done():
            return
        task.cancel()
        try:
            await asyncio.wait_for(
                asyncio.gather(task, return_exceptions=True),
                timeout=1.0,
            )
        except asyncio.TimeoutError:
            pass

    async def _await_or_revoked(
        self,
        awaitable: Awaitable[Any],
        session_monitor: asyncio.Task[None],
    ) -> tuple[Any, bool]:
        operation = asyncio.ensure_future(awaitable)
        done, _ = await asyncio.wait(
            {operation, session_monitor},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if session_monitor in done:
            await self._cancel_task_bounded(operation)
            return None, True
        return operation.result(), False

    async def stream_response(self, send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": self.status_code,
                "headers": self.raw_headers,
            }
        )
        session_monitor = asyncio.create_task(self._wait_for_session_revocation())
        iterator = self.body_iterator.__aiter__()
        revoked = False
        try:
            while True:
                try:
                    chunk, revoked = await self._await_or_revoked(
                        iterator.__anext__(),
                        session_monitor,
                    )
                except StopAsyncIteration:
                    break
                if revoked:
                    break
                if not isinstance(chunk, bytes | memoryview):
                    chunk = chunk.encode(self.charset)
                _, revoked = await self._await_or_revoked(
                    send(
                        {
                            "type": "http.response.body",
                            "body": chunk,
                            "more_body": True,
                        }
                    ),
                    session_monitor,
                )
                if revoked:
                    break
        finally:
            await self._cancel_task_bounded(session_monitor)
            close_iterator = getattr(iterator, "aclose", None)
            if close_iterator is not None:
                try:
                    await asyncio.wait_for(close_iterator(), timeout=1.0)
                except (asyncio.TimeoutError, RuntimeError):
                    pass

        try:
            await asyncio.wait_for(
                send(
                    {
                        "type": "http.response.body",
                        "body": b"",
                        "more_body": False,
                    }
                ),
                timeout=1.0,
            )
        except (asyncio.TimeoutError, RuntimeError):
            if not revoked:
                raise


async def video_feed(handler: Any, request: Any):
    """Serve optimized legacy HTTP MJPEG streaming with adaptive quality."""
    if not getattr(Parameters, "ENABLE_STREAMING", True):
        raise HTTPException(status_code=503, detail="Streaming is disabled")

    client_id = f"http_{time.time()}"
    principal = getattr(request.state, "api_principal", APIPrincipal.anonymous())

    async with handler.connection_lock:
        if len(handler.http_connections) >= Parameters.HTTP_MAX_CONNECTIONS:
            raise HTTPException(status_code=503, detail="Max connections reached")
        handler.http_connections.add(client_id)
        handler._update_active_connection_count()

    handler.frame_publisher.register_client()
    handler.quality_engine.register_client(client_id, Parameters.STREAM_QUALITY)

    async def generate():
        """Frame generator using FramePublisher and AdaptiveQualityEngine."""
        quality = Parameters.STREAM_QUALITY
        delivery_fps = 1.0 / handler.frame_interval if handler.frame_interval > 0 else Parameters.STREAM_FPS
        delivery_scale = 1.0
        next_send_at = time.monotonic()
        last_frame_id = -1

        try:
            if Parameters.ENABLE_ADAPTIVE_QUALITY:
                policy = handler.quality_engine.get_client_policy(client_id)
                if policy is not None:
                    quality, delivery_fps, delivery_scale = (
                        policy["quality"], policy["fps"], policy["resolution_scale"])
            while not handler.is_shutting_down:
                remaining = next_send_at - time.monotonic()
                if remaining > 0:
                    await asyncio.sleep(remaining)

                cycle_started = time.monotonic()
                stamped = handler.frame_publisher.get_latest(
                    prefer_osd=Parameters.STREAM_PROCESSED_OSD
                )
                if stamped is None:
                    await asyncio.sleep(0.01)
                    continue

                frame_key = getattr(stamped, "cache_identity", stamped.frame_id)
                if frame_key == last_frame_id:
                    await asyncio.sleep(0.005)
                    continue

                try:
                    source_key = frame_key
                    if isinstance(stamped, StampedFrame):
                        loop = asyncio.get_running_loop()
                        stamped = await loop.run_in_executor(
                            handler.stream_optimizer.encoder_pool,
                            handler.frame_publisher.delivery_variant, stamped, delivery_scale,
                        )
                        frame_key = stamped.cache_identity
                    frame_bytes = await handler.stream_optimizer.encode_frame_async(
                        stamped.frame,
                        frame_key,
                        quality,
                    )
                    encode_time = handler.stream_optimizer.encoding_seconds(frame_key, quality)
                    if isinstance(stamped, StampedFrame) and not handler.frame_publisher.is_current(stamped):
                        continue

                    delay = handler.video_budget.reserve(len(frame_bytes))
                    if delay is None:
                        handler.stats["frames_dropped"] += 1
                        if Parameters.ENABLE_ADAPTIVE_QUALITY:
                            policy = handler.quality_engine.report_budget_pressure(
                                client_id,
                                oversized=len(frame_bytes) > handler.video_budget.max_frame_bytes,
                            )
                            if policy is not None:
                                quality, delivery_fps, delivery_scale = (
                                    policy["quality"], policy["fps"], policy["resolution_scale"])
                        next_send_at = cycle_started + 1.0 / delivery_fps
                        continue
                    if delay > 0:
                        await asyncio.sleep(delay)
                    if isinstance(stamped, StampedFrame) and not handler.frame_publisher.is_current(stamped):
                        continue

                    send_started = time.monotonic()
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        b"Content-Length: "
                        + str(len(frame_bytes)).encode()
                        + b"\r\n"
                        b"\r\n"
                        + frame_bytes
                        + b"\r\n"
                    )

                    # Resumption follows ASGI's write, not remote presentation.
                    send_seconds = time.monotonic() - send_started
                    if Parameters.ENABLE_ADAPTIVE_QUALITY:
                        policy = handler.quality_engine.report_delivery(
                            client_id, len(frame_bytes), send_time_seconds=send_seconds,
                            encoding_time_seconds=encode_time,
                            budget_wait_seconds=delay,
                        )
                        if policy is not None:
                            quality, delivery_fps, delivery_scale = (
                                policy["quality"], policy["fps"], policy["resolution_scale"])
                    next_send_at = cycle_started + 1.0 / delivery_fps
                    last_frame_id = source_key
                    handler.stats["frames_sent"] += 1
                    handler.stats["total_bandwidth"] += len(frame_bytes)

                except Exception as exc:
                    handler.logger.error(f"Frame encoding error: {exc}")
                    handler.stats["frames_dropped"] += 1

        finally:
            handler.quality_engine.unregister_client(client_id)
            handler.frame_publisher.unregister_client()
            async with handler.connection_lock:
                handler.http_connections.discard(client_id)
                handler.stats["active_connections"] = len(
                    handler.http_connections
                ) + len(handler.ws_connections)

    response_kwargs = {
        "media_type": "multipart/x-mixed-replace; boundary=frame",
        "headers": {"Cache-Control": "no-cache"},
    }
    if principal.kind == APIPrincipalKind.SESSION:
        return SessionBoundStreamingResponse(
            generate(),
            session_is_active=lambda: handler._media_principal_is_active(principal),
            on_session_revoked=lambda: handler._record_media_session_revoked(
                principal=principal,
                transport="http",
                path="/video_feed",
            ),
            **response_kwargs,
        )
    return StreamingResponse(generate(), **response_kwargs)


async def video_feed_websocket_optimized(handler: Any, websocket: Any) -> None:
    """Serve optimized legacy WebSocket streaming with adaptive quality."""
    if not getattr(Parameters, "ENABLE_STREAMING", True):
        await websocket.close(code=1008, reason="Streaming is disabled")
        return

    if not _is_video_websocket_exposure_allowed(handler, websocket):
        handler._record_security_audit_event(
            event_type="api.websocket.origin",
            outcome="denied",
            reason="websocket_origin_not_allowed",
            transport="websocket",
            method="WEBSOCKET",
            path="/ws/video_feed",
            status_code=1008,
            principal=APIPrincipal.anonymous(),
            audit_policy=APIAuditPolicy.SECURITY_CRITICAL,
            sensitivity=APISensitivity.MEDIA,
            client_host=getattr(getattr(websocket, "client", None), "host", None),
            host_header=websocket.headers.get("host"),
            origin=websocket.headers.get("origin"),
        )
        await websocket.close(code=1008, reason="WebSocket Host or Origin not allowed")
        return

    auth_runtime = getattr(handler, "api_auth_runtime", None)
    connection_principal = APIPrincipal.anonymous()
    preview_source = None
    if auth_runtime is not None:
        auth_result = authorize_websocket_request(
            runtime=auth_runtime,
            path="/ws/video_feed",
            headers=websocket.headers,
            client_host=getattr(getattr(websocket, "client", None), "host", None),
            host_header=websocket.headers.get("host"),
            exposure_policy=handler.exposure_policy,
            query_string=getattr(getattr(websocket, "url", None), "query", ""),
        )
        audit_ok = handler._record_security_audit_event(
            event_type="api.websocket.authorization",
            outcome="allowed" if auth_result.allowed else "denied",
            reason=auth_result.reason,
            transport="websocket",
            method="WEBSOCKET",
            path="/ws/video_feed",
            status_code=101 if auth_result.allowed else 1008,
            principal=auth_result.principal,
            audit_policy=auth_result.audit_policy,
            sensitivity=auth_result.sensitivity,
            client_host=getattr(getattr(websocket, "client", None), "host", None),
            host_header=websocket.headers.get("host"),
            origin=websocket.headers.get("origin"),
            missing_scopes=auth_result.missing_scopes,
        )
        if not audit_ok:
            await websocket.close(code=1011, reason="Security audit unavailable")
            return
        if not auth_result.allowed:
            await websocket.close(
                code=1008,
                reason="WebSocket API request not authorized",
            )
            return
        connection_principal = auth_result.principal
        if connection_principal.kind == APIPrincipalKind.CAMERA_PREVIEW:
            try:
                preview_source = jpeg_video_identity(handler.frame_publisher, prefer_osd=Parameters.STREAM_PROCESSED_OSD)
            except ValueError:
                await websocket.close(code=1008, reason="Camera source is unavailable")
                return

    await websocket.accept()
    client_id = f"ws_{id(websocket)}_{time.time()}"

    async with handler.connection_lock:
        if len(handler.ws_connections) >= Parameters.WS_MAX_CONNECTIONS:
            await websocket.close(code=1008, reason="Max connections reached")
            return

        handler.ws_connections[client_id] = ClientConnection(
            id=client_id,
            connected_at=time.time(),
            last_frame_time=0,
            quality=Parameters.STREAM_QUALITY,
            frame_drops=0,
            bandwidth_estimate=0,
            frame_queue=deque(maxlen=Parameters.MAX_FRAME_QUEUE),
            websocket=websocket,
            principal=connection_principal,
            preview_source=preview_source,
        )
        handler._update_active_connection_count()

    handler.frame_publisher.register_client()
    handler.quality_engine.register_client(client_id, Parameters.STREAM_QUALITY)
    handler.logger.info(f"WebSocket connected: {client_id}")

    tasks = set()
    try:
        client = handler.ws_connections.get(client_id)
        if client is None:
            return
        tasks = {
            asyncio.create_task(handler._ws_send_frames(websocket, client)),
            asyncio.create_task(handler._ws_receive_messages(websocket, client)),
            asyncio.create_task(handler._ws_monitor_session(websocket, client)),
        }
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)

    except WebSocketDisconnect:
        handler.logger.info(f"WebSocket disconnected: {client_id}")
    except Exception as exc:
        handler.logger.error(f"WebSocket error: {exc}")
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await handler._cleanup_websocket_client(client_id)


def _is_video_websocket_exposure_allowed(handler: Any, websocket: Any) -> bool:
    origin = websocket.headers.get("origin")
    auth_runtime = getattr(handler, "api_auth_runtime", None)
    allow_unauthenticated_media = bool(
        getattr(auth_runtime, "allow_unauthenticated_media_streaming", False)
    )

    if not allow_unauthenticated_media:
        return is_websocket_request_allowed(
            host=websocket.headers.get("host"),
            origin=origin,
            client_host=getattr(getattr(websocket, "client", None), "host", None),
            policy=handler.exposure_policy,
        )

    if not is_http_host_allowed(websocket.headers.get("host"), handler.exposure_policy):
        return False

    # Native media clients often omit Origin. The explicit trusted-LAN lab
    # profile accepts changing browser origins; authentication remains required
    # by WebSocket authorization below.
    if origin and not is_websocket_origin_allowed(origin, handler.exposure_policy):
        return False
    return True


async def get_streaming_status(handler: Any) -> JSONResponse:
    """Report current legacy streaming method, quality, and config state."""
    quality_states = handler.quality_engine.get_all_states()
    webrtc_count = (
        len(handler.webrtc_manager.peer_connections)
        if hasattr(handler.webrtc_manager, "peer_connections")
        else 0
    )

    gstreamer_info = None
    if (
        hasattr(handler.app_controller, "gstreamer_handler")
        and handler.app_controller.gstreamer_handler
    ):
        gstreamer_info = handler.app_controller.gstreamer_handler.encoder_status

    pipeline_metrics = getattr(handler.app_controller, "_pipeline_metrics", {})

    return JSONResponse(
        content={
            "active_method": (
                "webrtc"
                if webrtc_count > 0
                else (
                    "websocket"
                    if handler.ws_connections
                    else "http" if handler.http_connections else "none"
                )
            ),
            "http_clients": len(handler.http_connections),
            "websocket_clients": len(handler.ws_connections),
            "webrtc_clients": webrtc_count,
            "adaptive_quality_enabled": getattr(
                Parameters,
                "ENABLE_ADAPTIVE_QUALITY",
                True,
            ),
            "quality_engine": quality_states,
            "gstreamer": gstreamer_info,
            "pipeline": pipeline_metrics,
            "config": {
                "stream_fps": Parameters.STREAM_FPS,
                "stream_width": Parameters.STREAM_WIDTH,
                "stream_height": Parameters.STREAM_HEIGHT,
                "min_quality": getattr(Parameters, "MIN_QUALITY", 20),
                "max_quality": getattr(Parameters, "MAX_QUALITY", 95),
                "default_protocol": getattr(Parameters, "DEFAULT_PROTOCOL", "auto"),
                "pipeline_mode": getattr(Parameters, "PIPELINE_MODE", "REALTIME"),
            },
            "timestamp": time.time(),
        }
    )


async def get_streaming_stats(handler: Any) -> JSONResponse:
    """Get current legacy streaming statistics."""
    ws_clients_info = []
    async with handler.connection_lock:
        for client in handler.ws_connections.values():
            ws_clients_info.append(
                {
                    "id": client.id,
                    "connected_duration": time.time() - client.connected_at,
                    "quality": client.quality,
                    "frame_drops": client.frame_drops,
                    "bandwidth_kbps": client.bandwidth_estimate * 8 / 1024,
                }
            )

    osd_pipeline_stats = {}
    if hasattr(handler.app_controller, "osd_pipeline"):
        try:
            osd_pipeline_stats = handler.app_controller.osd_pipeline.get_stats()
        except Exception as exc:
            handler.logger.debug(f"Could not read OSD pipeline stats: {exc}")

    return JSONResponse(
        content={
            "frames_sent": handler.stats["frames_sent"],
            "frames_dropped": handler.stats["frames_dropped"],
            "total_bandwidth_mb": handler.stats["total_bandwidth"] / 1024 / 1024,
            "http_connections": len(handler.http_connections),
            "websocket_connections": len(handler.ws_connections),
            "websocket_clients": ws_clients_info,
            "cache_size": len(handler.stream_optimizer.frame_cache),
            "uptime": (
                time.time()
                - (handler.server.started if handler.server else time.time())
            ),
            "osd_pipeline": osd_pipeline_stats,
        }
    )


async def get_video_health(handler: Any) -> JSONResponse:
    """Get legacy video subsystem health for degraded-mode observability."""
    try:
        health = (
            handler.video_handler.get_connection_health()
            if handler.video_handler
            else {"status": "unavailable"}
        )
        smart = getattr(handler.app_controller, "smart_tracker", None)
        obb_health = {
            "model_loaded": bool(smart and hasattr(smart, "model")),
            "adapter_initialized": bool(smart and hasattr(smart, "last_detections")),
            "geometry_utils_available": bool(
                smart and hasattr(smart, "current_geometry_mode")
            ),
            "geometry_mode": getattr(smart, "current_geometry_mode", None),
            "model_task": getattr(smart, "model_task", None),
        }
        return JSONResponse(
            content={
                "success": True,
                "video": health,
                "obb_pipeline": obb_health,
                "timestamp": time.time(),
            }
        )
    except Exception as exc:
        handler.logger.error(f"Error in get_video_health: {exc}")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


async def reconnect_video(handler: Any) -> JSONResponse:
    """Manually trigger a legacy video reconnection attempt."""
    try:
        if not handler.video_handler:
            raise HTTPException(status_code=503, detail="Video handler not initialized")

        # Camera open/probe calls can block in OpenCV or GStreamer. Keep that
        # work off Uvicorn's event loop so Settings, Logs, and health routes
        # remain responsive during recovery.
        success = await asyncio.to_thread(handler.video_handler.force_recovery)
        health = handler.video_handler.get_connection_health()

        return JSONResponse(
            content={
                "success": success,
                "message": (
                    "Video reconnect succeeded"
                    if success
                    else "Video reconnect attempted but source still unavailable"
                ),
                "video": health,
                "timestamp": time.time(),
            },
            status_code=200 if success else 503,
        )
    except HTTPException:
        raise
    except Exception as exc:
        handler.logger.error(f"Error in reconnect_video: {exc}")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
