"""Typed API v1 request/response contracts for PixEagle."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from classes.mds_camera_integration import (
    CameraConsentDecision, CameraConsentStatus, CameraJpegClientConfig, CameraPreviewContext,
)
from classes.runtime_logging import RUNTIME_LOG_CLAIM_BOUNDARY
from classes.tracker_output import TrackerDataType
from classes.tracker_runtime_status import TRACKER_RUNTIME_CLAIM_BOUNDARY


MAVLINK_TELEMETRY_CLAIM_BOUNDARY = (
    "PixEagle local MAVLink2REST client health only; not PX4, SITL, HIL, "
    "field, or follower-response proof."
)
RUNTIME_STATUS_CLAIM_BOUNDARY = (
    "PixEagle process-local runtime and subsystem snapshots only; not PX4, "
    "SITL, HIL, field, or follower-response proof."
)
FOLLOWING_STATUS_CLAIM_BOUNDARY = (
    "PixEagle process-local following state and command-publication health "
    "only; not PX4, SITL, HIL, field, or follower-response proof."
)
FOLLOWING_TELEMETRY_CLAIM_BOUNDARY = (
    "PixEagle process-local follower telemetry and setpoint snapshots only; "
    "not PX4-observed Offboard, SITL, HIL, field, or vehicle-response proof."
)
TRACKING_TELEMETRY_CLAIM_BOUNDARY = (
    "PixEagle process-local tracker telemetry and geometry snapshots only; "
    "not PX4, SITL, HIL, field, follower-response, or vehicle-response proof."
)
TRACKING_CATALOG_CLAIM_BOUNDARY = (
    "PixEagle process-local tracker catalog and configuration metadata only; "
    "not tracker runtime, PX4, SITL, HIL, field, follower-response, or "
    "vehicle-response proof."
)
STREAMING_MEDIA_CLAIM_BOUNDARY = (
    "PixEagle process-local media transport and frame-publisher health only; "
    "not proof that a remote browser, QGC, WebRTC peer, GCS, PX4, SITL, HIL, "
    "or field video path received usable media."
)
SYSTEM_ABOUT_CLAIM_BOUNDARY = (
    "PixEagle process-local version, repository, and runtime metadata only; "
    "not proof of update availability, deployment state, PX4, SITL, HIL, "
    "field, follower-response, or vehicle-response behavior."
)
SYSTEM_UPDATE_STATUS_REASON = (
    "Runtime About does not fetch, pull, restart, or check update availability. "
    "Open Software update to check official stable releases."
)
SYSTEM_UPDATE_SAFE_WORKFLOW = "Stopped-runtime host workflow: make update"
CONFIG_RUNTIME_STATUS_CLAIM_BOUNDARY = (
    "Process-start effective configuration compared with the current persisted "
    "configuration using ConfigService reload tiers; not proof that a supervisor "
    "restarted PixEagle or applied a change."
)
SITL_VALIDATION_STATUS_CLAIM_BOUNDARY = (
    "PixEagle SIH/SITL training metadata and local evidence manifest summary "
    "only. Managed lifecycle availability is not a command execution result; "
    "the separate guarded actions can start or stop only the pinned PX4 SIH "
    "container and do not manage routing or prove PX4 behavior, SITL runtime "
    "success, HIL, field, "
    "real-aircraft, follower-response, or vehicle-response behavior."
)


class APISystemRepositoryMetadata(BaseModel):
    """Public repository identity without reading local remotes."""

    name: str = "PixEagle"
    url: str = "https://github.com/alireza787b/PixEagle"
    docs_url: str = "https://github.com/alireza787b/PixEagle/tree/main/docs"


class APIIntegrationAircraftIdentity(BaseModel):
    source: Literal["mavsdk", "mavlink2rest"]
    connected: bool = False
    fresh: bool = False
    connection_generation: str = "0"
    system_id: Optional[int] = Field(default=None, ge=1, le=255)
    component_id: Optional[int] = Field(default=None, ge=1, le=255)
    autopilot_uid: Optional[str] = None
    hardware_uid: Optional[str] = None


class APIIntegrationAssociation(BaseModel):
    verified: bool = False
    reason_codes: List[str] = Field(default_factory=list)


class APIIntegrationReadiness(BaseModel):
    connection_ready: bool = False
    following_allowed: Literal[False] = False
    reason_codes: List[str] = Field(default_factory=list)


class APIIntegrationVideo(BaseModel):
    delivery_scaling_version: Optional[Literal["1"]] = None
    provenance_version: Optional[Literal["1"]] = None
    ws_path: Optional[Literal["/ws/video_feed"]] = None
    stream_id: Optional[str] = None
    stream_epoch: Optional[str] = None
    source_epoch: Optional[str] = None
    width: Optional[int] = Field(default=None, ge=1)
    height: Optional[int] = Field(default=None, ge=1)
    variant: Optional[Literal["processed_osd", "raw"]] = None
    capture_state: Literal["fresh", "cached", "unavailable", "unknown"] = "unavailable"
    geometry_verified: Literal[False] = False


class APIFrameProvenance(BaseModel):
    """Metadata belongs to exactly one adjacent JPEG, not a tracking target."""

    model_config = {"extra": "forbid", "strict": True, "allow_inf_nan": False}
    version: Literal["1"] = "1"
    instance_id: str = Field(min_length=1)
    runtime_id: str = Field(min_length=1)
    stream_id: str = Field(min_length=1)
    stream_epoch: str = Field(min_length=1)
    source_epoch: Optional[str] = Field(default=None, min_length=1)
    frame_id: str = Field(pattern=r"^[1-9][0-9]*$")
    capture_id: Optional[str] = Field(default=None, pattern=r"^[1-9][0-9]*$")
    capture_state: Literal["fresh", "cached", "unavailable", "unknown"]
    capture_age_ms: Optional[float] = Field(default=None, ge=0)
    publication_age_ms: float = Field(ge=0)
    encoded_width: int = Field(ge=1)
    encoded_height: int = Field(ge=1)
    variant: Literal["processed_osd", "raw"]
    geometry_verified: Literal[False] = False


class APIIntegrationPermissions(BaseModel):
    principal_kind: Literal["session", "bearer"]
    scopes: List[str] = Field(default_factory=list)


class APISelectionGeometry(BaseModel):
    """Local encoded-image mapping; never an aircraft alignment claim."""

    model_config = {"extra": "forbid", "strict": True}
    version: Literal["1"] = "1"
    verified: Literal[True] = True
    geometry_id: str = Field(min_length=1, max_length=160)
    mapping: Literal["full_frame_scale"] = "full_frame_scale"
    encoded_width: int = Field(ge=1)
    encoded_height: int = Field(ge=1)
    analysis_width: int = Field(ge=1)
    analysis_height: int = Field(ge=1)
    target_revision: str = Field(pattern=r"^(0|[1-9][0-9]*)$")
    token: str = Field(min_length=1, max_length=160)
    max_age_ms: Literal[1500] = 1500


class APINativeTargetGuard(BaseModel):
    model_config = {"extra": "forbid", "strict": True}
    version: Literal["1"] = "1"
    instance_id: str = Field(min_length=1)
    runtime_id: str = Field(min_length=1)
    target_revision: str = Field(pattern=r"^(0|[1-9][0-9]*)$")
    mode: Literal["classic", "smart", "external"]
    tracker_type: str
    command_generation: str
    telemetry_generation: str
    aircraft_uid: Optional[str] = None
    system_id: Optional[int] = Field(default=None, ge=1, le=255)
    component_id: Optional[int] = Field(default=None, ge=1, le=255)
    stream_id: Optional[str] = None
    stream_epoch: Optional[str] = None
    source_epoch: Optional[str] = None
    start_context_id: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class APINativeTargetFrame(BaseModel):
    model_config = {"extra": "forbid"}
    provenance: APIFrameProvenance
    selection_geometry: APISelectionGeometry


class APINativeTargetContext(BaseModel):
    model_config = {"extra": "forbid"}
    guard: APINativeTargetGuard
    binding_mode: Literal["companion_only", "vehicle"]
    frame: Optional[APINativeTargetFrame] = None


class APICameraSelectionMode(BaseModel):
    id: str
    label: str
    point: bool
    rectangle: bool


class APINativeTargetState(BaseModel):
    schema_version: Literal[1] = 1
    source: Literal["native_target_state"] = "native_target_state"
    instance_id: str
    runtime_id: str
    target_revision: str
    mode: Literal["classic", "smart", "external"]
    tracker_type: str
    saved_engine: Optional[Literal["local", "camera"]] = None
    external_selection_mode: Optional[Literal["classic", "smart"]] = None
    external_selection_modes: List[APICameraSelectionMode] = Field(default_factory=list)
    tracking_active: bool
    following_active: bool
    target_status: Literal["idle", "acquiring", "tracking", "lost", "unavailable"]
    allowed_actions: List[str] = Field(default_factory=list)
    reason_codes: List[str] = Field(default_factory=list)
    mode_availability: Dict[str, "APINativeTargetModeAvailability"] = Field(default_factory=dict)
    guard: APINativeTargetGuard


class APINativeTargetModeAvailability(BaseModel):
    available: bool
    reason: Optional[str] = None


class APINativeFollowingProfile(BaseModel):
    mode: str
    display_name: str
    control_type: str
    airframe_phase: str
    compatible: bool
    reason_code: Optional[str] = None
    description: str = ""
    family: Literal["multicopter", "fixed_wing", "external", "vtol"] = "multicopter"
    visibility: Literal["basic", "advanced", "experimental"] = "advanced"
    required_tracker_data: List[str] = Field(default_factory=list)
    phase_command_contracts: Dict[str, str] = Field(default_factory=dict)
    live_qualified_phases: List[Literal["multicopter", "fixed_wing", "vtol_transition"]] = Field(default_factory=list)
    selection_eligible: bool = False
    selection_reason_code: Optional[str] = None
    live_eligible: bool = False
    live_reason_code: Optional[str] = None
    preview_eligible: bool = False
    preview_reason_code: Optional[str] = None


class APIFollowingSessionControl(BaseModel):
    control_id: str
    label: str
    unit: str
    minimum: float
    maximum: Optional[float]
    step: float
    value: float
    revision: int
    available: bool
    increase_allowed: bool
    reason_code: Optional[str] = None
    effective_command_magnitude: Optional[float] = None
    limiting_reason: Optional[str] = None
    configured_maximum: Optional[float] = None
    override_active: bool = False
    reset_supported: bool = False
    description: Optional[str] = None
    guidance_generation: Optional[int] = Field(default=None, strict=True, ge=0)
    aircraft_phase: Optional[Literal["multicopter", "fixed_wing", "vtol_transition"]] = None
    speed_basis: Literal["translation_3d", "equivalent_airspeed"] = "translation_3d"
    observed_speed_m_s: Optional[float] = None
    observed_speed_source: Optional[Literal["sensor", "ground_minus_wind", "ground_speed_proxy", "native_airspeedless"]] = None


class APINativeFollowingHandoff(BaseModel):
    follow_session_id: Optional[str] = None
    aircraft_uid: Optional[str] = None
    reason_code: str
    result: Literal["pending", "confirmed_hold", "stopped", "failed"]
    execution_mode: Literal["PX4", "COMMAND_PREVIEW"]


class APINativeFollowingStatus(BaseModel):
    schema_version: Literal[1] = 1
    source: Literal["native_following_status"] = "native_following_status"
    instance_id: str
    runtime_id: str
    profile_generation: str = Field(pattern=r"^[0-9a-f]{64}$")
    configured_mode: str
    runtime_mode: str
    current_mode: Optional[str] = None
    activation_pending: bool
    execution_mode: Literal["PX4", "COMMAND_PREVIEW"]
    following_active: bool
    following_status: Literal["inactive", "active", "degraded", "unavailable"]
    sih_replay_authorized: bool = False
    continuity_authority_state: Literal[
        "INACTIVE", "ACTIVE", "COASTING", "REACQUIRING", "HANDOFF_PENDING", "UNKNOWN"
    ] = "UNKNOWN"
    continuity_target_transition_pending: bool = False
    continuity_transition_phase: Literal["none", "retarget", "loss"] = "none"
    continuity_effective_command_fields: Optional[Dict[str, float]] = None
    altitude_limited_reason: Optional[Literal["descent_limited", "climb_limited"]] = None
    last_handoff: Optional[APINativeFollowingHandoff] = None
    target_mode: Literal["classic", "smart", "external"]
    target_status: Literal["idle", "acquiring", "tracking", "lost", "unavailable"]
    profiles: List[APINativeFollowingProfile]
    start_allowed: bool
    start_reason_codes: List[str]
    stop_allowed: bool
    follow_session_id: Optional[str] = None
    follow_aircraft_uid: Optional[str] = None
    follow_connection_generation: Optional[str] = None
    pending_start_id: Optional[str] = None
    pending_aircraft_uid: Optional[str] = None
    session_controls: List[APIFollowingSessionControl] = Field(default_factory=list)
    guard: APINativeTargetGuard


class APINativeModelRuntime(BaseModel):
    backend: Optional[str] = None
    device: Optional[str] = None
    fallback_occurred: bool = False
    fallback_reason: Optional[str] = None


class APINativeModelEntry(BaseModel):
    model_id: str = Field(min_length=1, max_length=128)
    display_name: str = Field(max_length=240)
    task: str = Field(max_length=40)
    available: bool
    unavailable_reason: Optional[str] = None
    labels: List[str] = Field(default_factory=list, max_length=32)
    total_labels: int = Field(ge=0)
    has_more_labels: bool
    size_mb: Optional[float] = Field(default=None, ge=0)


class APINativeModelInventory(BaseModel):
    schema_version: Literal[1] = 1
    source: Literal["native_model_inventory"] = "native_model_inventory"
    instance_id: str
    runtime_id: str
    model_generation: str = Field(pattern=r"^[0-9a-f]{64}$")
    available: bool
    unavailable_reason: Optional[str] = None
    configured_model_id: Optional[str] = None
    active_model_id: Optional[str] = None
    runtime: APINativeModelRuntime = Field(default_factory=APINativeModelRuntime)
    models: List[APINativeModelEntry] = Field(default_factory=list, max_length=256)
    target_state: Optional[APINativeTargetState] = None


class APINativeModelLabel(BaseModel):
    class_id: int = Field(ge=0)
    label: str


class APINativeModelLabels(BaseModel):
    schema_version: Literal[1] = 1
    source: Literal["native_model_labels"] = "native_model_labels"
    instance_id: str
    runtime_id: str
    model_generation: str
    model_id: str
    labels: List[APINativeModelLabel] = Field(max_length=200)
    total_labels: int
    offset: int
    limit: int
    has_more: bool


class APIIntegrationContextResponse(BaseModel):
    contract_version: Literal["1"] = "1"
    backend_version: str
    instance_id: str
    instance_id_source: Literal["configured", "local_path"]
    runtime_id: str
    capabilities: List[str] = Field(default_factory=lambda: ["integration.context.v1"])
    command: APIIntegrationAircraftIdentity
    telemetry: APIIntegrationAircraftIdentity
    association: APIIntegrationAssociation
    video: APIIntegrationVideo = Field(default_factory=APIIntegrationVideo)
    permissions: APIIntegrationPermissions
    readiness: APIIntegrationReadiness


CameraContextResponse = APIIntegrationContextResponse | CameraPreviewContext


class APIIntegrationConnectionRequest(BaseModel):
    """Explicit observational discovery only; no control arguments accepted."""

    model_config = {"extra": "forbid"}


class APISystemGitMetadata(BaseModel):
    """Local git checkout metadata with unknown-safe fallbacks."""

    available: bool = False
    commit: str = "unknown"
    full_commit: Optional[str] = None
    branch: str = "unknown"
    date: str = "unknown"
    dirty: Optional[bool] = None
    describe: Optional[str] = None


class APISystemBackendStatus(BaseModel):
    """Backend process status safe for authenticated dashboard display."""

    status: Literal["running", "degraded", "unavailable"] = "running"
    restart_pending: bool = False
    pid: Optional[int] = None
    memory_mb: Optional[float] = None
    cpu_percent: Optional[float] = None
    video_available: Optional[bool] = None
    video_status: str = "unknown"


class APISystemRuntimeMetadata(BaseModel):
    """Local runtime metadata without filesystem paths or credential material."""

    uptime_seconds: Optional[float] = None
    started_at: Optional[str] = None
    python_version: str
    run_id: Optional[str] = None


class APISystemUpdateStatus(BaseModel):
    """Read-only boundary pointing to the maintained host update workflow."""

    supported: bool = False
    state: Literal["not_checked", "deferred"] = "not_checked"
    available: Optional[bool] = None
    checked_at: Optional[str] = None
    reason: str = SYSTEM_UPDATE_STATUS_REASON
    dashboard_path: Optional[str] = None
    safe_workflow: str = SYSTEM_UPDATE_SAFE_WORKFLOW


class APISoftwareUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    review: str = Field(pattern=r"^[0-9a-f]{64}$")
    idempotency_key: str = Field(pattern=r"^[0-9a-f]{32}$")
    migration: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    save_edits: bool = False
    confirm: Literal[True]


class APISoftwareUpdateJob(BaseModel):
    id: str
    stage: Literal["queued", "downloading", "preparing", "updating", "restarting", "restoring", "updated", "restored", "failed", "recovery_required", "review_settings"]
    started: float
    release: str
    message: Optional[str] = None
    stash: Optional[str] = None
    settings_pending: Optional[bool] = None
    migration: Optional[str] = None
    settings_changes: Optional[List[Dict[str, JsonValue]]] = None


class APISoftwareUpdateResponse(BaseModel):
    installed: str
    state: Literal["current", "available", "ahead", "different", "unknown"]
    release: Optional[str] = None
    commit: Optional[str] = None
    notes: Optional[str] = None
    checked: Optional[float] = None
    error: Optional[str] = None
    changes: List[str]
    review: Optional[str] = None
    blocked: Optional[str] = None
    job: Optional[APISoftwareUpdateJob] = None


class APISystemAboutResponse(BaseModel):
    """Typed system/about metadata for operators, dashboard, and agent context."""

    schema_version: int = 1
    source: Literal["pixeagle_system_about"] = "pixeagle_system_about"
    version: str
    repository: APISystemRepositoryMetadata
    git: APISystemGitMetadata
    backend: APISystemBackendStatus
    runtime: APISystemRuntimeMetadata
    update: APISystemUpdateStatus
    claim_boundary: str = SYSTEM_ABOUT_CLAIM_BOUNDARY
    timestamp: float


class SITLValidationCommand(BaseModel):
    """Operator terminal command advertised by the validation training surface."""

    label: str
    command: str
    mode: Literal["dry_run", "probe_only", "execute_px4"]
    starts_processes: bool = False
    writes_artifacts: bool = False
    requires_operator_stack: bool = False
    claim_boundary: str


class SITLValidationPlanSummary(BaseModel):
    """Static summary of the checked-in SIH validation plan."""

    name: str
    title: str
    level: Literal["L2"] = "L2"
    source: str
    hash: str
    scenario_count: int
    required_phase2_scenarios_present: List[str] = Field(default_factory=list)
    required_phase2_scenarios_missing: List[str] = Field(default_factory=list)
    evidence_artifact_count: int
    routing_provider: str = "mavlink-anywhere"
    px4_image: Optional[str] = None
    px4_model: Optional[str] = None


class SITLValidationLatestRun(BaseModel):
    """Latest local SITL evidence manifest summary without absolute paths."""

    available: bool = False
    run_id: Optional[str] = None
    mode: Optional[str] = None
    result: Optional[Literal["pass", "incomplete", "failed"]] = None
    result_reason: Optional[str] = None
    artifact_dir: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    updated_at: Optional[str] = None
    scenario_execution_enabled: bool = False
    control_actions_allowed: bool = False
    missing_or_placeholder_count: int = 0
    missing_or_placeholder_artifacts: List[str] = Field(default_factory=list)
    missing_or_placeholder_truncated: bool = False
    semantic_failures: List[str] = Field(default_factory=list)
    artifact_content_failures: List[str] = Field(default_factory=list)
    claim_boundary: str = SITL_VALIDATION_STATUS_CLAIM_BOUNDARY


class SITLManagedLifecycleStatus(BaseModel):
    """Read-only readiness and ownership state for the optional SIH lifecycle."""

    feature_enabled: bool = False
    readiness: Literal[
        "disabled",
        "setup_required",
        "ready",
        "running",
        "conflict",
        "unavailable",
    ]
    docker_cli_available: bool = False
    docker_daemon_accessible: bool = False
    docker_server_version: Optional[str] = None
    image_available: bool = False
    container_name: str
    container_state: Literal[
        "unknown",
        "absent",
        "running",
        "stopped",
        "conflict",
    ] = "unknown"
    container_id: Optional[str] = None
    ownership_verified: bool = False
    start_available: bool = False
    stop_available: bool = False
    start_path: str
    stop_path: str
    px4_connected: Optional[bool] = None
    system_address: Optional[str] = None
    control_state_available: bool = False
    control_active: bool = False
    routing_managed_by_dashboard: bool = False
    start_requires_no_real_aircraft_confirmation: bool = True
    stop_requires_no_real_aircraft_confirmation: bool = False
    reasons: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class SITLValidationStatusResponse(BaseModel):
    """Read-only SIH Dev/Training validation status for the dashboard."""

    schema_version: int = 3
    source: Literal["pixeagle_sitl_validation_status"] = (
        "pixeagle_sitl_validation_status"
    )
    profile: Literal["official_px4_sih"] = "official_px4_sih"
    default_artifact_root: str = "reports/sitl"
    injections_enabled: bool = False
    raw_injection_controls_exposed: bool = False
    plan: SITLValidationPlanSummary
    commands: List[SITLValidationCommand] = Field(default_factory=list)
    managed_lifecycle: SITLManagedLifecycleStatus
    latest_run: SITLValidationLatestRun
    claim_boundary: str = SITL_VALIDATION_STATUS_CLAIM_BOUNDARY
    timestamp: float


class APILogSessionManifest(BaseModel):
    """Runtime log session manifest exposed without credential material."""

    schema_version: int = 1
    app: str
    run_id: str
    created_at: str
    pid: int
    cwd: str
    python: str
    component_files: Dict[str, str] = Field(default_factory=dict)
    claim_boundary: str = RUNTIME_LOG_CLAIM_BOUNDARY


class APILogStatusResponse(BaseModel):
    """Runtime log subsystem status for operators and agents."""

    schema_version: int = 1
    enabled: bool
    active_run_id: str
    base_dir: str
    active_session_dir: str
    manifest: Optional[APILogSessionManifest] = None
    claim_boundary: str = RUNTIME_LOG_CLAIM_BOUNDARY


class APILogSessionSummary(BaseModel):
    """Summary of one durable runtime log session."""

    run_id: str
    active: bool = False
    created_at: Optional[str] = None
    size_bytes: int = 0
    modified_at: Optional[str] = None
    components: List[str] = Field(default_factory=list)
    claim_boundary: str = RUNTIME_LOG_CLAIM_BOUNDARY


class APILogSessionsResponse(BaseModel):
    """List of durable runtime log sessions."""

    schema_version: int = 1
    active_run_id: str
    sessions: List[APILogSessionSummary] = Field(default_factory=list)
    claim_boundary: str = RUNTIME_LOG_CLAIM_BOUNDARY


class APILogEntry(BaseModel):
    """One redacted runtime JSONL entry."""

    ts: str
    level: str
    component: str
    logger: str
    run_id: str
    pid: int
    thread: str
    module: Optional[str] = None
    function: Optional[str] = None
    line: Optional[int] = None
    stream: Optional[str] = None
    source: Optional[str] = None
    message: str
    extra: Optional[Dict[str, Any]] = None
    traceback: Optional[str] = None


class APILogSessionEntriesResponse(BaseModel):
    """Filtered runtime JSONL entries for one session/component."""

    schema_version: int = 1
    run_id: str
    component: str
    count: int
    limit: int
    offset: int
    next_offset: int = 0
    tail: bool = False
    matched_total: Optional[int] = None
    has_more: Optional[bool] = None
    level: Optional[str] = None
    since: Optional[str] = None
    entries: List[APILogEntry] = Field(default_factory=list)
    claim_boundary: str = RUNTIME_LOG_CLAIM_BOUNDARY


class APIFrontendErrorReportRequest(BaseModel):
    """Bounded browser-side runtime error report."""

    source: str = Field(default="dashboard", min_length=1, max_length=80)
    level: Literal["INFO", "WARNING", "ERROR", "CRITICAL"] = "ERROR"
    name: Optional[str] = Field(default=None, max_length=160)
    message: str = Field(min_length=1, max_length=2000)
    stack: Optional[str] = Field(default=None, max_length=8000)
    url: Optional[str] = Field(default=None, max_length=2048)
    route: Optional[str] = Field(default=None, max_length=512)
    user_agent: Optional[str] = Field(default=None, max_length=512)
    context: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        extra = "forbid"


class APIFrontendErrorReportResponse(BaseModel):
    """Acknowledgement for a stored browser-side runtime error report."""

    schema_version: int = 1
    accepted: bool = True
    run_id: str
    component: str
    entry_ts: str
    claim_boundary: str = RUNTIME_LOG_CLAIM_BOUNDARY


class APIErrorResponse(BaseModel):
    """Structured API error envelope for typed /api/v1 routes."""

    error: str
    code: str
    detail: Any
    timestamp: int
    path: str
    request_id: str


class APIAuthLoginRequest(BaseModel):
    """Browser/operator login request for session-backed API access."""

    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=4096, repr=False)

    class Config:
        extra = "forbid"


class APIAuthPrincipal(BaseModel):
    """Session principal details returned without credential material."""

    kind: Literal["anonymous", "session"]
    subject: str
    role: Optional[Literal["viewer", "operator", "admin"]] = None
    scopes: List[str] = Field(default_factory=list)
    session_id: Optional[str] = None


class APIAuthSessionResponse(BaseModel):
    """Current browser/operator session state."""

    authenticated: bool
    auth_mode: str
    principal: APIAuthPrincipal
    delegated: bool = False
    camera_label: Optional[str] = None
    csrf_required: bool = True
    csrf_header_name: str
    csrf_token: Optional[str] = None
    expires_at: Optional[float] = None


class APIAuthLoginResponse(BaseModel):
    """Successful browser/operator login response."""

    authenticated: bool = True
    auth_mode: str
    principal: APIAuthPrincipal
    csrf_required: bool = True
    csrf_header_name: str
    csrf_token: str
    expires_at: float


class APIAuthLogoutResponse(BaseModel):
    """Browser/operator logout result."""

    authenticated: bool = False
    revoked: bool
    auth_mode: str


class APIAuthUserSummary(BaseModel):
    """Credential-free browser-user metadata."""

    username: str
    role: Literal["viewer", "operator", "admin"]
    enabled: bool


class APIAuthUsersResponse(BaseModel):
    """Admin-only browser-user inventory without password hashes."""

    users: List[APIAuthUserSummary] = Field(default_factory=list)


class APIAuthUserCreateRequest(BaseModel):
    """Create one external browser-session user."""

    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=4096, repr=False)
    role: Literal["viewer", "operator", "admin"] = "operator"
    enabled: bool = True

    class Config:
        extra = "forbid"


class APIAuthUserUpdateRequest(BaseModel):
    """Update selected fields for one external browser-session user."""

    role: Optional[Literal["viewer", "operator", "admin"]] = None
    enabled: Optional[bool] = None
    password: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=4096,
        repr=False,
    )

    class Config:
        extra = "forbid"


class APIAuthUserMutationResponse(BaseModel):
    """Safe result for a browser-user create or update mutation."""

    user: APIAuthUserSummary
    sessions_revoked: int = Field(default=0, ge=0)


class APIAuthUserDeleteRequest(BaseModel):
    """Explicit username confirmation for destructive account deletion."""

    confirm_username: str = Field(min_length=1, max_length=120)

    class Config:
        extra = "forbid"


class APIAuthUserDeleteResponse(BaseModel):
    """Safe result for a committed browser-user deletion."""

    deleted: bool = True
    username: str
    sessions_revoked: int = Field(default=0, ge=0)


class APIAuthPasswordChangeRequest(BaseModel):
    """Current and replacement passwords for a session-owned change."""

    current_password: str = Field(min_length=1, max_length=4096, repr=False)
    new_password: str = Field(min_length=1, max_length=4096, repr=False)

    class Config:
        extra = "forbid"


class APIAuthPasswordChangeResponse(BaseModel):
    """Replacement browser session issued after a password change."""

    authenticated: bool = True
    auth_mode: str
    principal: APIAuthPrincipal
    csrf_required: bool = True
    csrf_header_name: str
    csrf_token: str
    expires_at: float
    sessions_revoked: int = Field(ge=1)


class APIConfigRuntimePendingChange(BaseModel):
    """One redacted persisted change that requires a process restart."""

    path: str
    section: str
    parameter: str
    change_type: Literal["added", "removed", "changed"]
    reload_tier: Literal["system_restart"] = "system_restart"
    sensitive: bool = False
    startup_value: Any = None
    persisted_value: Any = None


class APIConfigRestartActionStatus(BaseModel):
    """Current principal/runtime eligibility for a supervised process restart."""

    path: str
    available: bool
    reason: str
    requires_confirmation: bool = True
    requires_idempotency_key: bool = True


class APIConfigSourceGenerationStatus(BaseModel):
    """Whether the process and on-disk configuration definitions agree."""

    state: Literal["current", "changed", "unavailable"] = "current"
    restart_required: bool = False
    message: str
    changed_sources: List[str] = Field(default_factory=list)


class APIConfigRuntimeStatusResponse(BaseModel):
    """Typed pending-restart status derived from the immutable startup config."""

    schema_version: int = 1
    source: Literal["config_service"] = "config_service"
    startup_config_source: Literal["runtime_config", "checked_in_defaults"]
    persisted_config_source: Literal["runtime_config", "checked_in_defaults"]
    persisted_config_digest: str
    startup_snapshot_timestamp: float
    startup_snapshot_immutable: bool = True
    system_restart_policy: Literal["local_only", "lab_admin_browser", "authenticated_admin_https"]
    restart_required: bool
    pending_change_count: int
    pending_changes: List[APIConfigRuntimePendingChange] = Field(default_factory=list)
    source_generation: APIConfigSourceGenerationStatus = Field(
        default_factory=lambda: APIConfigSourceGenerationStatus(
            message="Loaded configuration definitions match the current source."
        )
    )
    restart_action: APIConfigRestartActionStatus
    claim_boundary: str = CONFIG_RUNTIME_STATUS_CLAIM_BOUNDARY
    timestamp: float


class APINativeSafetyContext(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    instance_id: str = Field(min_length=1)
    runtime_id: str = Field(min_length=1)
    state_generation: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_active: bool


class APIActionRequest(BaseModel):
    """Typed request envelope for operator or validation control actions."""

    source: str = Field(default="operator", min_length=1, max_length=120)
    reason: str = Field(default="operator_request", min_length=1, max_length=240)
    dry_run: bool = False
    confirm: bool = False
    idempotency_key: Optional[str] = Field(default=None, min_length=1, max_length=160)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    native_context: Optional[APINativeTargetContext] = None
    native_safety_context: Optional[APINativeSafetyContext] = None

    class Config:
        extra = "forbid"


class APIConfigEditorPendingChange(BaseModel):
    path: str
    reload_tier: Literal["immediate", "follower_restart", "tracker_restart", "system_restart"]


class APIConfigEditorSnapshot(BaseModel):
    revision: str
    config: dict[str, Any]
    writable: bool
    pending_changes: list[APIConfigEditorPendingChange]


class APIConfigEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    path: list[str] = Field(min_length=1, max_length=16)
    value: JsonValue = None
    unset: bool = False


class APIConfigSaveRequest(APIActionRequest):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    edits: list[APIConfigEdit] = Field(default_factory=list, max_length=1500)
    backup_id: str | None = Field(default=None, min_length=1, max_length=128)
    import_values: dict[str, JsonValue] | None = None
    excluded_paths: list[list[str]] = Field(default_factory=list, max_length=1500)
    preview_token: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_input(self):
        sources = (bool(self.edits), self.backup_id is not None, self.import_values is not None)
        if sum(sources) != 1:
            raise ValueError("Supply edits, a YAML mapping, or a backup to restore")
        if self.excluded_paths and self.import_values is None:
            raise ValueError("Only imports support excluded paths")
        if not self.dry_run and not (self.confirm and self.preview_token and self.idempotency_key):
            raise ValueError("Review changes before confirming a save")
        return self


class APINativeRestartContext(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    instance_id: str = Field(min_length=1)
    runtime_id: str = Field(min_length=1)
    config_generation: str = Field(pattern=r"^[0-9a-f]{64}$")


class APISystemRestartRequest(APIActionRequest):
    restart_context: Optional[APINativeRestartContext] = None


class APINativeFollowStartRequest(APIActionRequest):
    native_context: APINativeTargetContext
    start_attempt_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    profile_mode: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    profile_generation: str = Field(pattern=r"^[0-9a-f]{64}$")


class APINativeFollowStopRequest(APIActionRequest):
    instance_id: str = Field(min_length=1)
    runtime_id: str = Field(min_length=1)
    follow_session_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    aircraft_uid: str = Field(min_length=1)


class APINativeFollowerSelectRequest(APIActionRequest):
    native_context: APINativeTargetContext
    profile_mode: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    profile_generation: str = Field(pattern=r"^[0-9a-f]{64}$")


class APIFollowingControlRequest(APIActionRequest):
    instance_id: str = Field(min_length=1)
    runtime_id: str = Field(min_length=1)
    follow_session_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    aircraft_uid: Optional[str] = None
    connection_generation: Optional[str] = None
    control_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    value: Optional[float] = Field(..., strict=True, allow_inf_nan=False, ge=0)
    expected_revision: int = Field(strict=True, ge=0)
    guidance_generation: Optional[int] = Field(default=None, strict=True, ge=0)


class APINativeConfigChange(BaseModel):
    path: str
    reload_tier: Literal["immediate", "follower_restart", "tracker_restart", "system_restart"]


class APINativeConfigApplyCapability(BaseModel):
    available: bool
    reason: Optional[str] = None
    reload_tier: Optional[Literal["immediate", "follower_restart", "tracker_restart", "system_restart"]] = None


class APINativeOSDState(BaseModel):
    available: bool
    can_set: bool
    saved_enabled: Optional[bool] = None
    running_enabled: Optional[bool] = None
    unavailable_reason: Optional[str] = None
    scope: Literal["backend_overlay"] = "backend_overlay"


class APINativeConfigSnapshot(BaseModel):
    schema_version: Literal[1] = 1
    source: Literal["native_config_state"] = "native_config_state"
    instance_id: str
    runtime_id: str
    config_generation: str = Field(pattern=r"^[0-9a-f]{64}$")
    pending: bool
    pending_changes: list[APINativeConfigChange] = Field(max_length=256)
    osd: APINativeOSDState
    apply: APINativeConfigApplyCapability
    system_restart: APINativeConfigApplyCapability


class APINativeConfigRequest(APIActionRequest):
    instance_id: str = Field(min_length=1)
    runtime_id: str = Field(min_length=1)
    config_generation: str = Field(pattern=r"^[0-9a-f]{64}$")
    native_context: None = None


class APINativeOSDSetRequest(APINativeConfigRequest):
    enabled: bool = Field(strict=True)


class APINativeConfigApplyRequest(APINativeConfigRequest):
    reload_tier: Literal["immediate", "tracker_restart", "system_restart"]


class APINativeModelSelectRequest(APIActionRequest):
    native_context: APINativeTargetContext
    model_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    model_generation: str = Field(pattern=r"^[0-9a-f]{64}$")
    device: Literal["auto"] = "auto"


class APIGimbalMotionPreset(BaseModel):
    name: str
    label: str
    speed_deg_s: int
    duration_ms: int


class APIGimbalMotionSettings(BaseModel):
    min_speed_deg_s: int
    max_speed_deg_s: int
    min_duration_ms: int
    max_duration_ms: int
    default_speed_deg_s: int
    default_duration_ms: int
    presets: List[APIGimbalMotionPreset]


class APICameraGuard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera_id: str = Field(min_length=1, max_length=128)
    camera_generation: str = Field(min_length=1, max_length=128)
    source_epoch: Optional[str] = None


class APICameraContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    guard: APICameraGuard
    client_id: str = Field(min_length=1, max_length=128)


class APICameraManualIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    axis: Literal["pan", "tilt", "roll", "zoom"]
    value: float = Field(ge=-1, le=1, allow_inf_nan=False)


class APICameraManualState(BaseModel):
    gesture_id: Optional[str] = None
    sequence: int = -1
    state: Literal["idle", "preparing", "moving", "stopped", "expired", "failed"] = "idle"
    reason: Optional[str] = None
    renew_interval_ms: int = 100
    lease_timeout_ms: int = 350
    accepted_at_monotonic: Optional[float] = None
    dispatched_at_monotonic: Optional[float] = None
    stopped_at_monotonic: Optional[float] = None


class APICameraTelemetry(BaseModel):
    angles_deg: Optional[Dict[str, float]] = None
    angles_age_ms: Optional[float] = None
    angles_fresh: bool = False
    angles_max_age_ms: float = 2000
    coordinate_system: Optional[str] = None
    zoom: Optional[float] = None
    zoom_available: bool = False


class APICameraTransitionView(BaseModel):
    state: Literal["waiting", "unavailable", "pending", "sent", "skipped", "unconfirmed"]
    phase: Optional[Literal["multicopter", "fixed_wing"]] = None
    reason: Optional[str] = None


class APIGimbalControlStatus(BaseModel):
    """Optional external-camera controls and currently observed camera state."""

    instance_id: Optional[str] = None
    runtime_id: Optional[str] = None
    provider_id: Optional[str] = None
    camera_id: Optional[str] = None
    camera_generation: Optional[str] = None
    source_epoch: Optional[str] = None
    guard: Optional[APICameraGuard] = None
    target_engine: Literal["local", "camera"] = "local"
    selection_modes: List[APICameraSelectionMode] = Field(default_factory=list)
    motion_active: bool = False
    enabled: bool
    available: bool
    connected: bool
    tracking_state: str
    following_active: bool
    selection_mode: Literal["classic", "smart"] = Field(
        default="classic", description="Provider selection intent, not raw camera TRC mode."
    )
    capabilities: List[str] = Field(default_factory=list)
    motion_settings: Optional[APIGimbalMotionSettings] = None
    manual: Optional[APICameraManualState] = None
    telemetry: Optional[APICameraTelemetry] = None
    transition_view: Optional[APICameraTransitionView] = None
    reason: Optional[str] = None


class APIGimbalControlRequest(APIActionRequest):
    """One bounded camera command; selection uses displayed-image fractions."""

    camera_context: Optional[APICameraContext] = None

    operation: Literal["select", "cancel", "pan", "tilt", "roll", "zoom", "home", "stop", "set_mode", "manual_begin", "manual_update"]
    gesture_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    sequence: Optional[int] = Field(default=None, strict=True, ge=0, le=2147483647)
    intent: Optional[APICameraManualIntent] = None
    x: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    y: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    width: Optional[float] = Field(default=None, gt=0, le=1, allow_inf_nan=False,
                                  description="Optional Classic rectangle width; x/y are its center, in displayed-image fractions.")
    height: Optional[float] = Field(default=None, gt=0, le=1, allow_inf_nan=False)
    direction: Optional[Literal[-1, 1]] = None
    selection_mode: Optional[Literal["classic", "smart"]] = None
    speed_deg_s: Optional[int] = Field(default=None, strict=True, ge=1, le=99)
    duration_ms: Optional[int] = Field(default=None, strict=True, ge=50, le=1000)

    @model_validator(mode="after")
    def validate_operation_fields(self):
        operation = self.operation
        if self.camera_context is not None and self.native_context is not None:
            raise ValueError("Use camera_context for movement or native_context for target selection")
        if self.camera_context is not None and operation in {"select", "cancel", "set_mode"}:
            raise ValueError("Target actions require the retained-frame target context")
        if operation in {"manual_begin", "manual_update"}:
            if self.camera_context is None or self.gesture_id is None or self.sequence is None or self.intent is None:
                raise ValueError("Manual control requires camera_context, gesture_id, sequence and intent")
            if operation == "manual_begin" and self.sequence != 0:
                raise ValueError("Manual begin requires sequence zero")
            if operation == "manual_update" and self.sequence == 0:
                raise ValueError("Manual update requires a positive sequence")
            if any(getattr(self, field) is not None for field in
                   ("x", "y", "direction", "width", "height", "selection_mode", "speed_deg_s", "duration_ms")):
                raise ValueError("Manual intent cannot be mixed with step or selection fields")
            return self
        if self.intent is not None or (operation != "stop" and (self.gesture_id is not None or self.sequence is not None)):
            raise ValueError("Gesture fields are only accepted for manual controls and stop")
        if operation == "stop" and ((self.gesture_id is None) != (self.sequence is None)):
            raise ValueError("Scoped Stop requires both gesture_id and sequence")
        x, y, direction = self.x, self.y, self.direction
        if {"speed_deg_s", "duration_ms"} & self.model_fields_set:
            if operation not in {"pan", "tilt", "roll"}:
                raise ValueError("Movement settings are only accepted for pan, tilt and roll")
            if any(getattr(self, field) is None for field in ("speed_deg_s", "duration_ms")
                   if field in self.model_fields_set):
                raise ValueError("Omit movement settings to use defaults; null is not accepted")
        if operation != "select" and {"width", "height"} & self.model_fields_set:
            raise ValueError("width and height are only accepted for select")
        if operation == "select" and {"width", "height"} & self.model_fields_set:
            if self.width is None or self.height is None:
                raise ValueError("Rectangle selection requires both width and height")
            if x is not None and y is not None and (
                self.width / 2 > min(x, 1-x) + 1e-12
                or self.height / 2 > min(y, 1-y) + 1e-12
            ):
                raise ValueError("Selection rectangle must be inside the displayed image")
        if operation == "set_mode":
            if self.selection_mode is None or any(value is not None for value in (x, y, direction)):
                raise ValueError("set_mode requires selection_mode only")
            return self
        if "selection_mode" in self.model_fields_set:
            raise ValueError("selection_mode is only accepted for set_mode")
        if operation == "select":
            if x is None or y is None or direction is not None:
                raise ValueError("select requires x and y, and forbids direction")
        elif operation in {"pan", "tilt", "roll", "zoom"}:
            if direction is None or x is not None or y is not None:
                raise ValueError("pan, tilt, roll and zoom require direction only")
        elif x is not None or y is not None or direction is not None:
            raise ValueError("cancel, home and stop take no coordinates or direction")
        return self


class SITLManagedLifecycleRequest(APIActionRequest):
    """Explicit acknowledgement required for a managed SIH process mutation."""

    no_real_aircraft_confirmed: bool = False


class APICircuitBreakerSetRequest(APIActionRequest):
    """Explicit durable circuit-breaker state mutation."""

    enabled: bool


class APINativeSafetySnapshot(BaseModel):
    schema_version: Literal[1] = 1
    source: Literal["native_safety_status"] = "native_safety_status"
    instance_id: str
    runtime_id: str
    state_generation: str
    available: bool
    active: Optional[bool] = None
    persisted_active: Optional[bool] = None
    follower_test: bool
    following_active: bool
    can_set: bool
    reason_code: Optional[str] = None


class APITrackingBoundingBox(BaseModel):
    """Bounding box for typed manual tracking-start actions.

    Coordinate units are explicit. Existing clients that omit the field are
    interpreted as normalized; pixel clients must declare ``pixels``.
    """

    coordinate_space: Literal["normalized", "pixels"] = "normalized"
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    width: float = Field(allow_inf_nan=False)
    height: float = Field(allow_inf_nan=False)

    class Config:
        extra = "forbid"


class APITrackingStartRequest(APIActionRequest):
    """Typed manual tracking-start action request."""

    bbox: Optional[APITrackingBoundingBox] = None
    point: Optional["APITrackingClickPosition"] = None

    @model_validator(mode="after")
    def one_selection(self):
        if (self.bbox is None) == (self.point is None):
            raise ValueError("Supply exactly one bbox or point")
        if self.point is not None and self.native_context is None:
            raise ValueError("Point selection requires displayed-frame native_context")
        return self


class APITrackingClickPosition(BaseModel):
    """Click position for typed smart-tracker selection actions.

    Coordinate units are explicit. Existing clients that omit the field are
    interpreted as normalized; pixel clients must declare ``pixels``.
    """

    coordinate_space: Literal["normalized", "pixels"] = "normalized"
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)

    class Config:
        extra = "forbid"


class APITrackingSmartClickRequest(APIActionRequest):
    """Typed smart-tracker click-selection action request."""

    click: APITrackingClickPosition


class APITrackingModeRequest(APIActionRequest):
    enabled: Optional[bool] = Field(default=None, strict=True)

    @model_validator(mode="after")
    def explicit_native_mode(self):
        if self.native_context is not None and self.enabled is None:
            raise ValueError("Native mode changes require explicit enabled state")
        return self


class APITrackerSwitchRequest(APIActionRequest):
    """Typed tracker-selection action request."""

    tracker_type: str = Field(min_length=1, max_length=120)
    persist: bool = False
    restore_engine_selection: bool = False

    @model_validator(mode="after")
    def validate_engine_restoration(self):
        if self.restore_engine_selection and self.native_context is None:
            raise ValueError("Engine restoration requires native context")
        return self

    class Config:
        extra = "forbid"


class APIActionAuditEvent(BaseModel):
    """Audit event embedded in typed action resources."""

    event_id: str
    event_type: str
    timestamp: float
    source: str
    reason: str
    actor: Optional[Dict[str, str]] = None


class APIActionResponse(BaseModel):
    """Tracked action resource for typed /api/v1 control mutations."""

    action_id: str
    action_type: Literal[
        "native_follow_start",
        "native_follow_stop",
        "native_follower_select",
        "following_control_set",
        "model_select",
        "osd_set",
        "config_apply",
        "config_save",
        "gimbal_control",
        "circuit_breaker_set",
        "offboard_start",
        "offboard_stop",
        "operator_abort",
        "segmentation_toggle",
        "smart_click",
        "smart_mode_toggle",
        "managed_sih_start",
        "managed_sih_stop",
        "system_restart",
        "tracker_restart",
        "tracker_switch",
        "tracking_redetect",
        "tracking_start",
        "tracking_stop",
    ]
    status: Literal["validated", "success", "failure"]
    accepted: bool
    executed: bool
    dry_run: bool
    confirmed: bool
    idempotency_key: Optional[str] = None
    idempotent_replay: bool = False
    source: str
    reason: str
    following_active_before: Optional[bool] = None
    following_active_after: Optional[bool] = None
    result: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    claim_boundary: str
    audit_event: APIActionAuditEvent
    timestamp: float


class APIConfigReviewChange(BaseModel):
    path: list[str]
    old_value: Any = None
    new_value: Any = None
    kind: Literal["added", "removed", "changed"]
    reload_tier: Literal["immediate", "follower_restart", "tracker_restart", "system_restart"]


class APIConfigSaveResult(BaseModel):
    revision: str
    preview_token: str | None = None
    backup_id: str | None = None
    changes: list[APIConfigReviewChange]


class APIConfigSaveResponse(APIActionResponse):
    result: APIConfigSaveResult


class APITelemetryTransportHealth(BaseModel):
    """MAVLink2REST request/transport health for typed API consumers."""

    state: Optional[str] = None
    latest_request_ok: bool = False
    latest_request_result: Literal["not_attempted", "success", "failure"] = (
        "not_attempted"
    )
    latest_request_age_s: Optional[float] = None
    last_error: Optional[str] = None
    error_count: int = 0
    validation_timeout_active: bool = False
    request_timeout_s: Optional[float] = None
    request_retries: Optional[int] = None
    endpoint: Optional[str] = None


class APITelemetryRequestFreshness(BaseModel):
    """Freshness of the last successful MAVLink2REST sample."""

    fresh: bool = False
    last_success_age_s: Optional[float] = None
    stale_timeout_s: Optional[float] = None
    last_success_monotonic_available: bool = False


class APITelemetryPayloadHealth(BaseModel):
    """Availability of parsed telemetry payload cached by PixEagle."""

    has_payload: bool = False
    sample_count: int = 0
    available_keys: List[str] = Field(default_factory=list)
    flight_mode: Optional[Any] = None
    arm_status: Optional[Any] = None
    fresh: bool = False
    payload_age_s: Optional[float] = None


class APITelemetryHealthResponse(BaseModel):
    """Typed MAVLink telemetry health for API/MCP/dashboard consumers."""

    schema_version: int = 1
    source: Literal["mavlink2rest"] = "mavlink2rest"
    enabled: bool
    status: Literal[
        "disabled",
        "healthy",
        "degraded",
        "stale",
        "error",
        "connecting",
        "disconnected",
    ]
    consumer_guidance: Literal[
        "disabled",
        "usable",
        "degraded_latest_request_failed",
        "stale",
        "unavailable",
        "connecting",
    ]
    transport: APITelemetryTransportHealth
    request_freshness: APITelemetryRequestFreshness
    payload: APITelemetryPayloadHealth
    claim_boundary: str = MAVLINK_TELEMETRY_CLAIM_BOUNDARY
    timestamp: float


class APIStreamingTransportHealth(BaseModel):
    """Process-local health for one PixEagle media transport."""

    name: Literal[
        "http_mjpeg",
        "websocket_jpeg",
        "webrtc_signaling",
        "gstreamer_udp_h264",
    ]
    enabled: bool = True
    status: Literal["disabled", "idle", "active", "saturated", "unavailable"]
    endpoint: Optional[str] = None
    route_registered: bool = True
    active_connections: int = 0
    max_connections: Optional[int] = None
    cleanup_pending: bool = False
    last_error: Optional[str] = None
    details: Dict[str, Any] = Field(default_factory=dict)


class APIStreamingFrameHealth(BaseModel):
    """Frame-publisher freshness and stream output counters."""

    source_available: bool = False
    preferred_source: Literal["osd", "raw"]
    latest_frame_id: Optional[int] = None
    latest_frame_age_s: Optional[float] = None
    latest_frame_stale: bool = False
    stale_timeout_s: float
    latest_frame_is_osd: Optional[bool] = None
    publisher_client_count: int = 0
    frames_sent: int = 0
    frames_dropped: int = 0
    drop_ratio: float = 0.0
    total_bandwidth_mb: float = 0.0
    cache_size: int = 0


class APIStreamingSecurityBoundary(BaseModel):
    """Media route exposure/auth posture without exposing credential material."""

    exposure_mode: Optional[str] = None
    bind_host: Optional[str] = None
    auth_mode: Optional[str] = None
    required_scope: str = "media:read"
    websocket_origin_check: bool = True
    query_string_tokens_allowed: bool = False


class APIStreamingConfigSummary(BaseModel):
    """Runtime streaming config values relevant to clients and diagnostics."""

    streaming_enabled: bool = True
    stream_fps: int
    stream_width: int
    stream_height: int
    stream_quality: int
    processed_osd: bool
    adaptive_quality_enabled: bool
    default_protocol: str
    pipeline_mode: str


class APIStreamingClientTransports(BaseModel):
    """Browser transports available in this running backend process."""

    webrtc: bool = True
    websocket: bool = True
    http_mjpeg: bool = True


class APIStreamingNativeWebRTC(BaseModel):
    """Native-client WebRTC capability with an explicit selection-safety gate."""

    available: bool = False
    provider: Literal["none", "aiortc", "gstreamer"] = "none"
    frame_association: Literal["verified", "unavailable", "unknown"] = "unavailable"
    runtime_ready: bool = False
    missing_components: List[str] = Field(default_factory=list)
    signaling_path: Literal["/ws/webrtc_signaling"] = "/ws/webrtc_signaling"
    fallback: Literal["websocket_jpeg"] = "websocket_jpeg"
    reason: Optional[str] = None


class APIStreamingClientIceServer(BaseModel):
    """ICE server record consumed by an authorized browser peer."""

    urls: str
    username: Optional[str] = None
    credential: Optional[str] = None


class APIStreamingClientConfigResponse(BaseModel):
    """Runtime browser media configuration from the backend source of truth."""

    schema_version: int = 1
    source: Literal["streaming_client_config"] = "streaming_client_config"
    streaming_enabled: bool = True
    default_protocol: Literal["auto", "webrtc", "websocket", "http"] = "auto"
    target_fps: int = Field(ge=1, le=60)
    transports: APIStreamingClientTransports
    native_webrtc: APIStreamingNativeWebRTC = Field(default_factory=APIStreamingNativeWebRTC)
    ice_servers: List[APIStreamingClientIceServer] = Field(default_factory=list)
    claim_boundary: str = STREAMING_MEDIA_CLAIM_BOUNDARY
    timestamp: float


StreamingClientConfigResponse = APIStreamingClientConfigResponse | CameraJpegClientConfig


class APIStreamingMediaHealthResponse(BaseModel):
    """Typed media transport health for API/MCP/dashboard consumers."""

    schema_version: int = 1
    source: Literal["streaming_media"] = "streaming_media"
    status: Literal["idle", "active", "degraded", "unavailable"]
    consumer_guidance: Literal[
        "idle",
        "serving_media",
        "operator_attention",
        "unavailable",
    ]
    transports: List[APIStreamingTransportHealth] = Field(default_factory=list)
    frames: APIStreamingFrameHealth
    security: APIStreamingSecurityBoundary
    config: APIStreamingConfigSummary
    quality_engine: Dict[str, Any] = Field(default_factory=dict)
    health_issues: List[str] = Field(default_factory=list)
    claim_boundary: str = STREAMING_MEDIA_CLAIM_BOUNDARY
    timestamp: float


class APIRuntimeModesStatus(BaseModel):
    """Current PixEagle operator-mode flags."""

    smart_mode_active: bool = False
    tracking_started: bool = False
    segmentation_active: bool = False
    following_active: bool = False


class APIRuntimeSubsystemStatus(BaseModel):
    """Local subsystem snapshots exposed without expanding flight claims."""

    video_status: str = "unknown"
    offboard_commander: Optional[Dict[str, Any]] = None
    offboard_commander_failure: Optional[Any] = None
    px4_connection: Optional[Dict[str, Any]] = None
    mavlink_telemetry: Optional[Dict[str, Any]] = None
    smart_tracker_runtime: Optional[Dict[str, Any]] = None
    segmentation_capability: Optional[Dict[str, Any]] = None
    startup: Optional[Dict[str, Any]] = None


class APIRuntimeStatusResponse(BaseModel):
    """Typed PixEagle runtime status for API/MCP/dashboard consumers."""

    schema_version: int = 1
    source: Literal["pixeagle_runtime"] = "pixeagle_runtime"
    status: Literal["idle", "active", "degraded", "unavailable"]
    consumer_guidance: Literal[
        "idle",
        "vision_active",
        "following_active",
        "operator_attention",
        "unavailable",
    ]
    modes: APIRuntimeModesStatus
    subsystems: APIRuntimeSubsystemStatus
    reason: Optional[str] = None
    claim_boundary: str = RUNTIME_STATUS_CLAIM_BOUNDARY
    timestamp: float


class APIFollowingProfileStatus(BaseModel):
    """Follower profile identity without exposing legacy telemetry internals."""

    configured_mode: Optional[str] = None
    current_mode: Optional[str] = None
    profile_valid: bool = False
    display_name: Optional[str] = None
    control_type: Optional[str] = None
    available_fields: List[str] = Field(default_factory=list)
    manager_type: Optional[str] = None
    follower_type: Optional[str] = None
    follower_instance_present: bool = False


class APICommandPreviewReadiness(BaseModel):
    """Explicit tracker-to-intent preview state; never a PX4 authorization."""

    execution_mode: Literal["PX4", "COMMAND_PREVIEW"] = "PX4"
    configured: bool = False
    ready: bool = False
    usable_for_command_preview: bool = False
    autonomous_following_authorized: bool = False
    commands_sent_to_px4: bool = False
    tracker_requires_video: bool = True
    operational_limits_enforced: bool = False
    target_freshness_required: bool = True
    finite_validation_required: bool = True
    warnings: List[str] = Field(default_factory=list)
    reason: Optional[str] = None
    reason_code: Optional[str] = None
    circuit_breaker: Optional[Dict[str, Any]] = None
    video_frame_status: Dict[str, Any] = Field(default_factory=dict)


class APIFollowingCommandPublicationStatus(BaseModel):
    """Process-local command publication state for following consumers."""

    source: Literal["offboard_commander", "command_preview"] = "offboard_commander"
    execution_mode: Literal["PX4", "COMMAND_PREVIEW"] = "PX4"
    exists: bool = False
    running: Optional[bool] = None
    task_active: Optional[bool] = None
    health_state: Optional[str] = None
    command_publication_source: Optional[str] = None
    sends_mavsdk_commands: Optional[bool] = None
    dynamic_command_contract: bool = False
    observed_native_publications: Optional[int] = Field(default=None, ge=0)
    commands_sent_to_px4: bool = False
    last_intent_fresh: Optional[bool] = None
    failsafe_defaults_active: Optional[bool] = None
    successful_publishes: Optional[int] = None
    failed_publishes: Optional[int] = None
    consecutive_failures: Optional[int] = None
    local_successful_publish_observed: bool = False
    offboard_commander: Optional[Dict[str, Any]] = None


class APIFollowingStatusResponse(BaseModel):
    """Typed following status for API/MCP/dashboard consumers."""

    schema_version: int = 1
    source: Literal["following_runtime"] = "following_runtime"
    status: Literal["inactive", "active", "degraded", "unavailable"]
    consumer_guidance: Literal[
        "inactive",
        "following_active",
        "operator_attention",
        "unavailable",
    ]
    following_active: bool
    execution_mode: Literal["PX4", "COMMAND_PREVIEW"] = "PX4"
    commands_sent_to_px4: bool = False
    profile: APIFollowingProfileStatus
    command_preview: APICommandPreviewReadiness = Field(
        default_factory=APICommandPreviewReadiness
    )
    command_publication: APIFollowingCommandPublicationStatus
    health_issues: List[str] = Field(default_factory=list)
    reason: Optional[str] = None
    claim_boundary: str = FOLLOWING_STATUS_CLAIM_BOUNDARY
    timestamp: float


class APITargetContinuityHandoffRequest(BaseModel):
    """One idempotent request to transfer command authority away from following."""

    action: Literal["hold"]
    request_id: str
    reason_code: str


class APITargetContinuityHandoffResult(BaseModel):
    """Process-local observation of the most recent authority handoff attempt."""

    success: bool
    detail: str
    recorded_at_monotonic_s: float
    request_id: Optional[str] = None


class APITargetContinuityStatus(BaseModel):
    """Shared target-evidence command-authority state for the active session."""

    schema_version: int = 1
    source: Literal["target_continuity_supervisor"] = "target_continuity_supervisor"
    authority_state: Literal[
        "INACTIVE",
        "ACTIVE",
        "COASTING",
        "REACQUIRING",
        "HANDOFF_PENDING",
    ]
    policy_mode: Literal["immediate_handoff", "bounded_decay", "bounded_flight"]
    effective_policy: Optional[Dict[str, Any]] = None
    configuration_origin: Optional[str] = None
    distance_budget_applies: Optional[bool] = None
    pursuit_paused: bool = False
    target_transition_pending: bool = False
    transition_phase: Optional[Literal["none", "loss", "retarget"]] = None
    effective_command_fields: Optional[Dict[str, float]] = None
    terminal_action: Literal["hold"]
    session_epoch: int
    episode_id: int
    authority_fraction: float
    loss_elapsed_s: float
    coast_distance_m: float
    reason_code: str
    handoff_pending: bool
    handoff_request: Optional[APITargetContinuityHandoffRequest] = None
    last_handoff_result: Optional[APITargetContinuityHandoffResult] = None
    claim_boundary: str


class APIFollowingTelemetryResponse(BaseModel):
    """Typed follower telemetry/setpoint snapshot for API/MCP/dashboard consumers."""

    schema_version: int = 2
    source: Literal["following_telemetry"] = "following_telemetry"
    status: Literal["inactive", "active", "degraded", "unavailable"]
    consumer_guidance: Literal[
        "inactive",
        "following_active",
        "operator_attention",
        "unavailable",
    ]
    following_active: bool
    execution_mode: Literal["PX4", "COMMAND_PREVIEW"] = "PX4"
    commands_sent_to_px4: bool = False
    profile: APIFollowingProfileStatus
    command_preview: APICommandPreviewReadiness = Field(
        default_factory=APICommandPreviewReadiness
    )
    fields: Dict[str, Any] = Field(default_factory=dict)
    field_source: Literal[
        "active_follower",
        "command_publication",
        "legacy_telemetry",
        "schema_profile",
        "unavailable",
    ] = "unavailable"
    last_command_intent: Optional[Dict[str, Any]] = None
    continuity: Optional[APITargetContinuityStatus] = None
    safety_systems: Optional[Dict[str, Any]] = None
    performance: Optional[Dict[str, Any]] = None
    circuit_breaker: Optional[Dict[str, Any]] = None
    circuit_breaker_active: Optional[bool] = None
    command_publication: APIFollowingCommandPublicationStatus
    flight_mode: Optional[Any] = None
    flight_mode_text: Optional[str] = None
    is_offboard: Optional[bool] = None
    telemetry_enabled: bool = True
    legacy_payload_keys: List[str] = Field(default_factory=list)
    health_issues: List[str] = Field(default_factory=list)
    reason: Optional[str] = None
    claim_boundary: str = FOLLOWING_TELEMETRY_CLAIM_BOUNDARY
    timestamp: float


class APITrackingFollowingReadiness(BaseModel):
    """Canonical autonomous-following readiness derived from tracker and frame state."""

    usable_for_following: bool
    reason: Optional[str] = None
    tracker_requires_video: bool = True
    video_frame_status: Dict[str, Any] = Field(default_factory=dict)


class APITrackingRuntimeStatusResponse(BaseModel):
    """Typed tracker runtime status for API/MCP/dashboard consumers."""

    schema_version: int = 1
    source: Literal["tracker_runtime"] = "tracker_runtime"
    status: Literal[
        "no_output",
        "visible_output",
        "active_usable",
        "not_usable",
        "stale_output",
        "unavailable",
    ]
    consumer_guidance: Literal[
        "no_output",
        "diagnostic_only",
        "usable",
        "not_usable",
        "stale",
        "unavailable",
    ]
    has_output: bool
    active_tracking: bool
    usable_for_following: bool
    data_is_stale: bool
    reason: Optional[str] = None
    configured_tracker: Optional[str] = None
    active_tracker: Optional[str] = None
    tracker_id: Optional[str] = None
    tracker_type: Optional[str] = None
    data_type: Optional[str] = None
    provider: Optional[str] = None
    protocol: Optional[str] = None
    connection_status: Optional[str] = None
    tracking_status: Optional[str] = None
    target_count: int = 0
    selected_target_id: Optional[Any] = None
    output_fields: List[str] = Field(default_factory=list)
    smart_mode_active: bool = False
    following_active: bool = False
    following_readiness: APITrackingFollowingReadiness = Field(
        default_factory=lambda: APITrackingFollowingReadiness(
            usable_for_following=False,
            reason="Following readiness was not evaluated for this embedded snapshot",
        )
    )
    claim_boundary: str = TRACKER_RUNTIME_CLAIM_BOUNDARY
    timestamp: float


class APITrackingCatalogEntry(BaseModel):
    """One tracker catalog entry exposed by the typed tracker catalog route."""

    name: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    short_description: Optional[str] = None
    request_tracker_type: Optional[str] = None
    target_engine: Literal["local", "camera"] = "local"
    factory_key: Optional[str] = None
    data_type: Optional[str] = None
    smart_mode: bool = False
    available: bool = True
    unavailable_reason: Optional[str] = None
    source: Literal["schema_manager", "builtin_compatibility"]
    supported_schemas: List[str] = Field(default_factory=list)
    capabilities: List[Any] = Field(default_factory=list)
    performance: Dict[str, Any] = Field(default_factory=dict)
    suitable_for: List[str] = Field(default_factory=list)
    icon: Optional[str] = None
    performance_category: Optional[str] = None


class APITrackingCatalogResponse(BaseModel):
    """Typed tracker catalog/configuration metadata for dashboard/API consumers."""

    schema_version: int = 1
    source: Literal["tracking_catalog"] = "tracking_catalog"
    status: Literal["available", "degraded", "unavailable"]
    consumer_guidance: Literal[
        "selectable",
        "operator_attention",
        "schema_manager_unavailable",
    ]
    configured_tracker: Optional[str] = None
    active_tracker: Optional[str] = None
    smart_mode_active: bool = False
    tracking_started: bool = False
    tracking_active: bool = False
    ui_trackers: List[APITrackingCatalogEntry] = Field(default_factory=list)
    tracker_types: Dict[str, APITrackingCatalogEntry] = Field(default_factory=dict)
    data_type_schemas: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    total_trackers: int = 0
    runtime_status: APITrackingRuntimeStatusResponse
    health_issues: List[str] = Field(default_factory=list)
    claim_boundary: str = TRACKING_CATALOG_CLAIM_BOUNDARY
    timestamp: float


class APITrackingTelemetryResponse(BaseModel):
    """Typed tracker telemetry/geometry snapshot for dashboard/API/MCP consumers."""

    schema_version: int = 1
    source: Literal["tracking_telemetry"] = "tracking_telemetry"
    status: Literal[
        "no_output",
        "visible_output",
        "active_usable",
        "not_usable",
        "stale_output",
        "unavailable",
    ]
    consumer_guidance: Literal[
        "no_output",
        "diagnostic_only",
        "usable",
        "not_usable",
        "stale",
        "unavailable",
    ]
    has_output: bool
    active_tracking: bool
    tracking_active: bool = False
    tracker_started: bool = False
    usable_for_following: bool
    data_is_stale: bool
    center: Optional[List[float]] = None
    bounding_box: Optional[List[float]] = None
    fields: Dict[str, Any] = Field(default_factory=dict)
    tracker_data: Dict[str, Any] = Field(default_factory=dict)
    field_source: Literal[
        "tracker_output",
        "legacy_telemetry",
        "unavailable",
    ] = "unavailable"
    runtime_status: APITrackingRuntimeStatusResponse
    legacy_payload_keys: List[str] = Field(default_factory=list)
    reason: Optional[str] = None
    claim_boundary: str = TRACKING_TELEMETRY_CLAIM_BOUNDARY
    timestamp: float
    observed_at: float


ACTION_ERROR_RESPONSES = {
    status.HTTP_403_FORBIDDEN: {
        "model": APIErrorResponse,
        "description": "The action is outside its configured transport or principal policy.",
    },
    status.HTTP_404_NOT_FOUND: {
        "model": APIErrorResponse,
        "description": "Action resource was not found.",
    },
    status.HTTP_409_CONFLICT: {
        "model": APIErrorResponse,
        "description": "Action confirmation or state requirements were not met.",
    },
    status.HTTP_422_UNPROCESSABLE_ENTITY: {
        "model": APIErrorResponse,
        "description": "Invalid typed action request.",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": APIErrorResponse,
        "description": "A required state barrier, backup, or durable audit is unavailable.",
    },
}
ACTION_ROUTE_RESPONSES = {
    status.HTTP_200_OK: {
        "model": APIActionResponse,
        "description": "Dry-run validation result or idempotent action replay.",
    },
    **ACTION_ERROR_RESPONSES,
}
AUTH_ROUTE_RESPONSES = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": APIErrorResponse,
        "description": "Invalid credentials or missing session authentication.",
    },
    status.HTTP_403_FORBIDDEN: {
        "model": APIErrorResponse,
        "description": "Required scope, browser session, or CSRF proof was missing.",
    },
    status.HTTP_404_NOT_FOUND: {
        "model": APIErrorResponse,
        "description": "The requested browser-session user was not found.",
    },
    status.HTTP_409_CONFLICT: {
        "model": APIErrorResponse,
        "description": (
            "The account mutation conflicted with current state, confirmation, "
            "or final enabled-user/admin invariants."
        ),
    },
    status.HTTP_429_TOO_MANY_REQUESTS: {
        "model": APIErrorResponse,
        "description": (
            "Browser credential-attempt throttling or bounded password-hash "
            "capacity is active."
        ),
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": APIErrorResponse,
        "description": "Browser session authentication is not configured.",
    },
}
RUNTIME_STATUS_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "PixEagle runtime status could not be evaluated.",
    },
}
CONFIG_RUNTIME_STATUS_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Persisted configuration restart status could not be evaluated.",
    },
}
SYSTEM_ABOUT_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "PixEagle system/about metadata could not be evaluated.",
    },
}
FOLLOWING_STATUS_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Following status could not be evaluated.",
    },
}
FOLLOWING_TELEMETRY_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Following telemetry could not be evaluated.",
    },
}
TELEMETRY_HEALTH_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Telemetry health could not be evaluated.",
    },
}
STREAMING_MEDIA_HEALTH_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Streaming media health could not be evaluated.",
    },
}
STREAMING_CLIENT_CONFIG_ERROR_RESPONSES = {
    status.HTTP_409_CONFLICT: {
        "model": APIErrorResponse,
        "description": "The paired JPEG camera source is unavailable.",
    },
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Streaming browser client configuration could not be evaluated.",
    },
}
TRACKING_RUNTIME_STATUS_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Tracker runtime status could not be evaluated.",
    },
}
GIMBAL_CONTROL_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "External camera control status could not be evaluated.",
    },
}
TRACKING_CATALOG_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Tracker catalog could not be evaluated.",
    },
}
TRACKING_TELEMETRY_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Tracker telemetry could not be evaluated.",
    },
}
LOGS_ERROR_RESPONSES = {
    status.HTTP_429_TOO_MANY_REQUESTS: {
        "model": APIErrorResponse,
        "description": "Runtime log reporting rate limit was exceeded.",
    },
    status.HTTP_404_NOT_FOUND: {
        "model": APIErrorResponse,
        "description": "Runtime log session or component was not found.",
    },
    status.HTTP_422_UNPROCESSABLE_ENTITY: {
        "model": APIErrorResponse,
        "description": "Runtime log query parameters were invalid.",
    },
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "Runtime logs could not be evaluated.",
    },
}
LOGS_EXPORT_RESPONSES = {
    status.HTTP_200_OK: {
        "description": "Sanitized runtime log evidence bundle.",
        "content": {
            "application/gzip": {
                "schema": {
                    "type": "string",
                    "format": "binary",
                }
            }
        },
        "headers": {
            "X-PixEagle-Run-ID": {
                "schema": {"type": "string"},
                "description": "Runtime log session ID contained in the export.",
            },
            "X-PixEagle-Log-Export-Sha256": {
                "schema": {"type": "string"},
                "description": "SHA-256 digest of the generated tar.gz bundle.",
            },
            "X-PixEagle-Log-Export-Size": {
                "schema": {"type": "integer"},
                "description": "Generated bundle size in bytes.",
            },
            "X-PixEagle-Claim-Boundary": {
                "schema": {"type": "string"},
                "description": "Runtime evidence claim boundary for this bundle.",
            },
        },
    },
    **LOGS_ERROR_RESPONSES,
}


class SITLTrackerOutputInjection(BaseModel):
    """Validation-only tracker output stimulus for PX4/SITL scenarios."""

    injection_id: str = "sitl_tracker_output"
    source: str = "sitl_validation"
    dry_run: bool = False
    data_type: str = TrackerDataType.POSITION_2D.value
    timestamp: Optional[float] = None
    tracking_active: bool = True
    tracker_id: str = "sitl_validation"
    position_2d: Optional[Tuple[float, float]] = None
    position_3d: Optional[Tuple[float, float, float]] = None
    angular: Optional[Tuple[float, ...]] = None
    bbox: Optional[Tuple[int, int, int, int]] = None
    normalized_bbox: Optional[Tuple[float, float, float, float]] = None
    confidence: Optional[float] = None
    velocity: Optional[Tuple[float, float]] = None
    acceleration: Optional[Tuple[float, float]] = None
    target_id: Optional[int] = None
    targets: Optional[List[Dict[str, Any]]] = None
    quality_metrics: Dict[str, float] = Field(default_factory=dict)
    raw_data: Dict[str, Any] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    usable_for_following: Optional[bool] = None
    data_is_stale: Optional[bool] = None
    freshness_reason: Optional[str] = None
    has_output: Optional[bool] = None

    class Config:
        extra = "forbid"


class SITLTrackerInjectionSummary(BaseModel):
    source: str
    tracker_id: str
    data_type: str
    input_tracking_active: bool
    processed_tracking_active: Optional[bool] = None
    processed_usable_for_following: Optional[bool] = None
    processed_data_is_stale: Optional[bool] = None
    freshness_reason: Optional[str] = None
    has_output: Optional[bool] = None


class SITLCommandIntentSummary(BaseModel):
    profile_name: str
    control_type: str
    fields: Dict[str, float]
    source: str
    reason: Optional[str] = None
    created_at_monotonic_s: float
    created_at_utc: str


class SITLOffboardCommanderSummary(BaseModel):
    exists: bool
    running: Optional[bool] = None
    health_state: Optional[str] = None
    command_publication_source: Optional[str] = None
    command_failure_threshold: Optional[int] = None
    publish_count: Optional[int] = None
    last_intent_fresh: Optional[bool] = None
    failsafe_defaults_active: Optional[bool] = None
    successful_publishes: Optional[int] = None
    failed_publishes: Optional[int] = None
    consecutive_failures: Optional[int] = None
    rejected_intents: Optional[int] = None
    last_publish_success: Optional[bool] = None
    last_publish_reason: Optional[str] = None
    last_error: Optional[str] = None
    failure_policy_triggered: Optional[bool] = None
    failure_policy_reason: Optional[str] = None
    failure_policy_trigger_count: Optional[int] = None
    failure_action: Optional[str] = None


class SITLTrackerInjectionResponse(BaseModel):
    """Response from a validation-only tracker output injection."""

    status: str
    accepted: bool
    dispatch_accepted: bool = False
    reason: Optional[str] = None
    following_active: bool
    injection: SITLTrackerInjectionSummary
    command_intent: Optional[SITLCommandIntentSummary] = None
    offboard_commander: Optional[SITLOffboardCommanderSummary] = None
    continuity: Optional[APITargetContinuityStatus] = None
    timestamp: float


class SITLVideoStallInjection(BaseModel):
    """Validation-only video/frame stall stimulus for PX4/SITL scenarios."""

    injection_id: str = "sitl_video_stall"
    source: str = "sitl_validation"
    dry_run: bool = False
    frame_source: str = "sitl_validation"
    frame_status: str = "unavailable"
    usable_for_following: bool = False
    reason: str = "sitl_video_stall"
    timestamp: Optional[float] = None
    consecutive_failures: Optional[int] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        extra = "forbid"


class SITLFrameStatusSummary(BaseModel):
    """Stable frame-status evidence returned by video-stall validation routes."""

    source: str
    status: str
    usable_for_following: bool
    reason: str
    timestamp: float
    sitl_injection: bool = True
    sitl_injection_id: Optional[str] = None
    consecutive_failures: Optional[int] = None
    metadata: Optional[Dict[str, Any]] = None


class SITLVideoStallSummary(BaseModel):
    source: str
    tracker_requires_video: bool
    frame_status: SITLFrameStatusSummary


class SITLVideoStallResponse(BaseModel):
    """Response from a validation-only video stall injection."""

    status: str
    accepted: bool
    dispatch_accepted: bool = False
    reason: Optional[str] = None
    following_active: bool
    injection: SITLVideoStallSummary
    command_intent: Optional[SITLCommandIntentSummary] = None
    offboard_commander: Optional[SITLOffboardCommanderSummary] = None
    continuity: Optional[APITargetContinuityStatus] = None
    timestamp: float


class SITLCommanderPublishFailureInjection(BaseModel):
    """Validation-only OffboardCommander publish-failure stimulus."""

    injection_id: str = "sitl_commander_publish_failure"
    source: str = "sitl_validation"
    dry_run: bool = False
    failure_mode: Literal["recorded_failure"] = "recorded_failure"
    failure_count: Optional[int] = Field(default=None, ge=1, le=100)
    reason: str = "sitl_commander_publish_failure"
    metadata: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        extra = "forbid"


class SITLCommanderPublishFailureSummary(BaseModel):
    source: str
    failure_mode: Literal["recorded_failure"] = "recorded_failure"
    requested_failure_count: Optional[int] = None
    applied_failure_count: int
    failure_reason: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SITLCommanderPublishFailureResponse(BaseModel):
    """Response from a validation-only commander publish-failure injection."""

    status: str
    accepted: bool
    reason: Optional[str] = None
    following_active: bool
    injection: SITLCommanderPublishFailureSummary
    offboard_commander: Optional[SITLOffboardCommanderSummary] = None
    offboard_commander_before: Optional[SITLOffboardCommanderSummary] = None
    offboard_commander_after: Optional[SITLOffboardCommanderSummary] = None
    offboard_commander_failure: Optional[Dict[str, Any]] = None
    disconnect_result: Optional[Dict[str, Any]] = None
    timestamp: float


class SITLMavsdkDisconnectInjection(BaseModel):
    """Validation-only PixEagle-local MAVSDK command-path disconnect stimulus."""

    injection_id: str = "sitl_mavsdk_disconnect"
    source: str = "sitl_validation"
    dry_run: bool = False
    failure_mode: Literal[
        "local_mavsdk_command_disconnect"
    ] = "local_mavsdk_command_disconnect"
    failure_count: Optional[int] = Field(default=None, ge=1, le=100)
    reason: str = "sitl_mavsdk_disconnect"
    metadata: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        extra = "forbid"


class SITLPX4ConnectionSummary(BaseModel):
    status: Optional[str] = None
    connected: Optional[bool] = None
    active_mode: Optional[bool] = None
    validation_disconnect_active: Optional[bool] = None
    disconnect_reason: Optional[str] = None
    disconnect_source: Optional[str] = None
    disconnect_age_s: Optional[float] = None
    disconnect_count: Optional[int] = None
    last_error: Optional[str] = None
    system_address: Optional[str] = None
    uses_mavlink2rest: Optional[bool] = None


class SITLMavsdkDisconnectSummary(BaseModel):
    source: str
    failure_mode: Literal[
        "local_mavsdk_command_disconnect"
    ] = "local_mavsdk_command_disconnect"
    requested_failure_count: Optional[int] = None
    applied_failure_count: int
    failure_reason: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SITLDisconnectResultSummary(BaseModel):
    steps: List[str] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)


class SITLMavsdkDisconnectResponse(BaseModel):
    """Response from a validation-only local MAVSDK command-path disconnect."""

    status: str
    accepted: bool
    reason: Optional[str] = None
    following_active: bool
    injection: SITLMavsdkDisconnectSummary
    px4_connection_before: Optional[SITLPX4ConnectionSummary] = None
    px4_connection_after: Optional[SITLPX4ConnectionSummary] = None
    offboard_commander: Optional[SITLOffboardCommanderSummary] = None
    offboard_commander_before: Optional[SITLOffboardCommanderSummary] = None
    offboard_commander_after: Optional[SITLOffboardCommanderSummary] = None
    offboard_commander_failure: Optional[Dict[str, Any]] = None
    disconnect_result: Optional[SITLDisconnectResultSummary] = None
    timestamp: float


class SITLMavlinkTelemetrySummary(BaseModel):
    enabled: Optional[bool] = None
    status: Optional[str] = None
    connection_state: Optional[str] = None
    fresh: Optional[bool] = None
    last_success_age_s: Optional[float] = None
    stale_timeout_s: Optional[float] = None
    request_timeout_s: Optional[float] = None
    request_retries: Optional[int] = None
    connection_error_count: Optional[int] = None
    last_error: Optional[str] = None
    endpoint: Optional[str] = None
    validation_timeout_active: Optional[bool] = None


class SITLMavlink2RestTimeoutInjection(BaseModel):
    """Validation-only MAVLink2REST client timeout stimulus."""

    injection_id: str = "sitl_mavlink2rest_timeout"
    source: str = "sitl_validation"
    dry_run: bool = False
    failure_count: int = Field(default=1, ge=1, le=100)
    reason: str = "sitl_mavlink2rest_timeout"
    force_stale: bool = True
    timeout_window_s: float = Field(default=2.0, ge=0.0, le=30.0)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        extra = "forbid"


class SITLMavlink2RestTimeoutSummary(BaseModel):
    source: str
    requested_failure_count: int
    applied_failure_count: int
    failure_reason: str
    force_stale: bool
    timeout_window_s: float
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SITLMavlink2RestTimeoutResponse(BaseModel):
    """Response from a validation-only MAVLink2REST timeout injection."""

    status: str
    accepted: bool
    reason: Optional[str] = None
    injection: SITLMavlink2RestTimeoutSummary
    mavlink_telemetry: Optional[SITLMavlinkTelemetrySummary] = None
    timestamp: float


SITL_ERROR_RESPONSES = {
    status.HTTP_403_FORBIDDEN: {
        "model": APIErrorResponse,
        "description": "SITL validation injections are disabled.",
    },
    status.HTTP_409_CONFLICT: {
        "model": APIErrorResponse,
        "description": "SITL validation injection could not be dispatched.",
    },
    status.HTTP_422_UNPROCESSABLE_ENTITY: {
        "model": APIErrorResponse,
        "description": "Invalid SITL validation injection request.",
    },
    status.HTTP_501_NOT_IMPLEMENTED: {
        "model": APIErrorResponse,
        "description": "SITL validation injection hook unavailable.",
    },
}

SITL_VALIDATION_STATUS_ERROR_RESPONSES = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": APIErrorResponse,
        "description": "SITL validation status could not be evaluated.",
    },
}


INTEGRATION_ERROR_RESPONSES = {
    code: {"model": APIErrorResponse, "description": description}
    for code, description in {
        401: "Native session or bearer credential required.",
        403: "Required scope or session CSRF proof missing.",
        422: "Invalid observational discovery request.",
        503: "Observational connection or context unavailable.",
        504: "Observational discovery timed out.",
    }.items()
}

NATIVE_MODEL_READ_ERROR_RESPONSES = {
    code: {"model": APIErrorResponse, "description": description}
    for code, description in {
        401: "Native session or bearer credential required.",
        403: "Required model scope missing.",
        404: "The model is no longer in the installed inventory.",
        409: "The model store is busy.",
        422: "Invalid model label page request.",
        503: "Installed model inventory is unavailable.",
    }.items()
}
