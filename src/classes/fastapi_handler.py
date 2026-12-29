# src/classes/fastapi_handler.py

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.middleware.cors import CORSMiddleware
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import cv2
import numpy as np
import logging
import time
import hashlib
from typing import Any, Dict, Literal, Optional, Set, Tuple, List
from collections import deque
from dataclasses import dataclass, replace
from functools import partial
import json
from classes.parameters import Parameters
from classes.mds_camera_integration import CameraConsentRequest, CameraIntegration, CameraRemovalRequest, jpeg_video_identity
from classes.mds_camera_local import CameraLocalError, serve as serve_camera_pairing
from classes.camera_sign_in import CameraSignIn
from classes import api_v1_camera_sign_in
from classes.config_service import ConfigService
import uvicorn
from classes.webrtc_manager import WebRTCManager
from classes.setpoint_handler import SetpointHandler
from classes.frame_publisher import FramePublisher, StampedFrame
from classes.adaptive_quality_engine import AdaptiveQualityEngine
from classes.video_delivery_budget import VideoDeliveryBudget
from classes.api_v1_errors import (
    build_api_v1_error_response,
)
from classes.api_exposure_policy import (
    is_http_browser_request_allowed,
    resolve_api_exposure_policy_from_parameters,
)
from classes.api_auth_runtime import (
    APIAuthRuntime,
    authorize_http_request,
    resolve_api_auth_runtime_from_parameters,
)
from classes.api_security_audit import (
    APISecurityAuditError,
    audit_failure_must_block,
    resolve_api_security_audit_logger_from_parameters,
)
from classes.api_security_types import (
    APIAuditPolicy,
    APIPrincipal,
    APIPrincipalKind,
    APISensitivity,
)
from classes.api_v1_actions import (
    gimbal_control_action as dispatch_gimbal_control_action,
    ActionType,
    ApiActionStore,
    attach_legacy_action_audit,
    build_action_precondition_failed_response,
    circuit_breaker_set_action as dispatch_circuit_breaker_set_action,
    circuit_breaker_set_action_unlocked as dispatch_circuit_breaker_set_action_unlocked,
    ensure_api_action_store,
    get_action_resource as dispatch_get_action_resource,
    new_api_action_record,
    operator_abort_action as dispatch_operator_abort_action,
    operator_abort_action_unlocked as dispatch_operator_abort_action_unlocked,
    segmentation_toggle_action as dispatch_segmentation_toggle_action,
    segmentation_toggle_action_unlocked as dispatch_segmentation_toggle_action_unlocked,
    smart_click_action as dispatch_smart_click_action,
    smart_click_action_unlocked as dispatch_smart_click_action_unlocked,
    smart_mode_toggle_action as dispatch_smart_mode_toggle_action,
    smart_mode_toggle_action_unlocked as dispatch_smart_mode_toggle_action_unlocked,
    system_restart_action as dispatch_system_restart_action,
    system_restart_action_unlocked as dispatch_system_restart_action_unlocked,
    start_offboard_action as dispatch_start_offboard_action,
    start_offboard_action_unlocked as dispatch_start_offboard_action_unlocked,
    stop_offboard_action as dispatch_stop_offboard_action,
    stop_offboard_action_unlocked as dispatch_stop_offboard_action_unlocked,
    tracker_restart_action as dispatch_tracker_restart_action,
    tracker_restart_action_unlocked as dispatch_tracker_restart_action_unlocked,
    tracker_switch_action as dispatch_tracker_switch_action,
    tracker_switch_action_unlocked as dispatch_tracker_switch_action_unlocked,
    tracking_redetect_action as dispatch_tracking_redetect_action,
    tracking_redetect_action_unlocked as dispatch_tracking_redetect_action_unlocked,
    tracking_start_action as dispatch_tracking_start_action,
    tracking_start_action_unlocked as dispatch_tracking_start_action_unlocked,
    tracking_stop_action as dispatch_tracking_stop_action,
    tracking_stop_action_unlocked as dispatch_tracking_stop_action_unlocked,
)
from classes.managed_sih import managed_sih_action as dispatch_managed_sih_action
from classes.api_v1_auth_routes import (
    change_auth_password as dispatch_change_auth_password,
    create_auth_user as dispatch_create_auth_user,
    delete_auth_user as dispatch_delete_auth_user,
    get_auth_session as dispatch_get_auth_session,
    get_auth_users as dispatch_get_auth_users,
    login_auth_session as dispatch_login_auth_session,
    logout_auth_session as dispatch_logout_auth_session,
    update_auth_user as dispatch_update_auth_user,
)
from classes.api_v1_log_routes import (
    export_log_session_bundle as dispatch_export_log_session_bundle,
    get_log_session_entries as dispatch_get_log_session_entries,
    get_log_sessions as dispatch_get_log_sessions,
    get_logs_status as dispatch_get_logs_status,
    record_frontend_error as dispatch_record_frontend_error,
)
from classes.api_legacy_control_routes import (
    cancel_activities as dispatch_operator_abort_executor,
    start_offboard_mode as dispatch_offboard_start_executor,
    stop_offboard_mode as dispatch_offboard_stop_executor,
)
from classes.config_sync import (
    ConfigSyncApplyRequest,
    ConfigSyncPlanRequest,
)
from classes.api_legacy_config_routes import (
    ConfigImportRequest,
    ConfigParameterUpdate,
    ConfigSectionUpdate,
    apply_defaults_sync as dispatch_apply_defaults_sync,
    compare_configs as dispatch_compare_configs,
    export_config as dispatch_export_config,
    get_config_audit_log as dispatch_get_config_audit_log,
    get_config_backup_history as dispatch_get_config_backup_history,
    get_config_categories as dispatch_get_config_categories,
    get_config_diff as dispatch_get_config_diff,
    get_config_schema as dispatch_get_config_schema,
    get_config_section_schema as dispatch_get_config_section_schema,
    get_config_sections as dispatch_get_config_sections,
    get_current_config as dispatch_get_current_config,
    get_current_config_section as dispatch_get_current_config_section,
    get_default_config as dispatch_get_default_config,
    get_default_config_section as dispatch_get_default_config_section,
    get_defaults_sync as dispatch_get_defaults_sync,
    import_config as dispatch_import_config,
    plan_defaults_sync as dispatch_plan_defaults_sync,
    restore_config_backup as dispatch_restore_config_backup,
    revert_config_to_default as dispatch_revert_config_to_default,
    revert_parameter_to_default as dispatch_revert_parameter_to_default,
    revert_section_to_default as dispatch_revert_section_to_default,
    search_config_parameters as dispatch_search_config_parameters,
    update_config_parameter as dispatch_update_config_parameter,
    update_config_section as dispatch_update_config_section,
    validate_config_value as dispatch_validate_config_value,
)
from classes.api_legacy_model_routes import (
    delete_model as dispatch_delete_model,
    download_model_file as dispatch_download_model_file,
    get_active_model as dispatch_get_active_model,
    get_model_labels as dispatch_get_model_labels,
    get_models as dispatch_get_models,
    get_smart_model_activation_error,
    switch_model as dispatch_switch_model,
    upload_model as dispatch_upload_model,
)
from classes.api_legacy_gstreamer_routes import (
    get_gstreamer_status as dispatch_get_gstreamer_status,
    toggle_gstreamer as dispatch_toggle_gstreamer,
)
from classes.api_legacy_media_routes import (
    ClientConnection,
    get_streaming_stats as dispatch_get_streaming_stats,
    get_streaming_status as dispatch_get_streaming_status,
    get_video_health as dispatch_get_video_health,
    receive_preview_message,
    reconnect_video as dispatch_reconnect_video,
    video_feed as dispatch_video_feed,
    video_feed_websocket_optimized as dispatch_video_feed_websocket_optimized,
)
from classes.api_legacy_follower_routes import (
    get_configured_follower_mode as dispatch_get_configured_follower_mode,
    get_current_follower_mode as dispatch_get_current_follower_mode,
    get_current_follower_profile as dispatch_get_current_follower_profile,
    get_follower_config_effective as dispatch_get_follower_config_effective,
    get_follower_config_general as dispatch_get_follower_config_general,
    get_follower_health as dispatch_get_follower_health,
    get_follower_profiles as dispatch_get_follower_profiles,
    get_follower_schema as dispatch_get_follower_schema,
    get_follower_setpoints_with_status as dispatch_get_follower_setpoints_with_status,
    restart_follower as dispatch_restart_follower,
    switch_follower_profile as dispatch_switch_follower_profile,
)
from classes.api_legacy_tracker_routes import (
    restart_tracker as dispatch_restart_tracker,
    switch_tracker_to_type as dispatch_switch_tracker_to_type,
)
from classes.api_legacy_osd_routes import (
    get_osd_color_modes as dispatch_get_osd_color_modes,
    get_osd_modes as dispatch_get_osd_modes,
    get_osd_presets as dispatch_get_osd_presets,
    get_osd_status as dispatch_get_osd_status,
    load_osd_preset as dispatch_load_osd_preset,
    set_osd_color_mode as dispatch_set_osd_color_mode,
    toggle_osd as dispatch_toggle_osd,
)
from classes.api_legacy_recording_routes import (
    delete_recording_file as dispatch_delete_recording_file,
    download_recording as dispatch_download_recording,
    get_recording_status as dispatch_get_recording_status,
    get_storage_status as dispatch_get_storage_status,
    list_recordings as dispatch_list_recordings,
    pause_recording as dispatch_pause_recording,
    resume_recording as dispatch_resume_recording,
    set_recording_include_osd as dispatch_set_recording_include_osd,
    start_recording as dispatch_start_recording,
    stop_recording as dispatch_stop_recording,
    toggle_recording as dispatch_toggle_recording,
)
from classes.api_legacy_safety_routes import (
    get_circuit_breaker_statistics as dispatch_get_circuit_breaker_statistics,
    get_circuit_breaker_status as dispatch_get_circuit_breaker_status,
    get_effective_limits as dispatch_get_effective_limits,
    get_follower_safety_limits as dispatch_get_follower_safety_limits,
    get_relevant_sections as dispatch_get_relevant_sections,
    get_safety_config as dispatch_get_safety_config,
    reset_circuit_breaker_statistics as dispatch_reset_circuit_breaker_statistics,
    set_circuit_breaker_state as dispatch_set_circuit_breaker_state,
    toggle_circuit_breaker as dispatch_toggle_circuit_breaker,
)
from classes.api_v1_read_routes import (
    get_config_runtime_status as dispatch_get_config_runtime_status,
    get_following_status as dispatch_get_following_status,
    get_following_telemetry as dispatch_get_following_telemetry,
    get_runtime_status as dispatch_get_runtime_status,
    get_system_about as dispatch_get_system_about,
    get_streaming_client_config as dispatch_get_streaming_client_config,
    get_streaming_media_health as dispatch_get_streaming_media_health,
    get_telemetry_health as dispatch_get_telemetry_health,
    get_tracking_catalog as dispatch_get_tracking_catalog,
    get_tracking_runtime_status as dispatch_get_tracking_runtime_status,
    get_tracking_telemetry as dispatch_get_tracking_telemetry,
)
from classes.api_v1_snapshots import (
    TRACKER_OUTPUT_UNSET,
    classify_following_commander_degradation,
    classify_inactive_following_commander_issue,
    classify_runtime_status,
    coerce_mapping,
    first_present,
    get_active_following_setpoint_handler,
    get_circuit_breaker_snapshot,
    get_following_command_publication_status,
    get_following_profile_status,
    get_following_status_snapshot,
    get_following_telemetry_snapshot,
    get_legacy_follower_telemetry_snapshot,
    get_legacy_runtime_status_snapshot,
    get_legacy_tracker_telemetry_snapshot,
    get_runtime_status_snapshot,
    get_system_about_snapshot,
    get_tracker_following_readiness,
    get_tracker_runtime_status_snapshot,
    get_tracking_catalog_snapshot,
    get_tracking_telemetry_snapshot,
    optional_float_list,
    position_3d_projection,
    sanitize_tracking_field_value,
    serialize_command_intent,
    tracker_output_to_field_map,
)
from classes.api_v1_sitl import (
    frame_status_from_sitl_video_stall,
    get_sitl_validation_status as dispatch_get_sitl_validation_status,
    get_sitl_validation_status_snapshot,
    inject_sitl_commander_publish_failure as dispatch_sitl_commander_publish_failure,
    inject_sitl_mavlink2rest_timeout as dispatch_sitl_mavlink2rest_timeout,
    inject_sitl_mavsdk_disconnect as dispatch_sitl_mavsdk_disconnect,
    inject_sitl_tracker_output as dispatch_sitl_tracker_output,
    inject_sitl_video_stall as dispatch_sitl_video_stall,
    parse_tracker_data_type,
    sitl_error_response,
    sitl_injections_enabled,
    tracker_output_from_sitl_injection,
)
from classes.api_v1_paths import (
    SITL_COMMANDER_PUBLISH_FAILURE_INJECTION_PATH,
    SITL_MAVLINK2REST_TIMEOUT_INJECTION_PATH,
    SITL_MAVSDK_DISCONNECT_INJECTION_PATH,
    SITL_TRACKER_OUTPUT_INJECTION_PATH,
    SITL_VALIDATION_INJECTION_PATHS,
    SITL_VIDEO_STALL_INJECTION_PATH,
    is_api_v1_auth_path,
    uses_typed_api_error_envelope,
)
from classes import api_v1_software_update
from classes.api_v1_contracts import APISoftwareUpdateRequest, APISoftwareUpdateResponse, APISoftwareUpdateJob
from classes.api_v1_contracts import (
    APIIntegrationContextResponse, CameraContextResponse, CameraConsentDecision, CameraConsentStatus,
    APINativeTargetState,
    APINativeFollowingStatus,
    APINativeFollowStartRequest,
    APINativeFollowStopRequest,
    APINativeFollowerSelectRequest,
    APIFollowingControlRequest,
    APINativeConfigSnapshot,
    APIConfigEditorSnapshot,
    APIConfigSaveRequest,
    APIConfigSaveResponse,
    APINativeSafetySnapshot,
    APINativeConfigApplyRequest,
    APINativeOSDSetRequest,
    APINativeModelInventory,
    APINativeModelLabels,
    APINativeModelSelectRequest,
    APITrackingModeRequest,
    APIIntegrationConnectionRequest,
    INTEGRATION_ERROR_RESPONSES,
    NATIVE_MODEL_READ_ERROR_RESPONSES,
    ACTION_ERROR_RESPONSES,
    ACTION_ROUTE_RESPONSES,
    APIActionAuditEvent,
    APIActionRequest,
    APISystemRestartRequest,
    APIGimbalControlRequest,
    APIGimbalControlStatus,
    GIMBAL_CONTROL_ERROR_RESPONSES,
    APIActionResponse,
    APIAuthLoginRequest,
    APIAuthLoginResponse,
    APIAuthLogoutResponse,
    APIAuthPasswordChangeRequest,
    APIAuthPasswordChangeResponse,
    APIAuthPrincipal,
    APIAuthSessionResponse,
    APIAuthUserCreateRequest,
    APIAuthUserDeleteRequest,
    APIAuthUserDeleteResponse,
    APIAuthUserMutationResponse,
    APIAuthUserSummary,
    APIAuthUsersResponse,
    APIAuthUserUpdateRequest,
    APICircuitBreakerSetRequest,
    APIConfigRuntimePendingChange,
    APIConfigRestartActionStatus,
    APIConfigSourceGenerationStatus,
    APIConfigRuntimeStatusResponse,
    APIErrorResponse,
    APIFrontendErrorReportRequest,
    APIFrontendErrorReportResponse,
    APIFollowingCommandPublicationStatus,
    APIFollowingProfileStatus,
    APIFollowingStatusResponse,
    APIFollowingTelemetryResponse,
    APILogSessionEntriesResponse,
    APILogSessionsResponse,
    APILogStatusResponse,
    APIRuntimeModesStatus,
    APIRuntimeStatusResponse,
    APIRuntimeSubsystemStatus,
    APISystemAboutResponse,
    APISystemBackendStatus,
    APISystemGitMetadata,
    APISystemRepositoryMetadata,
    APISystemRuntimeMetadata,
    APISystemUpdateStatus,
    APIStreamingConfigSummary,
    StreamingClientConfigResponse,
    APIStreamingClientIceServer,
    APIStreamingClientTransports,
    APIStreamingFrameHealth,
    APIStreamingMediaHealthResponse,
    APIStreamingSecurityBoundary,
    APIStreamingTransportHealth,
    APITrackingCatalogEntry,
    APITrackingCatalogResponse,
    APITrackingBoundingBox,
    APITrackingClickPosition,
    APITrackingRuntimeStatusResponse,
    APITrackingSmartClickRequest,
    APITrackingStartRequest,
    APITrackingTelemetryResponse,
    APITrackerSwitchRequest,
    APITelemetryHealthResponse,
    APITelemetryPayloadHealth,
    APITelemetryRequestFreshness,
    APITelemetryTransportHealth,
    AUTH_ROUTE_RESPONSES,
    CONFIG_RUNTIME_STATUS_ERROR_RESPONSES,
    FOLLOWING_STATUS_ERROR_RESPONSES,
    FOLLOWING_TELEMETRY_ERROR_RESPONSES,
    LOGS_EXPORT_RESPONSES,
    LOGS_ERROR_RESPONSES,
    RUNTIME_STATUS_ERROR_RESPONSES,
    SYSTEM_ABOUT_ERROR_RESPONSES,
    STREAMING_CLIENT_CONFIG_ERROR_RESPONSES,
    STREAMING_MEDIA_HEALTH_ERROR_RESPONSES,
    SITLCommandIntentSummary,
    SITLCommanderPublishFailureInjection,
    SITLCommanderPublishFailureResponse,
    SITLCommanderPublishFailureSummary,
    SITLDisconnectResultSummary,
    SITLFrameStatusSummary,
    SITLMavlink2RestTimeoutInjection,
    SITLMavlink2RestTimeoutResponse,
    SITLMavlink2RestTimeoutSummary,
    SITLMavlinkTelemetrySummary,
    SITLMavsdkDisconnectInjection,
    SITLMavsdkDisconnectResponse,
    SITLMavsdkDisconnectSummary,
    SITLOffboardCommanderSummary,
    SITLPX4ConnectionSummary,
    SITLManagedLifecycleRequest,
    SITLManagedLifecycleStatus,
    SITLTrackerInjectionResponse,
    SITLTrackerInjectionSummary,
    SITLTrackerOutputInjection,
    SITLValidationCommand,
    SITLValidationLatestRun,
    SITLValidationPlanSummary,
    SITLValidationStatusResponse,
    SITLVideoStallInjection,
    SITLVideoStallResponse,
    SITLVideoStallSummary,
    SITL_ERROR_RESPONSES,
    SITL_VALIDATION_STATUS_ERROR_RESPONSES,
    TELEMETRY_HEALTH_ERROR_RESPONSES,
    TRACKING_CATALOG_ERROR_RESPONSES,
    TRACKING_RUNTIME_STATUS_ERROR_RESPONSES,
    TRACKING_TELEMETRY_ERROR_RESPONSES,
)
from classes.fastapi_api_v1_routes import register_api_v1_routes
from classes.tracker_output import TrackerDataType
from classes.tracking_roi import (
    TrackingROIError,
    tracking_point_to_pixels,
    tracking_roi_to_pixels,
)
from classes.model_manager import create_model_manager_from_parameters
from classes.app_version import PIXEAGLE_VERSION


BACKEND_RESTART_SHUTDOWN_TIMEOUT_SECONDS = 10.0
BACKEND_RESTART_EXIT_CODE = 42

# Performance monitoring
from contextlib import asynccontextmanager
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
import subprocess
import os

@dataclass
class CachedFrame:
    """Cached encoded frame."""
    data: bytes
    timestamp: float
    hash: str
    quality: int
    encoding_seconds: float = 0.0


class RateLimiter:
    """Simple in-memory rate limiter for API endpoints."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: Dict[str, deque] = {}
        self._lock = threading.Lock()

    def is_allowed(self, key: str) -> Tuple[bool, Optional[int]]:
        """
        Check if request is allowed for given key.

        Returns:
            Tuple of (allowed: bool, retry_after: Optional[int])
        """
        now = time.time()
        with self._lock:
            if key not in self._requests:
                self._requests[key] = deque()

            # Clean old entries
            while self._requests[key] and self._requests[key][0] < now - self.window_seconds:
                self._requests[key].popleft()

            # Check limit
            if len(self._requests[key]) >= self.max_requests:
                oldest = self._requests[key][0]
                retry_after = int(oldest + self.window_seconds - now) + 1
                return False, retry_after

            # Record request
            self._requests[key].append(now)
            return True, None


class StreamingOptimizer:
    """
    Optimized frame encoding with frame_id-based caching.

    Uses monotonic frame_id from FramePublisher instead of MD5 hashing
    (zero hash overhead). The encoding lock only protects the cache dict,
    not cv2.imencode itself (which is thread-safe for independent buffers).
    """

    def __init__(self, max_cache_size: int = 10):
        self.frame_cache: Dict[str, CachedFrame] = {}
        self.max_cache_size = max_cache_size
        self.encoder_pool = ThreadPoolExecutor(max_workers=Parameters.ENCODING_THREADS)
        self._cache_lock = threading.Lock()
        self._inflight: Dict[str, Future] = {}

    def encode_frame_for_id(self, frame: np.ndarray, frame_id: int | str, quality: int) -> bytes:
        """
        Encode frame using frame_id for dedup instead of MD5 hash.

        If the same frame_id + quality was already encoded, returns cached bytes.
        cv2.imencode runs without any lock (thread-safe for independent buffers).
        """
        cache_key = f"{frame_id}_{quality}"
        with self._cache_lock:
            cached = self.frame_cache.get(cache_key)
            if cached is not None and getattr(Parameters, 'ENABLE_FRAME_CACHE', True):
                return cached.data
            pending = self._inflight.get(cache_key)
            owner = pending is None
            if owner:
                pending = Future()
                self._inflight[cache_key] = pending
        if not owner:
            return pending.result()

        try:
            started = time.monotonic()
            ret, buffer = cv2.imencode('.jpg', frame,
                                      [cv2.IMWRITE_JPEG_QUALITY, quality])
            if not ret:
                raise ValueError("Failed to encode frame")
            frame_bytes = buffer.tobytes()
            encoded = CachedFrame(frame_bytes, time.monotonic(), str(frame_id), quality,
                                  time.monotonic() - started)
            with self._cache_lock:
                # Cache identity includes source/stream epoch and immutable frame ID.
                self.frame_cache[cache_key] = encoded
                while len(self.frame_cache) > self.max_cache_size:
                    del self.frame_cache[next(iter(self.frame_cache))]
            pending.set_result(frame_bytes)
            return frame_bytes
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            with self._cache_lock:
                self._inflight.pop(cache_key, None)

    def encoding_seconds(self, frame_id: int | str, quality: int) -> float | None:
        """Encoder service time excludes executor wait and cache lookup time."""
        with self._cache_lock:
            cached = self.frame_cache.get(f"{frame_id}_{quality}")
            return cached.encoding_seconds if cached is not None else None

    async def encode_frame_async(self, frame: np.ndarray, frame_id: int | str, quality: int) -> bytes:
        """Async wrapper for frame encoding."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            self.encoder_pool,
            self.encode_frame_for_id,
            frame, frame_id, quality,
        )


class FastAPIHandler:
    """
    Optimized FastAPI handler with professional streaming capabilities.
    Features adaptive quality, frame caching, and connection management.
    """

    def __init__(self, app_controller):
        """Initialize with optimized streaming support."""
        # Core dependencies
        self.app_controller = app_controller
        self.video_handler = app_controller.video_handler
        self.telemetry_handler = app_controller.telemetry_handler

        # Thread-safe frame publisher (shared with app_controller)
        self.frame_publisher: FramePublisher = app_controller.frame_publisher

        # Streaming optimization (frame_id-based, no MD5 hashing)
        self.stream_optimizer = StreamingOptimizer(
            max_cache_size=getattr(Parameters, 'MAX_FRAME_CACHE_SIZE', 10)
        )

        # Per-client delivery feedback; CPU load remains diagnostic.
        self.quality_engine = AdaptiveQualityEngine()
        self.video_budget = VideoDeliveryBudget(getattr(Parameters, "STREAM_MAX_BITRATE_KBPS", 8000))

        # Fail-closed process exposure policy shared by HTTP and WebSockets
        self.exposure_policy = resolve_api_exposure_policy_from_parameters(Parameters)
        self.api_auth_runtime = resolve_api_auth_runtime_from_parameters(Parameters)
        camera = CameraIntegration.from_runtime(app_controller, self.exposure_policy, self.api_auth_runtime)
        if camera is not None:
            self.api_auth_runtime = replace(self.api_auth_runtime, camera_preview=camera)
        self.camera_sign_in = CameraSignIn.from_runtime(camera, self.api_auth_runtime)
        self.security_audit_logger = resolve_api_security_audit_logger_from_parameters(Parameters)

        # Rate limiter for config write endpoints (10 requests per minute)
        self.config_rate_limiter = RateLimiter(max_requests=60, window_seconds=60)  # 1/sec average for private system

        # WebRTC Manager (uses FramePublisher instead of direct video_handler access)
        self.webrtc_manager = WebRTCManager(
            self.frame_publisher,
            self.exposure_policy,
            self.api_auth_runtime,
            self.security_audit_logger,
            video_budget=self.video_budget,
        )

        # Detection Model Manager
        self.model_manager = create_model_manager_from_parameters(Parameters)
        if not getattr(self.model_manager, "available", True):
            logging.warning(
                "Detection model management unavailable: %s",
                self.model_manager.unavailable_reason,
            )
        self.model_ingest_semaphore = asyncio.Semaphore(1)
        self._api_action_store = ApiActionStore()

        # FastAPI app
        self.app = FastAPI(title="PixEagle API", version=PIXEAGLE_VERSION, lifespan=self._update_lifespan)
        self.app.add_exception_handler(
            RequestValidationError,
            self._handle_request_validation_error,
        )
        self._setup_middleware()

        # Logging
        self.logger = logging.getLogger(__name__)
        self.logger.setLevel(logging.INFO)

        # Define routes
        self.define_routes()

        # Streaming parameters
        self.frame_rate = max(1, min(60, int(Parameters.STREAM_FPS)))
        self.width = Parameters.STREAM_WIDTH
        self.height = Parameters.STREAM_HEIGHT
        self.quality = Parameters.STREAM_QUALITY
        self.frame_interval = 1.0 / self.frame_rate

        # Connection management
        self.http_connections: Set[str] = set()
        self.ws_connections: Dict[str, ClientConnection] = {}
        self.connection_lock = asyncio.Lock()

        # State
        self.is_shutting_down = False
        self.server = None

        # Performance monitoring
        self.stats = {
            'frames_sent': 0,
            'frames_dropped': 0,
            'total_bandwidth': 0,
            'active_connections': 0
        }

        # Background tasks will be started when the server starts
        self.background_tasks = []

        # Frame timing for rate limiting
        self.last_http_send_time = 0.0
        self.last_ws_send_time = 0.0

    def _setup_middleware(self):
        """Configure explicit CORS policy for the selected exposure mode."""
        # Starlette prepends each middleware registration. Register authorization
        # first so validated browser requests traverse Origin -> CORS -> auth.
        # This keeps hostile Host/Origin requests outside CORS while allowing an
        # approved dashboard origin to observe a fail-closed 401/403 response.
        self.app.middleware("http")(self._enforce_http_authorization)
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=list(self.exposure_policy.cors_allowed_origins),
            allow_origin_regex=self.exposure_policy.cors_origin_regex,
            allow_credentials=self.exposure_policy.allow_credentials,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Accept",
                "Authorization",
                "Cache-Control",
                "Content-Type",
                "Expires",
                "Idempotency-Key",
                "Pragma",
                "X-PixEagle-CSRF",
                self.api_auth_runtime.csrf_header_name,
                "X-Request-ID",
            ],
            expose_headers=[
                "Content-Disposition",
                "X-PixEagle-Run-ID",
                "X-PixEagle-Log-Export-Sha256",
                "X-PixEagle-Log-Export-Size",
                "X-PixEagle-Claim-Boundary",
            ],
            max_age=3600
        )
        # Register last so Host/Origin validation remains the outer boundary and
        # rejects DNS-rebinding attempts before CORS handles a preflight.
        self.app.middleware("http")(self._enforce_http_browser_origin)

    def _record_security_audit_event(
        self,
        *,
        event_type: str,
        outcome: str,
        reason: str,
        transport: str,
        method: Optional[str],
        path: str,
        status_code: Optional[int],
        principal: APIPrincipal,
        audit_policy: APIAuditPolicy | str,
        sensitivity: APISensitivity | str,
        client_host: Optional[str] = None,
        host_header: Optional[str] = None,
        origin: Optional[str] = None,
        sec_fetch_site: Optional[str] = None,
        missing_scopes: tuple[str, ...] = (),
        request_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Record a sanitized security audit event without exposing credentials."""
        audit_logger = getattr(self, "security_audit_logger", None)
        if audit_logger is None:
            return True
        try:
            recorded = audit_logger.record_event(
                event_type=event_type,
                outcome=outcome,
                reason=reason,
                transport=transport,
                method=method,
                path=path,
                status_code=status_code,
                principal=principal,
                audit_policy=audit_policy,
                sensitivity=sensitivity,
                client_host=client_host,
                host_header=host_header,
                origin=origin,
                sec_fetch_site=sec_fetch_site,
                missing_scopes=missing_scopes,
                request_id=request_id,
                metadata=metadata,
            )
            if recorded:
                return True
            return not audit_failure_must_block(
                audit_policy=audit_policy,
                outcome=outcome,
            )
        except APISecurityAuditError as exc:
            logging.getLogger(__name__).error("API security audit write failed: %s", exc)
            return not audit_failure_must_block(
                audit_policy=audit_policy,
                outcome=outcome,
            )

    def _record_http_auth_audit(
        self,
        request: Request,
        auth_result,
    ) -> bool:
        return self._record_security_audit_event(
            event_type="api.http.authorization",
            outcome="allowed" if auth_result.allowed else "denied",
            reason=auth_result.reason,
            transport="http",
            method=getattr(request, "method", None),
            path=str(getattr(getattr(request, "url", None), "path", "")),
            status_code=200 if auth_result.allowed else auth_result.status_code,
            principal=auth_result.principal,
            audit_policy=auth_result.audit_policy,
            sensitivity=auth_result.sensitivity,
            client_host=getattr(getattr(request, "client", None), "host", None),
            host_header=request.headers.get("host"),
            origin=request.headers.get("origin"),
            sec_fetch_site=request.headers.get("sec-fetch-site"),
            missing_scopes=auth_result.missing_scopes,
            request_id=request.headers.get("x-request-id"),
        )

    def _security_audit_unavailable_response(self, path: str):
        if self._uses_typed_api_error_envelope(path):
            return self._api_v1_error_response(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="security_audit_unavailable",
                detail="API security audit event could not be recorded.",
                path=path,
            )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "API security audit event could not be recorded."},
        )

    async def _enforce_http_browser_origin(self, request: Request, call_next):
        """Reject untrusted Host/Origin requests before CORS or route execution."""
        request_path = str(getattr(getattr(request, "url", None), "path", ""))
        sign_in = getattr(self, "camera_sign_in", None)
        if sign_in is not None and request_path in api_v1_camera_sign_in.SIGN_IN_PATHS:
            allowed = await asyncio.to_thread(api_v1_camera_sign_in.browser_origin_allowed, sign_in, request, request_path)
        else:
            allowed = is_http_browser_request_allowed(
                host=request.headers.get("host"), origin=request.headers.get("origin"),
                sec_fetch_site=request.headers.get("sec-fetch-site"), policy=self.exposure_policy,
            )
        if not allowed:
            self._record_security_audit_event(
                event_type="api.http.origin",
                outcome="denied",
                reason="browser_origin_not_allowed",
                transport="http",
                method=getattr(request, "method", None),
                path=request_path,
                status_code=status.HTTP_403_FORBIDDEN,
                principal=APIPrincipal.anonymous(),
                audit_policy=APIAuditPolicy.SECURITY_CRITICAL,
                sensitivity=APISensitivity.SYSTEM,
                client_host=getattr(getattr(request, "client", None), "host", None),
                host_header=request.headers.get("host"),
                origin=request.headers.get("origin"),
                sec_fetch_site=request.headers.get("sec-fetch-site"),
                request_id=request.headers.get("x-request-id"),
            )
            if self._uses_typed_api_error_envelope(request_path):
                return self._api_v1_error_response(
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="browser_origin_not_allowed",
                    detail="Browser Origin not allowed",
                    path=request_path,
                )
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Browser Origin not allowed"},
            )

        response = await call_next(request)
        if request_path in api_v1_camera_sign_in.SIGN_IN_PATHS:
            response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
            response.headers["Cache-Control"] = "no-store"
        else:
            response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        response.headers["Cross-Origin-Resource-Policy"] = "same-site"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    async def _enforce_http_authorization(self, request: Request, call_next):
        """Authorize validated HTTP requests inside the standard CORS boundary."""
        request_path = str(getattr(getattr(request, "url", None), "path", ""))
        if request.method.upper() != "OPTIONS":
            auth_result = authorize_http_request(
                runtime=self.api_auth_runtime,
                method=request.method,
                path=request_path,
                headers=request.headers,
                client_host=getattr(request.client, "host", None),
                host_header=request.headers.get("host"),
                exposure_policy=self.exposure_policy,
                query_params=request.query_params,
                query_string=getattr(request.url, "query", ""),
            )
            if not self._record_http_auth_audit(request, auth_result):
                return self._security_audit_unavailable_response(request_path)
            if not auth_result.allowed:
                headers = {}
                if auth_result.is_authentication_failure:
                    headers["WWW-Authenticate"] = "Bearer"
                if self._uses_typed_api_error_envelope(str(request.url.path)):
                    response = self._api_v1_error_response(
                        status_code=auth_result.status_code,
                        code=auth_result.reason,
                        detail={
                            "message": "API request not authorized",
                            "reason": auth_result.reason,
                            "missing_scopes": list(auth_result.missing_scopes),
                        },
                        path=request_path,
                    )
                    for key, value in headers.items():
                        response.headers[key] = value
                    return response
                return JSONResponse(
                    status_code=auth_result.status_code,
                    content={
                        "detail": "API request not authorized",
                        "reason": auth_result.reason,
                        "missing_scopes": list(auth_result.missing_scopes),
                    },
                    headers=headers,
                )
            request.state.api_principal = auth_result.principal
            barrier = getattr(self, "_software_update_barrier", None)
            if barrier and request.method.upper() not in {"HEAD", "GET", "OPTIONS"}:
                job = api_v1_software_update.updates.current_job(api_v1_software_update.ROOT) or {}
                if job.get("id") != barrier.name or job.get("stage") in api_v1_software_update.updates.TERMINAL:
                    self._software_update_barrier = None
                elif request_path not in {"/api/v1/actions/software-update", "/api/v1/actions/operator-abort"} and not request_path.endswith(("-stop", "/stop")):
                    return self._api_v1_error_response(status_code=409, code="software_update_pending",
                        detail={"message": "PixEagle is restarting for a software update."}, path=request_path)

        return await call_next(request)

    def define_routes(self):
        """Define all API routes."""
        # Streaming endpoints
        self.app.get("/video_feed")(self.video_feed)
        self.app.websocket("/ws/video_feed")(self.video_feed_websocket_optimized)
        self.app.websocket("/ws/webrtc_signaling")(self.webrtc_manager.signaling_handler)

        # Streaming status API
        self.app.get("/api/streaming/status")(self.get_streaming_status)

        # Telemetry
        self.app.get("/telemetry/tracker_data")(self.tracker_data)
        self.app.get("/telemetry/follower_data")(self.follower_data)
        self.app.get("/status")(self.get_status)
        register_api_v1_routes(self, globals())
        self.app.get("/stats")(self.get_streaming_stats)
        self.app.get("/api/video/health")(self.get_video_health)
        self.app.post("/api/video/reconnect")(self.reconnect_video)

        self.app.get("/api/compatibility/report")(self.get_compatibility_report)
        self.app.get("/api/system/schema_info")(self.get_schema_info)

        # Debug endpoints
        self.app.get("/debug/coordinate_mapping")(self.get_coordinate_mapping_info)

        # Follower API
        self.app.get("/api/follower/schema")(self.get_follower_schema)
        self.app.get("/api/follower/profiles")(self.get_follower_profiles)
        self.app.get("/api/follower/current-profile")(self.get_current_follower_profile)
        self.app.get("/api/follower/configured-mode")(self.get_configured_follower_mode)
        self.app.get("/api/follower/setpoints-status")(self.get_follower_setpoints_with_status)
        self.app.post("/api/follower/switch-profile")(self.switch_follower_profile)
        self.app.get("/api/follower/health")(self.get_follower_health)
        self.app.post("/api/follower/restart")(self.restart_follower)  # Hot-reload: recreate follower with fresh config

        # Detection Model Management API
        self.app.get("/api/models")(self.get_models)
        self.app.get("/api/models/active")(self.get_active_model)
        self.app.get("/api/models/{model_id}/labels")(self.get_model_labels)
        self.app.post("/api/models/switch")(self.switch_model)
        self.app.post("/api/models/upload")(self.upload_model)
        self.app.get("/api/models/{model_id}/file")(self.download_model_file)
        self.app.delete("/api/models/{model_id}")(self.delete_model)
        # Backward-compat aliases (deprecated — use /api/models/* instead)
        self.app.get("/api/yolo/models")(self.get_models)
        self.app.get("/api/yolo/active-model")(self.get_active_model)
        self.app.get("/api/yolo/models/{model_id}/labels")(self.get_model_labels)
        self.app.post("/api/yolo/switch-model")(self.switch_model)
        self.app.post("/api/yolo/upload")(self.upload_model)
        self.app.post("/api/yolo/delete/{model_id}")(self.delete_model)

        # Circuit breaker API endpoints
        self.app.get("/api/circuit-breaker/status")(self.get_circuit_breaker_status)
        self.app.post("/api/circuit-breaker/toggle")(self.toggle_circuit_breaker)
        self.app.get("/api/circuit-breaker/statistics")(self.get_circuit_breaker_statistics)
        self.app.post("/api/circuit-breaker/reset-statistics")(self.reset_circuit_breaker_statistics)

        # OSD Control API endpoints
        self.app.get("/api/osd/status")(self.get_osd_status)
        self.app.post("/api/osd/toggle")(self.toggle_osd)
        self.app.get("/api/osd/presets")(self.get_osd_presets)
        self.app.post("/api/osd/preset/{preset_name}")(self.load_osd_preset)
        self.app.get("/api/osd/color-modes")(self.get_osd_color_modes)
        self.app.post("/api/osd/color-mode/{mode}")(self.set_osd_color_mode)
        self.app.get("/api/osd/modes")(self.get_osd_modes)

        # GStreamer QGC Output API endpoints
        self.app.get("/api/gstreamer/status")(self.get_gstreamer_status)
        self.app.post("/api/gstreamer/toggle")(self.toggle_gstreamer)

        # Recording API endpoints
        self.app.post("/api/recording/start")(self.start_recording)
        self.app.post("/api/recording/pause")(self.pause_recording)
        self.app.post("/api/recording/resume")(self.resume_recording)
        self.app.post("/api/recording/stop")(self.stop_recording)
        self.app.get("/api/recording/status")(self.get_recording_status)
        self.app.post("/api/recording/toggle")(self.toggle_recording)
        self.app.get("/api/recordings")(self.list_recordings)
        self.app.get("/api/recordings/{filename}")(self.download_recording)
        self.app.delete("/api/recordings/{filename}")(self.delete_recording_file)
        self.app.get("/api/storage/status")(self.get_storage_status)
        self.app.post("/api/recording/include-osd/{enabled}")(self.set_recording_include_osd)

        # Safety configuration API endpoints (v3.5.0+)
        self.app.get("/api/safety/config")(self.get_safety_config)
        self.app.get("/api/safety/limits/{follower_name}")(self.get_follower_safety_limits)

        # Follower configuration API endpoints (v6.1.0+)
        self.app.get("/api/follower/config/general")(self.get_follower_config_general)
        self.app.get("/api/follower/config/{follower_name}")(self.get_follower_config_effective)

        # Enhanced safety/config endpoints (v5.0.0+)
        self.app.get("/api/config/effective-limits")(self.get_effective_limits)
        self.app.get("/api/config/sections/relevant")(self.get_relevant_sections)
        self.app.get("/api/follower/current-mode")(self.get_current_follower_mode)

        # Configuration management API (v4.0.0+)
        # Schema & metadata
        self.app.get("/api/config/schema")(self.get_config_schema)
        self.app.get("/api/config/schema/{section}")(self.get_config_section_schema)
        self.app.get("/api/config/sections")(self.get_config_sections)
        self.app.get("/api/config/categories")(self.get_config_categories)
        # Read configuration
        self.app.get("/api/config/current")(self.get_current_config)
        self.app.get("/api/config/current/{section}")(self.get_current_config_section)
        self.app.get("/api/config/default")(self.get_default_config)
        self.app.get("/api/config/default/{section}")(self.get_default_config_section)
        # Write configuration
        self.app.put("/api/config/{section}/{parameter}")(self.update_config_parameter)
        self.app.put("/api/config/{section}")(self.update_config_section)
        self.app.post("/api/config/validate")(self.validate_config_value)
        # Diff & comparison
        self.app.get("/api/config/diff")(self.get_config_diff)
        self.app.post("/api/config/diff")(self.compare_configs)
        # Defaults sync (v5.4.0+)
        self.app.get("/api/config/defaults-sync")(self.get_defaults_sync)
        self.app.post("/api/config/defaults-sync/plan")(self.plan_defaults_sync)
        self.app.post("/api/config/defaults-sync/apply")(self.apply_defaults_sync)
        # Revert operations
        self.app.post("/api/config/revert")(self.revert_config_to_default)
        self.app.post("/api/config/revert/{section}")(self.revert_section_to_default)
        self.app.post("/api/config/revert/{section}/{parameter}")(self.revert_parameter_to_default)
        # Backup & history
        self.app.get("/api/config/history")(self.get_config_backup_history)
        self.app.post("/api/config/restore/{backup_id}")(self.restore_config_backup)
        # Import/export
        self.app.get("/api/config/export")(self.export_config)
        self.app.post("/api/config/import")(self.import_config)
        # Search
        self.app.get("/api/config/search")(self.search_config_parameters)
        # Audit log
        self.app.get("/api/config/audit")(self.get_config_audit_log)

        # System management
        self.app.get("/api/system/status")(self.get_system_status)
        self.app.get("/api/system/config")(self.get_frontend_config)

    def _media_principal_is_active(self, principal: Optional[APIPrincipal]) -> bool:
        """Check either revocable credential type used by long-lived media."""
        if principal is None:
            return True
        runtime = getattr(self, "api_auth_runtime", None)
        if principal.kind == APIPrincipalKind.CAMERA_PREVIEW:
            integration = getattr(runtime, "camera_preview", None)
            return integration is not None and integration.media_generation_is_active(
                principal.credential_id, principal.subject,
            )
        if principal.kind == APIPrincipalKind.SESSION:
            return bool(runtime and runtime.principal_session_is_active(principal))
        return True

    def _record_media_session_revoked(
        self,
        *,
        principal: Optional[APIPrincipal],
        transport: str,
        path: str,
    ) -> None:
        if principal is None or principal.kind not in (APIPrincipalKind.SESSION, APIPrincipalKind.CAMERA_PREVIEW):
            return
        self._record_security_audit_event(
            event_type="api.media.session",
            outcome="denied",
            reason="camera_preview_expired_or_revoked" if principal.kind == APIPrincipalKind.CAMERA_PREVIEW
            else "session_expired_or_revoked",
            transport=transport,
            method="GET" if transport == "http" else "WEBSOCKET",
            path=path,
            status_code=401 if transport == "http" else 1008,
            principal=principal,
            audit_policy=APIAuditPolicy.SENSITIVE_READ,
            sensitivity=APISensitivity.MEDIA,
        )

    async def video_feed(self, request: Request):
        """Optimized HTTP MJPEG streaming with adaptive quality."""
        return await dispatch_video_feed(self, request)

    async def video_feed_websocket_optimized(self, websocket: WebSocket):
        """Optimized WebSocket streaming with adaptive quality and queuing."""
        return await dispatch_video_feed_websocket_optimized(self, websocket)

    def _update_active_connection_count(self) -> None:
        """Refresh aggregate active connection stats from tracked clients."""
        self.stats['active_connections'] = len(self.http_connections) + len(self.ws_connections)

    def _is_websocket_client_stale(
        self,
        client: ClientConnection,
        *,
        current_time: float,
        stale_timeout: float,
    ) -> bool:
        """Return true when a WebSocket client has missed its media freshness window."""
        reference_time = client.last_frame_time if client.last_frame_time > 0 else client.connected_at
        return current_time - reference_time > stale_timeout

    def _stale_websocket_client_ids(
        self,
        *,
        current_time: float,
        stale_timeout: float,
    ) -> List[str]:
        """List stale WebSocket client IDs without mutating connection state."""
        return [
            client_id
            for client_id, client in self.ws_connections.items()
            if self._is_websocket_client_stale(
                client,
                current_time=current_time,
                stale_timeout=stale_timeout,
            )
        ]

    async def _cleanup_websocket_client(
        self,
        client_id: str,
        *,
        close_code: Optional[int] = None,
        close_reason: str = "",
    ) -> bool:
        """Remove one WebSocket client and unregister its streaming resources once."""
        async with self.connection_lock:
            client = self.ws_connections.pop(client_id, None)
            self._update_active_connection_count()

        if client is None:
            return False

        try:
            self.quality_engine.unregister_client(client_id)
        except Exception as exc:
            self.logger.warning("Error unregistering WebSocket quality client %s: %s", client_id, exc)

        try:
            release_selection = getattr(self.frame_publisher, "unpin_selection_client", None)
            if release_selection is not None and client.preview_source is None:
                release_selection(client_id)
            self.frame_publisher.unregister_client()
        except Exception as exc:
            self.logger.warning("Error unregistering WebSocket frame client %s: %s", client_id, exc)

        websocket = getattr(client, "websocket", None)
        if websocket is not None and close_code is not None:
            await self._close_video_socket(websocket, code=close_code, reason=close_reason)

        return True

    async def _close_all_websocket_clients(
        self,
        *,
        close_code: int,
        close_reason: str,
    ) -> int:
        """Close and unregister every tracked WebSocket streaming client."""
        async with self.connection_lock:
            client_ids = list(self.ws_connections.keys())

        closed = 0
        for client_id in client_ids:
            if await self._cleanup_websocket_client(
                client_id,
                close_code=close_code,
                close_reason=close_reason,
            ):
                closed += 1
        return closed

    async def _ws_send_frames(self, websocket: WebSocket, client: ClientConnection):
        """Send the newest frame without building a reliable-transport backlog."""
        preview = client.preview_source is not None
        if preview:
            try:
                await asyncio.wait_for(client.frame_ack_event.wait(), timeout=client.frame_ack_timeout_seconds)
            except asyncio.TimeoutError:
                await self._close_video_socket(websocket, code=1008, reason="Camera preview negotiation is required")
                return
            client.frame_ack_event.clear()
        next_send_at = time.monotonic()
        last_frame_id = None
        if Parameters.ENABLE_ADAPTIVE_QUALITY:
            policy = self.quality_engine.get_client_policy(client.id)
            if policy is not None:
                client.quality = policy["quality"]
                client.delivery_fps = policy["fps"]
                client.delivery_scale = policy["resolution_scale"]
        consecutive_errors = 0

        while not self.is_shutting_down and not client.preview_closed:
            while (
                client.latest_frame_ack_enabled
                and client.frame_in_flight_id is not None
                and not self.is_shutting_down
            ):
                try:
                    await asyncio.wait_for(client.frame_ack_event.wait(),
                                           timeout=client.frame_ack_timeout_seconds)
                except asyncio.TimeoutError:
                    await self._close_video_socket(websocket, code=1013,
                                                   reason="Video acknowledgement timed out")
                    return
                client.frame_ack_event.clear()

            remaining = next_send_at - time.monotonic()
            if remaining > 0:
                await asyncio.sleep(remaining)

            cycle_started = time.monotonic()

            # Get frame from thread-safe publisher
            stamped = self.frame_publisher.get_latest(
                prefer_osd=Parameters.STREAM_PROCESSED_OSD
            )
            if stamped is None:
                await asyncio.sleep(0.01)
                continue
            if preview and (not isinstance(stamped, StampedFrame) or stamped.capture.state != "fresh"
                            or stamped.capture.capture_id is None or stamped.capture.captured_at is None):
                await asyncio.sleep(0.01)
                continue

            # Skip identical frames
            source_key = getattr(stamped, "cache_identity", stamped.frame_id)
            frame_key = source_key
            if source_key == last_frame_id:
                await asyncio.sleep(0.005)
                continue

            if isinstance(stamped, StampedFrame) and client.adaptive_dimensions:
                loop = asyncio.get_running_loop()
                resize = self.frame_publisher.delivery_variant
                if preview:
                    resize = partial(resize, retain_selection=False)
                stamped = await loop.run_in_executor(
                    self.stream_optimizer.encoder_pool, resize, stamped, client.delivery_scale)
                frame_key = stamped.cache_identity

            selection_pinned = not preview and (
                not isinstance(stamped, StampedFrame) or self.frame_publisher.pin_selection_delivery(stamped, client.id)
            )
            pair_started = False
            try:
                # Encode frame with epoch and variant aware caching
                encoded_quality = client.quality
                frame_bytes = await self.stream_optimizer.encode_frame_async(
                    stamped.frame, frame_key, encoded_quality
                )
                if isinstance(stamped, StampedFrame) and not self.frame_publisher.is_current(stamped):
                    continue
                client.frame_encoding_seconds = self.stream_optimizer.encoding_seconds(
                    frame_key, encoded_quality)

                delay = self.video_budget.reserve(len(frame_bytes))
                if delay is None:
                    client.frame_drops += 1
                    self.stats["frames_dropped"] += 1
                    if Parameters.ENABLE_ADAPTIVE_QUALITY:
                        policy = self.quality_engine.report_budget_pressure(
                            client.id, oversized=len(frame_bytes) > self.video_budget.max_frame_bytes,
                            can_resize=client.adaptive_dimensions)
                        if policy is not None:
                            client.quality = policy["quality"]
                            client.delivery_fps = policy["fps"]
                            client.delivery_scale = policy["resolution_scale"]
                    await asyncio.sleep(1.0 / (client.delivery_fps or 20))
                    continue
                if delay > 0:
                    await asyncio.sleep(delay)
                client.frame_budget_seconds = delay

                # Send frame with metadata
                sent_at = time.time()
                published_at = getattr(stamped, "timestamp", None)
                frame_age_ms = (
                    max(0.0, (time.monotonic() - published_at) * 1000.0)
                    if isinstance(published_at, (int, float))
                    else None
                )
                message = {
                    'type': 'frame',
                    'timestamp': sent_at,
                    'quality': encoded_quality,
                    'size': len(frame_bytes),
                    'frame_id': stamped.frame_id,
                    'frame_age_ms': (
                        round(frame_age_ms, 1) if frame_age_ms is not None else None
                    ),
                }

                # A pair is serialized against pong/control output. Failure after
                # either send retires this socket: never pair a later JPEG with
                # metadata the peer may already have received.
                pair_started = True
                if not await self._ws_send_frame_pair(websocket, client, message, frame_bytes,
                                                      stamped=stamped, selection_pinned=selection_pinned):
                    continue

                interval = (1.0 / client.delivery_fps if client.delivery_fps else self.frame_interval)
                next_send_at = cycle_started + interval
                last_frame_id = source_key
                client.last_frame_time = sent_at
                consecutive_errors = 0

                self.stats['frames_sent'] += 1
                self.stats['total_bandwidth'] += len(frame_bytes)

            except Exception as e:
                if pair_started:
                    client.frame_drops += 1
                    self.stats["frames_dropped"] += 1
                    self.logger.warning("WebSocket frame pair failed; connection retired")
                    break
                consecutive_errors += 1
                if consecutive_errors >= 3:
                    self.logger.error(f"WebSocket stream terminated after {consecutive_errors} send errors: {e}")
                    client.frame_drops += 1
                    self.stats['frames_dropped'] += 1
                    break
                self.logger.warning(f"WebSocket send error ({consecutive_errors}/3): {e}")
                client.frame_drops += 1
                self.stats['frames_dropped'] += 1
                await asyncio.sleep(0.1)

    async def _ws_send_frame_pair(self, websocket, client, message, frame_bytes, *,
                                  stamped=None, selection_pinned=True):
        async with client.send_lock:
            if client.preview_closed:
                return False
            if isinstance(stamped, StampedFrame):
                if not self.frame_publisher.is_current(stamped):
                    return False
                provenance = stamped.provenance()
                if client.preview_source is not None and any(
                    provenance[field] != expected for field, expected in client.preview_source.model_dump().items()
                ):
                    return False
                message["provenance"] = provenance
                if client.preview_source is None and selection_pinned and stamped.selection_geometry is not None:
                    message["selection_geometry"] = dict(stamped.selection_geometry)
                message["frame_age_ms"] = round(message["provenance"]["publication_age_ms"], 1)
            if client.latest_frame_ack_enabled and client.delivery_token is not None:
                message["delivery_token"] = client.delivery_token
            if client.latest_frame_ack_enabled:
                client.frame_ack_event.clear()
                client.frame_in_flight_id = message["frame_id"]
            client.frame_delivery_started = time.monotonic()
            client.frame_delivery_bytes = len(frame_bytes)
            client.frame_write_seconds = 0.0
            try:
                async def send_pair():
                    await websocket.send_json(message)
                    await websocket.send_bytes(frame_bytes)
                await asyncio.wait_for(send_pair(), timeout=client.frame_ack_timeout_seconds)
                if client.frame_delivery_started is not None:
                    client.frame_write_seconds = time.monotonic() - client.frame_delivery_started
                if not client.latest_frame_ack_enabled:
                    self._record_video_delivery(client)
                return True
            except (Exception, asyncio.CancelledError):
                client.frame_in_flight_id = None
                client.frame_delivery_started = None
                client.frame_ack_event.set()
                await self._close_video_socket(websocket, code=1011,
                                               reason="Incomplete video frame pair")
                raise

    @staticmethod
    async def _close_video_socket(websocket, *, code, reason):
        try:
            await asyncio.wait_for(websocket.close(code=code, reason=reason), timeout=0.5)
        except (Exception, asyncio.CancelledError):
            # The owner cancels the send/receive tasks and releases this client.
            pass

    def _record_video_delivery(self, client, *, acknowledged=False, presentation_delay=None,
                               dropped_frames=0, ack_received_at=None):
        if client.frame_delivery_started is None:
            return
        completed_at = ack_received_at if ack_received_at is not None else time.monotonic()
        elapsed = max(client.frame_write_seconds, completed_at - client.frame_delivery_started, 0.0)
        client.frame_delivery_started = None
        if Parameters.ENABLE_ADAPTIVE_QUALITY:
            policy = self.quality_engine.report_delivery(
                client.id, client.frame_delivery_bytes,
                send_time_seconds=min(client.frame_write_seconds, elapsed),
                ack_time_seconds=elapsed if acknowledged else None,
                encoding_time_seconds=client.frame_encoding_seconds,
                budget_wait_seconds=getattr(client, "frame_budget_seconds", None),
                presentation_delay_seconds=presentation_delay,
                dropped_frames=dropped_frames,
                can_resize=client.adaptive_dimensions,
            )
            if policy is not None:
                client.quality = policy["quality"]
                client.delivery_fps = policy["fps"]
                client.delivery_scale = policy.get("resolution_scale", 1.0)

    async def _ws_receive_messages(self, websocket: WebSocket, client: ClientConnection):
        """Handle incoming WebSocket messages."""
        preview = client.preview_source is not None
        try:
            while not self.is_shutting_down:
                if preview:
                    message = await receive_preview_message(websocket, client)
                    if message is None:
                        client.preview_closed = True
                        await self._close_video_socket(websocket, code=1008, reason="Invalid camera preview message")
                        return
                else:
                    message = await websocket.receive_json()
                received_at = time.monotonic()

                msg_type = message.get('type')

                if msg_type == 'stream_capabilities':
                    client.adaptive_dimensions = message.get("adaptive_dimensions") is True
                    client.latest_frame_ack_enabled = bool(
                        message.get('latest_frame_ack', False)
                    )
                    if client.latest_frame_ack_enabled:
                        client.accept_delivery_token(message.get("delivery_token"))
                        if preview:
                            client.frame_ack_event.set()
                    else:
                        client.delivery_token = None
                        client.frame_in_flight_id = None
                        client.frame_ack_event.set()

                elif msg_type == 'frame_ack':
                    acknowledged = message.get('frame_id')
                    if (
                        client.latest_frame_ack_enabled
                        and isinstance(acknowledged, int)
                        and not isinstance(acknowledged, bool)
                        and acknowledged == client.frame_in_flight_id
                    ):
                        client.accept_delivery_token(message.get("delivery_token"))
                        client.last_acknowledged_frame_id = acknowledged
                        delay_ms = message.get("presentation_delay_ms")
                        presentation_delay = (delay_ms / 1000.0
                            if isinstance(delay_ms, (int, float)) and not isinstance(delay_ms, bool)
                            and 0 <= delay_ms <= 10000 else None)
                        dropped = 1 if message.get("dropped_frames") == 1 else 0
                        async with client.send_lock:
                            self._record_video_delivery(client, acknowledged=True,
                                presentation_delay=presentation_delay, dropped_frames=dropped,
                                ack_received_at=received_at)
                        client.frame_in_flight_id = None
                        client.frame_ack_event.set()

                # Handle quality adjustment requests
                elif msg_type == 'quality':
                    requested_quality = message.get('quality')
                    if isinstance(requested_quality, (int, float)):
                        requested_quality = int(requested_quality)
                        if Parameters.MIN_QUALITY <= requested_quality <= Parameters.MAX_QUALITY:
                            self.quality_engine.set_client_quality(client.id, requested_quality)
                            policy = self.quality_engine.get_client_policy(client.id)
                            client.quality = policy["quality"] if policy is not None else requested_quality
                            self.logger.debug(f"Client {client.id} requested quality: {requested_quality}")

                # Handle heartbeat (echo client_timestamp for RTT-based latency)
                elif msg_type == 'ping':
                    async with client.send_lock:
                        await websocket.send_json({
                            'type': 'pong',
                            'timestamp': time.time(),
                            'client_timestamp': message.get('client_timestamp', 0),
                        })

        except WebSocketDisconnect:
            pass
        except Exception as e:
            self.logger.error(f"Error receiving WebSocket message: {e}")

    async def _ws_monitor_session(
        self,
        websocket: WebSocket,
        client: ClientConnection,
    ) -> None:
        """Close a media WebSocket after its session or camera authority ends."""
        principal = client.principal
        if principal is None or principal.kind not in (APIPrincipalKind.SESSION, APIPrincipalKind.CAMERA_PREVIEW):
            await asyncio.Future()
            return
        preview = principal.kind == APIPrincipalKind.CAMERA_PREVIEW
        while not self.is_shutting_down:
            active = (await asyncio.to_thread(self._media_principal_is_active, principal) if preview
                      else self._media_principal_is_active(principal))
            if not active:
                client.preview_closed = preview
                self._record_media_session_revoked(
                    principal=principal,
                    transport="websocket",
                    path="/ws/video_feed",
                )
                await websocket.close(
                    code=1008,
                    reason="Camera access expired or was revoked" if preview else "Browser session expired or revoked",
                )
                return
            if preview:
                try:
                    current_source = jpeg_video_identity(self.frame_publisher, prefer_osd=Parameters.STREAM_PROCESSED_OSD)
                except ValueError:
                    current_source = None
                if current_source != client.preview_source or not getattr(Parameters, "ENABLE_STREAMING", True):
                    client.preview_closed = True
                    await self._close_video_socket(websocket, code=1008, reason="Camera source changed")
                    return
            await asyncio.sleep(0.25)

    async def _heartbeat_task(self):
        """Check for stale WebSocket connections periodically."""
        heartbeat_interval = getattr(Parameters, 'WS_HEARTBEAT_INTERVAL', 30)
        stale_multiplier = getattr(Parameters, 'WS_STALE_TIMEOUT_MULTIPLIER', 2)

        while not self.is_shutting_down:
            await asyncio.sleep(heartbeat_interval)

            # Check for stale connections
            current_time = time.time()
            stale_timeout = heartbeat_interval * stale_multiplier
            async with self.connection_lock:
                stale_clients = self._stale_websocket_client_ids(
                    current_time=current_time,
                    stale_timeout=stale_timeout,
                )

            for client_id in stale_clients:
                self.logger.warning(f"Closing stale WebSocket client: {client_id}")
                await self._cleanup_websocket_client(
                    client_id,
                    close_code=1001,
                    close_reason="WebSocket media stream stale",
                )

    async def _stats_reporter(self):
        """Report streaming statistics periodically."""
        while not self.is_shutting_down:
            await asyncio.sleep(30)  # Report every 30 seconds

            if self.stats['frames_sent'] > 0:
                self.logger.info(
                    f"Streaming stats - Frames sent: {self.stats['frames_sent']}, "
                    f"Dropped: {self.stats['frames_dropped']}, "
                    f"Bandwidth: {self.stats['total_bandwidth'] / 1024 / 1024:.2f} MB, "
                    f"Connections: {self.stats['active_connections']}"
                )

    async def _cpu_monitor_task(self):
        """Monitor CPU load for adaptive quality engine."""
        try:
            import psutil
        except ImportError:
            self.logger.warning("psutil not available — CPU-based quality adaptation disabled")
            return

        while not self.is_shutting_down:
            try:
                cpu = psutil.cpu_percent(interval=None)
                self.quality_engine.update_cpu_load(cpu)
            except Exception:
                pass
            await asyncio.sleep(5)

    async def get_streaming_status(self):
        """Report current streaming method, quality, FPS, adaptation status."""
        return await dispatch_get_streaming_status(self)

    async def get_streaming_stats(self):
        """Get current streaming statistics."""
        return await dispatch_get_streaming_stats(self)

    async def _execute_tracking_start_action(self, bbox: APITrackingBoundingBox):
        """
        Internal executor to start tracking with the provided bounding box.

        Args:
            bbox: Explicit normalized or pixel bounding box for tracking.

        Returns:
            dict: Status of the operation.
        """
        try:
            frame_snapshot = self.app_controller.get_tracking_input_frame_snapshot()
            if frame_snapshot is None:
                raise HTTPException(
                    status_code=409,
                    detail="Video source is unavailable. Restore camera connection before starting tracking."
                )
            frame_height, frame_width = frame_snapshot.shape[:2]
            try:
                bbox_pixels = tracking_roi_to_pixels(
                    x=bbox.x,
                    y=bbox.y,
                    width=bbox.width,
                    height=bbox.height,
                    coordinate_space=bbox.coordinate_space,
                    frame_width=frame_width,
                    frame_height=frame_height,
                )
            except TrackingROIError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

            # Start tracking using the app controller
            start_result = await self.app_controller.start_tracking(
                bbox_pixels,
                frame=frame_snapshot,
            )
            if not start_result.get("started", False):
                raise HTTPException(
                    status_code=409,
                    detail=f"Tracking start refused: {start_result.get('reason', 'unknown')}",
                )
            result = {
                "status": (
                    "Tracking target replaced"
                    if start_result.get("retargeted")
                    else "Tracking started"
                ),
                "started": True,
                "retargeted": bool(start_result.get("retargeted")),
                "bbox": bbox_pixels,
                "coordinate_space": bbox.coordinate_space,
                "frame_dimensions": {
                    "width": frame_width,
                    "height": frame_height,
                },
            }
            if "target_transition" in start_result:
                result["target_transition"] = start_result["target_transition"]
            return result
        except HTTPException:
            raise
        except Exception as e:
            self.logger.error(f"Error in start_tracking: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))

    async def _execute_tracking_stop_action(self):
        """
        Internal executor to stop tracking.

        Returns:
            dict: Status of the operation.
        """
        try:
            result = await self.app_controller.stop_tracking()
            return {"status": "Tracking stopped", "result": result}
        except Exception as e:
            self.logger.error(f"Error in stop_tracking: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def _execute_smart_mode_toggle_action(self, enabled=None):
        """
        Internal executor to toggle the AI-based smart tracking mode.

        Returns:
            dict: Smart mode status.
        """
        try:
            if enabled is not None and bool(self.app_controller.smart_mode_active) == enabled:
                return {"status": "Smart mode " + ("enabled" if enabled else "disabled"), "follow_stop": None}
            if not getattr(self.app_controller, "smart_mode_active", False) and enabled is not False:
                readiness_error = await get_smart_model_activation_error(self)
                if readiness_error:
                    self.app_controller.last_smart_mode_error = readiness_error
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=readiness_error,
                    )

            follow_stop = None
            if getattr(self.app_controller, "following_active", False):
                follow_stop = await self.app_controller.cancel_activities_async()
            setter = getattr(self.app_controller, "set_smart_mode_async", None)
            if callable(setter):
                changed = await setter(enabled)
            else:
                changed = self.app_controller.toggle_smart_mode()
            mode_status = (
                "enabled" if self.app_controller.smart_mode_active else "disabled"
            )
            result = {
                "status": f"Smart mode {mode_status}",
                "follow_stop": follow_stop,
            }
            if changed is False:
                result["error"] = getattr(
                    self.app_controller,
                    "last_smart_mode_error",
                    None,
                ) or "Smart mode could not be changed."
            return result
        except HTTPException:
            raise
        except Exception as e:
            self.logger.error(f"Error in toggle_smart_mode: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def _execute_smart_click_action(self, click: APITrackingClickPosition):
        """
        Internal executor for selecting an object in smart mode.

        Args:
            click: Explicit normalized or pixel click coordinates.

        Returns:
            dict: Selection status.
        """
        try:
            if not self.app_controller.smart_mode_active:
                raise HTTPException(status_code=400, detail="Smart mode not active.")
            frame_snapshot = self.app_controller.get_tracking_input_frame_snapshot()
            if frame_snapshot is None:
                raise HTTPException(
                    status_code=409,
                    detail="Video source is unavailable. Smart click requires an active frame."
                )
            frame_height, frame_width = frame_snapshot.shape[:2]
            try:
                x_px, y_px = tracking_point_to_pixels(
                    x=click.x,
                    y=click.y,
                    coordinate_space=click.coordinate_space,
                    frame_width=frame_width,
                    frame_height=frame_height,
                )
            except TrackingROIError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

            selector = getattr(self.app_controller, "select_smart_target", None)
            if not callable(selector):
                raise HTTPException(
                    status_code=503,
                    detail="Tracker mutation state barrier is unavailable.",
                )
            click_result = await selector(x_px, y_px)
            if not isinstance(click_result, dict):
                click_result = {
                    "success": False,
                    "reason": "unknown_smart_click_result",
                    "message": "Smart click did not report a target-selection result.",
                }
            applied = bool(click_result.get("success"))
            return {
                "status": "Click processed" if applied else "Click not applied",
                "applied": applied,
                "x": x_px,
                "y": y_px,
                **click_result,
            }

        except HTTPException:
            raise
        except Exception as e:
            self.logger.error(f"Error in smart_click: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))

    def _sitl_injections_enabled(self) -> bool:
        return sitl_injections_enabled()

    def _api_v1_error_response(
        self,
        *,
        status_code: int,
        code: str,
        detail: Any,
        path: str = SITL_TRACKER_OUTPUT_INJECTION_PATH,
    ) -> JSONResponse:
        """Build a typed /api/v1 error envelope."""
        return build_api_v1_error_response(
            status_code=status_code,
            code=code,
            detail=detail,
            path=path,
        )

    def _sitl_error_response(
        self,
        *,
        status_code: int,
        code: str,
        detail: Any,
        path: str = SITL_TRACKER_OUTPUT_INJECTION_PATH,
    ) -> JSONResponse:
        return sitl_error_response(
            status_code=status_code,
            code=code,
            detail=detail,
            path=path,
        )

    @staticmethod
    def _uses_typed_api_error_envelope(path: str) -> bool:
        return uses_typed_api_error_envelope(path)

    def _ensure_action_store(self) -> ApiActionStore:
        """Initialize action storage for tests that construct via __new__."""
        return ensure_api_action_store(self)

    def _action_lock_for_key(
        self,
        action_type: str,
        idempotency_key: Optional[str],
    ) -> Optional[asyncio.Lock]:
        """Return a per-idempotency-key async lock for confirmed mutations."""
        return self._ensure_action_store().action_lock_for_key(
            action_type,
            idempotency_key,
        )

    def _lookup_idempotent_action(
        self,
        action_type: str,
        idempotency_key: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        return self._ensure_action_store().lookup_idempotent_action(
            action_type,
            idempotency_key,
        )

    def _store_action_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        return self._ensure_action_store().store_action_record(record)

    @staticmethod
    def _new_api_action_record(
        *,
        action_type: ActionType,
        request: APIActionRequest,
        status_value: Literal["validated", "success", "failure"],
        accepted: bool,
        executed: bool,
        following_active_before: Optional[bool],
        following_active_after: Optional[bool],
        result: Dict[str, Any],
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        return new_api_action_record(
            action_type=action_type,
            request=request,
            status_value=status_value,
            accepted=accepted,
            executed=executed,
            following_active_before=following_active_before,
            following_active_after=following_active_after,
            result=result,
            error=error,
        )

    def _attach_legacy_action_audit(
        self,
        payload: Dict[str, Any],
        *,
        action_type: ActionType,
        internal_handler: str,
        following_active_before: Optional[bool],
        following_active_after: Optional[bool],
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Attach an audit record for an internal compatibility executor."""
        return attach_legacy_action_audit(
            payload,
            store=self._ensure_action_store(),
            action_type=action_type,
            internal_handler=internal_handler,
            following_active_before=following_active_before,
            following_active_after=following_active_after,
            error=error,
        )

    def _action_precondition_failed_response(
        self,
        *,
        action_type: ActionType,
        request: APIActionRequest,
        path: str,
        code: str,
        message: str,
    ) -> JSONResponse:
        following_current = bool(getattr(self.app_controller, "following_active", False))
        return build_action_precondition_failed_response(
            store=self._ensure_action_store(),
            action_type=action_type,
            request=request,
            path=path,
            code=code,
            message=message,
            following_active=following_current,
        )

    def _confirmation_required_response(
        self,
        *,
        action_type: ActionType,
        request: APIActionRequest,
        path: str,
    ) -> JSONResponse:
        return self._action_precondition_failed_response(
            action_type=action_type,
            request=request,
            path=path,
            code="ACTION_CONFIRMATION_REQUIRED",
            message=(
                "Set confirm=true to execute this control action, or "
                "dry_run=true to validate the request without mutation."
            ),
        )

    def _idempotency_key_required_response(
        self,
        *,
        action_type: ActionType,
        request: APIActionRequest,
        path: str,
    ) -> JSONResponse:
        return self._action_precondition_failed_response(
            action_type=action_type,
            request=request,
            path=path,
            code="ACTION_IDEMPOTENCY_KEY_REQUIRED",
            message=(
                "Set idempotency_key for confirmed control actions so retries "
                "and concurrent duplicate requests cannot execute the mutation twice."
            ),
        )

    async def _handle_request_validation_error(
        self,
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """
        Return the /api/v1 envelope for SITL validation request errors.

        Existing legacy routes keep FastAPI's default-style `detail` response
        until the broader API migration replaces their contracts.
        """
        errors = jsonable_encoder(exc.errors())
        request_path = str(request.url.path)
        if is_api_v1_auth_path(request_path):
            errors = [
                {
                    key: "[REDACTED]" if key == "input" else value
                    for key, value in error.items()
                }
                for error in errors
            ]
        if self._uses_typed_api_error_envelope(request_path):
            return self._api_v1_error_response(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="REQUEST_VALIDATION_ERROR",
                detail={"validation_errors": errors},
                path=request_path,
            )

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": errors},
        )

    @staticmethod
    def _parse_tracker_data_type(value: str) -> TrackerDataType:
        return parse_tracker_data_type(value)

    def _tracker_output_from_sitl_injection(
        self,
        injection: SITLTrackerOutputInjection,
    ) -> Any:
        return tracker_output_from_sitl_injection(injection)

    @staticmethod
    def _frame_status_from_sitl_video_stall(
        injection: SITLVideoStallInjection,
    ) -> Dict[str, Any]:
        return frame_status_from_sitl_video_stall(injection)

    async def inject_sitl_tracker_output(
        self,
        injection: SITLTrackerOutputInjection,
        response: Response,
    ) -> Any:
        return await dispatch_sitl_tracker_output(self, injection, response)

    async def inject_sitl_video_stall(
        self,
        injection: SITLVideoStallInjection,
        response: Response,
    ) -> Any:
        return await dispatch_sitl_video_stall(self, injection, response)

    async def inject_sitl_commander_publish_failure(
        self,
        injection: SITLCommanderPublishFailureInjection,
        response: Response,
    ) -> Any:
        return await dispatch_sitl_commander_publish_failure(self, injection, response)

    async def inject_sitl_mavsdk_disconnect(
        self,
        injection: SITLMavsdkDisconnectInjection,
        response: Response,
    ) -> Any:
        return await dispatch_sitl_mavsdk_disconnect(self, injection, response)

    async def inject_sitl_mavlink2rest_timeout(
        self,
        injection: SITLMavlink2RestTimeoutInjection,
        response: Response,
    ) -> Any:
        return await dispatch_sitl_mavlink2rest_timeout(self, injection, response)

    async def get_sitl_validation_status(self) -> Any:
        return await dispatch_get_sitl_validation_status(self)

    async def get_status(self):
        try:
            return self._get_legacy_runtime_status_snapshot()
        except Exception as e:
            self.logger.error(f"Error in get_status: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def get_auth_session(
        self,
        request: Request,
    ) -> APIAuthSessionResponse:
        return await dispatch_get_auth_session(self, request)

    async def login_auth_session(
        self,
        request: Request,
        request_body: APIAuthLoginRequest,
        response: Response,
    ) -> APIAuthLoginResponse:
        return await dispatch_login_auth_session(self, request, request_body, response)

    async def logout_auth_session(
        self,
        request: Request,
        response: Response,
    ) -> APIAuthLogoutResponse:
        return await dispatch_logout_auth_session(self, request, response)

    async def get_auth_users(
        self,
        request: Request,
    ) -> APIAuthUsersResponse:
        return await dispatch_get_auth_users(self, request)

    async def create_auth_user(
        self,
        request: Request,
        request_body: APIAuthUserCreateRequest,
    ) -> APIAuthUserMutationResponse:
        return await dispatch_create_auth_user(self, request, request_body)

    async def update_auth_user(
        self,
        username: str,
        request: Request,
        request_body: APIAuthUserUpdateRequest,
    ) -> APIAuthUserMutationResponse:
        return await dispatch_update_auth_user(
            self,
            username,
            request,
            request_body,
        )

    async def delete_auth_user(
        self,
        username: str,
        request: Request,
        request_body: APIAuthUserDeleteRequest,
    ) -> APIAuthUserDeleteResponse:
        return await dispatch_delete_auth_user(
            self,
            username,
            request,
            request_body,
        )

    async def change_auth_password(
        self,
        request: Request,
        request_body: APIAuthPasswordChangeRequest,
        response: Response,
    ) -> APIAuthPasswordChangeResponse:
        return await dispatch_change_auth_password(
            self,
            request,
            request_body,
            response,
        )

    async def get_integration_context(self, http_request: Request):
        from classes.api_v1_integration import integration_context
        return await integration_context(self, http_request)

    def _camera_consent(self, request: Request):
        camera = self.api_auth_runtime.camera_preview
        principal = getattr(request.state, "api_principal", APIPrincipal.anonymous())
        if (principal.kind != APIPrincipalKind.SESSION or principal.role != "admin"
                or not self.api_auth_runtime.principal_session_is_active(principal)):
            raise HTTPException(403, "Use a PixEagle administrator session to approve the camera.")
        if camera is not None and request.headers.get("host") != camera.authority:
            raise HTTPException(403, "Open the verified camera address to approve the station.")
        return camera, principal

    def get_camera_pairing(self, request: Request, response: Response):
        camera, _ = self._camera_consent(request)
        response.headers["Cache-Control"] = "no-store"
        try:
            pending = camera.store.pending_consent() if camera else None
            if pending is not None:
                camera.require_current_consent(pending)
            approved = camera.store.approval_review() if camera and pending is None else None
            if approved is not None:
                camera.require_local_approval(approved)
            return {"pending": pending, "approved": approved}
        except (OSError, ValueError):
            raise HTTPException(503, "Camera approval needs local setup review.") from None

    def decide_camera_pairing(self, data: CameraConsentRequest, request: Request, response: Response):
        camera, principal = self._camera_consent(request)
        if camera is None:
            raise HTTPException(409, "Camera-only setup and secure browser access are required.")
        if request.headers.get("origin") != camera.origin:
            raise HTTPException(403, "Open the verified camera address to approve the station.")
        response.headers["Cache-Control"] = "no-store"
        try:
            if isinstance(data, CameraRemovalRequest):
                camera.require_local_approval(data.remove)
                return camera.store.remove_approval(data.remove)
            pending = camera.store.pending_consent()
            if pending is None or pending["operation_id"] != str(data.operation_id):
                raise ValueError("The camera proposal has changed")
            camera.require_current_consent(pending)
            result = camera.store.approve(data.operation_id, administrator=principal.subject, accept=data.accept,
                                         sign_in=data.sign_in)
        except (OSError, ValueError):
            raise HTTPException(409, "Camera access changed. Check the current approval again.") from None
        return result

    camera_sign_in_capability = api_v1_camera_sign_in.camera_sign_in_capability
    begin_camera_sign_in = api_v1_camera_sign_in.begin_camera_sign_in
    camera_sign_in_callback = api_v1_camera_sign_in.camera_sign_in_callback
    finish_camera_sign_in = api_v1_camera_sign_in.finish_camera_sign_in

    async def get_native_following(self, http_request: Request,
                                   control_contract_version: int = Query(default=1, ge=1, le=2)):
        from classes.api_v1_native_following import get_native_following
        return await get_native_following(self, http_request, client_control_contract_version=control_contract_version)

    async def native_follow_start_action(self, request: APINativeFollowStartRequest,
                                         response: Response, http_request: Request):
        from classes.api_v1_native_following import native_follow_action
        return await native_follow_action(self, request, response, http_request, start=True)

    async def native_follow_stop_action(self, request: APINativeFollowStopRequest,
                                        response: Response, http_request: Request):
        from classes.api_v1_native_following import native_follow_action
        return await native_follow_action(self, request, response, http_request, start=False)

    async def native_follower_select_action(self, request: APINativeFollowerSelectRequest,
                                            response: Response, http_request: Request):
        from classes.api_v1_native_following import native_follower_select
        return await native_follower_select(self, request, response, http_request)

    async def following_control_action(self, request: APIFollowingControlRequest,
                                       response: Response, http_request: Request):
        from classes.api_v1_following_controls import set_following_control
        return await set_following_control(self, request, response, http_request)

    async def get_config_editor(self, http_request: Request):
        from classes.api_v1_config_editor import get_config_editor
        return await get_config_editor(self, http_request)

    async def config_save_action(self, request: APIConfigSaveRequest, http_request: Request):
        from classes.api_v1_config_editor import config_save_action
        return await config_save_action(self, request, http_request)

    async def get_native_config(self, http_request: Request):
        from classes.api_v1_native_config import get_config
        return await get_config(self, http_request)

    async def get_native_safety(self, http_request: Request):
        from classes.api_v1_native_safety import get_native_safety
        return await get_native_safety(self, http_request)

    async def native_config_apply_action(self, request: APINativeConfigApplyRequest,
                                         response: Response, http_request: Request):
        from classes.api_v1_native_config import config_action
        return await config_action(self, request, response, http_request, action="config_apply")

    async def native_osd_set_action(self, request: APINativeOSDSetRequest,
                                    response: Response, http_request: Request):
        from classes.api_v1_native_config import config_action
        return await config_action(self, request, response, http_request, action="osd_set")

    async def get_native_models(self, http_request: Request):
        from classes.api_v1_native_models import get_models
        return await get_models(self, http_request)

    async def get_native_model_labels(self, http_request: Request, model_id: str,
                                     offset: int = 0, limit: int = 200):
        from classes.api_v1_native_models import get_labels
        return await get_labels(self, http_request, model_id, offset=offset, limit=limit)

    async def native_model_select_action(self, request: APINativeModelSelectRequest,
                                         response: Response, http_request: Request):
        from classes.api_v1_native_models import select_model
        return await select_model(self, request, response, http_request)

    async def get_native_target_state(self, http_request: Request):
        from classes.api_v1_native_targets import get_target_state
        return await get_target_state(self, http_request)

    async def observe_integration_connection(
        self, http_request: Request, request: APIIntegrationConnectionRequest,
    ):
        from classes.api_v1_integration import integration_context
        return await integration_context(self, http_request, connect=True)

    @asynccontextmanager
    async def _update_lifespan(self, app):
        try:
            self._software_update_barrier = await asyncio.to_thread(
                api_v1_software_update.updates.publish_ready, api_v1_software_update.ROOT
            )
        except Exception:
            self.logger.exception("Could not acknowledge software update readiness")
        camera = self.api_auth_runtime.camera_preview
        if camera is None:
            yield
            return

        async def local_camera_request(request):
            return await asyncio.to_thread(camera.local_request, request)

        async with AsyncExitStack() as owners:
            if self.camera_sign_in is not None:
                await owners.enter_async_context(self.camera_sign_in.serve())
            try:
                await owners.enter_async_context(serve_camera_pairing(local_camera_request))
            except CameraLocalError:
                self.logger.warning("Local camera pairing is unavailable.")
            yield

    async def get_software_update(self, http_request: Request, refresh: bool = False):
        return await asyncio.to_thread(api_v1_software_update.status_snapshot, self, http_request, refresh)

    async def install_software_update(self, request: APISoftwareUpdateRequest, http_request: Request):
        return await api_v1_software_update.install(self, request, http_request)

    async def get_system_about(self):
        return await dispatch_get_system_about(self)

    async def get_runtime_status(self):
        return await dispatch_get_runtime_status(self)

    async def get_config_runtime_status(self, request: Request):
        return await dispatch_get_config_runtime_status(self, request)

    async def get_following_status(self):
        return await dispatch_get_following_status(self)

    async def get_following_telemetry(self):
        return await dispatch_get_following_telemetry(self)

    async def get_telemetry_health(self):
        return await dispatch_get_telemetry_health(self)

    async def get_logs_status(self) -> APILogStatusResponse:
        return await dispatch_get_logs_status(self)

    async def get_log_sessions(
        self,
        limit: int = 50,
    ) -> APILogSessionsResponse:
        return await dispatch_get_log_sessions(self, limit=limit)

    async def get_log_session_entries(
        self,
        run_id: str,
        component: str = "backend",
        level: Optional[str] = None,
        limit: int = 200,
        offset: int = 0,
        since: Optional[str] = None,
        tail: bool = False,
    ) -> APILogSessionEntriesResponse:
        return await dispatch_get_log_session_entries(
            self,
            run_id=run_id,
            component=component,
            level=level,
            limit=limit,
            offset=offset,
            since=since,
            tail=tail,
        )

    async def export_log_session_bundle(
        self,
        run_id: str,
    ) -> FileResponse:
        return await dispatch_export_log_session_bundle(self, run_id)

    async def record_frontend_error(
        self,
        request: Request,
        request_body: APIFrontendErrorReportRequest,
    ) -> APIFrontendErrorReportResponse:
        return await dispatch_record_frontend_error(self, request, request_body)

    async def get_streaming_media_health(self):
        return await dispatch_get_streaming_media_health(self)

    async def get_streaming_client_config(self, http_request: Request):
        return await dispatch_get_streaming_client_config(self, http_request)

    async def get_tracking_runtime_status(self):
        return await dispatch_get_tracking_runtime_status(self)

    async def get_tracking_catalog(self):
        return await dispatch_get_tracking_catalog(self)

    async def get_tracking_telemetry(self):
        return await dispatch_get_tracking_telemetry(self)

    async def get_video_health(self):
        """Get video subsystem health for degraded-mode observability."""
        return await dispatch_get_video_health(self)

    async def reconnect_video(self):
        """Manually trigger video reconnection attempt."""
        return await dispatch_reconnect_video(self)





    async def tracker_data(self):
        """
        FastAPI route to provide tracker telemetry data.

        Returns:
            JSONResponse: The latest tracker data.
        """
        try:
            self.logger.debug("Received request at /telemetry/tracker_data")
            tracker_data = self.telemetry_handler.latest_tracker_data
            self.logger.debug(f"Returning tracker data: {tracker_data}")
            return JSONResponse(content=tracker_data or {})
        except Exception as e:
            self.logger.error(f"Error in /telemetry/tracker_data: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def follower_data(self):
        """
        FastAPI route to provide follower telemetry data.

        Returns:
            JSONResponse: The latest follower data.
        """
        try:
            self.logger.debug("Received request at /telemetry/follower_data")
            follower_data = self.telemetry_handler.latest_follower_data
            self.logger.debug(f"Returning follower data: {follower_data}")
            return JSONResponse(content=follower_data or {})
        except Exception as e:
            self.logger.error(f"Error in /telemetry/follower_data: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def _execute_segmentation_toggle_action(self):
        """
        Internal executor to toggle segmentation state.

        Returns:
            dict: Status of the operation and the current state of segmentation.
        """
        try:
            if (
                not self.app_controller.segmentation_active
                and self.app_controller.smart_mode_active
            ):
                return {
                    "status": "error",
                    "segmentation_active": False,
                    "error": (
                        "Segmentation overlay cannot be enabled while Smart mode "
                        "is active. Disable Smart mode first."
                    ),
                }
            if not self.app_controller.segmentation_active:
                segmentor = getattr(self.app_controller, "segmentor", None)
                capability_getter = getattr(segmentor, "get_capability_status", None)
                capability = (
                    capability_getter()
                    if callable(capability_getter)
                    else {
                        "available": False,
                        "unavailable_reason": "capability_status_unavailable",
                    }
                )
                if not capability.get("available", False):
                    return {
                        "status": "error",
                        "segmentation_active": False,
                        "error": (
                            "Segmentation is unavailable: "
                            f"{capability.get('unavailable_reason', 'unknown')}"
                        ),
                        "capability": capability,
                    }
            previous_state = bool(self.app_controller.segmentation_active)
            current_state = self.app_controller.toggle_segmentation()
            if current_state is (not previous_state):
                return {"status": "success", "segmentation_active": current_state}
            return {
                "status": "error",
                "segmentation_active": bool(self.app_controller.segmentation_active),
                "error": "Segmentation state change was refused.",
            }
        except Exception as e:
            self.logger.error(f"Error in toggle_segmentation: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def _execute_tracking_redetect_action(self):
        """
        Internal executor to attempt redetection of the object being tracked.

        Returns:
            dict: Status of the operation and details of the redetection attempt.
        """
        try:
            result = self.app_controller.initiate_redetection()
            return {"status": "success", "detection_result": result}
        except Exception as e:
            self.logger.error(f"Error in redetect: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def _execute_operator_abort_action(self):
        return await dispatch_operator_abort_executor(self)

    async def _execute_tracker_switch_action(
        self,
        tracker_type: str,
        *,
        persist: bool = False,
    ):
        response = await dispatch_switch_tracker_to_type(
            self,
            tracker_type,
            persist=persist,
        )
        payload = json.loads(response.body.decode("utf-8"))
        payload["http_status_code"] = response.status_code
        return payload

    async def _execute_tracker_restart_action(self):
        response = await dispatch_restart_tracker(self)
        payload = json.loads(response.body.decode("utf-8"))
        payload["http_status_code"] = response.status_code
        return payload

    async def _execute_circuit_breaker_set_action(self, enabled: bool, native_safety_context=None):
        response = await dispatch_set_circuit_breaker_state(
            self, enabled, expected_context=native_safety_context,
        )
        payload = json.loads(response.body.decode("utf-8"))
        payload["http_status_code"] = response.status_code
        return payload

    async def circuit_breaker_set_action(
        self,
        request: APICircuitBreakerSetRequest,
        response: Response,
    ) -> Any:
        return await dispatch_circuit_breaker_set_action(self, request, response)

    async def _circuit_breaker_set_action_unlocked(
        self,
        request: APICircuitBreakerSetRequest,
        response: Response,
    ) -> Any:
        return await dispatch_circuit_breaker_set_action_unlocked(
            self,
            request,
            response,
        )

    async def start_offboard_action(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_start_offboard_action(self, request, response)

    async def _start_offboard_action_unlocked(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_start_offboard_action_unlocked(self, request, response)

    async def operator_abort_action(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_operator_abort_action(self, request, response)

    async def _operator_abort_action_unlocked(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_operator_abort_action_unlocked(self, request, response)

    async def get_action_resource(self, action_id: str) -> Any:
        return await dispatch_get_action_resource(self, action_id)

    async def _execute_offboard_start_action(self):
        return await dispatch_offboard_start_executor(self)

    async def stop_offboard_action(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_stop_offboard_action(self, request, response)

    async def _stop_offboard_action_unlocked(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_stop_offboard_action_unlocked(self, request, response)

    async def tracking_start_action(
        self,
        request: APITrackingStartRequest,
        response: Response,
        http_request: Request = None,
    ) -> Any:
        return await dispatch_tracking_start_action(self, request, response, http_request=http_request)

    async def _tracking_start_action_unlocked(
        self,
        request: APITrackingStartRequest,
        response: Response,
    ) -> Any:
        return await dispatch_tracking_start_action_unlocked(self, request, response)

    async def tracking_stop_action(
        self,
        request: APIActionRequest,
        response: Response,
        http_request: Request = None,
    ) -> Any:
        return await dispatch_tracking_stop_action(self, request, response, http_request=http_request)

    async def _tracking_stop_action_unlocked(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_tracking_stop_action_unlocked(self, request, response)

    async def tracking_redetect_action(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_tracking_redetect_action(self, request, response)

    async def _tracking_redetect_action_unlocked(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_tracking_redetect_action_unlocked(self, request, response)

    async def segmentation_toggle_action(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_segmentation_toggle_action(self, request, response)

    async def _segmentation_toggle_action_unlocked(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_segmentation_toggle_action_unlocked(self, request, response)

    async def smart_mode_toggle_action(
        self,
        request: APITrackingModeRequest,
        response: Response,
        http_request: Request = None,
    ) -> Any:
        return await dispatch_smart_mode_toggle_action(self, request, response, http_request=http_request)

    async def _smart_mode_toggle_action_unlocked(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_smart_mode_toggle_action_unlocked(self, request, response)

    async def get_gimbal_control_status(self):
        from classes.api_v1_read_routes import get_gimbal_control_status
        return await get_gimbal_control_status(self)

    async def gimbal_control_action(
        self, request: APIGimbalControlRequest, response: Response, http_request: Request = None,
    ):
        return await dispatch_gimbal_control_action(self, request, response, http_request=http_request)

    async def smart_click_action(
        self,
        request: APITrackingSmartClickRequest,
        response: Response,
        http_request: Request = None,
    ) -> Any:
        return await dispatch_smart_click_action(self, request, response, http_request=http_request)

    async def _smart_click_action_unlocked(
        self,
        request: APITrackingSmartClickRequest,
        response: Response,
    ) -> Any:
        return await dispatch_smart_click_action_unlocked(self, request, response)

    async def tracker_switch_action(
        self,
        request: APITrackerSwitchRequest,
        response: Response,
        http_request: Request = None,
    ) -> Any:
        return await dispatch_tracker_switch_action(self, request, response, http_request=http_request)

    async def _tracker_switch_action_unlocked(
        self,
        request: APITrackerSwitchRequest,
        response: Response,
    ) -> Any:
        return await dispatch_tracker_switch_action_unlocked(self, request, response)

    async def tracker_restart_action(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_tracker_restart_action(self, request, response)

    async def _tracker_restart_action_unlocked(
        self,
        request: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_tracker_restart_action_unlocked(self, request, response)

    async def system_restart_action(
        self,
        request: Request,
        request_body: APISystemRestartRequest,
        response: Response,
    ) -> Any:
        return await dispatch_system_restart_action(
            self,
            request_body,
            response,
            request,
        )

    async def _system_restart_action_unlocked(
        self,
        request: Request,
        request_body: APIActionRequest,
        response: Response,
    ) -> Any:
        return await dispatch_system_restart_action_unlocked(
            self,
            request_body,
            response,
            request,
        )

    async def managed_sih_start_action(
        self,
        request: Request,
        request_body: SITLManagedLifecycleRequest,
        response: Response,
    ) -> Any:
        return await dispatch_managed_sih_action(
            self,
            request_body,
            response,
            request,
            operation="start",
        )

    async def managed_sih_stop_action(
        self,
        request: Request,
        request_body: SITLManagedLifecycleRequest,
        response: Response,
    ) -> Any:
        return await dispatch_managed_sih_action(
            self,
            request_body,
            response,
            request,
            operation="stop",
        )

    def _get_legacy_runtime_status_snapshot(self) -> Dict[str, Any]:
        return get_legacy_runtime_status_snapshot(self)

    @staticmethod
    def _classify_following_commander_degradation(
        commander_status: Optional[Dict[str, Any]],
        following_active: bool,
    ) -> Optional[str]:
        return classify_following_commander_degradation(
            commander_status,
            following_active,
        )

    @staticmethod
    def _classify_inactive_following_commander_issue(
        commander_status: Optional[Dict[str, Any]],
    ) -> Optional[str]:
        return classify_inactive_following_commander_issue(commander_status)

    @staticmethod
    def _classify_runtime_status(
        legacy_status: Dict[str, Any],
    ) -> Tuple[str, str, Optional[str]]:
        return classify_runtime_status(legacy_status)

    def _get_following_profile_status(
        self,
        following_active: bool,
    ) -> Tuple[Dict[str, Any], List[str]]:
        return get_following_profile_status(self, following_active)

    def _get_following_command_publication_status(self) -> Dict[str, Any]:
        return get_following_command_publication_status(self)

    def _get_following_status_snapshot(self) -> Dict[str, Any]:
        return get_following_status_snapshot(self)

    def _get_active_following_setpoint_handler(self) -> Optional[Any]:
        return get_active_following_setpoint_handler(self)

    def _get_legacy_follower_telemetry_snapshot(self) -> Dict[str, Any]:
        return get_legacy_follower_telemetry_snapshot(self)

    def _get_legacy_tracker_telemetry_snapshot(self) -> Dict[str, Any]:
        return get_legacy_tracker_telemetry_snapshot(self)

    @staticmethod
    def _coerce_mapping(value: Any) -> Dict[str, Any]:
        return coerce_mapping(value)

    @staticmethod
    def _first_present(*values: Any) -> Any:
        return first_present(*values)

    @staticmethod
    def _serialize_command_intent(intent: Any) -> Optional[Dict[str, Any]]:
        return serialize_command_intent(intent)

    def _get_circuit_breaker_snapshot(
        self,
        legacy_telemetry: Dict[str, Any],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[bool], List[str]]:
        return get_circuit_breaker_snapshot(legacy_telemetry)

    def _get_following_telemetry_snapshot(self) -> Dict[str, Any]:
        return get_following_telemetry_snapshot(self)

    def _get_runtime_status_snapshot(self) -> Dict[str, Any]:
        return get_runtime_status_snapshot(self)

    def _get_system_about_snapshot(self) -> Dict[str, Any]:
        return get_system_about_snapshot(self)

    def _get_sitl_validation_status_snapshot(self) -> Dict[str, Any]:
        return get_sitl_validation_status_snapshot(self)

    def _get_tracker_runtime_status_snapshot(
        self,
        tracker_output: Any = TRACKER_OUTPUT_UNSET,
    ) -> Dict[str, Any]:
        return get_tracker_runtime_status_snapshot(
            self,
            tracker_output=tracker_output,
        )

    @staticmethod
    def _optional_float_list(
        value: Any,
        *,
        expected_length: Optional[int] = None,
        normalized: bool = False,
    ) -> Optional[List[float]]:
        return optional_float_list(
            value,
            expected_length=expected_length,
            normalized=normalized,
        )

    @staticmethod
    def _sanitize_tracking_field_value(value: Any) -> Any:
        return sanitize_tracking_field_value(value)

    @staticmethod
    def _tracker_output_to_field_map(tracker_output: Any) -> Dict[str, Any]:
        return tracker_output_to_field_map(tracker_output)

    @staticmethod
    def _position_3d_projection(value: Any) -> Optional[List[float]]:
        return position_3d_projection(value)

    def _get_tracking_telemetry_snapshot(self) -> Dict[str, Any]:
        return get_tracking_telemetry_snapshot(self)

    def _get_tracking_catalog_snapshot(self) -> Dict[str, Any]:
        return get_tracking_catalog_snapshot(self)

    def _get_tracker_following_readiness(
        self,
        runtime_status: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return get_tracker_following_readiness(
            self,
            runtime_status=runtime_status,
        )

    async def _execute_offboard_stop_action(self):
        return await dispatch_offboard_stop_executor(self)

    async def _start_background_tasks(self):
        """Start background tasks now that we have an event loop."""
        self.background_tasks = []

        # Start heartbeat task
        heartbeat_task = asyncio.create_task(self._heartbeat_task())
        self.background_tasks.append(heartbeat_task)

        # Start stats reporter task
        stats_task = asyncio.create_task(self._stats_reporter())
        self.background_tasks.append(stats_task)

        # Start CPU monitoring for adaptive quality
        cpu_task = asyncio.create_task(self._cpu_monitor_task())
        self.background_tasks.append(cpu_task)

        self.logger.info("Started background tasks: heartbeat, stats reporter, CPU monitor")

    async def start(self, host=None, port=None):
        """Start the FastAPI server."""
        host = host or Parameters.HTTP_STREAM_HOST
        port = port or Parameters.HTTP_STREAM_PORT
        self.exposure_policy = resolve_api_exposure_policy_from_parameters(
            Parameters,
            bind_host=host,
        )
        host = self.exposure_policy.bind_host
        Parameters.HTTP_STREAM_HOST = host
        self.webrtc_manager.exposure_policy = self.exposure_policy
        if self.exposure_policy.legacy_remote_bind_migrated:
            self.logger.warning(
                "Legacy API bind without API_EXPOSURE_MODE was coerced to %s. "
                "Set Streaming.API_EXPOSURE_MODE=trusted_lan_legacy explicitly "
                "only for temporary isolated-network compatibility.",
                host,
            )
        if self.exposure_policy.is_legacy_remote_exposure:
            self.logger.critical(
                "Starting lab-only trusted_lan_legacy API exposure on %s:%s "
                "with authentication mode %s; direct non-loopback HTTP is not "
                "production-approved. Use a reviewed TLS reverse proxy or "
                "private trusted transport for operational deployments",
                host,
                port,
                Parameters.API_AUTH_MODE,
            )

        # Start background tasks now that we have an event loop
        await self._start_background_tasks()

        config = uvicorn.Config(
            self.app,
            host=host,
            port=port,
            log_level="info",
            access_log=False,
            proxy_headers=False,
        )
        self.server = uvicorn.Server(config)
        self.logger.info(f"Starting FastAPI server on {host}:{port}")
        await self.server.serve()

    async def stop(self):
        """Stop the FastAPI server."""
        self.is_shutting_down = True

        # Cancel background tasks
        for task in self.background_tasks:
            task.cancel()
        if self.background_tasks:
            await asyncio.gather(*self.background_tasks, return_exceptions=True)
        self.background_tasks = []

        # Close streaming transports owned by this handler.
        closed_ws = await self._close_all_websocket_clients(
            close_code=1001,
            close_reason="PixEagle API server stopping",
        )
        async with self.connection_lock:
            http_count = len(self.http_connections)
            self.http_connections.clear()
            self._update_active_connection_count()
        self.logger.info(
            "Closed %s WebSocket streaming clients; cleared %s HTTP MJPEG records",
            closed_ws,
            http_count,
        )

        # Close WebRTC peer connections before releasing shared frame resources.
        if hasattr(self, 'webrtc_manager') and self.webrtc_manager:
            await self.webrtc_manager.shutdown()

        # Shutdown encoder pool if exists
        if hasattr(self, 'stream_optimizer') and self.stream_optimizer:
            self.stream_optimizer.encoder_pool.shutdown(wait=True)

        if self.server:
            self.logger.info("Stopping FastAPI server...")
            self.server.should_exit = True
            await self.server.shutdown()
            self.logger.info("Stopped FastAPI server")


    async def get_follower_schema(self):
        return await dispatch_get_follower_schema(self)

    async def get_follower_profiles(self):
        return await dispatch_get_follower_profiles(self)

    async def get_current_follower_profile(self):
        return await dispatch_get_current_follower_profile(self)

    async def switch_follower_profile(self, request: Request):
        return await dispatch_switch_follower_profile(self, request)

    async def get_follower_health(self):
        return await dispatch_get_follower_health(self)

    async def get_configured_follower_mode(self):
        return await dispatch_get_configured_follower_mode(self)

    async def restart_follower(self):
        return await dispatch_restart_follower(self)

    # ==================== Detection Model Management API Endpoints ====================

    async def get_models(self, request: Request = None):
        return await dispatch_get_models(self, request)

    async def get_active_model(self):
        return await dispatch_get_active_model(self)

    async def get_model_labels(self, model_id: str, request: Request):
        return await dispatch_get_model_labels(self, model_id, request)

    async def download_model_file(self, model_id: str):
        return await dispatch_download_model_file(self, model_id)

    async def switch_model(self, request: Request):
        return await dispatch_switch_model(self, request)

    async def upload_model(self, request: Request):
        return await dispatch_upload_model(self, request)

    async def delete_model(self, model_id: str):
        return await dispatch_delete_model(self, model_id)

    async def get_compatibility_report(self):
        """
        API endpoint to get tracker-follower compatibility analysis.

        Returns:
            JSONResponse: Detailed compatibility report
        """
        try:
            self.logger.debug("Received request at /api/compatibility/report")

            if not hasattr(self.app_controller, 'get_system_compatibility_report'):
                return JSONResponse(content={
                    'error': 'Compatibility API not available',
                    'legacy_mode': True
                })

            report = self.app_controller.get_system_compatibility_report()

            # Add API metadata
            report['api_version'] = '2.0'
            report['report_generated_at'] = time.time()

            self.logger.debug(f"Returning compatibility report: compatible={report.get('compatible', False)}")
            return JSONResponse(content=report)

        except Exception as e:
            self.logger.error(f"Error in /api/compatibility/report: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def get_schema_info(self):
        """
        API endpoint to get information about the tracker schema system.

        Returns:
            JSONResponse: Schema system information
        """
        try:
            self.logger.debug("Received request at /api/system/schema_info")

            # Get available tracker data types
            data_types = [dt.value for dt in TrackerDataType]

            # Get current system status
            system_info = {
                'schema_version': '2.0',
                'api_version': '2.0',
                'supported_data_types': data_types,
                'data_type_descriptions': {
                    'position_2d': 'Standard 2D position tracking',
                    'position_3d': '3D position with depth information',
                    'angular': 'Bearing and elevation angles',
                    'bbox_confidence': 'Bounding box with confidence metrics',
                    'velocity_aware': 'Position with velocity estimates',
                    'external': 'External data source (e.g., radar)',
                    'multi_target': 'Multiple target tracking'
                },
                'current_tracker': {
                    'active': bool(self.app_controller.tracker),
                    'class_name': self.app_controller.tracker.__class__.__name__ if self.app_controller.tracker else None,
                    'enhanced_schema': hasattr(self.app_controller.tracker, 'get_output') if self.app_controller.tracker else False
                },
                'current_follower': {
                    'active': bool(self.app_controller.follower),
                    'class_name': self.app_controller.follower.__class__.__name__ if self.app_controller.follower else None,
                    'enhanced_schema': hasattr(self.app_controller.follower, 'validate_tracker_compatibility') if self.app_controller.follower else False
                },
                'backward_compatibility': {
                    'enabled': True,
                    'legacy_endpoints_available': True,
                    'automatic_fallback': False,
                    'remaining_tracker_diagnostic_routes': [],
                    'retired_tracker_catalog_config_routes': [
                        '/api/tracker/available',
                        '/api/tracker/current',
                        '/api/tracker/available-types',
                        '/api/tracker/current-config',
                    ],
                    'retired_tracker_diagnostic_routes': [
                        '/api/tracker/current-status',
                        '/api/tracker/output',
                        '/api/tracker/schema',
                        '/api/tracker/capabilities',
                    ],
                    'claim_boundary': (
                        'Legacy compatibility is explicit per registered route; '
                        'retired tracker aliases are not available and are not '
                        'used as automatic fallbacks.'
                    ),
                },
                'timestamp': time.time()
            }

            self.logger.debug("Returning schema system information")
            return JSONResponse(content=system_info)

        except Exception as e:
            self.logger.error(f"Error in /api/system/schema_info: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def get_coordinate_mapping_info(self):
        """
        Debug endpoint to validate coordinate mapping configuration.

        Returns:
            dict: Coordinate mapping validation information
        """
        try:
            # Get validation from video handler
            validation = self.video_handler.validate_coordinate_mapping()

            # Add FastAPI handler info
            validation['fastapi_info'] = {
                'frame_rate': self.frame_rate,
                'streaming_width': self.width,
                'streaming_height': self.height,
                'quality': self.quality
            }

            # Add sample coordinate transformation
            sample_click = {'x': 0.5, 'y': 0.5}  # Center of screen
            if validation['is_valid']:
                sample_pixel_x = int(sample_click['x'] * self.video_handler.width)
                sample_pixel_y = int(sample_click['y'] * self.video_handler.height)
                validation['sample_transform'] = {
                    'dashboard_click': sample_click,
                    'pixel_coordinates': {'x': sample_pixel_x, 'y': sample_pixel_y},
                    'explanation': f"Dashboard center click maps to pixel ({sample_pixel_x}, {sample_pixel_y})"
                }
            else:
                validation['sample_transform'] = {
                    'error': 'Cannot provide sample due to validation failures'
                }

            return validation

        except Exception as e:
            self.logger.error(f"Error getting coordinate mapping info: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    async def get_follower_setpoints_with_status(self):
        return await dispatch_get_follower_setpoints_with_status(self)

    # ==================== Circuit Breaker API Endpoints ====================

    async def get_circuit_breaker_status(self):
        return await dispatch_get_circuit_breaker_status(self)

    async def toggle_circuit_breaker(self):
        """
        Toggle circuit breaker on/off.

        Returns:
            dict: New circuit breaker status
        """
        return await dispatch_toggle_circuit_breaker(self)

    async def get_circuit_breaker_statistics(self):
        return await dispatch_get_circuit_breaker_statistics(self)

    async def reset_circuit_breaker_statistics(self):
        """
        Reset circuit breaker statistics and counters.

        Returns:
            dict: Reset operation status
        """
        return await dispatch_reset_circuit_breaker_statistics(self)

    # ==================== OSD Control API Endpoints ====================

    async def get_osd_status(self):
        return await dispatch_get_osd_status(self)

    async def toggle_osd(self):
        return await dispatch_toggle_osd(self)

    async def get_osd_presets(self):
        return await dispatch_get_osd_presets(self)

    async def load_osd_preset(self, preset_name: str):
        return await dispatch_load_osd_preset(self, preset_name)

    # ==================== OSD Color Mode & Mode Management ====================

    async def get_osd_color_modes(self):
        return await dispatch_get_osd_color_modes(self)

    async def set_osd_color_mode(self, mode: str):
        return await dispatch_set_osd_color_mode(self, mode)

    async def get_osd_modes(self):
        return await dispatch_get_osd_modes(self)

    # ==================== GStreamer QGC Output API Endpoints ====================

    async def get_gstreamer_status(self):
        return await dispatch_get_gstreamer_status(self)

    async def toggle_gstreamer(self):
        return await dispatch_toggle_gstreamer(self)

    # ==================== Recording API Endpoints ====================

    async def start_recording(self):
        return await dispatch_start_recording(self)

    async def pause_recording(self):
        return await dispatch_pause_recording(self)

    async def resume_recording(self):
        return await dispatch_resume_recording(self)

    async def stop_recording(self):
        return await dispatch_stop_recording(self)

    async def get_recording_status(self):
        return await dispatch_get_recording_status(self)

    async def toggle_recording(self):
        return await dispatch_toggle_recording(self)

    async def list_recordings(self):
        return await dispatch_list_recordings(self)

    async def download_recording(self, filename: str, request: Request = None):
        return await dispatch_download_recording(self, filename, request)

    async def delete_recording_file(self, filename: str):
        return await dispatch_delete_recording_file(self, filename)

    async def get_storage_status(self):
        return await dispatch_get_storage_status(self)

    async def set_recording_include_osd(self, enabled: str):
        return await dispatch_set_recording_include_osd(self, enabled)

    # ==================== Safety Configuration API Endpoints (v3.5.0+) ====================

    async def get_safety_config(self):
        return await dispatch_get_safety_config(self)

    async def get_follower_safety_limits(self, follower_name: str):
        return await dispatch_get_follower_safety_limits(self, follower_name)

    # Note: get_vehicle_profiles() removed in v4.0.0 (was deprecated in v3.6.0)

    # ==================== Follower Config API Endpoints (v6.1.0+) ====================

    async def get_follower_config_general(self):
        return await dispatch_get_follower_config_general(self)

    async def get_follower_config_effective(self, follower_name: str):
        return await dispatch_get_follower_config_effective(self, follower_name)

    # ==================== Enhanced Safety/Config API Endpoints (v5.0.0+) ====================

    async def get_effective_limits(self, follower_name: str = None):
        return await dispatch_get_effective_limits(self, follower_name)

    async def get_relevant_sections(self, follower_mode: str = None):
        return await dispatch_get_relevant_sections(self, follower_mode)

    async def get_current_follower_mode(self):
        return await dispatch_get_current_follower_mode(self)

    # =========================================================================
    # Configuration Management API Handlers (v4.0.0+)
    # =========================================================================

    def _get_config_service(self) -> ConfigService:
        """Get ConfigService singleton instance."""
        return ConfigService.get_instance()

    async def get_config_schema(self):
        return await dispatch_get_config_schema(self)

    async def get_config_section_schema(self, section: str):
        return await dispatch_get_config_section_schema(self, section)

    async def get_config_sections(self):
        return await dispatch_get_config_sections(self)

    async def get_config_categories(self):
        return await dispatch_get_config_categories(self)

    async def get_current_config(self):
        return await dispatch_get_current_config(self)

    async def get_current_config_section(self, section: str):
        return await dispatch_get_current_config_section(self, section)

    async def get_default_config(self):
        return await dispatch_get_default_config(self)

    async def get_default_config_section(self, section: str):
        return await dispatch_get_default_config_section(self, section)

    async def update_config_parameter(self, section: str, parameter: str, body: ConfigParameterUpdate):
        return await dispatch_update_config_parameter(self, section, parameter, body)

    async def update_config_section(self, section: str, body: ConfigSectionUpdate):
        return await dispatch_update_config_section(self, section, body)

    async def validate_config_value(self, request: Request):
        return await dispatch_validate_config_value(self, request)

    async def get_config_diff(self):
        return await dispatch_get_config_diff(self)

    async def compare_configs(self, request: Request):
        return await dispatch_compare_configs(self, request)

    async def get_defaults_sync(self):
        return await dispatch_get_defaults_sync(self)

    async def plan_defaults_sync(self, body: ConfigSyncPlanRequest):
        return await dispatch_plan_defaults_sync(self, body)

    async def apply_defaults_sync(self, body: ConfigSyncApplyRequest):
        return await dispatch_apply_defaults_sync(self, body)

    async def revert_config_to_default(self):
        return await dispatch_revert_config_to_default(self)

    async def revert_section_to_default(self, section: str):
        return await dispatch_revert_section_to_default(self, section)

    async def revert_parameter_to_default(self, section: str, parameter: str):
        return await dispatch_revert_parameter_to_default(self, section, parameter)

    async def get_config_backup_history(self, request: Request):
        return await dispatch_get_config_backup_history(self, request)

    async def restore_config_backup(self, backup_id: str):
        return await dispatch_restore_config_backup(self, backup_id)

    async def export_config(self, request: Request):
        return await dispatch_export_config(self, request)

    async def import_config(self, body: ConfigImportRequest):
        return await dispatch_import_config(self, body)

    async def search_config_parameters(self, request: Request):
        return await dispatch_search_config_parameters(self, request)

    async def get_config_audit_log(self, request: Request):
        return await dispatch_get_config_audit_log(self, request)

    # ==================== System Management ====================

    async def get_system_status(self):
        """Get current system status for health checks."""
        try:
            import psutil

            process = psutil.Process()
            memory_info = process.memory_info()
            try:
                video_health = (
                    self.video_handler.get_connection_health()
                    if self.video_handler
                    else {"status": "unavailable"}
                )
            except Exception:
                video_health = {
                    "status": "error",
                    "reason": "video_health_snapshot_failed",
                }
            startup_getter = getattr(self.app_controller, "get_startup_status", None)
            try:
                startup_status = startup_getter() if callable(startup_getter) else None
            except Exception:
                startup_status = {
                    "status": "degraded",
                    "degraded_components": ["startup_status"],
                    "components": {},
                }
            degraded = (
                video_health.get("status") in {"unavailable", "error", "failed"}
                or (
                    isinstance(startup_status, dict)
                    and startup_status.get("status") in {"degraded", "initializing"}
                )
            )

            return JSONResponse(content={
                'success': True,
                'status': 'degraded' if degraded else 'running',
                'uptime': time.time() - process.create_time(),
                'memory_mb': memory_info.rss / (1024 * 1024),
                'cpu_percent': process.cpu_percent(),
                'pid': process.pid,
                'restart_pending': getattr(self, '_restart_pending', False),
                'video': {
                    'available': bool(self.video_handler and self.video_handler.is_available()),
                    'status': video_health.get('status', 'unknown'),
                    'time_since_last_frame': video_health.get('time_since_last_frame'),
                    'recovery_attempts': video_health.get('recovery_attempts', 0),
                },
                'startup': startup_status,
                'timestamp': time.time()
            })
        except Exception as e:
            self.logger.error(f"Error getting system status: {e}")
            return JSONResponse(content={
                'success': True,
                'status': 'running',
                'video': {'available': False, 'status': 'unknown'},
                'timestamp': time.time()
            })

    async def get_frontend_config(self):
        """Return frontend configuration for runtime config injection.

        This endpoint provides configuration values that the frontend may need
        at runtime, supporting dynamic host detection and network configuration.
        Includes version and git metadata for dashboard display.
        """
        try:
            # Get git metadata (gracefully fallback if git unavailable)
            git_info = {}
            try:
                project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))

                commit_hash = subprocess.check_output(
                    ['git', 'rev-parse', '--short', 'HEAD'],
                    cwd=project_root,
                    stderr=subprocess.DEVNULL,
                    text=True
                ).strip()

                commit_date = subprocess.check_output(
                    ['git', 'log', '-1', '--format=%cd', '--date=short'],
                    cwd=project_root,
                    stderr=subprocess.DEVNULL,
                    text=True
                ).strip()

                branch = subprocess.check_output(
                    ['git', 'rev-parse', '--abbrev-ref', 'HEAD'],
                    cwd=project_root,
                    stderr=subprocess.DEVNULL,
                    text=True
                ).strip()

                git_info = {
                    'commit': commit_hash,
                    'date': commit_date,
                    'branch': branch
                }
            except (subprocess.CalledProcessError, FileNotFoundError, Exception):
                # Git not available or not a git repo - provide minimal info
                git_info = {
                    'commit': 'unknown',
                    'date': 'unknown',
                    'branch': 'unknown'
                }

            return JSONResponse(content={
                'success': True,
                'config': {
                    'api_port': Parameters.HTTP_STREAM_PORT,
                    'websocket_port': Parameters.HTTP_STREAM_PORT,
                    'version': PIXEAGLE_VERSION,
                    'api_host': Parameters.HTTP_STREAM_HOST,
                    'git': git_info
                },
                'timestamp': time.time()
            })
        except Exception as e:
            self.logger.error(f"Error getting frontend config: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    def _schedule_backend_restart(
        self,
        *,
        state_lock: Optional[asyncio.Lock] = None,
    ) -> asyncio.Task:
        """Schedule the fixed PixEagle process restart path."""

        # Persist restart intent before the response-flush delay. If an
        # independent shutdown arrives during that window, every process exit
        # path must still ask the supervisor for a replacement backend.
        self.app_controller.requested_process_exit_code = BACKEND_RESTART_EXIT_CODE

        async def initiate_restart():
            transferred_lock = state_lock
            try:
                await asyncio.sleep(0.5)
                self.logger.info("Initiating backend process restart sequence")
                self.app_controller.shutdown_flag = True
                # Shutdown acquires this same lifecycle barrier to disconnect.
                # Mark shutdown first so queued starts fail closed, then return
                # the transferred lock before awaiting that disconnect path.
                if transferred_lock is not None:
                    transferred_lock.release()
                    transferred_lock = None
                try:
                    await asyncio.wait_for(
                        self.app_controller.shutdown(),
                        timeout=BACKEND_RESTART_SHUTDOWN_TIMEOUT_SECONDS,
                    )
                except asyncio.TimeoutError:
                    self.logger.error(
                        "Backend restart shutdown exceeded %.1f seconds; forcing process exit",
                        BACKEND_RESTART_SHUTDOWN_TIMEOUT_SECONDS,
                    )
                except Exception as exc:
                    self.logger.error("Error during restart shutdown: %s", exc)
                if self.server:
                    self.server.should_exit = True
                self.logger.info(
                    "Exiting with PixEagle restart code %d",
                    BACKEND_RESTART_EXIT_CODE,
                )
                os._exit(BACKEND_RESTART_EXIT_CODE)
            finally:
                if transferred_lock is not None:
                    try:
                        transferred_lock.release()
                    except RuntimeError:
                        pass

        task = asyncio.create_task(initiate_restart())
        self._restart_task = task
        return task
