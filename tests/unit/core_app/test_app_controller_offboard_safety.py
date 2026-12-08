"""AppController Offboard safety regression tests."""

import asyncio
import json
import os
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException, Response
import numpy as np
import pytest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

from classes.frame_publisher import CaptureStamp
from tests.fixtures.following_observation import bind_controller_source, bind_image_source, image_output, gimbal_output
from classes.app_controller import AppController
from classes.command_intent import CommandIntent
from classes.circuit_breaker import FollowerCircuitBreaker
from classes.offboard_commander import OffboardCommander
from classes.fastapi_handler import (
    APIActionRequest,
    APICircuitBreakerSetRequest,
    APITrackingCatalogResponse,
    APITrackingSmartClickRequest,
    APITrackingStartRequest,
    APITrackerSwitchRequest,
    FastAPIHandler,
)
from classes.api_legacy_model_routes import get_smart_model_activation_error
from classes.api_security_types import APIPrincipal
from classes.parameters import Parameters
from classes.follower import Follower, FollowerFactory
from classes.aircraft_state import AircraftKind
from classes.followers.gm_velocity_vector_follower import GMVelocityVectorFollower, Vector3D
from classes.followers.mc_attitude_rate_follower import MCAttitudeRateFollower
from classes.followers.mc_velocity_position_follower import MCVelocityPositionFollower
from classes.tracker_output import TrackerDataType, TrackerOutput


@pytest.fixture(autouse=True)
def _permit_reviewed_command_path_by_default(monkeypatch):
    """Individual circuit-breaker tests opt back into command inhibition."""
    monkeypatch.setattr("classes.api_v1_actions.supervisor_available", lambda: True)
    monkeypatch.setattr(
        Parameters,
        "FOLLOWER_EXECUTION_MODE",
        "PX4",
        raising=False,
    )
    monkeypatch.setattr(
        Parameters,
        "FOLLOWER_CIRCUIT_BREAKER",
        False,
        raising=False,
    )
    monkeypatch.setattr(
        AppController,
        "_get_follow_start_readiness",
        lambda _self: {
            "usable_for_following": True,
            "tracker_requires_video": False,
            "video_frame_status": {},
            "reason": None,
        },
    )


def _active_gimbal_output() -> TrackerOutput:
    return gimbal_output(TrackerOutput(
        data_type=TrackerDataType.GIMBAL_ANGLES,
        timestamp=time.time(),
        tracking_active=True,
        tracker_id='gimbal_tracker',
        angular=(0.0, 0.0, 0.0),
        raw_data={'usable_for_following': True},
    ))


def _ready_offboard_preflight(_owner):
    return {
        "ready": True,
        "issues": [],
        "tracker_runtime": {"usable_for_following": True},
        "circuit_breaker": {"available": True, "active": False, "reason": None},
    }


def test_circuit_breaker_fails_closed_on_non_boolean_configuration(monkeypatch):
    monkeypatch.setattr(
        Parameters,
        "FOLLOWER_CIRCUIT_BREAKER",
        "false",
        raising=False,
    )

    state = FollowerCircuitBreaker.get_activation_state()

    assert state == {
        "available": False,
        "active": True,
        "reason": "circuit_breaker_state_unavailable",
    }
    assert FollowerCircuitBreaker.is_active() is True


def _inactive_gimbal_output() -> TrackerOutput:
    return TrackerOutput(
        data_type=TrackerDataType.GIMBAL_ANGLES,
        timestamp=time.time(),
        tracking_active=False,
        tracker_id='gimbal_tracker',
        angular=(0.0, 0.0, 0.0),
        raw_data={'usable_for_following': True},
    )


def _stale_gimbal_output() -> TrackerOutput:
    return TrackerOutput(
        data_type=TrackerDataType.GIMBAL_ANGLES,
        timestamp=time.time(),
        tracking_active=False,
        tracker_id='gimbal_tracker',
        angular=(0.0, 0.0, 0.0),
        raw_data={'usable_for_following': False, 'data_is_stale': True},
    )


def _inactive_position_output() -> TrackerOutput:
    return TrackerOutput(
        data_type=TrackerDataType.POSITION_2D,
        timestamp=time.time(),
        tracking_active=False,
        tracker_id='vision_tracker',
        position_2d=(0.2, -0.1),
        confidence=0.2,
    )


def _active_position_output(**raw_overrides) -> TrackerOutput:
    raw_data = {'usable_for_following': True, 'measurement_source': 'measurement'}
    raw_data.update(raw_overrides)
    return image_output(TrackerOutput(
        data_type=TrackerDataType.POSITION_2D,
        timestamp=time.time(),
        tracking_active=True,
        tracker_id='vision_tracker',
        position_2d=(0.2, -0.1),
        confidence=0.8,
        raw_data=raw_data,
        metadata={'usable_for_following': raw_data.get('usable_for_following', True)},
    ))


def _active_position_output_without_usability_metadata() -> TrackerOutput:
    return image_output(TrackerOutput(
        data_type=TrackerDataType.POSITION_2D,
        timestamp=time.time(),
        tracking_active=True,
        tracker_id='custom_tracker',
        position_2d=(0.2, -0.1),
        confidence=0.8,
        raw_data={'measurement_source': 'measurement'},
        metadata={},
    ))


def _start_event_loop_thread(loop):
    """Run one explicit owner loop until the test asks it to stop."""
    ready = threading.Event()

    def run_loop():
        asyncio.set_event_loop(loop)
        ready.set()
        loop.run_forever()

    thread = threading.Thread(target=run_loop)
    thread.start()
    assert ready.wait(timeout=2.0)
    return thread


def _stale_multi_target_output() -> TrackerOutput:
    return TrackerOutput(
        data_type=TrackerDataType.MULTI_TARGET,
        timestamp=time.time(),
        tracking_active=True,
        tracker_id='smart_tracker',
        position_2d=(0.2, -0.1),
        targets=[
            {
                'target_id': 7,
                'bbox': (100, 100, 50, 50),
                'center': (125, 125),
                'confidence': 0.8,
                'is_selected': True,
            }
        ],
        confidence=0.8,
        raw_data={
            'usable_for_following': False,
            'data_is_stale': True,
            'prediction_only': True,
            'freshness_reason': 'prediction_only',
        },
        metadata={'usable_for_following': False},
    )


def _visible_multi_target_output() -> TrackerOutput:
    return TrackerOutput(
        data_type=TrackerDataType.MULTI_TARGET,
        timestamp=time.time(),
        tracking_active=False,
        tracker_id='smart_tracker',
        targets=[
            {
                'target_id': 7,
                'bbox': (100, 100, 50, 50),
                'center': (125, 125),
                'confidence': 0.8,
                'is_selected': False,
            }
        ],
        confidence=0.8,
        raw_data={
            'usable_for_following': False,
            'data_is_stale': False,
        },
        metadata={'usable_for_following': False},
    )


def _follower_manager_stub(control_type='velocity_body_offboard'):
    follower = MagicMock()
    follower.follower.require_guidance_input.return_value = None
    follower.follower.session_controls.return_value = []
    follower.follower.altitude_limits = SimpleNamespace(safety_enabled=False)
    follower.validate_tracker_compatibility.return_value = True
    follower.follow_target.return_value = True
    follower.get_control_type.return_value = control_type
    follower.get_airframe_phase.return_value = 'multicopter'
    follower.get_last_command_intent.return_value = _command_intent(control_type=control_type)
    follower.get_display_name.return_value = 'GM Velocity Vector'
    follower.get_available_fields.return_value = [
        'vel_body_fwd',
        'vel_body_right',
        'vel_body_down',
        'yawspeed_deg_s',
    ]
    follower.validate_current_mode.return_value = True
    return follower


def _command_intent(control_type='velocity_body_offboard', fields=None):
    if fields is None:
        if control_type == 'attitude_rate':
            fields = {
                'rollspeed_deg_s': 0.0,
                'pitchspeed_deg_s': 0.0,
                'yawspeed_deg_s': 0.0,
                'thrust': 0.5,
            }
        else:
            fields = {
                'vel_body_fwd': 0.0,
                'vel_body_right': 0.0,
                'vel_body_down': 0.0,
                'yawspeed_deg_s': 0.0,
            }

    return CommandIntent(
        profile_name='unit_test',
        control_type=control_type,
        fields=fields,
        source='unit_test',
        reason='unit_test',
    )


def _commander_stub(accepted=True):
    return SimpleNamespace(
        submit_intent=MagicMock(return_value=accepted),
        stop=AsyncMock(return_value=True),
        get_status=MagicMock(return_value={
            'exists': True,
            'running': True,
            'task_active': True,
            'health_state': 'running',
            'sends_mavsdk_commands': True,
            'command_publication_source': 'offboard_commander',
        }),
    )


def _prepare_dispatch_controller(ctrl, output=None):
    """Complete the lifecycle fields required by the authority boundary."""
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl._tracking_session_generation = 0
    ctrl.following_execution_mode = 'COMMAND_PREVIEW'
    Parameters.FOLLOWER_CIRCUIT_BREAKER = True
    ctrl._active_following_controller = SimpleNamespace(current_yaw=0.0)
    ctrl.setpoint_sender = None
    ctrl.telemetry_handler = SimpleNamespace(follower=getattr(ctrl, 'follower', None))
    if output is None:
        getter = ctrl.__dict__.get('get_tracker_output')
        output = getter() if callable(getter) else _active_position_output()
    bind_controller_source(ctrl, output, active=True)
    return ctrl


def _assert_no_frame_loop_px4_send(ctrl):
    ctrl.px4_interface.send_attitude_rate_commands.assert_not_awaited()
    ctrl.px4_interface.send_velocity_body_offboard_commands.assert_not_awaited()


def _manager_for_concrete_follower(concrete_follower):
    manager = Follower.__new__(Follower)
    manager.follower = concrete_follower
    manager.mode = 'test'
    return manager


def _external_non_video_tracker():
    """External tracker fixture with an explicit non-video contract."""
    return SimpleNamespace(
        is_external_tracker=True,
        get_capabilities=MagicMock(return_value={'requires_video': False}),
    )


def _set_following_inactive(ctrl):
    async def _disconnect():
        ctrl.following_active = False
        return {"steps": ["Offboard mode stopped"], "errors": []}

    return _disconnect


def _system_restart_test_handler(
    *,
    policy="local_only",
    following_active=False,
    audit_enabled=True,
    runtime_config_exists=True,
    backup_path="/tmp/config_20260714_120000.yaml",
    restart_required=True,
):
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.exposure_policy = SimpleNamespace(
        mode="local_only",
        bind_host="127.0.0.1",
    )
    handler.app_controller = SimpleNamespace(
        _follower_state_lock=asyncio.Lock(),
        following_active=following_active,
        offboard_commander=None,
        mavlink_data_manager=None,
    )
    handler._restart_pending = False

    config_status = {
        "schema_version": 1,
        "source": "config_service",
        "restart_required": restart_required,
        "pending_change_count": 1 if restart_required else 0,
        "pending_changes": (
            [{"path": "VideoSource.VIDEO_SOURCE_TYPE"}]
            if restart_required
            else []
        ),
        "system_restart_policy": policy,
    }
    service = MagicMock()
    service.SYSTEM_RESTART_POLICY_LOCAL_ONLY = "local_only"
    service.SYSTEM_RESTART_POLICY_LAB_ADMIN_BROWSER = "lab_admin_browser"
    service.SYSTEM_RESTART_POLICY_AUTHENTICATED_ADMIN_HTTPS = "authenticated_admin_https"
    service.get_startup_effective_config.return_value = {"Streaming": {}}
    service.get_startup_system_restart_policy.return_value = policy
    service.get_runtime_config_status.return_value = config_status
    service.runtime_config_exists.return_value = runtime_config_exists
    service.create_backup.return_value = backup_path
    service.mutation_guard.return_value.__enter__.return_value = service
    service.mutation_guard.return_value.__exit__.return_value = False
    handler._get_config_service = MagicMock(return_value=service)

    audit_logger = SimpleNamespace(
        enabled=audit_enabled,
        record_event=MagicMock(return_value=True),
    )
    handler.security_audit_logger = audit_logger

    def schedule_restart(*, state_lock=None):
        if state_lock is not None and state_lock.locked():
            state_lock.release()
        return MagicMock()

    handler._schedule_backend_restart = MagicMock(side_effect=schedule_restart)
    return handler, service, audit_logger


def _system_restart_http_request(
    *,
    client_host="127.0.0.1",
    principal=None,
):
    return SimpleNamespace(
        state=SimpleNamespace(
            api_principal=principal or APIPrincipal.local_compat(),
        ),
        client=SimpleNamespace(host=client_host),
        headers={"host": "127.0.0.1:5077"},
    )


def _minimal_update_loop_controller(frame):
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl._tracker_model_state_lock = threading.RLock()
    ctrl.last_system_status_time = time.time()
    ctrl.system_status_interval = 9999.0
    ctrl.preprocessor = None
    ctrl.segmentation_active = False
    ctrl.segmentor = None
    ctrl.smart_tracker = None
    ctrl.smart_mode_active = False
    ctrl.tracking_started = True
    ctrl.following_active = True
    ctrl.tracking_failure_start_time = None
    ctrl.frame_counter = 0
    ctrl.detector = SimpleNamespace(update_template=MagicMock())
    ctrl.telemetry_handler = SimpleNamespace(
        should_send_telemetry=MagicMock(return_value=False),
        send_telemetry=MagicMock(),
    )
    ctrl.video_handler = SimpleNamespace(
        get_capture_stamp=MagicMock(return_value=CaptureStamp()),
        analysis_frame=lambda captured: captured,
        current_raw_frame=frame,
        current_resized_raw_frame=None,
        current_osd_frame=None,
        current_resized_osd_frame=None,
        update_resized_frames=MagicMock(),
        resize_frame=MagicMock(return_value=frame),
    )
    ctrl.osd_pipeline = SimpleNamespace(compose=MagicMock(return_value=frame))
    ctrl.frame_publisher = SimpleNamespace(publish=MagicMock())
    ctrl.recording_manager = None
    ctrl._pipeline_metrics = {}
    ctrl.px4_interface = SimpleNamespace(
        failsafe_active=False,
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    ctrl._is_always_reporting_tracker = MagicMock(return_value=False)
    ctrl.is_smart_override_active = MagicMock(return_value=False)
    ctrl.follower = _follower_manager_stub(control_type='attitude_rate')
    ctrl.follower.validate_tracker_compatibility.side_effect = lambda output: output.tracking_active
    return _prepare_dispatch_controller(ctrl)


@pytest.mark.asyncio
async def test_update_loop_keeps_segmentation_overlay_out_of_tracker_analysis():
    analysis_frame = np.zeros((12, 16, 3), dtype=np.uint8)
    annotated_frame = np.full_like(analysis_frame, 200)
    ctrl = _minimal_update_loop_controller(analysis_frame)
    ctrl.following_active = False
    ctrl.segmentation_active = True
    ctrl.segmentor = SimpleNamespace(
        segment_frame=MagicMock(return_value=annotated_frame),
        get_last_detections=MagicMock(return_value=[(2, 3, 10, 11)]),
    )
    ctrl.tracker = SimpleNamespace(
        is_external_tracker=False,
        update=MagicMock(return_value=(True, (2, 3, 8, 8))),
        get_output=MagicMock(return_value=_active_position_output()),
        draw_tracking=MagicMock(side_effect=lambda display, **_kwargs: display),
        get_confidence=MagicMock(return_value=0.0),
        position_estimator=None,
        bbox=None,
    )

    with patch('classes.app_controller.Parameters.ENABLE_PREPROCESSING', False), \
            patch('classes.app_controller.Parameters.ENABLE_DEBUGGING', False), \
            patch('classes.app_controller.Parameters.STREAM_PROCESSED_OSD', False), \
            patch('classes.app_controller.Parameters.ENABLE_GSTREAMER_STREAM', False):
        displayed = await ctrl.update_loop(analysis_frame)

    tracker_frame = ctrl.tracker.update.call_args.args[0]
    assert np.array_equal(tracker_frame, analysis_frame)
    assert np.all(tracker_frame == 0)
    assert np.array_equal(displayed, annotated_frame)
    assert np.array_equal(ctrl.tracking_input_frame, analysis_frame)
    selection_frame, detections = ctrl.get_segmentation_selection_snapshot()
    assert np.array_equal(selection_frame, analysis_frame)
    assert detections == [(2, 3, 10, 11)]


def test_segmentation_click_uses_associated_clean_frame_and_xywh_conversion():
    selection_frame = np.full((100, 200, 3), 17, dtype=np.uint8)
    controller = object.__new__(AppController)
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.segmentation_active = True
    controller.following_active = False
    controller.segmentation_selection_frame = selection_frame
    controller.segmentation_selection_detections = ((10.2, 20.1, 40.4, 60.2),)
    controller.tracking_started = False
    controller.tracking_failure_start_time = 1.0
    controller.tracker = SimpleNamespace(
        reinitialize_tracker=MagicMock(),
        stop_tracking=MagicMock(),
    )

    result = controller.handle_user_click(20, 30)

    assert result == {
        "success": True,
        "reason": "tracker_initialized",
        "bounding_box": (10, 20, 31, 41),
    }
    initialized_frame, initialized_bbox = (
        controller.tracker.reinitialize_tracker.call_args.args
    )
    assert np.array_equal(initialized_frame, selection_frame)
    assert initialized_frame is not selection_frame
    assert initialized_bbox == (10, 20, 31, 41)
    assert controller.tracking_started is True
    assert controller.tracking_failure_start_time is None


def test_segmentation_click_initializer_failure_clears_tracking_state():
    controller = object.__new__(AppController)
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.segmentation_active = True
    controller.following_active = False
    controller.segmentation_selection_frame = np.zeros((100, 200, 3), dtype=np.uint8)
    controller.segmentation_selection_detections = ((10, 20, 40, 60),)
    controller.tracking_started = True
    controller.tracking_failure_start_time = 1.0
    controller.tracker = SimpleNamespace(
        reinitialize_tracker=MagicMock(side_effect=RuntimeError("init failed")),
        stop_tracking=MagicMock(),
    )

    result = controller.handle_user_click(20, 30)

    assert result == {
        "success": False,
        "reason": "tracker_initialization_failed",
    }
    assert controller.tracking_started is False
    assert controller.tracking_failure_start_time is None
    controller.tracker.stop_tracking.assert_called_once_with()


@pytest.mark.asyncio
async def test_update_loop_first_classic_tracker_failure_dispatches_unusable_output():
    """First failed classic update must request handoff without invoking a follower."""
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    ctrl = _minimal_update_loop_controller(frame)
    ctrl.tracker = SimpleNamespace(
        is_external_tracker=False,
        update=MagicMock(return_value=(False, None)),
        get_output=MagicMock(return_value=_active_position_output()),
        position_estimator=None,
    )
    ctrl._execute_target_continuity_handoff = AsyncMock()

    with patch('classes.app_controller.Parameters.ENABLE_PREPROCESSING', False), \
            patch('classes.app_controller.Parameters.ENABLE_DEBUGGING', False), \
            patch('classes.app_controller.Parameters.STREAM_PROCESSED_OSD', False), \
            patch('classes.app_controller.Parameters.ENABLE_GSTREAMER_STREAM', False):
        await ctrl.update_loop(frame)

    ctrl.tracker.update.assert_called_once_with(frame)
    assert ctrl.tracking_failure_start_time is not None
    ctrl.follower.follow_target.assert_not_called()
    ctrl.offboard_commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        'classic_tracker_update_failed'
    )
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_update_loop_transient_classic_failure_waits_for_tracker_tolerance():
    """Transient visual uncertainty must not launch detector recovery early."""
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    ctrl = _minimal_update_loop_controller(frame)
    uncertain_output = _active_position_output(
        usable_for_following=False,
        data_is_stale=True,
        prediction_only=True,
        freshness_reason="prediction_only",
        recovery_recommended=False,
        continuity_state="uncertain",
    )
    ctrl.tracker = SimpleNamespace(
        is_external_tracker=False,
        update=MagicMock(return_value=(False, None)),
        get_output=MagicMock(return_value=uncertain_output),
        update_estimator_without_measurement=MagicMock(),
        draw_tracking=MagicMock(side_effect=lambda display, **_kwargs: display),
        draw_estimate=MagicMock(side_effect=lambda display, **_kwargs: display),
        position_estimator=None,
    )
    ctrl._dispatch_unusable_tracker_output = AsyncMock(return_value=True)
    ctrl.check_failsafe = AsyncMock()
    ctrl.handle_tracking_failure = MagicMock()

    with patch('classes.app_controller.Parameters.ENABLE_PREPROCESSING', False), \
            patch('classes.app_controller.Parameters.ENABLE_DEBUGGING', False), \
            patch('classes.app_controller.Parameters.STREAM_PROCESSED_OSD', False), \
            patch('classes.app_controller.Parameters.ENABLE_GSTREAMER_STREAM', False):
        await ctrl.update_loop(frame)

    assert ctrl.tracking_failure_start_time is None
    ctrl.handle_tracking_failure.assert_not_called()
    ctrl.tracker.update_estimator_without_measurement.assert_called_once_with()
    ctrl.tracker.draw_tracking.assert_called_once()
    ctrl.tracker.draw_estimate.assert_called_once()
    ctrl._dispatch_unusable_tracker_output.assert_awaited_once_with(
        reason="classic_tracker_measurement_uncertain",
        frame_status=None,
    )
    ctrl.check_failsafe.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_failed_redetection_result_does_not_reset_original_loss_deadline():
    """A non-empty {success:false} result must not recreate an endless recovery loop."""
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    ctrl = _minimal_update_loop_controller(frame)
    ctrl.tracker = SimpleNamespace(
        get_output=MagicMock(return_value=_active_position_output(
            usable_for_following=False,
            data_is_stale=True,
            prediction_only=True,
        )),
        update_estimator_without_measurement=MagicMock(),
        draw_estimate=MagicMock(return_value=frame),
        stop_tracking=MagicMock(),
    )
    ctrl.handle_tracking_failure = MagicMock(
        return_value={"success": False, "message": "not found"}
    )

    with patch('classes.app_controller.Parameters.TRACKING_FAILURE_TIMEOUT', 5.0), \
            patch('classes.app_controller.Parameters.REDETECTION_ATTEMPTS', 5), \
            patch('classes.app_controller.Parameters.USE_DETECTOR', True), \
            patch('classes.app_controller.Parameters.AUTO_REDETECT', True), \
            patch('classes.app_controller.time.monotonic', return_value=100.0):
        await ctrl._handle_classic_tracking_loss(frame)

    original_deadline_start = ctrl.tracking_failure_start_time
    assert original_deadline_start == 100.0
    ctrl.handle_tracking_failure.assert_not_called()

    with patch('classes.app_controller.Parameters.TRACKING_FAILURE_TIMEOUT', 5.0), \
            patch('classes.app_controller.Parameters.REDETECTION_ATTEMPTS', 5), \
            patch('classes.app_controller.Parameters.USE_DETECTOR', True), \
            patch('classes.app_controller.Parameters.AUTO_REDETECT', True), \
            patch('classes.app_controller.time.monotonic', return_value=101.0):
        await ctrl._handle_classic_tracking_loss(frame)

    assert ctrl.tracking_failure_start_time == original_deadline_start
    assert ctrl._tracking_recovery_attempts == 1
    ctrl.handle_tracking_failure.assert_called_once_with(
        frame,
        attempt=1,
        max_attempts=5,
    )
    ctrl.tracker.stop_tracking.assert_not_called()


@pytest.mark.asyncio
async def test_classic_tracking_loss_timeout_clears_target_once():
    """The immutable loss deadline ends the session and clears tracker geometry."""
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    ctrl = _minimal_update_loop_controller(frame)
    ctrl.tracking_failure_start_time = 200.0
    ctrl._tracking_recovery_attempts = 2
    ctrl._tracking_next_recovery_attempt_at = 204.0
    ctrl.tracker = SimpleNamespace(
        get_output=MagicMock(return_value=_active_position_output(
            usable_for_following=False,
            data_is_stale=True,
            prediction_only=True,
        )),
        update_estimator_without_measurement=MagicMock(),
        draw_estimate=MagicMock(return_value=frame),
        stop_tracking=MagicMock(),
    )

    with patch('classes.app_controller.Parameters.TRACKING_FAILURE_TIMEOUT', 5.0), \
            patch('classes.app_controller.Parameters.REDETECTION_ATTEMPTS', 5), \
            patch('classes.app_controller.Parameters.USE_DETECTOR', False), \
            patch('classes.app_controller.Parameters.AUTO_REDETECT', False), \
            patch('classes.app_controller.time.monotonic', return_value=205.1):
        await ctrl._handle_classic_tracking_loss(frame)

    assert ctrl.tracking_started is False
    assert ctrl.tracking_failure_start_time is None
    assert ctrl._tracking_recovery_attempts == 0
    ctrl.tracker.stop_tracking.assert_called_once_with()


@pytest.mark.asyncio
async def test_video_stall_times_out_classic_tracking_without_follow_mode():
    """A capture stall must not leave a UI-only classic target latched forever."""
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    ctrl = _minimal_update_loop_controller(frame)
    ctrl.following_active = False
    ctrl._tracking_session_generation = 4
    ctrl.tracker = SimpleNamespace(
        is_external_tracker=False,
        update_estimator_without_measurement=MagicMock(),
        stop_tracking=MagicMock(),
    )

    with patch('classes.app_controller.Parameters.TRACKING_FAILURE_TIMEOUT', 5.0), \
            patch('classes.app_controller.Parameters.REDETECTION_ATTEMPTS', 0), \
            patch('classes.app_controller.Parameters.USE_DETECTOR', False), \
            patch('classes.app_controller.Parameters.AUTO_REDETECT', False), \
            patch('classes.app_controller.time.monotonic', return_value=100.0):
        assert await ctrl.handle_video_frame_unavailable({"status": "unavailable"}) is True

    assert ctrl.tracking_started is True

    with patch('classes.app_controller.Parameters.TRACKING_FAILURE_TIMEOUT', 5.0), \
            patch('classes.app_controller.Parameters.REDETECTION_ATTEMPTS', 0), \
            patch('classes.app_controller.Parameters.USE_DETECTOR', False), \
            patch('classes.app_controller.Parameters.AUTO_REDETECT', False), \
            patch('classes.app_controller.time.monotonic', return_value=105.1):
        assert await ctrl.handle_video_frame_unavailable({"status": "unavailable"}) is True

    assert ctrl.tracking_started is False
    assert ctrl._tracking_session_generation == 5
    ctrl.tracker.stop_tracking.assert_called_once_with()


@pytest.mark.asyncio
async def test_old_loss_coroutine_cannot_stop_replacement_target_after_await():
    """A target selected during fail-closed dispatch owns a new session."""
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    ctrl = _minimal_update_loop_controller(frame)
    ctrl._tracking_session_generation = 7
    ctrl.tracking_failure_start_time = 100.0
    ctrl.tracker = SimpleNamespace(
        update_estimator_without_measurement=MagicMock(),
        draw_estimate=MagicMock(return_value=frame),
        stop_tracking=MagicMock(),
    )

    async def replace_target_during_dispatch(*, reason, frame_status=None):
        ctrl._tracking_session_generation = 8
        ctrl.tracking_started = True
        ctrl.tracking_failure_start_time = None
        return True

    ctrl._dispatch_unusable_tracker_output = AsyncMock(
        side_effect=replace_target_during_dispatch
    )
    ctrl.check_failsafe = AsyncMock()

    with patch('classes.app_controller.Parameters.TRACKING_FAILURE_TIMEOUT', 5.0), \
            patch('classes.app_controller.Parameters.REDETECTION_ATTEMPTS', 0), \
            patch('classes.app_controller.Parameters.USE_DETECTOR', False), \
            patch('classes.app_controller.Parameters.AUTO_REDETECT', False), \
            patch('classes.app_controller.time.monotonic', return_value=106.0):
        await ctrl._handle_classic_tracking_loss(frame)

    assert ctrl.tracking_started is True
    assert ctrl._tracking_session_generation == 8
    ctrl.tracker.stop_tracking.assert_not_called()


def test_failed_redetection_initializer_rolls_back_without_raising():
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    controller = object.__new__(AppController)
    controller.smart_mode_active = False
    controller.tracking_started = True
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.tracker = SimpleNamespace(
        get_estimated_position=MagicMock(return_value=None),
        reinitialize_tracker=MagicMock(side_effect=RuntimeError("init failed")),
        stop_tracking=MagicMock(),
    )
    controller.detector = SimpleNamespace(
        smart_redetection=MagicMock(return_value=True),
        get_latest_bbox=MagicMock(return_value=(10, 20, 30, 40)),
    )

    with patch('classes.app_controller.Parameters.USE_DETECTOR', True):
        result = controller.initiate_redetection(frame=frame)

    assert result == {
        "success": False,
        "message": "Re-detection could not initialize the tracker.",
    }
    assert controller.tracking_started is True
    controller.tracker.stop_tracking.assert_called_once_with()


def test_recovery_candidate_uses_estimator_preserving_tracker_contract():
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    bbox = (10, 20, 30, 40)
    recovery_initializer = MagicMock()
    legacy_initializer = MagicMock()

    controller = object.__new__(AppController)
    controller.tracking_started = False
    controller.detector = SimpleNamespace(set_latest_bbox=MagicMock())
    controller.tracker = SimpleNamespace(
        reinitialize_for_recovery=recovery_initializer,
        reinitialize_tracker=legacy_initializer,
        stop_tracking=MagicMock(),
    )

    initialized, error = controller._reinitialize_recovery_candidate(frame, bbox)

    assert initialized is True
    assert error is None
    recovery_initializer.assert_called_once_with(frame, bbox)
    legacy_initializer.assert_not_called()
    controller.detector.set_latest_bbox.assert_called_once_with(bbox)
    assert controller.tracking_started is True


def test_successful_redetection_preserves_original_detector_identity():
    from classes.detectors.template_matching_detector import (
        TemplateMatchingDetector,
    )
    from classes.tracking_recovery import (
        RecoveryCandidate,
        RecoveryDetectionResult,
        RecoveryHint,
    )

    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    frame[10:30, 10:40] = (0, 0, 255)
    frame[40:60, 100:130] = (0, 255, 0)
    detector = TemplateMatchingDetector()
    detector.initialize_target(frame, (10, 10, 30, 20))
    original_identity = detector.initial_template.copy()
    detector.set_latest_bbox((100, 40, 30, 20))
    detector.propose_recovery = MagicMock(
        return_value=RecoveryDetectionResult(
            accepted=True,
            reason="unique_validated_candidate",
            candidate=RecoveryCandidate(
                bbox=(100, 40, 30, 20),
                visual_confidence=0.95,
                appearance_confidence=0.95,
                association_confidence=0.95,
                source="initial",
            ),
            candidate_count=1,
        )
    )

    controller = object.__new__(AppController)
    controller.smart_mode_active = False
    controller.tracking_started = True
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.detector = detector

    def initialize_candidate(recovery_frame, bbox):
        detector.initialize_target(recovery_frame, bbox)

    controller.tracker = SimpleNamespace(
        get_recovery_hint=MagicMock(
            return_value=RecoveryHint(
                predicted_center=(115.0, 50.0),
                last_seen_bbox=(10, 10, 30, 20),
                prediction_reliable=True,
            )
        ),
        reinitialize_tracker=MagicMock(side_effect=initialize_candidate),
        stop_tracking=MagicMock(),
    )

    with patch('classes.app_controller.Parameters.USE_DETECTOR', True):
        result = controller.initiate_redetection(
            frame=frame,
            attempt=5,
            max_attempts=5,
        )

    assert result["success"] is True
    assert result["search_scope"] == "global"
    assert np.array_equal(detector.initial_template, original_identity)
    assert np.array_equal(detector.template, original_identity)
    assert np.array_equal(detector.trusted_template, original_identity)
    assert detector.get_latest_bbox() == (100, 40, 30, 20)


def test_ambiguous_recovery_never_reinitializes_tracker_target():
    from classes.tracking_recovery import (
        RecoveryDetectionResult,
        RecoveryHint,
    )

    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    controller = object.__new__(AppController)
    controller.smart_mode_active = False
    controller.tracking_started = True
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.detector = SimpleNamespace(
        propose_recovery=MagicMock(
            return_value=RecoveryDetectionResult(
                accepted=False,
                reason="ambiguous_candidates",
                candidate_count=2,
                ambiguous=True,
                runner_up_confidence=0.93,
                confidence_margin=0.01,
            )
        )
    )
    controller.tracker = SimpleNamespace(
        get_recovery_hint=MagicMock(
            return_value=RecoveryHint(
                predicted_center=(100.0, 50.0),
                last_seen_bbox=(85, 40, 30, 20),
                prediction_reliable=True,
            )
        ),
        reinitialize_tracker=MagicMock(),
        stop_tracking=MagicMock(),
    )

    with patch('classes.app_controller.Parameters.USE_DETECTOR', True):
        result = controller.initiate_redetection(
            frame=frame,
            attempt=5,
            max_attempts=5,
        )

    assert result == {
        "success": False,
        "message": (
            "Re-detection found similar candidates but could not confirm a "
            "unique target."
        ),
        "search_scope": "global",
        "recovery_reason": "ambiguous_candidates",
        "candidate_count": 2,
        "ambiguous": True,
    }
    controller.tracker.reinitialize_tracker.assert_not_called()
    controller.tracker.stop_tracking.assert_not_called()


def test_shared_recovery_reacquires_far_reentry_on_global_attempt():
    from classes.detectors.template_matching_detector import (
        TemplateMatchingDetector,
    )
    from classes.tracking_recovery import RecoveryHint

    rng = np.random.default_rng(42)
    target = rng.integers(0, 256, size=(16, 20, 3), dtype=np.uint8)
    initial_frame = np.zeros((120, 200, 3), dtype=np.uint8)
    initial_frame[50:66, 80:100] = target
    reentry_frame = np.zeros_like(initial_frame)
    reentry_frame[80:96, 10:30] = target

    detector = TemplateMatchingDetector()
    detector.initialize_target(initial_frame, (80, 50, 20, 16))
    original_identity = detector.initial_template.copy()

    controller = object.__new__(AppController)
    controller.smart_mode_active = False
    controller.tracking_started = True
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.detector = detector

    def initialize_candidate(recovery_frame, bbox):
        detector.initialize_target(recovery_frame, bbox)

    controller.tracker = SimpleNamespace(
        get_recovery_hint=MagicMock(
            return_value=RecoveryHint(
                predicted_center=(500.0, 10.0),
                last_seen_bbox=(170, 10, 20, 16),
                prediction_reliable=True,
                exit_edge="right",
            )
        ),
        reinitialize_tracker=MagicMock(side_effect=initialize_candidate),
        stop_tracking=MagicMock(),
    )

    with (
        patch('classes.app_controller.Parameters.USE_DETECTOR', True),
        patch(
            'classes.app_controller.Parameters.REDETECTION_GLOBAL_SEARCH_ATTEMPTS',
            2,
            create=True,
        ),
        patch(
            'classes.detectors.template_matching_detector.Parameters.TEMPLATE_MATCHING_SCALES',
            [1.0],
        ),
        patch(
            'classes.detectors.template_matching_detector.Parameters.TEMPLATE_MATCHING_THRESHOLD',
            0.99,
        ),
        patch(
            'classes.detectors.template_matching_detector.Parameters.APPEARANCE_CONFIDENCE_THRESHOLD',
            0.99,
        ),
    ):
        local_result = controller.initiate_redetection(
            frame=reentry_frame,
            attempt=1,
            max_attempts=5,
        )
        global_result = controller.initiate_redetection(
            frame=reentry_frame,
            attempt=4,
            max_attempts=5,
        )

    assert local_result["success"] is False
    assert local_result["search_scope"] == "local"
    assert global_result["success"] is True
    assert global_result["search_scope"] == "global"
    assert global_result["bounding_box"] == (10, 80, 20, 16)
    assert np.array_equal(detector.initial_template, original_identity)


def test_classic_tracker_update_requires_explicit_fresh_measurement_metadata():
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(
        get_output=MagicMock(return_value=_active_position_output(
            usable_for_following=False,
            data_is_stale=True,
            prediction_only=True,
        ))
    )

    assert ctrl._classic_tracker_update_is_usable(True) is False

    ctrl.tracker.get_output.return_value = _active_position_output()
    assert ctrl._classic_tracker_update_is_usable(True) is True
    assert ctrl._classic_tracker_update_is_usable(False) is False


def test_classic_tracker_freshness_uses_the_output_from_the_same_update():
    measured_output = _active_position_output()
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(
        get_output=MagicMock(
            side_effect=AssertionError("freshness re-read raced the tracker update")
        )
    )

    assert ctrl._classic_tracker_update_is_usable(True, measured_output) is True
    ctrl.tracker.get_output.assert_not_called()


@pytest.mark.asyncio
async def test_update_loop_dispatches_failed_always_reporting_tracker_output():
    """Failed external updates request handoff without follower-local stop commands."""
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    ctrl = _minimal_update_loop_controller(frame)
    tracker_output = _stale_gimbal_output()
    ctrl.tracking_started = False
    ctrl._is_always_reporting_tracker.return_value = True
    ctrl.tracker = SimpleNamespace(
        is_external_tracker=True,
        get_capabilities=MagicMock(return_value={'requires_video': False}),
        update=MagicMock(return_value=(False, tracker_output)),
        draw_tracking=MagicMock(return_value=frame),
    )
    ctrl._execute_target_continuity_handoff = AsyncMock()

    with patch('classes.app_controller.Parameters.ENABLE_PREPROCESSING', False), \
            patch('classes.app_controller.Parameters.STREAM_PROCESSED_OSD', False), \
            patch('classes.app_controller.Parameters.ENABLE_GSTREAMER_STREAM', False):
        await ctrl.update_loop(frame)

    ctrl.tracker.update.assert_called_once_with(frame)
    assert ctrl.tracker.draw_tracking.call_args.kwargs['tracking_successful'] is False
    ctrl.follower.follow_target.assert_not_called()
    ctrl.offboard_commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        'tracker_unusable_for_following'
    )
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_follow_target_returns_false_when_commander_rejects_intent():
    """A rejected command intent must not look like a successful follow cycle."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = _external_non_video_tracker()
    ctrl.tracking_started = False
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub()
    ctrl.get_tracker_output = MagicMock(return_value=_active_gimbal_output())
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    commander = _commander_stub(accepted=False)
    ctrl.offboard_commander = commander
    _prepare_dispatch_controller(ctrl)

    result = await ctrl.follow_target()

    assert result is False
    commander.submit_intent.assert_called_once()
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_follow_target_inactive_output_bypasses_follower_and_requests_handoff():
    """An inactive target cannot recover command authority through a follower."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = _external_non_video_tracker()
    ctrl.tracking_started = False
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub()
    ctrl.follower.validate_tracker_compatibility.return_value = False
    tracker_output = _inactive_gimbal_output()
    ctrl.get_tracker_output = MagicMock(return_value=tracker_output)
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    follower = ctrl.follower
    commander = ctrl.offboard_commander
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.follow_target()

    assert result is False
    follower.follow_target.assert_not_called()
    commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        "tracking_inactive"
    )
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_follow_target_rejects_inactive_output_with_permissive_validator():
    """Inactive output cannot regain authority through follower validation."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(is_external_tracker=False)
    ctrl.tracking_started = True
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub(control_type='attitude_rate')
    ctrl.follower.validate_tracker_compatibility.return_value = True
    tracker_output = _inactive_position_output()
    ctrl.get_tracker_output = MagicMock(return_value=tracker_output)
    ctrl.video_handler = SimpleNamespace(
        get_frame_status=MagicMock(return_value={
            'source': 'fresh',
            'status': 'fresh',
            'usable_for_following': True,
            'reason': 'capture_success',
        })
    )
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    follower = ctrl.follower
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.follow_target()

    assert result is False
    follower.follow_target.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once()
    _assert_no_frame_loop_px4_send(ctrl)


def test_external_tracker_without_capabilities_requires_video_by_default():
    """Only explicit non-video external trackers may bypass video freshness."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(is_external_tracker=True)

    assert ctrl._tracker_requires_video_for_following() is True


@pytest.mark.asyncio
async def test_real_gimbal_follower_does_not_own_inactive_output_commands():
    """The manager must not route inactive evidence into follower-local commands."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = _external_non_video_tracker()
    ctrl.tracking_started = False
    ctrl.following_active = True
    tracker_output = _stale_gimbal_output()
    ctrl.get_tracker_output = MagicMock(return_value=tracker_output)

    concrete = GMVelocityVectorFollower.__new__(GMVelocityVectorFollower)
    concrete.total_follow_calls = 0
    concrete.successful_updates = 0
    concrete.current_velocity_magnitude = 4.0
    concrete.last_velocity_vector = Vector3D(4.0, 0.0, 0.0)
    concrete.following_active = True
    concrete._perform_safety_checks = MagicMock(
        return_value={'safe_to_proceed': True, 'reason': 'test'}
    )
    concrete.set_command_fields = MagicMock(return_value=True)
    concrete.log_follower_event = MagicMock()
    concrete.get_control_type = MagicMock(return_value='velocity_body_offboard')
    concrete.setpoint_handler = SimpleNamespace(
        get_airframe_phase=MagicMock(return_value='multicopter')
    )
    concrete.get_last_command_intent = MagicMock(
        return_value=_command_intent(control_type='velocity_body_offboard')
    )
    ctrl.follower = _manager_for_concrete_follower(concrete)
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    manager = ctrl.follower
    commander = ctrl.offboard_commander
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.follow_target()

    assert result is False
    concrete.set_command_fields.assert_not_called()
    manager.follower.set_command_fields.assert_not_called()
    commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once()
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_real_attitude_follower_does_not_own_inactive_output_commands():
    """Attitude followers cannot synthesize hover commands from lost evidence."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(is_external_tracker=True)
    ctrl.tracking_started = False
    ctrl.following_active = True
    tracker_output = _inactive_position_output()
    ctrl.get_tracker_output = MagicMock(return_value=tracker_output)

    concrete = MCAttitudeRateFollower.__new__(MCAttitudeRateFollower)
    concrete.emergency_stop_active = False
    concrete.hover_thrust = 0.5
    concrete.validate_tracker_compatibility = MagicMock(return_value=False)
    concrete._check_altitude_safety = MagicMock(return_value=True)
    concrete.set_command_fields = MagicMock(return_value=True)
    concrete.update_telemetry_metadata = MagicMock()
    concrete.get_control_type = MagicMock(return_value='attitude_rate')
    concrete.setpoint_handler = SimpleNamespace(
        get_airframe_phase=MagicMock(return_value='multicopter')
    )
    concrete.get_last_command_intent = MagicMock(
        return_value=_command_intent(control_type='attitude_rate')
    )
    ctrl.follower = _manager_for_concrete_follower(concrete)
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    commander = ctrl.offboard_commander
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.follow_target()

    assert result is False
    concrete.set_command_fields.assert_not_called()
    commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once()
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_follow_target_converts_cached_video_frame_to_inactive_fail_closed_output():
    """Cached video frames must not be treated as active command-fresh targets."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(is_external_tracker=False)
    ctrl.tracking_started = True
    ctrl.following_active = True
    ctrl.video_handler = SimpleNamespace(
        get_frame_status=MagicMock(return_value={
            'source': 'cached',
            'status': 'cached',
            'usable_for_following': False,
            'reason': 'using_cached_frame',
        })
    )
    tracker_output = _active_position_output()
    ctrl.get_tracker_output = MagicMock(return_value=tracker_output)
    ctrl.follower = _follower_manager_stub(control_type='attitude_rate')
    ctrl.follower.validate_tracker_compatibility.side_effect = lambda output: output.tracking_active
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    follower = ctrl.follower
    commander = ctrl.offboard_commander
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.follow_target()

    assert result is False
    follower.follow_target.assert_not_called()
    commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        'video_frame_cached'
    )
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_follow_target_converts_prediction_only_output_to_fail_closed_output():
    """Estimator-only tracker output should be visible but unusable for commands."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(is_external_tracker=False)
    ctrl.tracking_started = True
    ctrl.following_active = True
    ctrl.video_handler = SimpleNamespace(
        get_frame_status=MagicMock(return_value={
            'source': 'fresh',
            'status': 'fresh',
            'usable_for_following': True,
            'reason': 'capture_success',
        })
    )
    tracker_output = _active_position_output(
        usable_for_following=False,
        data_is_stale=True,
        prediction_only=True,
        freshness_reason='prediction_only',
    )
    ctrl.get_tracker_output = MagicMock(return_value=tracker_output)
    ctrl.follower = _follower_manager_stub(control_type='velocity_body_offboard')
    ctrl.follower.validate_tracker_compatibility.side_effect = lambda output: output.tracking_active
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    follower = ctrl.follower
    commander = ctrl.offboard_commander
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.follow_target()

    assert result is False
    follower.follow_target.assert_not_called()
    commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        'prediction_only'
    )
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_follow_target_routes_inactive_smart_tracker_multi_target_to_safe_hold():
    """Stale SmartTracker MULTI_TARGET output must not skip safe publication."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(is_external_tracker=False)
    ctrl.tracking_started = True
    ctrl.following_active = True
    ctrl.video_handler = SimpleNamespace(
        get_frame_status=MagicMock(return_value={
            'source': 'fresh',
            'status': 'fresh',
            'usable_for_following': True,
            'reason': 'capture_success',
        })
    )
    ctrl.get_tracker_output = MagicMock(return_value=_stale_multi_target_output())

    concrete = MCVelocityPositionFollower.__new__(MCVelocityPositionFollower)
    concrete._last_yaw_command = 0.8
    concrete._last_vertical_velocity_up_m_s = -0.3
    concrete._last_update_time = 0.0
    concrete.validate_tracker_compatibility = MagicMock(return_value=False)
    concrete.extract_target_coordinates = MagicMock()
    concrete.calculate_control_commands = MagicMock()
    concrete.set_command_fields = MagicMock(return_value=True)
    concrete.update_telemetry_metadata = MagicMock()
    concrete.get_control_type = MagicMock(return_value='velocity_body_offboard')
    concrete.setpoint_handler = SimpleNamespace(
        get_airframe_phase=MagicMock(return_value='multicopter')
    )
    concrete.get_last_command_intent = MagicMock(
        return_value=_command_intent(control_type='velocity_body_offboard')
    )
    ctrl.follower = _manager_for_concrete_follower(concrete)
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    commander = ctrl.offboard_commander
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.follow_target()

    assert result is False
    concrete.extract_target_coordinates.assert_not_called()
    concrete.calculate_control_commands.assert_not_called()
    concrete.validate_tracker_compatibility.assert_not_called()
    concrete.set_command_fields.assert_not_called()
    commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        'prediction_only'
    )
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_video_frame_unavailable_requests_authority_handoff():
    """A hard video stall must bypass followers and request handoff."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(
        is_external_tracker=False,
        get_output=MagicMock(return_value=_active_position_output()),
    )
    ctrl.tracking_started = True
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub(control_type='attitude_rate')
    ctrl.follower.validate_tracker_compatibility.side_effect = lambda output: output.tracking_active
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    follower = ctrl.follower
    commander = ctrl.offboard_commander
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.handle_video_frame_unavailable({
        'source': 'none',
        'status': 'unavailable',
        'usable_for_following': False,
        'reason': 'frame_read_failed_no_cache',
    })

    assert result is True
    follower.follow_target.assert_not_called()
    commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        'video_frame_unavailable'
    )
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_sitl_video_stall_injection_uses_frame_unavailable_path():
    """The validation injector must reuse the video-frame unavailable path."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(
        is_external_tracker=False,
        get_output=MagicMock(return_value=_active_position_output()),
    )
    ctrl.tracking_started = True
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub(control_type='attitude_rate')
    ctrl.follower.validate_tracker_compatibility.side_effect = lambda output: output.tracking_active
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = _commander_stub()
    follower = ctrl.follower
    commander = ctrl.offboard_commander
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    result = await ctrl.inject_video_stall_for_validation(
        {
            'source': 'sitl_test',
            'status': 'unavailable',
            'usable_for_following': False,
            'reason': 'sitl_video_stall',
        },
        source='unit.video_stall',
    )

    assert result['status'] == 'accepted'
    assert result['accepted'] is True
    assert result['dispatch_accepted'] is False
    assert result['injection']['source'] == 'unit.video_stall'
    assert result['injection']['tracker_requires_video'] is True
    assert result['injection']['frame_status']['reason'] == 'sitl_video_stall'
    assert result['command_intent'] is None
    assert result['offboard_commander']['running'] is True
    assert result['continuity']['authority_state'] == 'HANDOFF_PENDING'
    follower.follow_target.assert_not_called()
    commander.submit_intent.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        'video_frame_unavailable'
    )
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_sitl_video_stall_injection_refuses_inactive_following():
    ctrl = object.__new__(AppController)
    ctrl.tracker = SimpleNamespace(is_external_tracker=False)
    ctrl.following_active = False

    result = await ctrl.inject_video_stall_for_validation(
        {'reason': 'sitl_video_stall'},
        source='unit.video_stall',
    )

    assert result['status'] == 'rejected'
    assert result['accepted'] is False
    assert result['reason'] == 'following_not_active'
    assert result['offboard_commander'] is None


@pytest.mark.asyncio
async def test_px4_connection_loss_stops_following_without_link_commands():
    """Known link loss must use local cleanup and skip final MAVSDK commands."""
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl._disconnect_px4_internal = AsyncMock(return_value={"steps": [], "errors": []})

    await ctrl._handle_px4_connection_loss(
        {
            "status": "connection_lost",
            "connected": False,
            "last_error": "MAVSDK reported that the PX4 vehicle disconnected",
        }
    )

    ctrl._disconnect_px4_internal.assert_awaited_once_with(
        commander_publish_final=False,
        attempt_offboard_stop=False,
        reason_code="aircraft_connection_lost",
    )


@pytest.mark.asyncio
async def test_connect_px4_rejects_unconfirmed_mavsdk_connection_without_stop_command():
    """Connection setup must fail before any Offboard command or cleanup command."""
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = False
    ctrl.follower = None
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    ctrl.telemetry_handler = SimpleNamespace(follower=None)
    ctrl._apply_pending_follower_config = AsyncMock(
        return_value={"applied_count": 0}
    )
    ctrl.px4_interface = SimpleNamespace(
        connect=AsyncMock(
            return_value={"status": "connection_failed", "connected": False}
        ),
        stop_offboard_mode=AsyncMock(),
    )

    bind_image_source(ctrl)
    result = await ctrl.connect_px4()

    assert ctrl.following_active is False
    assert any("confirming a PX4 vehicle" in error for error in result["errors"])
    ctrl.px4_interface.stop_offboard_mode.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_px4_does_not_mark_following_active_when_offboard_start_fails(monkeypatch):
    """Offboard start errors returned by PX4InterfaceManager must fail closed."""
    monkeypatch.setattr(
        'classes.app_controller.Parameters.TARGET_POSITION_MODE',
        'initial',
        raising=False,
    )

    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = False
    ctrl.follower = None
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    ctrl.tracker = SimpleNamespace(normalized_center=(0.5, 0.5))
    ctrl.telemetry_handler = SimpleNamespace(follower=None)
    ctrl._apply_pending_follower_config = AsyncMock(
        return_value={"applied_count": 0}
    )
    follower_manager = _follower_manager_stub()
    setpoint_handler = follower_manager.follower.setpoint_handler
    ctrl.px4_interface = SimpleNamespace(
        setpoint_handler=setpoint_handler,
        connect=AsyncMock(return_value={"status": "connected", "connected": True}),
        get_aircraft_kind=MagicMock(return_value=AircraftKind.MULTICOPTER),
        wait_for_telemetry_ready=AsyncMock(
            return_value={"state": "ready", "ready": True, "source": "mavsdk"}
        ),
        start_offboard_mode=AsyncMock(
            return_value={
                "command": "start_offboard_mode",
                "status": "failed",
                "executed": False,
                "simulated": False,
                "blocked": False,
                "degraded": False,
                "reason": "mavsdk_action_failed",
                "steps": [],
                "errors": ["PX4 rejected Offboard mode"],
            }
        ),
        stop_offboard_mode=AsyncMock(),
    )

    bind_image_source(ctrl)
    with patch('classes.app_controller.Follower', return_value=follower_manager) as factory:
        factory.get_mode_info.return_value = FollowerFactory.get_follower_info("mc_velocity_position")
        result = await ctrl.connect_px4()

    assert ctrl.following_active is False
    assert result["errors"]
    assert any("PX4 rejected Offboard mode" in error for error in result["errors"])
    ctrl.px4_interface.stop_offboard_mode.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_px4_rechecks_target_readiness_after_telemetry_wait(monkeypatch):
    """A target that becomes stale during startup must never enter Offboard."""
    monkeypatch.setattr(
        'classes.app_controller.Parameters.TARGET_POSITION_MODE',
        'initial',
        raising=False,
    )

    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = False
    ctrl.follower = None
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    ctrl.tracker = SimpleNamespace(normalized_center=(0.5, 0.5))
    ctrl.telemetry_handler = SimpleNamespace(follower=None)
    ctrl._apply_pending_follower_config = AsyncMock(
        return_value={"applied_count": 0}
    )
    stale_readiness = {
        "usable_for_following": False,
        "tracker_requires_video": True,
        "video_frame_status": {
            "usable_for_following": False,
            "reason": "frame_stale",
        },
        "reason": "Video frame is not usable for following: frame_stale",
    }

    async def telemetry_ready_after_target_stales():
        ctrl._get_follow_start_readiness = MagicMock(
            return_value=stale_readiness
        )
        return {"state": "ready", "ready": True, "source": "mavsdk"}

    follower_manager = _follower_manager_stub()
    ctrl.px4_interface = SimpleNamespace(
        setpoint_handler=follower_manager.follower.setpoint_handler,
        connect=AsyncMock(return_value={"status": "connected", "connected": True}),
        get_aircraft_kind=MagicMock(return_value=AircraftKind.MULTICOPTER),
        wait_for_telemetry_ready=AsyncMock(
            side_effect=telemetry_ready_after_target_stales
        ),
        start_offboard_mode=AsyncMock(),
        stop_offboard_mode=AsyncMock(),
    )

    bind_image_source(ctrl)
    with patch('classes.app_controller.Follower', return_value=follower_manager) as factory:
        factory.get_mode_info.return_value = FollowerFactory.get_follower_info("mc_velocity_position")
        result = await ctrl.connect_px4()

    assert ctrl.following_active is False
    assert result["precondition"] == {
        "code": "video_or_tracker_not_fresh",
        "stage": "before_offboard",
        "reason": "Video frame is not usable for following: frame_stale",
    }
    assert result["tracker_readiness_before_offboard"] == stale_readiness
    ctrl.px4_interface.start_offboard_mode.assert_not_awaited()
    ctrl.px4_interface.stop_offboard_mode.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_px4_rejects_low_altitude_before_offboard():
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = False
    ctrl.follower = None
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    ctrl.tracker = SimpleNamespace(normalized_center=(0.5, 0.5))
    ctrl.telemetry_handler = SimpleNamespace(follower=None)
    ctrl._apply_pending_follower_config = AsyncMock(return_value={"applied_count": 0})
    follower_manager = _follower_manager_stub()
    follower_manager.follower.altitude_limits = SimpleNamespace(
        safety_enabled=True, min_altitude=3.0, max_altitude=120.0, warning_buffer=2.0,
    )
    ctrl.px4_interface = SimpleNamespace(
        setpoint_handler=follower_manager.follower.setpoint_handler,
        current_altitude=3.0,
        connect=AsyncMock(return_value={"status": "connected", "connected": True}),
        get_aircraft_kind=MagicMock(return_value=AircraftKind.MULTICOPTER),
        wait_for_telemetry_ready=AsyncMock(return_value={"state": "ready", "ready": True, "source": "mavsdk"}),
        start_offboard_mode=AsyncMock(),
        stop_offboard_mode=AsyncMock(),
    )

    bind_image_source(ctrl)
    with patch('classes.app_controller.Follower', return_value=follower_manager) as factory:
        factory.get_mode_info.return_value = FollowerFactory.get_follower_info("mc_velocity_position")
        result = await ctrl.connect_px4()

    assert result["precondition"]["code"] == "following_altitude_below_start_margin"
    assert result["precondition"]["stage"] == "before_offboard"
    assert ctrl.following_active is False
    ctrl.px4_interface.start_offboard_mode.assert_not_awaited()
    ctrl.px4_interface.stop_offboard_mode.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_px4_refuses_follow_when_link_has_no_usable_telemetry():
    """Vehicle discovery alone is insufficient for Offboard activation."""
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = False
    ctrl.follower = None
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    ctrl.telemetry_handler = SimpleNamespace(follower=None)
    ctrl._apply_pending_follower_config = AsyncMock(
        return_value={"applied_count": 0}
    )
    ctrl.px4_interface = SimpleNamespace(
        connect=AsyncMock(return_value={"status": "connected", "connected": True}),
        get_aircraft_kind=MagicMock(return_value=AircraftKind.MULTICOPTER),
        wait_for_telemetry_ready=AsyncMock(
            return_value={
                "state": "failed",
                "ready": False,
                "source": "mavsdk",
                "last_error": "no complete sample",
            }
        ),
        stop_offboard_mode=AsyncMock(),
    )

    bind_image_source(ctrl)
    result = await ctrl.connect_px4()

    assert ctrl.following_active is False
    assert result["px4_telemetry"]["state"] == "failed"
    assert any("telemetry is not ready" in error for error in result["errors"])
    ctrl.px4_interface.stop_offboard_mode.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_px4_starts_offboard_commander_instead_of_setpoint_sender(monkeypatch):
    """Successful follow activation starts the commander heartbeat owner."""
    monkeypatch.setattr(
        'classes.app_controller.Parameters.TARGET_POSITION_MODE',
        'initial',
        raising=False,
    )

    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = False
    ctrl.follower = None
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    ctrl.tracker = SimpleNamespace(normalized_center=(0.5, 0.5))
    ctrl.telemetry_handler = SimpleNamespace(follower=None)
    ctrl._apply_pending_follower_config = AsyncMock(
        return_value={"applied_count": 0}
    )
    follower_manager = _follower_manager_stub()
    setpoint_handler = follower_manager.follower.setpoint_handler
    ctrl.px4_interface = SimpleNamespace(
        setpoint_handler=setpoint_handler,
        connect=AsyncMock(return_value={"status": "connected", "connected": True}),
        get_aircraft_kind=MagicMock(return_value=AircraftKind.MULTICOPTER),
        wait_for_telemetry_ready=AsyncMock(
            return_value={"state": "ready", "ready": True, "source": "mavsdk"}
        ),
        get_connection_status=MagicMock(
            return_value={"status": "connected", "connected": True}
        ),
        start_offboard_mode=AsyncMock(
            return_value={
                "command": "start_offboard_mode",
                "status": "executed",
                "executed": True,
                "simulated": False,
                "blocked": False,
                "degraded": False,
                "reason": "mavsdk_action_completed",
                "steps": [],
                "errors": [],
            }
        ),
        stop_offboard_mode=AsyncMock(),
    )
    commander = SimpleNamespace(
        setpoint_handler=setpoint_handler,
        start=AsyncMock(return_value=True),
        stop=AsyncMock(),
        get_status=MagicMock(return_value={"running": True}),
    )

    bind_image_source(ctrl)
    with patch('classes.app_controller.Follower', return_value=follower_manager) as factory, \
            patch('classes.app_controller.OffboardCommander', return_value=commander) as commander_ctor:
        factory.get_mode_info.return_value = FollowerFactory.get_follower_info("mc_velocity_position")
        result = await ctrl.connect_px4()

    assert result["errors"] == []
    assert ctrl.following_active is True
    assert ctrl.offboard_commander is commander
    assert ctrl.setpoint_sender is None
    commander.start.assert_awaited_once()
    commander_ctor.assert_called_once()
    assert callable(commander_ctor.call_args.kwargs["on_failure_threshold"])
    assert result["offboard_action"]["executed"] is True
    assert any("start command acknowledged" in step for step in result["steps"])


@pytest.mark.asyncio
async def test_connect_px4_rejects_circuit_breaker_before_px4_connection(
    monkeypatch,
):
    """Command inhibition must reject before MAVSDK or follower construction."""
    monkeypatch.setattr(
        Parameters,
        "FOLLOWER_CIRCUIT_BREAKER",
        True,
        raising=False,
    )
    monkeypatch.setattr(
        'classes.app_controller.Parameters.TARGET_POSITION_MODE',
        'initial',
        raising=False,
    )

    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = False
    ctrl.follower = None
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    ctrl.tracker = SimpleNamespace(normalized_center=(0.5, 0.5))
    ctrl.telemetry_handler = SimpleNamespace(follower=None)
    ctrl._apply_pending_follower_config = AsyncMock(
        return_value={"applied_count": 0}
    )
    follower_manager = _follower_manager_stub()
    setpoint_handler = follower_manager.follower.setpoint_handler
    ctrl.px4_interface = SimpleNamespace(
        setpoint_handler=setpoint_handler,
        connect=AsyncMock(return_value={"status": "connected", "connected": True}),
        get_aircraft_kind=MagicMock(return_value=AircraftKind.MULTICOPTER),
        wait_for_telemetry_ready=AsyncMock(
            return_value={"state": "ready", "ready": True, "source": "mavsdk"}
        ),
        get_connection_status=MagicMock(
            return_value={"status": "connected", "connected": True}
        ),
        start_offboard_mode=AsyncMock(
            return_value={
                "command": "start_offboard_mode",
                "status": "simulated",
                "executed": False,
                "simulated": True,
                "blocked": True,
                "degraded": False,
                "reason": "circuit_breaker_active",
                "steps": ["Offboard start intercepted"],
                "errors": [],
            }
        ),
        stop_offboard_mode=AsyncMock(),
    )
    commander = SimpleNamespace(
        setpoint_handler=setpoint_handler,
        start=AsyncMock(return_value=True),
        stop=AsyncMock(),
        get_status=MagicMock(return_value={"running": True}),
    )

    with patch('classes.app_controller.Follower', return_value=follower_manager) as factory, \
            patch('classes.app_controller.OffboardCommander', return_value=commander):
        factory.get_mode_info.return_value = FollowerFactory.get_follower_info('mc_velocity_position')
        result = await ctrl.connect_px4()

    assert result["errors"]
    assert ctrl.following_active is False
    assert result["precondition"]["code"] == "circuit_breaker_command_inhibit_active"
    assert "offboard_action" not in result
    ctrl.px4_interface.connect.assert_not_awaited()
    ctrl.px4_interface.wait_for_telemetry_ready.assert_not_awaited()
    ctrl.px4_interface.start_offboard_mode.assert_not_awaited()
    commander.start.assert_not_awaited()
    ctrl.px4_interface.stop_offboard_mode.assert_not_awaited()


@pytest.mark.asyncio
async def test_follow_target_fails_closed_without_offboard_commander():
    """Frame-loop code must not fall back to direct PX4 sends if commander is absent."""
    ctrl = object.__new__(AppController)
    ctrl.tracker = _external_non_video_tracker()
    ctrl.tracking_started = False
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub()
    ctrl.get_tracker_output = MagicMock(return_value=_active_gimbal_output())
    ctrl.px4_interface = SimpleNamespace(
        send_attitude_rate_commands=AsyncMock(return_value=True),
        send_velocity_body_offboard_commands=AsyncMock(return_value=True),
    )
    ctrl.offboard_commander = None

    result = await ctrl.follow_target()

    assert result is False
    _assert_no_frame_loop_px4_send(ctrl)


@pytest.mark.asyncio
async def test_disconnect_stops_offboard_commander_before_offboard_stop():
    """Disconnect must stop the heartbeat owner before leaving Offboard."""
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.follower = SimpleNamespace(get_status_report=MagicMock(return_value="status"))
    ctrl.setpoint_sender = None
    events = []

    async def stop_commander(*, publish_final):
        events.append(("commander", publish_final))
        return True

    async def stop_offboard():
        events.append(("offboard", None))
        return {"executed": True}
        return {"executed": True}

    ctrl.offboard_commander = SimpleNamespace(
        get_status=MagicMock(return_value={"running": True}),
        stop=AsyncMock(side_effect=stop_commander),
    )
    ctrl.px4_interface = SimpleNamespace(stop_offboard_mode=AsyncMock(side_effect=stop_offboard))

    result = await ctrl._disconnect_px4_internal()

    assert result["errors"] == []
    assert ctrl.offboard_commander is None
    assert ctrl.following_active is False
    assert events == [("commander", True), ("offboard", None)]


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel_first", [False, True])
async def test_concurrent_follow_teardown_blocks_guidance_and_preserves_original_reason(cancel_first):
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl._following_session_id = "session-1"
    ctrl._following_session_aircraft_uid = "aircraft-1"
    ctrl.follower = SimpleNamespace(get_status_report=lambda: "test")
    ctrl.telemetry_handler = SimpleNamespace(follower=ctrl.follower)
    ctrl.setpoint_sender = None
    stopping = asyncio.Event()
    release = asyncio.Event()

    async def stop_commander(**_):
        stopping.set()
        await release.wait()
        return True

    ctrl.offboard_commander = SimpleNamespace(get_status=lambda: {}, stop=AsyncMock(side_effect=stop_commander))
    commander = ctrl.offboard_commander
    ctrl.px4_interface = SimpleNamespace(stop_offboard_mode=AsyncMock(return_value={"executed": True}))
    first = asyncio.create_task(ctrl._disconnect_px4_internal(reason_code="invalid_camera_geometry"))
    ctrl._continuity_watchdog_task = first
    await stopping.wait()
    assert ctrl._following_stopping
    assert ctrl._prepare_following_target_transition("operator_target_retarget") == {
        "prepared": False, "reason": "following_stop_pending",
    }
    assert await ctrl._dispatch_tracker_output_on_flight_loop(_active_gimbal_output()) is False
    second = asyncio.create_task(ctrl._disconnect_px4_internal(reason_code="command_publisher_unhealthy"))
    await asyncio.sleep(0)
    if cancel_first:
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
    release.set()
    if cancel_first:
        first_result = second_result = await second
    else:
        first_result, second_result = await asyncio.gather(first, second)
    assert first_result == second_result and not first_result["errors"]
    commander.stop.assert_awaited_once()
    ctrl.px4_interface.stop_offboard_mode.assert_awaited_once()
    assert ctrl._last_following_handoff == {
        "follow_session_id": "session-1", "aircraft_uid": "aircraft-1",
        "reason_code": "invalid_camera_geometry", "result": "confirmed_hold", "execution_mode": "PX4",
    }
    assert not ctrl._following_stopping
    assert ctrl._prepare_following_target_transition("operator_target_retarget")["prepared"]
    assert await ctrl._disconnect_px4_internal(reason_code="operator_stop") == first_result
    ctrl.px4_interface.stop_offboard_mode.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_teardown_waiters_do_not_implicitly_retry():
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.follower = None
    ctrl.setpoint_sender = None
    release = asyncio.Event()
    calls = 0

    async def stop_offboard():
        nonlocal calls
        calls += 1
        await release.wait()
        return {"errors": ["temporary transport failure"]}

    ctrl.px4_interface = SimpleNamespace(stop_offboard_mode=stop_offboard)
    first = asyncio.create_task(ctrl._disconnect_px4_internal())
    await asyncio.sleep(0)
    second = asyncio.create_task(ctrl._disconnect_px4_internal())
    release.set()
    first_result, second_result = await asyncio.gather(first, second)
    assert first_result == second_result and first_result["errors"]
    assert calls == 1
    assert (await ctrl._disconnect_px4_internal()) == first_result
    assert calls == 1


@pytest.mark.asyncio
async def test_native_stop_retries_only_the_retained_failed_owner():
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = False
    ctrl._last_following_handoff = {
        "follow_session_id": "session-1", "aircraft_uid": "aircraft-1",
        "reason_code": "operator_stop", "result": "failed", "execution_mode": "PX4",
    }
    ctrl._following_teardown_context = {
        "follow_session_id": "session-1", "aircraft_uid": "aircraft-1",
        "connection_generation": "generation-1", "reason_code": "operator_stop",
        "execution_mode": "PX4",
    }
    ctrl.px4_interface = SimpleNamespace(get_aircraft_identity=lambda: {
        "autopilot_uid": "aircraft-1", "connection_generation": "generation-1",
    })
    ctrl._activate_offboard_commander_failsafe_defaults = MagicMock()
    ctrl._disconnect_px4_internal = AsyncMock(return_value={"steps": [], "errors": []})

    async def run(operation):
        return await operation()

    ctrl._run_on_flight_event_loop = run
    result = await ctrl.stop_native_following("session-1", "aircraft-1")
    assert not result["errors"]
    ctrl._disconnect_px4_internal.assert_awaited_once_with(
        commander_publish_final=True, attempt_offboard_stop=True, retry_failed=True,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("execution_mode", ["PX4", "COMMAND_PREVIEW"])
@pytest.mark.parametrize("stop_fails", [False, True])
async def test_follow_stop_reopens_target_selection_only_after_clean_teardown(execution_mode, stop_fails):
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl._tracker_model_state_lock = threading.RLock()
    ctrl.following_active = True
    ctrl.following_execution_mode = execution_mode
    ctrl._following_session_id = "completed-session"
    ctrl.follower = SimpleNamespace(get_status_report=lambda: "test")
    ctrl.telemetry_handler = SimpleNamespace(follower=ctrl.follower)
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    ctrl.px4_interface = SimpleNamespace(stop_offboard_mode=AsyncMock(
        return_value={"executed": not stop_fails, "errors": ["Hold unconfirmed"] if stop_fails else []},
    ))
    ctrl.tracker = MagicMock(is_external_tracker=False)
    ctrl.tracking_started = True
    ctrl.smart_mode_active = False
    ctrl.current_frame = np.zeros((80, 160, 3), dtype=np.uint8)

    result = await ctrl._disconnect_px4_internal()
    handoff = dict(ctrl._last_following_handoff)
    failed = stop_fails and execution_mode == "PX4"
    assert bool(result["errors"]) == failed
    assert not ctrl.following_active
    assert ctrl._following_stopping is False
    selection = await ctrl.start_tracking({"x": 40, "y": 20, "width": 40, "height": 20})
    if failed:
        assert not selection["started"]
        assert selection["reason"] == "following_hold_unconfirmed"
        ctrl.tracker.start_tracking.assert_not_called()
        return
    assert selection["started"] and selection["retargeted"]
    assert ctrl.tracking_started
    ctrl.tracker.start_tracking.assert_called_once()
    assert ctrl._last_following_handoff == handoff
    assert not ctrl.following_active


@pytest.mark.asyncio
async def test_live_publication_owner_keeps_target_selection_blocked_after_stop_failure():
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.follower = None
    ctrl.setpoint_sender = None
    commander = SimpleNamespace(get_status=lambda: {}, stop=AsyncMock(return_value=False))
    ctrl.offboard_commander = commander
    ctrl.px4_interface = SimpleNamespace(stop_offboard_mode=AsyncMock(return_value={"executed": True}))
    result = await ctrl._disconnect_px4_internal()
    assert result["errors"]
    assert ctrl.offboard_commander is commander
    assert not ctrl._following_stopping
    assert ctrl._last_following_handoff["result"] == "failed"
    assert ctrl._following_teardown_context
    assert not ctrl._prepare_following_target_transition("operator_target_retarget")["prepared"]


@pytest.mark.asyncio
async def test_failed_offboard_stop_can_be_explicitly_retried_without_reopening_admission():
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.follower = None
    ctrl.setpoint_sender = None
    ctrl.offboard_commander = None
    outcomes = [
        {"errors": ["temporary transport failure"]},
        {"executed": True},
    ]
    ctrl.px4_interface = SimpleNamespace(
        stop_offboard_mode=AsyncMock(side_effect=outcomes),
    )

    first = await ctrl._disconnect_px4_internal(reason_code="operator_stop")
    assert first["errors"]
    assert not ctrl._following_stopping
    assert ctrl._following_offboard_cleanup_required
    assert not ctrl._prepare_following_target_transition("operator_target_retarget")["prepared"]

    second = await ctrl._disconnect_px4_internal(reason_code="different_reason", retry_failed=True)
    assert second["errors"] == []
    assert ctrl.px4_interface.stop_offboard_mode.await_count == 2
    assert not ctrl._following_stopping
    assert not ctrl._following_offboard_cleanup_required
    assert ctrl._last_following_handoff["reason_code"] == "operator_stop"
    assert ctrl._last_following_handoff["result"] == "confirmed_hold"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["gm_velocity_chase", "gm_velocity_vector"])
@pytest.mark.parametrize("accepted", [False, True])
async def test_dispatch_records_only_successfully_submitted_shaped_gimbal_command(mode, accepted):
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub()
    _prepare_dispatch_controller(ctrl, _active_gimbal_output())
    original = _command_intent(fields={"vel_body_fwd": .5, "vel_body_right": .2,
                                     "vel_body_down": -.1, "yawspeed_deg_s": 4.0})
    original = CommandIntent(profile_name=mode, control_type=original.control_type,
                             fields=original.fields, source="test")
    ctrl.follower.get_last_command_intent.return_value = original
    shaped = dict(original.fields, vel_body_fwd=.1)
    concrete = SimpleNamespace(_geometry_invalid=None, _safety_rejection=None,
                               limit_authorized_command=MagicMock(return_value=shaped),
                               record_submitted_command=MagicMock())
    concrete.limit_session_control_command = lambda fields: fields
    from classes.followers.base_follower import BaseFollower
    concrete.prepare_authorized_command = lambda fields, loss_decay: BaseFollower.prepare_shaped_authorized_command(concrete, fields, loss_decay=loss_decay)
    concrete.on_command_submitted = concrete.record_submitted_command
    ctrl.follower.follower = concrete
    ctrl.offboard_commander = _commander_stub()
    ctrl.offboard_commander.submit_intent.return_value = accepted
    ctrl._stop_following_after_continuity_failure = AsyncMock()
    assert await ctrl._dispatch_tracker_output_on_flight_loop(_active_gimbal_output()) is accepted
    submitted = ctrl.offboard_commander.submit_intent.call_args.args[0]
    assert submitted.fields == shaped
    if accepted:
        concrete.record_submitted_command.assert_called_once_with(shaped)
        assert ctrl.get_target_continuity_status()["effective_command_fields"] == shaped
    else:
        concrete.record_submitted_command.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['bounded_horizontal_decay', 'authority_restore_ramp'])
async def test_confirmed_loss_restoration_reuses_the_normal_slew_limiter(reason):
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub()
    _prepare_dispatch_controller(ctrl, _active_gimbal_output())
    original = CommandIntent(profile_name='gm_velocity_vector', control_type='velocity_body_offboard',
                             fields=dict(vel_body_fwd=.5, vel_body_right=.1, vel_body_down=-.1, yawspeed_deg_s=4),
                             source='target_continuity', reason=reason)
    ctrl.follower.get_last_command_intent.return_value = original
    limited = dict(original.fields, vel_body_fwd=.1)
    concrete = SimpleNamespace(_geometry_invalid=None, _safety_rejection=None,
                               limit_authorized_command=MagicMock(return_value=limited),
                               guard_authorized_command=MagicMock(return_value=dict(original.fields)),
                               record_submitted_command=MagicMock())
    concrete.limit_session_control_command = lambda fields: fields
    from classes.followers.base_follower import BaseFollower
    concrete.prepare_authorized_command = lambda fields, loss_decay: BaseFollower.prepare_shaped_authorized_command(concrete, fields, loss_decay=loss_decay)
    concrete.on_command_submitted = concrete.record_submitted_command
    ctrl.follower.follower = concrete
    supervisor = MagicMock()
    supervisor.get_status.return_value = {'transition_phase': 'loss', 'target_transition_pending': False}
    supervisor.evaluate.return_value = SimpleNamespace(handoff_request=None, authorized_intent=original)
    ctrl._get_target_continuity_supervisor = lambda: supervisor
    ctrl.offboard_commander = _commander_stub()
    assert await ctrl._dispatch_tracker_output_on_flight_loop(_active_gimbal_output())
    submitted = ctrl.offboard_commander.submit_intent.call_args.args[0]
    if reason == 'bounded_horizontal_decay':
        concrete.limit_authorized_command.assert_not_called()
        concrete.guard_authorized_command.assert_called_once()
        assert submitted.fields['vel_body_down'] == submitted.fields['yawspeed_deg_s'] == 0
    else:
        concrete.limit_authorized_command.assert_called_once()
        concrete.guard_authorized_command.assert_not_called()
        assert submitted.fields == limited


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["_geometry_invalid", "_safety_rejection"])
async def test_hard_gimbal_rejection_cannot_enter_bounded_loss_recovery(failure):
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.follower = _follower_manager_stub()
    _prepare_dispatch_controller(ctrl)
    ctrl.follower.follower = SimpleNamespace(_geometry_invalid=None, _safety_rejection=None)
    setattr(ctrl.follower.follower, failure, "invalid-observation")
    ctrl.follower.follow_target.return_value = False
    ctrl.offboard_commander = _commander_stub()
    ctrl._stop_following_after_continuity_failure = AsyncMock()
    assert not await ctrl._dispatch_tracker_output_on_flight_loop(_active_gimbal_output())
    ctrl.offboard_commander.submit_intent.assert_not_called()
    ctrl._stop_following_after_continuity_failure.assert_awaited_once_with(
        "camera_geometry_invalid" if failure == "_geometry_invalid" else "follower_safety_rejected",
    )


@pytest.mark.asyncio
async def test_offboard_commander_failure_handler_stops_following_without_final_publish():
    """Sustained commander publish failures must stop local follow mode fail-closed."""
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = True
    ctrl.follower = SimpleNamespace(get_status_report=MagicMock(return_value="status"))
    ctrl.setpoint_sender = None
    events = []

    async def stop_commander(*, publish_final):
        events.append(("commander", publish_final))
        return True

    async def stop_offboard():
        events.append(("offboard", None))
        return {"executed": True}

    ctrl.offboard_commander = SimpleNamespace(
        get_status=MagicMock(return_value={"running": False, "health_state": "failed"}),
        stop=AsyncMock(side_effect=stop_commander),
    )
    ctrl.px4_interface = SimpleNamespace(stop_offboard_mode=AsyncMock(side_effect=stop_offboard))
    failure_status = {
        "failure_policy_triggered": True,
        "failure_policy_reason": "3 consecutive publish failures",
        "consecutive_failures": 3,
    }

    await ctrl._handle_offboard_commander_failure(failure_status)

    assert ctrl.following_active is False
    assert ctrl.offboard_commander is None
    assert ctrl.last_offboard_commander_failure["failure_policy_triggered"] is True
    assert ctrl.last_offboard_commander_failure["disconnect_result"]["errors"] == []
    assert events == [("commander", False), ("offboard", None)]


@pytest.mark.asyncio
async def test_sitl_commander_publish_failure_injection_awaits_cleanup_without_mavsdk_send():
    """Validation-only publish failures should trip cleanup without sending to PX4."""
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = True
    ctrl.last_offboard_commander_failure = None
    ctrl.follower = SimpleNamespace(get_status_report=MagicMock(return_value="status"))
    ctrl.setpoint_sender = None
    ctrl.px4_interface = SimpleNamespace(stop_offboard_mode=AsyncMock(return_value={"executed": True}))
    px4_publish_interface = SimpleNamespace(
        send_commands_unified=AsyncMock(return_value=True)
    )
    commander = OffboardCommander(
        px4_publish_interface,
        setpoint_handler=object(),
        command_failure_threshold=3,
    )
    commander.running = True
    ctrl.offboard_commander = commander

    result = await ctrl.inject_commander_publish_failure_for_validation(
        source="unit.commander_failure",
        reason="sitl_commander_publish_failure",
        metadata={"scenario": "commander_publish_failure"},
    )

    px4_publish_interface.send_commands_unified.assert_not_awaited()
    ctrl.px4_interface.stop_offboard_mode.assert_awaited_once()
    assert result["accepted"] is True
    assert result["following_active"] is False
    assert result["injection"]["applied_failure_count"] == 3
    assert result["offboard_commander_before"]["running"] is True
    assert result["offboard_commander_after"]["running"] is False
    assert result["offboard_commander_after"]["health_state"] == "failed"
    assert result["offboard_commander_after"]["consecutive_failures"] == 3
    assert result["offboard_commander_after"]["failure_policy_triggered"] is True
    assert result["offboard_commander_failure"]["failure_policy_triggered"] is True
    assert result["disconnect_result"]["errors"] == []
    assert ctrl.offboard_commander is None
    assert ctrl.following_active is False


@pytest.mark.asyncio
async def test_sitl_mavsdk_disconnect_injection_marks_px4_and_records_stop_error():
    """MAVSDK disconnect injection should prove the local command path failed closed."""
    ctrl = object.__new__(AppController)
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl.following_active = True
    ctrl.last_offboard_commander_failure = None
    ctrl.follower = SimpleNamespace(get_status_report=MagicMock(return_value="status"))
    ctrl.setpoint_sender = None

    class PX4Probe:
        def __init__(self):
            self.validation_disconnect_active = False
            self.reason = None
            self.source = None
            self.disconnect_count = 0
            self.stop_offboard_calls = 0
            self.send_commands_unified = AsyncMock(return_value=True)

        def get_connection_status(self):
            if self.validation_disconnect_active:
                return {
                    "status": "validation_disconnected",
                    "connected": False,
                    "active_mode": False,
                    "validation_disconnect_active": True,
                    "disconnect_reason": self.reason,
                    "disconnect_source": self.source,
                    "disconnect_count": self.disconnect_count,
                    "last_error": f"MAVSDK disconnected - {self.reason}",
                    "system_address": "udpin://127.0.0.1:14540",
                    "uses_mavlink2rest": True,
                }
            return {
                "status": "connected",
                "connected": True,
                "active_mode": True,
                "validation_disconnect_active": False,
                "disconnect_count": self.disconnect_count,
                "last_error": None,
                "system_address": "udpin://127.0.0.1:14540",
                "uses_mavlink2rest": True,
            }

        async def inject_mavsdk_disconnect_for_validation(self, *, reason, source):
            self.validation_disconnect_active = True
            self.reason = reason
            self.source = source
            self.disconnect_count += 1
            return self.get_connection_status()

        async def stop_offboard_mode(self):
            self.stop_offboard_calls += 1
            raise RuntimeError(f"MAVSDK disconnected - {self.reason}")

    px4_probe = PX4Probe()
    commander = OffboardCommander(
        px4_probe,
        setpoint_handler=object(),
        command_failure_threshold=3,
    )
    commander.running = True
    ctrl.offboard_commander = commander
    ctrl.px4_interface = px4_probe

    result = await ctrl.inject_mavsdk_disconnect_for_validation(
        source="unit.mavsdk_disconnect",
        reason="sitl_mavsdk_disconnect",
        failure_count=1,
        metadata={"scenario": "mavsdk_disconnect"},
    )

    px4_probe.send_commands_unified.assert_not_awaited()
    assert px4_probe.stop_offboard_calls == 1
    assert result["accepted"] is True
    assert result["following_active"] is False
    assert result["injection"]["failure_mode"] == "local_mavsdk_command_disconnect"
    assert result["injection"]["requested_failure_count"] == 1
    assert result["injection"]["applied_failure_count"] == 3
    assert result["px4_connection_before"]["connected"] is True
    assert result["px4_connection_after"]["status"] == "validation_disconnected"
    assert result["px4_connection_after"]["validation_disconnect_active"] is True
    assert result["px4_connection_after"]["disconnect_reason"] == "sitl_mavsdk_disconnect"
    assert result["offboard_commander_before"]["running"] is True
    assert result["offboard_commander_after"]["running"] is False
    assert result["offboard_commander_after"]["health_state"] == "failed"
    assert result["offboard_commander_after"]["last_publish_reason"] == "sitl_mavsdk_disconnect"
    assert result["offboard_commander_failure"]["failure_policy_triggered"] is True
    assert result["disconnect_result"]["errors"] == [
        "Failed to stop offboard mode: MAVSDK disconnected - sitl_mavsdk_disconnect"
    ]
    assert ctrl.offboard_commander is None
    assert ctrl.following_active is False


@pytest.mark.asyncio
async def test_offboard_commander_failure_scheduler_uses_running_loop():
    """Commander failure callbacks must schedule cleanup on the app event loop."""
    ctrl = object.__new__(AppController)
    ctrl._app_event_loop = asyncio.get_running_loop()
    ctrl.following_active = True
    ctrl._handle_offboard_commander_failure = AsyncMock()

    status = {"failure_policy_triggered": True, "consecutive_failures": 3}
    ctrl._schedule_offboard_commander_failure(status)
    await asyncio.sleep(0.05)

    ctrl._handle_offboard_commander_failure.assert_awaited_once_with(status)


@pytest.mark.asyncio
async def test_follow_start_called_from_other_loop_runs_on_bound_flight_loop():
    owner_loop = asyncio.new_event_loop()
    owner_thread = _start_event_loop_thread(owner_loop)
    ctrl = object.__new__(AppController)
    ctrl._flight_event_loop = owner_loop
    ctrl._app_event_loop = owner_loop
    ctrl._follow_start_task = None
    observed = {}

    async def fake_connect(_guard, *, guidance_start_context):
        assert guidance_start_context is None
        observed["loop"] = asyncio.get_running_loop()
        observed["thread_id"] = threading.get_ident()
        future = observed["loop"].create_future()
        observed["loop"].call_soon(future.set_result, True)
        await future
        return {"steps": ["connected"], "errors": []}

    ctrl._connect_px4_on_flight_loop = fake_connect
    try:
        result = await ctrl.connect_px4()
    finally:
        owner_loop.call_soon_threadsafe(owner_loop.stop)
        owner_thread.join(timeout=2.0)
        owner_loop.close()

    assert result["errors"] == []
    assert observed["loop"] is owner_loop
    assert observed["thread_id"] == owner_thread.ident


@pytest.mark.asyncio
async def test_follower_dispatch_called_from_other_loop_is_owner_loop_atomic():
    owner_loop = asyncio.new_event_loop()
    owner_thread = _start_event_loop_thread(owner_loop)
    ctrl = object.__new__(AppController)
    ctrl._flight_event_loop = owner_loop
    ctrl._app_event_loop = owner_loop
    ctrl.validate_tracker_follower_compatibility = MagicMock(return_value=True)
    ctrl._record_tracker_dispatch_trace = MagicMock()
    observed = {}
    intent = CommandIntent(
        profile_name="test",
        control_type="velocity_body_offboard",
        fields={
            "vel_body_fwd": 0.0,
            "vel_body_right": 0.0,
            "vel_body_down": 0.0,
            "yawspeed_deg_s": 0.0,
        },
        source="test",
    )

    def follow_target(_output):
        observed["follower_loop"] = asyncio.get_running_loop()
        observed["follower_thread_id"] = threading.get_ident()
        return True

    def submit_intent(_intent):
        observed["commander_loop"] = asyncio.get_running_loop()
        observed["commander_thread_id"] = threading.get_ident()
        return True

    ctrl.follower = SimpleNamespace(
        follow_target=follow_target,
        get_last_command_intent=MagicMock(return_value=intent),
        get_control_type=MagicMock(return_value='velocity_body_offboard'),
        get_airframe_phase=MagicMock(return_value='multicopter'),
    )
    ctrl.offboard_commander = SimpleNamespace(
        submit_intent=submit_intent,
        get_status=MagicMock(return_value={
            'running': True,
            'task_active': True,
        }),
    )
    _prepare_dispatch_controller(ctrl)

    try:
        accepted = await ctrl._dispatch_tracker_output_to_follower(
            _active_position_output()
        )
    finally:
        owner_loop.call_soon_threadsafe(owner_loop.stop)
        owner_thread.join(timeout=2.0)
        owner_loop.close()

    assert accepted is True
    assert observed["follower_loop"] is owner_loop
    assert observed["commander_loop"] is owner_loop
    assert observed["follower_thread_id"] == owner_thread.ident
    assert observed["commander_thread_id"] == owner_thread.ident


@pytest.mark.asyncio
async def test_rejected_follower_update_invalidates_previous_commander_intent():
    ctrl = object.__new__(AppController)
    ctrl.validate_tracker_follower_compatibility = MagicMock(return_value=True)
    ctrl._record_tracker_dispatch_trace = MagicMock()
    ctrl.follower = SimpleNamespace(
        follow_target=MagicMock(return_value=False),
        get_last_command_intent=MagicMock(return_value=None),
        get_control_type=MagicMock(return_value='velocity_body_offboard'),
        get_airframe_phase=MagicMock(return_value='multicopter'),
    )
    ctrl.offboard_commander = _commander_stub()
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    accepted = await ctrl._dispatch_tracker_output_on_flight_loop(
        _active_position_output()
    )

    assert accepted is False
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        "follower_rejected_measurement"
    )


@pytest.mark.asyncio
async def test_incompatible_tracker_output_invalidates_previous_commander_intent():
    ctrl = object.__new__(AppController)
    ctrl.validate_tracker_follower_compatibility = MagicMock(return_value=False)
    ctrl._record_tracker_dispatch_trace = MagicMock()
    ctrl.follower = SimpleNamespace(
        follow_target=MagicMock(),
        get_control_type=MagicMock(return_value='velocity_body_offboard'),
        get_airframe_phase=MagicMock(return_value='multicopter'),
    )
    ctrl.offboard_commander = _commander_stub()
    follower = ctrl.follower
    _prepare_dispatch_controller(ctrl)
    ctrl._execute_target_continuity_handoff = AsyncMock()

    accepted = await ctrl._dispatch_tracker_output_on_flight_loop(
        _active_position_output()
    )

    assert accepted is False
    follower.follow_target.assert_not_called()
    ctrl._execute_target_continuity_handoff.assert_awaited_once_with(
        "tracker_follower_incompatible"
    )


@pytest.mark.asyncio
async def test_offboard_exit_callback_from_worker_thread_uses_app_loop():
    """MAVLink polling thread callbacks must schedule cleanup on the app loop."""
    ctrl = object.__new__(AppController)
    ctrl._app_event_loop = asyncio.get_running_loop()
    ctrl.following_active = True
    ctrl._following_session_id = 'fixture-follow-session'
    ctrl._handle_offboard_mode_exit = AsyncMock()

    worker = threading.Thread(
        target=ctrl._schedule_offboard_mode_exit,
        args=(393216, 196608),
    )
    worker.start()
    worker.join(timeout=2.0)
    await asyncio.sleep(0.05)

    assert not worker.is_alive()
    ctrl._handle_offboard_mode_exit.assert_awaited_once_with(393216, 196608, expected_session_id='fixture-follow-session')


def test_offboard_exit_callback_without_loop_fails_closed_locally():
    """If no loop is available, local following state is cleared synchronously."""
    ctrl = object.__new__(AppController)
    ctrl._app_event_loop = None
    ctrl.following_active = True
    ctrl._handle_offboard_mode_exit = AsyncMock()

    ctrl._schedule_offboard_mode_exit(393216, 196608)

    assert ctrl.following_active is False
    ctrl._handle_offboard_mode_exit.assert_not_awaited()


@pytest.mark.asyncio
async def test_target_continuity_handoff_records_confirmed_px4_stop():
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl._is_command_preview_session = MagicMock(return_value=False)
    ctrl._disconnect_px4_teardown = AsyncMock(
        return_value={
            "steps": ["Offboard mode stopped on PX4"],
            "errors": [],
            "offboard_stop_action": {"executed": True},
        }
    )
    supervisor = MagicMock()
    ctrl.target_continuity = supervisor
    ctrl._get_target_continuity_supervisor = MagicMock(return_value=supervisor)

    await ctrl._execute_target_continuity_handoff("target_evidence_absent")

    ctrl._disconnect_px4_teardown.assert_awaited_once()
    options = ctrl._disconnect_px4_teardown.call_args.kwargs
    assert options["commander_publish_final"] is False
    assert options["attempt_offboard_stop"] is True
    assert options["reset_continuity"] is False
    assert options["teardown_context"]["reason_code"] == "target_evidence_absent"
    supervisor.record_handoff_result.assert_called_once_with(
        success=True,
        detail="px4_offboard_stop_confirmed",
    )


@pytest.mark.asyncio
async def test_native_stop_clears_motion_before_waiting_for_camera_selection_barrier():
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl._following_session_id = "session-1"
    ctrl._following_session_aircraft_uid = "123"
    ctrl._following_session_connection_generation = 4
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl._activate_offboard_commander_failsafe_defaults = MagicMock()
    ctrl.px4_interface = SimpleNamespace(get_aircraft_identity=lambda: {
        "autopilot_uid": "123", "connection_generation": 4,
    })
    ctrl._disconnect_px4_internal = AsyncMock(return_value={"steps": [], "errors": []})

    async with ctrl._follower_state_lock:
        task = asyncio.create_task(ctrl.stop_native_following("session-1", "123"))
        await asyncio.sleep(0)
        ctrl._activate_offboard_commander_failsafe_defaults.assert_called_once_with(
            "operator_stop_pending"
        )
        assert ctrl._operator_stop_pending_session_id == "session-1"
        ctrl._disconnect_px4_internal.assert_not_awaited()
    await task
    ctrl._disconnect_px4_internal.assert_awaited_once()


@pytest.mark.asyncio
async def test_target_continuity_handoff_does_not_overstate_unconfirmed_stop():
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl._follower_state_lock = asyncio.Lock()
    ctrl._is_command_preview_session = MagicMock(return_value=False)
    ctrl._disconnect_px4_teardown = AsyncMock(
        return_value={"steps": ["local cleanup complete"], "errors": []}
    )
    supervisor = MagicMock()
    ctrl.target_continuity = supervisor
    ctrl._get_target_continuity_supervisor = MagicMock(return_value=supervisor)

    await ctrl._execute_target_continuity_handoff("target_evidence_absent")

    supervisor.record_handoff_result.assert_called_once_with(
        success=False,
        detail="handoff_not_confirmed",
    )


@pytest.mark.asyncio
async def test_cancel_activities_async_disconnects_before_clearing_tracking():
    """Operator cancel must stop PX4 following before clearing tracker state."""
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.tracking_started = True
    ctrl.segmentation_active = True
    ctrl.selected_bbox = (1, 2, 3, 4)
    ctrl.setpoint_sender = None
    ctrl.smart_tracker = None
    ctrl.tracker = MagicMock()
    ctrl.tracker.is_external_tracker = False
    ctrl.disconnect_px4 = AsyncMock(side_effect=_set_following_inactive(ctrl))

    result = await ctrl.cancel_activities_async()

    ctrl.disconnect_px4.assert_awaited_once()
    ctrl.tracker.stop_tracking.assert_called_once()
    ctrl.tracker.clear_external_override.assert_called_once()
    assert ctrl.tracking_started is False
    assert ctrl.segmentation_active is False
    assert result["errors"] == []


@pytest.mark.asyncio
async def test_keyboard_smart_mode_stops_following_before_sync_toggle():
    """Keyboard smart-mode toggle must stop following before clearing tracker state."""
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    events = []

    async def cancel_activities_async():
        events.append("cancel")
        ctrl.following_active = False
        return {"steps": ["stopped"], "errors": []}

    def toggle_smart_mode():
        events.append("toggle")

    ctrl.cancel_activities_async = AsyncMock(side_effect=cancel_activities_async)
    ctrl.toggle_smart_mode = MagicMock(side_effect=toggle_smart_mode)

    await ctrl.handle_key_input_async(ord('s'), None)

    assert events == ["cancel", "toggle"]
    ctrl.cancel_activities_async.assert_awaited_once()
    ctrl.toggle_smart_mode.assert_called_once()


@pytest.mark.asyncio
async def test_start_offboard_mode_api_reports_failure_when_controller_returns_errors():
    """The start-Offboard API must not return success for failed controller activation."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        px4_interface=SimpleNamespace(current_altitude=40.0),
        tracker=object(),
        video_handler=SimpleNamespace(
            get_frame_status=lambda: {
                "usable_for_following": True,
                "replay_source": False,
            }
        ),
        get_tracker_output=MagicMock(return_value=_active_position_output()),
        connect_px4=AsyncMock(return_value={
            "steps": ["initial setpoint sent"],
            "errors": ["OffboardCommander configuration validation failed"],
        }),
    )

    result = await handler._execute_offboard_start_action()

    assert result["status"] == "failure"
    assert "OffboardCommander configuration validation failed" in result["error"]
    assert result["details"]["final_state"] == "inactive"
    assert result["action_audit"]["action_type"] == "offboard_start"
    assert result["action_audit"]["status"] == "failure"
    assert result["action_audit"]["canonical_route"] == "/api/v1/actions/offboard-start"


@pytest.mark.asyncio
async def test_start_offboard_mode_api_blocks_unusable_tracker_output():
    """Direct API starts must fail closed when tracker output is stale/unusable."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        px4_interface=object(),
        tracker=object(),
        video_handler=object(),
        _tracker_requires_video_for_following=lambda: False,
        get_tracker_output=MagicMock(return_value=_stale_gimbal_output()),
        connect_px4=AsyncMock(),
    )

    result = await handler._execute_offboard_start_action()

    assert result["status"] == "failure"
    assert "Tracker output is stale" in result["error"]
    assert result["details"]["tracker_runtime"]["usable_for_following"] is False
    assert result["action_audit"]["status"] == "failure"
    handler.app_controller.connect_px4.assert_not_awaited()


@pytest.mark.asyncio
async def test_stop_offboard_mode_api_is_idempotent_when_inactive():
    """Internal stop-Offboard executor must be safe when already inactive."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        disconnect_px4=AsyncMock(),
    )

    result = await handler._execute_offboard_stop_action()
    action = await handler.get_action_resource(result["action_audit"]["action_id"])

    assert result["status"] == "success"
    assert result["details"]["was_active"] is False
    assert result["details"]["final_state"] == "inactive"
    assert result["details"]["errors"] == []
    assert result["action_audit"]["action_type"] == "offboard_stop"
    assert result["action_audit"]["canonical_route"] == "/api/v1/actions/offboard-stop"
    assert action["source"] == "internal_compatibility"
    assert action["following_active_before"] is False
    assert action["following_active_after"] is False
    handler.app_controller.disconnect_px4.assert_not_awaited()


@pytest.mark.asyncio
async def test_stop_offboard_mode_api_disconnects_when_active():
    """Legacy stop-Offboard API should delegate active cleanup to AppController."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)

    async def disconnect():
        controller.following_active = False
        return {"steps": ["stopped"], "errors": []}

    controller.disconnect_px4 = AsyncMock(side_effect=disconnect)
    handler.app_controller = controller

    result = await handler._execute_offboard_stop_action()
    action = await handler.get_action_resource(result["action_audit"]["action_id"])

    assert result["status"] == "success"
    assert result["details"]["initial_state"] == "active"
    assert result["details"]["final_state"] == "inactive"
    assert result["details"]["was_active"] is True
    assert result["details"]["errors"] == []
    assert result["action_audit"]["action_type"] == "offboard_stop"
    assert result["action_audit"]["status"] == "success"
    assert result["action_audit"]["canonical_route"] == "/api/v1/actions/offboard-stop"
    assert action["following_active_before"] is True
    assert action["following_active_after"] is False
    controller.disconnect_px4.assert_awaited_once()


@pytest.mark.asyncio
async def test_stop_offboard_mode_api_reports_disconnect_warnings_as_failure():
    """Legacy stop-Offboard API must not hide cleanup warnings as success."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)

    async def disconnect():
        controller.following_active = False
        return {"steps": ["stopped"], "errors": ["Failed to stop offboard mode: link down"]}

    controller.disconnect_px4 = AsyncMock(side_effect=disconnect)
    handler.app_controller = controller

    result = await handler._execute_offboard_stop_action()
    action = await handler.get_action_resource(result["action_audit"]["action_id"])

    assert result["status"] == "failure"
    assert result["error"] == "Failed to stop offboard mode: link down"
    assert result["details"]["final_state"] == "inactive"
    assert result["action_audit"]["status"] == "failure"
    assert action["status"] == "failure"
    assert action["following_active_after"] is False
    controller.disconnect_px4.assert_awaited_once()


@pytest.mark.asyncio
async def test_stop_offboard_mode_api_fails_if_following_remains_active():
    """Legacy stop-Offboard API must fail closed when local following stays active."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(
        following_active=True,
        disconnect_px4=AsyncMock(return_value={"steps": ["stopped"], "errors": []}),
    )
    handler.app_controller = controller

    result = await handler._execute_offboard_stop_action()
    action = await handler.get_action_resource(result["action_audit"]["action_id"])

    assert result["status"] == "failure"
    assert result["details"]["final_state"] == "active"
    assert result["error"] == "Offboard stop command returned with following still active."
    assert result["action_audit"]["status"] == "failure"
    assert action["following_active_after"] is True
    controller.disconnect_px4.assert_awaited_once()


@pytest.mark.asyncio
async def test_stop_offboard_mode_api_emergency_cleanup_on_disconnect_exception():
    """Legacy stop-Offboard API keeps its emergency cleanup fallback."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    offboard_commander = SimpleNamespace(stop=AsyncMock())
    setpoint_sender = SimpleNamespace(stop=MagicMock())
    controller = SimpleNamespace(
        following_active=True,
        disconnect_px4=AsyncMock(side_effect=RuntimeError("disconnect failed")),
        offboard_commander=offboard_commander,
        setpoint_sender=setpoint_sender,
        follower=object(),
    )
    handler.app_controller = controller

    result = await handler._execute_offboard_stop_action()
    action = await handler.get_action_resource(result["action_audit"]["action_id"])

    assert result["status"] == "failure"
    assert result["error"] == "disconnect failed"
    assert result["details"]["initial_state"] == "active"
    assert result["details"]["final_state"] == "inactive"
    assert result["details"]["was_active"] is True
    assert result["details"]["exception_type"] == "RuntimeError"
    assert controller.following_active is False
    assert controller.offboard_commander is None
    assert controller.setpoint_sender is None
    assert controller.follower is None
    assert result["action_audit"]["action_type"] == "offboard_stop"
    assert result["action_audit"]["status"] == "failure"
    assert action["error"] == "disconnect failed"
    offboard_commander.stop.assert_awaited_once_with(publish_final=True)
    setpoint_sender.stop.assert_called_once()


@pytest.mark.asyncio
async def test_stop_offboard_mode_api_reports_cleanup_failure():
    """Emergency cleanup failures should remain visible in the stop result."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    offboard_commander = SimpleNamespace(
        stop=AsyncMock(side_effect=RuntimeError("cleanup failed"))
    )
    controller = SimpleNamespace(
        following_active=True,
        disconnect_px4=AsyncMock(side_effect=RuntimeError("disconnect failed")),
        offboard_commander=offboard_commander,
        setpoint_sender=SimpleNamespace(stop=MagicMock()),
        follower=object(),
    )
    handler.app_controller = controller

    result = await handler._execute_offboard_stop_action()
    action = await handler.get_action_resource(result["action_audit"]["action_id"])

    assert result["status"] == "failure"
    assert result["error"] == (
        "disconnect failed; Emergency cleanup failed: cleanup failed"
    )
    assert result["details"]["final_state"] == "active"
    assert result["details"]["was_active"] is True
    assert result["details"]["errors"] == [
        "disconnect failed",
        "Emergency cleanup failed: cleanup failed",
    ]
    assert result["details"]["cleanup_errors"] == [
        "Emergency cleanup failed: cleanup failed",
    ]
    assert action["error"] == result["error"]
    assert controller.following_active is True
    offboard_commander.stop.assert_awaited_once_with(publish_final=True)
    handler.logger.error.assert_any_call("❌ Emergency cleanup failed: cleanup failed")


@pytest.mark.asyncio
async def test_stop_offboard_mode_api_handles_unreadable_final_state():
    """The legacy final-state fallback should survive unreadable state access."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()

    class UnreadableFinalStateController:
        def __init__(self):
            self._following_active = True
            self._reads = 0
            self.disconnect_px4 = AsyncMock(side_effect=RuntimeError("disconnect failed"))
            self.offboard_commander = None
            self.setpoint_sender = None
            self.follower = None

        @property
        def following_active(self):
            self._reads += 1
            if self._reads >= 4:
                raise BaseException("state unavailable")
            return self._following_active

        @following_active.setter
        def following_active(self, value):
            self._following_active = value

    controller = UnreadableFinalStateController()
    handler.app_controller = controller

    result = await handler._execute_offboard_stop_action()

    assert result["status"] == "failure"
    assert result["error"] == "disconnect failed"
    assert result["details"]["initial_state"] == "active"
    assert result["details"]["final_state"] == "unknown"
    assert result["details"]["was_active"] is True
    assert controller._following_active is False


@pytest.mark.asyncio
async def test_api_v1_offboard_stop_action_dry_run_does_not_execute_legacy_route():
    """Dry-run stop requests must validate without stopping Offboard."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=True)
    handler._execute_offboard_stop_action = AsyncMock()
    response = Response()

    result = await handler.stop_offboard_action(
        APIActionRequest(dry_run=True, source="operator_test"),
        response,
    )

    assert response.status_code == 200
    assert result["action_type"] == "offboard_stop"
    assert result["status"] == "validated"
    assert result["accepted"] is True
    assert result["executed"] is False
    assert result["following_active_before"] is True
    assert result["following_active_after"] is True
    assert result["result"]["would_execute"] == "api_legacy_control_routes.stop_offboard_mode"
    handler._execute_offboard_stop_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_offboard_stop_action_requires_confirmation_before_mutation():
    """Typed Offboard stop requires explicit confirmation unless dry-run."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=True)
    handler._execute_offboard_stop_action = AsyncMock()
    response = Response()

    result = await handler.stop_offboard_action(APIActionRequest(), response)
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_CONFIRMATION_REQUIRED"
    assert payload["detail"]["action_type"] == "offboard_stop"
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["accepted"] is False
    assert action["executed"] is False
    assert action["status"] == "failure"
    handler._execute_offboard_stop_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_offboard_stop_action_requires_idempotency_key():
    """Confirmed Offboard stop mutations must be idempotent before execution."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=True)
    handler._execute_offboard_stop_action = AsyncMock()

    result = await handler.stop_offboard_action(
        APIActionRequest(confirm=True, source="operator_test"),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_IDEMPOTENCY_KEY_REQUIRED"
    assert payload["detail"]["action_type"] == "offboard_stop"
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["accepted"] is False
    assert action["executed"] is False
    assert action["status"] == "failure"
    handler._execute_offboard_stop_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_offboard_stop_action_executes_once_with_idempotency_key():
    """Idempotency keys prevent duplicate Offboard-stop execution."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)
    handler.app_controller = controller

    async def stop_offboard():
        controller.following_active = False
        return {"status": "success", "details": {"errors": [], "final_state": "inactive"}}

    handler._execute_offboard_stop_action = AsyncMock(side_effect=stop_offboard)
    request = APIActionRequest(
        confirm=True,
        idempotency_key="operator-stop",
        source="operator_test",
    )

    first_response = Response()
    first = await handler.stop_offboard_action(request, first_response)
    second_response = Response()
    second = await handler.stop_offboard_action(request, second_response)

    assert first_response.status_code == 202
    assert first["action_type"] == "offboard_stop"
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["following_active_before"] is True
    assert first["following_active_after"] is False
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert handler._execute_offboard_stop_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_offboard_stop_action_serializes_concurrent_idempotent_requests():
    """Concurrent duplicate Offboard-stop requests must not both execute cleanup."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)
    handler.app_controller = controller
    entered = asyncio.Event()
    release = asyncio.Event()

    async def stop_offboard():
        entered.set()
        await release.wait()
        controller.following_active = False
        return {"status": "success", "details": {"errors": [], "final_state": "inactive"}}

    handler._execute_offboard_stop_action = AsyncMock(side_effect=stop_offboard)
    request = APIActionRequest(
        confirm=True,
        idempotency_key="concurrent-stop",
        source="operator_test",
    )
    response_one = Response()
    response_two = Response()

    task_one = asyncio.create_task(handler.stop_offboard_action(request, response_one))
    await entered.wait()
    task_two = asyncio.create_task(handler.stop_offboard_action(request, response_two))
    await asyncio.sleep(0)
    assert handler._execute_offboard_stop_action.await_count == 1
    release.set()

    first, second = await asyncio.gather(task_one, task_two)

    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["following_active_before"] is True
    assert first["following_active_after"] is False
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert response_one.status_code == 202
    assert response_two.status_code == 200
    assert handler._execute_offboard_stop_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_offboard_stop_action_fails_on_legacy_warnings():
    """Typed stop should not report success when legacy cleanup reports errors."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)
    handler.app_controller = controller

    async def stop_offboard():
        controller.following_active = False
        return {"status": "success", "details": {"errors": ["cleanup warning"]}}

    handler._execute_offboard_stop_action = AsyncMock(side_effect=stop_offboard)

    result = await handler.stop_offboard_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="operator-stop-warning",
            source="operator_test",
        ),
        Response(),
    )

    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["following_active_after"] is False
    assert result["error"] == "cleanup warning"


@pytest.mark.asyncio
async def test_api_v1_offboard_stop_action_fails_if_following_remains_active():
    """A successful legacy body is not enough if local following stays active."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=True)
    handler._execute_offboard_stop_action = AsyncMock(
        return_value={"status": "success", "details": {"errors": []}}
    )

    result = await handler.stop_offboard_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="operator-stop-remains-active",
            source="operator_test",
        ),
        Response(),
    )

    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["following_active_after"] is True
    assert "did not leave local following inactive" in result["error"]


@pytest.mark.asyncio
async def test_api_v1_offboard_stop_action_wraps_legacy_exception_as_action_record():
    """Typed Offboard stop must not leak legacy route exceptions."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=True)
    handler._execute_offboard_stop_action = AsyncMock(
        side_effect=HTTPException(status_code=500, detail="legacy stop failure")
    )
    response = Response()

    result = await handler.stop_offboard_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="operator-stop-exception",
            source="operator_test",
        ),
        response,
    )

    assert response.status_code == 202
    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["action_type"] == "offboard_stop"
    assert "HTTPException" in result["error"]


@pytest.mark.asyncio
async def test_api_v1_offboard_action_blocks_unusable_tracker_output():
    """Typed action callers inherit the same tracker usability guard."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        px4_interface=object(),
        tracker=object(),
        video_handler=object(),
        _tracker_requires_video_for_following=lambda: False,
        get_tracker_output=MagicMock(return_value=_stale_gimbal_output()),
        connect_px4=AsyncMock(),
    )

    response = Response()
    result = await handler.start_offboard_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="stale-output-start",
            source="operator_test",
        ),
        response,
    )

    assert result.status_code == 409
    payload = json.loads(result.body)
    assert payload["code"] == "ACTION_OFFBOARD_TRACKER_NOT_USABLE"
    assert "Tracker output is stale" in payload["detail"]["message"]
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["accepted"] is False
    assert action["executed"] is False
    handler.app_controller.connect_px4.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("reason_code", [
    "following_observation_source_unavailable",
    "following_observation_source_changed",
    "guidance_input_contract_invalid",
    "alignment_pose_stale",
    "future_guidance_precondition",
])
async def test_api_v1_offboard_preflight_preserves_guidance_refusal(reason_code, dry_run):
    """New guidance refusals remain typed refusals before any acquire attempt."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        px4_interface=object(),
        tracker=object(),
        video_handler=object(),
        _tracker_requires_video_for_following=lambda: False,
        get_tracker_output=MagicMock(return_value=_active_gimbal_output()),
        _guidance_source_readiness=lambda _output: {"ready": False, "reason_code": reason_code},
        connect_px4=AsyncMock(),
    )
    response = Response()
    result = await handler.start_offboard_action(
        APIActionRequest(confirm=True, dry_run=dry_run, idempotency_key=f"refused-{reason_code}-{dry_run}",
                         source="operator_test"),
        response,
    )
    assert result.status_code == 409
    payload = json.loads(result.body)
    assert payload["code"] == reason_code
    assert reason_code in payload["detail"]["message"]
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["status"] == "failure"
    assert action["accepted"] is False
    assert action["executed"] is False
    assert action["following_active_after"] is False
    handler.app_controller.connect_px4.assert_not_awaited()


@pytest.mark.asyncio
async def test_api_v1_offboard_action_rejects_command_inhibit_before_execution(
    monkeypatch,
):
    monkeypatch.setattr(
        Parameters,
        "FOLLOWER_CIRCUIT_BREAKER",
        True,
        raising=False,
    )
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        px4_interface=object(),
        tracker=object(),
        video_handler=object(),
        _tracker_requires_video_for_following=lambda: False,
        get_tracker_output=MagicMock(return_value=_active_gimbal_output()),
        connect_px4=AsyncMock(),
    )

    result = await handler.start_offboard_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="command-inhibit-start",
            source="operator_test",
        ),
        Response(),
    )

    assert result.status_code == 409
    payload = json.loads(result.body)
    assert payload["code"] == "ACTION_OFFBOARD_COMMAND_INHIBIT_ACTIVE"
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["accepted"] is False
    assert action["executed"] is False
    handler.app_controller.connect_px4.assert_not_awaited()


@pytest.mark.asyncio
async def test_api_v1_tracking_runtime_status_reports_visible_output_without_following():
    """The typed tracker runtime API separates visible output from live targets."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=True,
        following_active=False,
        current_tracker_type="SmartTracker",
        get_tracker_output=MagicMock(return_value=_visible_multi_target_output()),
    )

    payload = await handler.get_tracking_runtime_status()

    assert payload["schema_version"] == 1
    assert payload["status"] == "visible_output"
    assert payload["consumer_guidance"] == "diagnostic_only"
    assert payload["has_output"] is True
    assert payload["active_tracking"] is False
    assert payload["usable_for_following"] is False
    assert payload["target_count"] == 1
    assert payload["configured_tracker"] == "SmartTracker"
    assert payload["claim_boundary"].startswith("PixEagle local tracker runtime status")


@pytest.mark.asyncio
async def test_api_v1_tracking_catalog_reports_schema_and_builtin_types(monkeypatch):
    """Typed tracker catalog combines schema-manager UI entries and built-ins."""
    tracker_output = _active_position_output()

    class FakeTracker:
        pass

    class FakeSchemaManager:
        schemas = {
            "POSITION_2D": {
                "name": "2D Position Tracking",
                "required_fields": ["position_2d"],
            }
        }

        @staticmethod
        def get_available_classic_trackers():
            return {
                "CSRTTracker": {
                    "name": "CSRT Tracker",
                    "description": "OpenCV CSRT tracker",
                    "supported_schemas": ["POSITION_2D"],
                    "capabilities": ["manual_bbox"],
                    "performance": {"cpu": "medium"},
                    "ui_metadata": {
                        "display_name": "CSRT",
                        "short_description": "Stable single target tracker",
                        "suitable_for": ["stable targets"],
                        "icon": "target",
                        "performance_category": "balanced",
                        "factory_key": "CSRT",
                    },
                }
            }

        @staticmethod
        def resolve_tracker_for_ui(requested):
            if requested in {"CSRT", "CSRTTracker"}:
                return "CSRTTracker", FakeSchemaManager.get_available_classic_trackers()["CSRTTracker"], None
            return None, None, "unregistered"

    monkeypatch.setattr(
        "classes.schema_manager.get_schema_manager",
        lambda: FakeSchemaManager(),
    )
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=FakeTracker(),
        smart_mode_active=False,
        tracking_started=True,
        tracking_active=True,
        following_active=False,
        current_tracker_type="CSRT",
        get_tracker_output=MagicMock(return_value=tracker_output),
    )

    payload = await handler.get_tracking_catalog()
    model = APITrackingCatalogResponse(**payload)

    assert payload["schema_version"] == 1
    assert payload["source"] == "tracking_catalog"
    assert model.source == "tracking_catalog"
    assert payload["status"] == "available"
    assert payload["consumer_guidance"] == "selectable"
    assert payload["configured_tracker"] == "CSRT"
    assert payload["active_tracker"] == "FakeTracker"
    assert payload["tracking_started"] is True
    assert payload["tracking_active"] is True
    assert payload["total_trackers"] == 1
    assert payload["ui_trackers"][0]["source"] == "schema_manager"
    assert payload["ui_trackers"][0]["name"] == "CSRTTracker"
    assert payload["ui_trackers"][0]["display_name"] == "CSRT"
    assert payload["ui_trackers"][0]["request_tracker_type"] == "CSRTTracker"
    assert payload["ui_trackers"][0]["factory_key"] == "CSRT"
    assert payload["ui_trackers"][0]["supported_schemas"] == ["POSITION_2D"]
    assert payload["data_type_schemas"]["POSITION_2D"]["required_fields"] == [
        "position_2d"
    ]
    assert payload["tracker_types"]["SmartTracker"]["source"] == "builtin_compatibility"
    assert "ParticleFilter" not in payload["tracker_types"]
    assert payload["runtime_status"]["status"] == "active_usable"
    assert "legacy_compatibility" not in payload
    assert not hasattr(model, "legacy_compatibility")
    assert payload["claim_boundary"].startswith(
        "PixEagle process-local tracker catalog"
    )


@pytest.mark.asyncio
async def test_api_v1_tracking_catalog_ui_names_are_switch_action_valid():
    """Real catalog UI tracker names must be accepted by tracker-switch validation."""
    from classes.schema_manager import get_schema_manager

    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=None,
        smart_mode_active=False,
        tracking_started=False,
        tracking_active=False,
        following_active=False,
        current_tracker_type="CSRT",
        get_tracker_output=MagicMock(return_value=None),
    )

    payload = await handler.get_tracking_catalog()
    ui_tracker_names = [entry["name"] for entry in payload["ui_trackers"]]

    assert "CSRTTracker" in ui_tracker_names
    assert "SparseFlowTracker" in ui_tracker_names
    assert "GimbalTracker" in ui_tracker_names

    schema_manager = get_schema_manager()
    invalid = []
    for tracker_name in ui_tracker_names:
        is_valid, error_msg = schema_manager.validate_tracker_for_ui(tracker_name)
        if not is_valid:
            invalid.append((tracker_name, error_msg))

    assert invalid == []


@pytest.mark.asyncio
async def test_real_tracker_schema_accepts_ui_and_factory_identifiers():
    """Tracker switch validation accepts both catalog names and existing config keys."""
    from classes.schema_manager import get_schema_manager

    schema_manager = get_schema_manager()

    expectations = {
        "CSRTTracker": "CSRTTracker",
        "CSRT": "CSRTTracker",
        "KCFKalmanTracker": "KCFKalmanTracker",
        "KCF": "KCFKalmanTracker",
        "SparseFlowTracker": "SparseFlowTracker",
        "SparseFlow": "SparseFlowTracker",
        "DlibTracker": "DlibTracker",
        "dlib": "DlibTracker",
        "GimbalTracker": "GimbalTracker",
        "Gimbal": "GimbalTracker",
    }

    for identifier, expected_canonical in expectations.items():
        canonical, tracker_info, error = schema_manager.resolve_tracker_for_ui(
            identifier
        )
        assert error == ""
        assert canonical == expected_canonical
        assert tracker_info is not None
        valid, message = schema_manager.validate_tracker_for_ui(identifier)
        assert valid is True
        assert message == ""


@pytest.mark.asyncio
async def test_schema_info_does_not_advertise_retired_tracker_fallbacks():
    """Legacy schema metadata must not imply retired tracker aliases still fallback."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=None,
        follower=None,
    )

    response = await handler.get_schema_info()
    payload = json.loads(response.body)

    compatibility = payload["backward_compatibility"]
    assert compatibility["enabled"] is True
    assert compatibility["legacy_endpoints_available"] is True
    assert compatibility["automatic_fallback"] is False
    assert compatibility["remaining_tracker_diagnostic_routes"] == []
    assert set(compatibility["retired_tracker_catalog_config_routes"]) == {
        "/api/tracker/available",
        "/api/tracker/current",
        "/api/tracker/available-types",
        "/api/tracker/current-config",
    }
    assert set(compatibility["retired_tracker_diagnostic_routes"]) == {
        "/api/tracker/current-status",
        "/api/tracker/output",
        "/api/tracker/schema",
        "/api/tracker/capabilities",
    }
    assert "not available" in compatibility["claim_boundary"]


@pytest.mark.asyncio
async def test_api_v1_tracking_catalog_degrades_when_schema_manager_fails(monkeypatch):
    """Schema-manager failure should not hide built-in compatibility types."""
    def fail_schema_manager():
        raise RuntimeError("schema unavailable")

    monkeypatch.setattr(
        "classes.schema_manager.get_schema_manager",
        fail_schema_manager,
    )
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=None,
        smart_mode_active=True,
        tracking_started=False,
        tracking_active=False,
        following_active=False,
        current_tracker_type="SmartTracker",
        get_tracker_output=MagicMock(return_value=None),
    )

    payload = await handler.get_tracking_catalog()
    model = APITrackingCatalogResponse(**payload)

    assert payload["status"] == "degraded"
    assert model.status == "degraded"
    assert payload["consumer_guidance"] == "schema_manager_unavailable"
    assert payload["ui_trackers"] == []
    assert payload["total_trackers"] == 0
    assert "CSRT" in payload["tracker_types"]
    assert payload["tracker_types"]["CSRT"]["available"] is True
    assert payload["health_issues"] == [
        "schema_manager_unavailable: RuntimeError: schema unavailable"
    ]
    assert payload["runtime_status"]["status"] == "no_output"
    assert "legacy_compatibility" not in payload
    assert not hasattr(model, "legacy_compatibility")


@pytest.mark.asyncio
async def test_tracking_runtime_status_and_offboard_readiness_reject_stale_active_output():
    """Active tracking does not override stale/unusable tracker metadata."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=True,
        following_active=False,
        current_tracker_type="SmartTracker",
        get_tracker_output=MagicMock(return_value=_stale_multi_target_output()),
    )

    payload = await handler.get_tracking_runtime_status()
    readiness = handler._get_tracker_following_readiness()

    assert payload["active_tracking"] is True
    assert payload["has_output"] is True
    assert payload["usable_for_following"] is False
    assert payload["data_is_stale"] is True
    assert payload["status"] == "stale_output"
    assert payload["consumer_guidance"] == "stale"
    assert readiness["usable_for_following"] is False
    assert readiness["status"] == payload["status"]


@pytest.mark.asyncio
async def test_tracking_runtime_status_rejects_active_not_usable_output():
    """Active fresh output still fails closed when not marked follower-usable."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=False,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(
            return_value=_active_position_output(usable_for_following=False)
        ),
    )

    payload = await handler.get_tracking_runtime_status()

    assert payload["active_tracking"] is True
    assert payload["has_output"] is True
    assert payload["data_is_stale"] is False
    assert payload["usable_for_following"] is False
    assert payload["status"] == "not_usable"
    assert payload["consumer_guidance"] == "not_usable"


@pytest.mark.asyncio
async def test_following_readiness_rejects_video_file_replay_for_video_tracker():
    """A replay frame may drive tracking UI, but cannot start real Offboard."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=False,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(return_value=_active_position_output()),
        _tracker_requires_video_for_following=MagicMock(return_value=True),
        video_handler=SimpleNamespace(
            get_frame_status=MagicMock(return_value={
                "source": "fresh",
                "usable_for_following": False,
                "reason": "video_file_replay_frame",
                "replay_source": True,
                "video_file_playback_epoch": 0,
            })
        ),
    )

    readiness = handler._get_tracker_following_readiness()
    payload = await handler.get_tracking_runtime_status()

    assert readiness["active_tracking"] is True
    assert readiness["usable_for_following"] is False
    assert readiness["status"] == "not_usable"
    assert "Video-file replay" in readiness["reason"]
    assert readiness["video_frame_status"]["replay_source"] is True
    assert payload["status"] == "active_usable"
    assert payload["usable_for_following"] is True
    assert payload["following_readiness"]["usable_for_following"] is False
    assert "Video-file replay" in payload["following_readiness"]["reason"]


def test_following_readiness_requires_explicit_fresh_video_frame():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=False,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(return_value=_active_position_output()),
        _tracker_requires_video_for_following=MagicMock(return_value=True),
        video_handler=SimpleNamespace(
            get_frame_status=MagicMock(return_value={
                "usable_for_following": False,
                "reason": "cached_frame",
                "replay_source": False,
            })
        ),
    )

    readiness = handler._get_tracker_following_readiness()

    assert readiness["usable_for_following"] is False
    assert readiness["reason"] == "Video frame is not usable for following: cached_frame"


def test_following_readiness_fails_closed_without_frame_status_contract():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=False,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(return_value=_active_position_output()),
        _tracker_requires_video_for_following=MagicMock(return_value=True),
        video_handler=object(),
    )

    readiness = handler._get_tracker_following_readiness()

    assert readiness["usable_for_following"] is False
    assert readiness["reason"] == "Video frame readiness is unavailable"


def test_following_readiness_allows_explicit_non_video_tracker_with_replay_loaded():
    """External providers with requires_video=false keep their independent contract."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=False,
        following_active=False,
        current_tracker_type="ExternalTracker",
        get_tracker_output=MagicMock(return_value=_active_position_output()),
        _tracker_requires_video_for_following=MagicMock(return_value=False),
        video_handler=SimpleNamespace(
            get_frame_status=MagicMock(return_value={"replay_source": True})
        ),
    )

    readiness = handler._get_tracker_following_readiness()

    assert readiness["usable_for_following"] is True


@pytest.mark.asyncio
async def test_tracking_runtime_status_requires_explicit_usability_metadata():
    """Custom trackers must opt in before active output can drive following."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=False,
        following_active=False,
        current_tracker_type="CustomTracker",
        get_tracker_output=MagicMock(
            return_value=_active_position_output_without_usability_metadata()
        ),
    )

    payload = await handler.get_tracking_runtime_status()
    readiness = handler._get_tracker_following_readiness()

    assert payload["active_tracking"] is True
    assert payload["has_output"] is True
    assert payload["data_is_stale"] is False
    assert payload["usable_for_following"] is False
    assert payload["status"] == "not_usable"
    assert "explicitly marked usable" in payload["reason"]
    assert readiness["usable_for_following"] is False


@pytest.mark.asyncio
async def test_api_v1_tracking_telemetry_reports_live_tracker_geometry():
    """Typed tracker telemetry exposes geometry without using the legacy route."""
    tracker_output = _active_position_output()
    tracker_output.normalized_bbox = (0.1, 0.2, 0.3, 0.4)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=True,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(return_value=tracker_output),
    )
    handler.telemetry_handler = SimpleNamespace(
        get_tracker_data=MagicMock(return_value={
            "center": [9.0, 9.0],
            "bounding_box": [0.9, 0.9, 0.1, 0.1],
            "tracker_data": {
                "position_2d": [9.0, 9.0],
                "normalized_bbox": [0.9, 0.9, 0.1, 0.1],
            },
        })
    )

    payload = await handler.get_tracking_telemetry()

    assert payload["schema_version"] == 1
    assert payload["source"] == "tracking_telemetry"
    assert payload["status"] == "active_usable"
    assert payload["consumer_guidance"] == "usable"
    assert payload["has_output"] is True
    assert payload["active_tracking"] is True
    assert payload["tracking_active"] is True
    assert payload["tracker_started"] is True
    assert payload["usable_for_following"] is True
    assert payload["data_is_stale"] is False
    assert payload["center"] == [0.2, -0.1]
    assert payload["bounding_box"] == [0.1, 0.2, 0.3, 0.4]
    assert payload["fields"]["position_2d"] == [0.2, -0.1]
    assert payload["fields"]["normalized_bbox"] == [0.1, 0.2, 0.3, 0.4]
    assert payload["field_source"] == "tracker_output"
    assert payload["timestamp"] == tracker_output.timestamp
    assert payload["observed_at"] >= payload["timestamp"]
    assert payload["runtime_status"]["usable_for_following"] is True
    assert payload["claim_boundary"].startswith(
        "PixEagle process-local tracker telemetry"
    )


@pytest.mark.asyncio
async def test_tracking_telemetry_does_not_refresh_stale_measurement_timestamp():
    """Polling stale geometry changes observation time, not sample time."""
    measurement_time = time.time() - 30.0
    tracker_output = _active_position_output(
        usable_for_following=False,
        data_is_stale=True,
        prediction_only=True,
    )
    tracker_output.timestamp = measurement_time
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=False,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(return_value=tracker_output),
    )
    handler.telemetry_handler = SimpleNamespace(
        get_tracker_data=MagicMock(return_value={})
    )

    first = await handler.get_tracking_telemetry()
    second = await handler.get_tracking_telemetry()

    assert first["timestamp"] == measurement_time
    assert second["timestamp"] == measurement_time
    assert first["observed_at"] >= measurement_time
    assert second["observed_at"] >= first["observed_at"]


@pytest.mark.asyncio
async def test_api_v1_tracking_telemetry_keeps_pixel_bbox_out_of_top_level_bbox():
    """Top-level bounding_box must stay normalized-only for plot consumers."""
    tracker_output = _active_position_output()
    tracker_output.bbox = (100, 120, 30, 40)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=True,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(return_value=tracker_output),
    )
    handler.telemetry_handler = SimpleNamespace(get_tracker_data=MagicMock(return_value={}))

    payload = await handler.get_tracking_telemetry()

    assert payload["center"] == [0.2, -0.1]
    assert payload["bounding_box"] is None
    assert payload["fields"]["bbox"] == [100, 120, 30, 40]
    assert "normalized_bbox" not in payload["fields"]
    assert payload["field_source"] == "tracker_output"


@pytest.mark.asyncio
async def test_api_v1_tracking_telemetry_live_output_does_not_depend_on_legacy_cache():
    """Live TrackerOutput telemetry must not fail because legacy cache retrieval fails."""
    tracker_output = _active_position_output()
    tracker_output.normalized_bbox = (0.1, 0.2, 0.3, 0.4)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=True,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(return_value=tracker_output),
    )
    handler.telemetry_handler = SimpleNamespace(
        get_tracker_data=MagicMock(side_effect=RuntimeError("legacy cache failed"))
    )

    payload = await handler.get_tracking_telemetry()

    assert payload["status"] == "active_usable"
    assert payload["center"] == [0.2, -0.1]
    assert payload["bounding_box"] == [0.1, 0.2, 0.3, 0.4]
    assert payload["field_source"] == "tracker_output"
    assert payload["legacy_payload_keys"] == []
    handler.telemetry_handler.get_tracker_data.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracking_telemetry_rejects_malformed_top_level_geometry():
    """Malformed or non-finite geometry must not enter top-level plot fields."""
    tracker_output = _active_position_output()
    tracker_output.position_2d = (float("inf"), 0.1)
    tracker_output.normalized_bbox = (0.1, 0.2, 0.3)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=True,
        following_active=False,
        current_tracker_type="VisionTracker",
        get_tracker_output=MagicMock(return_value=tracker_output),
    )
    handler.telemetry_handler = SimpleNamespace(get_tracker_data=MagicMock(return_value={}))

    payload = await handler.get_tracking_telemetry()

    assert payload["center"] is None
    assert payload["bounding_box"] is None
    assert payload["fields"]["position_2d"] == [None, 0.1]
    assert payload["fields"]["normalized_bbox"] == [0.1, 0.2, 0.3]
    assert payload["field_source"] == "tracker_output"


@pytest.mark.asyncio
async def test_api_v1_tracking_telemetry_uses_legacy_snapshot_as_compatibility_source():
    """The typed route can still report legacy tracker payloads for old internals."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        tracker=object(),
        smart_mode_active=False,
        following_active=False,
        current_tracker_type="LegacyTracker",
        get_tracker_output=MagicMock(return_value=None),
    )
    handler.telemetry_handler = SimpleNamespace(
        get_tracker_data=MagicMock(return_value={
            "timestamp": "2026-06-06T00:00:00.000Z",
            "center": [0.3, -0.2],
            "bounding_box": [0.2, 0.3, 0.4, 0.5],
            "tracker_started": True,
            "tracker_data": {
                "position_2d": [0.3, -0.2],
                "normalized_bbox": [0.2, 0.3, 0.4, 0.5],
            },
        })
    )

    payload = await handler.get_tracking_telemetry()

    assert payload["status"] == "no_output"
    assert payload["has_output"] is False
    assert payload["tracker_started"] is True
    assert payload["center"] == [0.3, -0.2]
    assert payload["bounding_box"] == [0.2, 0.3, 0.4, 0.5]
    assert payload["field_source"] == "legacy_telemetry"
    assert payload["legacy_payload_keys"] == [
        "bounding_box",
        "center",
        "timestamp",
        "tracker_data",
        "tracker_started",
    ]


@pytest.mark.asyncio
async def test_api_v1_tracking_telemetry_returns_structured_error_on_failure():
    """Typed tracker telemetry failures must use the shared error envelope."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler._get_tracking_telemetry_snapshot = MagicMock(
        side_effect=RuntimeError("tracker telemetry failed")
    )

    response = await handler.get_tracking_telemetry()
    payload = json.loads(response.body)

    assert response.status_code == 500
    assert payload["code"] == "tracking_telemetry_error"
    assert payload["path"] == "/api/v1/tracking/telemetry"
    assert "tracker telemetry failed" in payload["detail"]


@pytest.mark.asyncio
async def test_api_v1_tracking_catalog_returns_structured_error_on_failure():
    """Typed tracker catalog failures must use the shared error envelope."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler._get_tracking_catalog_snapshot = MagicMock(
        side_effect=RuntimeError("tracker catalog failed")
    )

    response = await handler.get_tracking_catalog()
    payload = json.loads(response.body)

    assert response.status_code == 500
    assert payload["code"] == "tracking_catalog_error"
    assert payload["path"] == "/api/v1/tracking/catalog"
    assert "tracker catalog failed" in payload["detail"]


@pytest.mark.asyncio
async def test_legacy_cancel_activities_route_records_action_audit():
    """Compatibility cancel route should leave a typed action audit record."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)

    async def cancel():
        controller.following_active = False
        return {"steps": ["stopped"], "errors": []}

    controller.cancel_activities_async = AsyncMock(side_effect=cancel)
    handler.app_controller = controller

    result = await handler._execute_operator_abort_action()
    action = await handler.get_action_resource(result["action_audit"]["action_id"])

    assert result["status"] == "success"
    assert result["action_audit"]["action_type"] == "operator_abort"
    assert result["action_audit"]["status"] == "success"
    assert result["action_audit"]["canonical_route"] == "/api/v1/actions/operator-abort"
    assert action["source"] == "internal_compatibility"
    assert action["following_active_before"] is True
    assert action["following_active_after"] is False


@pytest.mark.asyncio
async def test_api_v1_offboard_action_dry_run_does_not_execute_legacy_route(monkeypatch):
    """Dry-run action requests must validate without starting Offboard."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=False)
    handler._execute_offboard_start_action = AsyncMock()
    response = Response()
    monkeypatch.setattr(
        "classes.api_v1_actions.get_offboard_start_preflight",
        _ready_offboard_preflight,
    )

    result = await handler.start_offboard_action(
        APIActionRequest(dry_run=True, source="sitl_validation"),
        response,
    )

    assert response.status_code == 200
    assert result["action_type"] == "offboard_start"
    assert result["status"] == "validated"
    assert result["accepted"] is True
    assert result["executed"] is False
    assert result["following_active_before"] is False
    assert result["following_active_after"] is False
    assert result["result"]["would_execute"] == "api_legacy_control_routes.start_offboard_mode"
    assert result["result"]["preflight"]["ready"] is True
    handler._execute_offboard_start_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_offboard_dry_run_reports_failed_live_preflight(monkeypatch):
    """Dry-run must not claim validation when execution preconditions fail."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=False)
    handler._execute_offboard_start_action = AsyncMock()
    response = Response()
    failed_preflight = {
        "ready": False,
        "issues": [{
            "code": "ACTION_OFFBOARD_VIDEO_FRAME_NOT_USABLE",
            "message": "Video frame is stale",
        }],
        "tracker_runtime": {"usable_for_following": False},
        "circuit_breaker": {"available": True, "active": False, "reason": None},
    }
    monkeypatch.setattr(
        "classes.api_v1_actions.get_offboard_start_preflight",
        lambda _owner: failed_preflight,
    )

    result = await handler.start_offboard_action(
        APIActionRequest(dry_run=True, source="operator_preview"),
        response,
    )
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_OFFBOARD_VIDEO_FRAME_NOT_USABLE"
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["status"] == "failure"
    assert action["executed"] is False
    handler._execute_offboard_start_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_offboard_action_requires_confirmation_before_mutation():
    """Typed control actions require explicit confirmation unless dry-run."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=False)
    handler._execute_offboard_start_action = AsyncMock()
    response = Response()

    result = await handler.start_offboard_action(APIActionRequest(), response)
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_CONFIRMATION_REQUIRED"
    assert payload["detail"]["action_type"] == "offboard_start"
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["accepted"] is False
    assert action["executed"] is False
    assert action["status"] == "failure"
    handler._execute_offboard_start_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_offboard_action_requires_idempotency_key_for_confirmed_mutation():
    """Confirmed dangerous actions must be idempotent before execution."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=False)
    handler._execute_offboard_start_action = AsyncMock()

    result = await handler.start_offboard_action(
        APIActionRequest(confirm=True, source="operator_test"),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_IDEMPOTENCY_KEY_REQUIRED"
    assert payload["detail"]["action_type"] == "offboard_start"
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["accepted"] is False
    assert action["executed"] is False
    assert action["status"] == "failure"
    handler._execute_offboard_start_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_offboard_action_executes_once_with_idempotency_key(monkeypatch):
    """Idempotency keys prevent duplicate Offboard-start execution."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=False)
    handler.app_controller = controller
    monkeypatch.setattr(
        "classes.api_v1_actions.get_offboard_start_preflight",
        _ready_offboard_preflight,
    )

    async def start_offboard():
        controller.following_active = True
        return {"status": "success", "details": {"final_state": "active"}}

    handler._execute_offboard_start_action = AsyncMock(side_effect=start_offboard)
    request = APIActionRequest(
        confirm=True,
        idempotency_key="phase2-offboard-entry",
        source="phase2_follower_validation",
    )

    first_response = Response()
    first = await handler.start_offboard_action(request, first_response)
    second_response = Response()
    second = await handler.start_offboard_action(request, second_response)

    assert first_response.status_code == 202
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["following_active_before"] is False
    assert first["following_active_after"] is True
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert handler._execute_offboard_start_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_offboard_action_serializes_concurrent_idempotent_requests(monkeypatch):
    """Concurrent duplicate action requests must not both execute the mutation."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=False)
    handler.app_controller = controller
    monkeypatch.setattr(
        "classes.api_v1_actions.get_offboard_start_preflight",
        _ready_offboard_preflight,
    )
    entered = asyncio.Event()
    release = asyncio.Event()

    async def start_offboard():
        entered.set()
        await release.wait()
        controller.following_active = True
        return {"status": "success", "details": {"final_state": "active"}}

    handler._execute_offboard_start_action = AsyncMock(side_effect=start_offboard)
    request = APIActionRequest(
        confirm=True,
        idempotency_key="concurrent-start",
        source="operator_test",
    )
    response_one = Response()
    response_two = Response()

    task_one = asyncio.create_task(handler.start_offboard_action(request, response_one))
    await entered.wait()
    task_two = asyncio.create_task(handler.start_offboard_action(request, response_two))
    await asyncio.sleep(0)
    assert handler._execute_offboard_start_action.await_count == 1
    release.set()

    first, second = await asyncio.gather(task_one, task_two)

    assert first["status"] == "success"
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert response_one.status_code == 202
    assert response_two.status_code == 200
    assert handler._execute_offboard_start_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_offboard_action_dry_run_does_not_consume_idempotency_key(monkeypatch):
    """A dry-run preview must not block a later confirmed mutation retry key."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=False)
    handler.app_controller = controller
    monkeypatch.setattr(
        "classes.api_v1_actions.get_offboard_start_preflight",
        _ready_offboard_preflight,
    )

    async def start_offboard():
        controller.following_active = True
        return {"status": "success", "details": {"final_state": "active"}}

    handler._execute_offboard_start_action = AsyncMock(side_effect=start_offboard)

    preview = await handler.start_offboard_action(
        APIActionRequest(
            dry_run=True,
            idempotency_key="operator-start-preview",
            source="operator_test",
        ),
        Response(),
    )
    confirmed = await handler.start_offboard_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="operator-start-preview",
            source="operator_test",
        ),
        Response(),
    )

    assert preview["status"] == "validated"
    assert preview["executed"] is False
    assert confirmed["status"] == "success"
    assert confirmed["executed"] is True
    assert confirmed["action_id"] != preview["action_id"]
    handler._execute_offboard_start_action.assert_awaited_once()


@pytest.mark.asyncio
async def test_api_v1_operator_abort_action_records_safe_cancel_result():
    """Operator abort action should call the safe cancel route and track state."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)
    handler.app_controller = controller

    async def cancel():
        controller.following_active = False
        return {"status": "success", "result": {"steps": ["stopped"], "errors": []}}

    handler._execute_operator_abort_action = AsyncMock(side_effect=cancel)
    response = Response()

    result = await handler.operator_abort_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="abort-safe-cancel",
            source="operator_test",
        ),
        response,
    )
    fetched = await handler.get_action_resource(result["action_id"])

    assert response.status_code == 202
    assert result["action_type"] == "operator_abort"
    assert result["status"] == "success"
    assert result["executed"] is True
    assert result["following_active_before"] is True
    assert result["following_active_after"] is False
    assert fetched["action_id"] == result["action_id"]
    handler._execute_operator_abort_action.assert_awaited_once()


@pytest.mark.asyncio
async def test_api_v1_operator_abort_action_serializes_concurrent_idempotent_requests():
    """Concurrent duplicate abort requests must not both execute the mutation."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)
    handler.app_controller = controller
    entered = asyncio.Event()
    release = asyncio.Event()

    async def cancel():
        entered.set()
        await release.wait()
        controller.following_active = False
        return {"status": "success", "result": {"steps": ["stopped"], "errors": []}}

    handler._execute_operator_abort_action = AsyncMock(side_effect=cancel)
    request = APIActionRequest(
        confirm=True,
        idempotency_key="concurrent-abort",
        source="operator_test",
    )
    response_one = Response()
    response_two = Response()

    task_one = asyncio.create_task(handler.operator_abort_action(request, response_one))
    await entered.wait()
    task_two = asyncio.create_task(handler.operator_abort_action(request, response_two))
    await asyncio.sleep(0)
    assert handler._execute_operator_abort_action.await_count == 1
    release.set()

    first, second = await asyncio.gather(task_one, task_two)

    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["following_active_before"] is True
    assert first["following_active_after"] is False
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert response_one.status_code == 202
    assert response_two.status_code == 200
    assert handler._execute_operator_abort_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_operator_abort_action_fails_if_following_remains_active():
    """A successful legacy body is not enough if local following stays active."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(following_active=True)
    handler.app_controller = controller
    handler._execute_operator_abort_action = AsyncMock(
        return_value={"status": "success", "result": {"steps": [], "errors": []}}
    )

    result = await handler.operator_abort_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="abort-remains-active",
            source="operator_test",
        ),
        Response(),
    )

    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["following_active_after"] is True
    assert "did not leave local following inactive" in result["error"]


@pytest.mark.asyncio
async def test_api_v1_operator_abort_action_wraps_legacy_exception_as_action_record():
    """Typed action routes must not leak legacy HTTPException bodies."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(following_active=True)
    handler._execute_operator_abort_action = AsyncMock(
        side_effect=HTTPException(status_code=500, detail="legacy failure")
    )
    response = Response()

    result = await handler.operator_abort_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="abort-exception",
            source="operator_test",
        ),
        response,
    )

    assert response.status_code == 202
    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["action_type"] == "operator_abort"
    assert "HTTPException" in result["error"]
    assert result["idempotency_key"] == "abort-exception"


@pytest.mark.asyncio
async def test_tracking_start_executor_uses_one_clean_frame_and_explicit_units():
    frame_snapshot = np.zeros((100, 200, 3), dtype=np.uint8)
    target_transition = {
        "prepared": True,
        "command_hold_applied": True,
        "following_continued": True,
        "execution_mode": "COMMAND_PREVIEW",
    }
    start_tracking = AsyncMock(
        return_value={
            "started": True,
            "retargeted": True,
            "target_transition": target_transition,
        }
    )
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        get_tracking_input_frame_snapshot=MagicMock(return_value=frame_snapshot),
        start_tracking=start_tracking,
    )
    bbox = APITrackingStartRequest(
        bbox={
            "coordinate_space": "normalized",
            "x": 0.1,
            "y": 0.1,
            "width": 0.4,
            "height": 0.4,
        }
    ).bbox

    result = await handler._execute_tracking_start_action(bbox)

    assert result["bbox"] == {"x": 20, "y": 10, "width": 80, "height": 40}
    assert result["coordinate_space"] == "normalized"
    assert result["retargeted"] is True
    assert result["target_transition"] == target_transition
    start_tracking.assert_awaited_once()
    args, kwargs = start_tracking.await_args
    assert args == ({"x": 20, "y": 10, "width": 80, "height": 40},)
    assert kwargs["frame"] is frame_snapshot


@pytest.mark.asyncio
async def test_tracking_start_executor_rejects_tiny_roi_before_tracker_mutation():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        get_tracking_input_frame_snapshot=MagicMock(
            return_value=np.zeros((480, 640, 3), dtype=np.uint8)
        ),
        start_tracking=AsyncMock(),
    )
    bbox = APITrackingStartRequest(
        bbox={
            "coordinate_space": "normalized",
            "x": 0.1,
            "y": 0.1,
            "width": 0.001,
            "height": 0.001,
        }
    ).bbox

    with pytest.raises(HTTPException) as error:
        await handler._execute_tracking_start_action(bbox)

    assert error.value.status_code == 422
    handler.app_controller.start_tracking.assert_not_awaited()


@pytest.mark.asyncio
async def test_app_controller_tracking_start_rolls_back_failed_initializer():
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    tracker = SimpleNamespace(
        is_external_tracker=False,
        reset=MagicMock(),
        start_tracking=MagicMock(side_effect=RuntimeError("initializer rejected ROI")),
        stop_tracking=MagicMock(),
    )
    controller = object.__new__(AppController)
    controller.tracker = tracker
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.following_active = False
    controller.tracking_started = False
    controller.tracking_input_frame = frame
    controller.current_frame = frame
    controller.tracking_failure_start_time = 1.0

    with pytest.raises(RuntimeError, match="initializer rejected ROI"):
        await controller.start_tracking(
            {"x": 1, "y": 1, "width": 8, "height": 8},
            frame=frame,
        )

    assert controller.tracking_started is False
    tracker.reset.assert_called_once_with()
    tracker.stop_tracking.assert_called_once_with()
    assert controller.tracking_failure_start_time is None


@pytest.mark.asyncio
async def test_config_runtime_status_exposes_current_restart_eligibility():
    handler, _, _ = _system_restart_test_handler()
    request = _system_restart_http_request()

    result = await handler.get_config_runtime_status(request)

    assert result["restart_required"] is True
    assert result["restart_action"] == {
        "path": "/api/v1/actions/system-restart",
        "available": True,
        "reason": "available",
        "requires_confirmation": True,
        "requires_idempotency_key": True,
    }


@pytest.mark.asyncio
async def test_config_runtime_status_allows_guarded_manual_restart_without_pending_config():
    handler, _, _ = _system_restart_test_handler(restart_required=False)

    result = await handler.get_config_runtime_status(_system_restart_http_request())

    assert result["restart_required"] is False
    assert result["pending_change_count"] == 0
    assert result["restart_action"]["available"] is True
    assert result["restart_action"]["reason"] == "available"


@pytest.mark.asyncio
async def test_system_restart_dry_run_has_no_backup_audit_or_schedule_side_effects():
    handler, service, audit_logger = _system_restart_test_handler()
    response = Response()

    result = await handler.system_restart_action(
        _system_restart_http_request(),
        APIActionRequest(dry_run=True, source="operator_test"),
        response,
    )

    assert response.status_code == 200
    assert result["status"] == "validated"
    assert result["executed"] is False
    service.create_backup.assert_not_called()
    audit_logger.record_event.assert_not_called()
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_denies_remote_admin_outside_lab_policy():
    handler, _, _ = _system_restart_test_handler(policy="local_only")

    result = await handler.system_restart_action(
        _system_restart_http_request(
            client_host="192.168.1.40",
            principal=APIPrincipal.session(
                username="admin",
                role="admin",
                session_id="session-1",
            ),
        ),
        APIActionRequest(
            confirm=True,
            idempotency_key="remote-restart",
            source="operator_test",
        ),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 403
    assert payload["code"] == "ACTION_SYSTEM_RESTART_POLICY_DENIED"
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_allows_remote_admin_session_in_lab_policy():
    handler, service, audit_logger = _system_restart_test_handler(
        policy="lab_admin_browser",
        restart_required=False,
    )
    response = Response()

    result = await handler.system_restart_action(
        _system_restart_http_request(
            client_host="192.168.1.40",
            principal=APIPrincipal.session(
                username="admin",
                role="admin",
                session_id="session-1",
            ),
        ),
        APIActionRequest(
            confirm=True,
            idempotency_key="remote-lab-admin-restart",
            source="dashboard",
            reason="manual_operator_restart",
        ),
        response,
    )

    assert response.status_code == 202
    assert result["status"] == "success"
    assert result["result"]["policy_reason"] == "lab_admin_browser_session"
    service.create_backup.assert_not_called()
    audit_logger.record_event.assert_called_once()
    handler._schedule_backend_restart.assert_called_once()


@pytest.mark.asyncio
async def test_system_restart_denies_remote_bearer_in_lab_browser_policy():
    handler, _, _ = _system_restart_test_handler(policy="lab_admin_browser")

    result = await handler.system_restart_action(
        _system_restart_http_request(
            client_host="192.168.1.40",
            principal=APIPrincipal.bearer(
                token_id="remote-system-admin",
                subject="automation",
                scopes={"system:admin"},
            ),
        ),
        APIActionRequest(
            confirm=True,
            idempotency_key="remote-bearer-restart",
            source="automation",
        ),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 403
    assert payload["code"] == "ACTION_SYSTEM_RESTART_POLICY_DENIED"
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_fails_closed_while_following_is_active():
    handler, _, _ = _system_restart_test_handler(following_active=True)

    result = await handler.system_restart_action(
        _system_restart_http_request(),
        APIActionRequest(
            confirm=True,
            idempotency_key="active-following-restart",
            source="operator_test",
        ),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_SYSTEM_RESTART_RUNTIME_ACTIVE"
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_requires_durable_audit_before_backup():
    handler, service, _ = _system_restart_test_handler(audit_enabled=False)

    result = await handler.system_restart_action(
        _system_restart_http_request(),
        APIActionRequest(
            confirm=True,
            idempotency_key="missing-audit-restart",
            source="operator_test",
        ),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 503
    assert payload["code"] == "ACTION_SYSTEM_RESTART_AUDIT_UNAVAILABLE"
    service.create_backup.assert_not_called()
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_requires_runtime_config_backup():
    handler, _, audit_logger = _system_restart_test_handler(backup_path=None)

    result = await handler.system_restart_action(
        _system_restart_http_request(),
        APIActionRequest(
            confirm=True,
            idempotency_key="backup-failure-restart",
            source="operator_test",
        ),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 503
    assert payload["code"] == "ACTION_SYSTEM_RESTART_BACKUP_UNAVAILABLE"
    audit_logger.record_event.assert_not_called()
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_schedules_once_and_replays_idempotently():
    handler, service, audit_logger = _system_restart_test_handler()
    request = APIActionRequest(
        confirm=True,
        idempotency_key="confirmed-system-restart",
        source="operator_test",
    )
    first_response = Response()
    second_response = Response()

    first = await handler.system_restart_action(
        _system_restart_http_request(),
        request,
        first_response,
    )
    second = await handler.system_restart_action(
        _system_restart_http_request(),
        request,
        second_response,
    )

    assert first_response.status_code == 202
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["result"]["restart_exit_code"] == 42
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    service.create_backup.assert_called_once_with(lock_acquired=True)
    audit_logger.record_event.assert_called_once()
    handler._schedule_backend_restart.assert_called_once()


@pytest.mark.asyncio
async def test_manual_system_restart_without_pending_config_does_not_create_backup():
    handler, service, audit_logger = _system_restart_test_handler(
        restart_required=False,
    )
    response = Response()

    result = await handler.system_restart_action(
        _system_restart_http_request(),
        APIActionRequest(
            confirm=True,
            idempotency_key="manual-system-restart",
            source="dashboard",
            reason="manual_operator_restart",
        ),
        response,
    )

    assert response.status_code == 202
    assert result["status"] == "success"
    assert result["executed"] is True
    assert result["result"]["pending_change_count"] == 0
    assert result["result"]["backup_created"] is False
    service.create_backup.assert_not_called()
    audit_logger.record_event.assert_called_once()
    handler._schedule_backend_restart.assert_called_once()


@pytest.mark.asyncio
async def test_backend_restart_forces_exit_after_bounded_shutdown_timeout():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        shutdown_flag=False,
        shutdown=AsyncMock(),
    )
    handler.server = SimpleNamespace(should_exit=False)
    state_lock = asyncio.Lock()
    await state_lock.acquire()

    async def timeout_wait_for(awaitable, *, timeout):
        awaitable.close()
        raise asyncio.TimeoutError

    with patch(
        "classes.fastapi_handler.asyncio.sleep",
        new=AsyncMock(),
    ), patch(
        "classes.fastapi_handler.asyncio.wait_for",
        new=AsyncMock(side_effect=timeout_wait_for),
    ) as wait_for, patch("classes.fastapi_handler.os._exit") as process_exit:
        task = handler._schedule_backend_restart(state_lock=state_lock)
        assert handler.app_controller.requested_process_exit_code == 42
        await task

    assert handler.app_controller.shutdown_flag is True
    wait_for.assert_awaited_once()
    assert wait_for.await_args.kwargs["timeout"] == 10.0
    assert handler.server.should_exit is True
    process_exit.assert_called_once_with(42)
    assert state_lock.locked() is False


@pytest.mark.asyncio
async def test_api_v1_circuit_breaker_set_dry_run_does_not_mutate():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        _follower_state_lock=asyncio.Lock(),
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler._execute_circuit_breaker_set_action = AsyncMock()
    response = Response()

    result = await handler.circuit_breaker_set_action(
        APICircuitBreakerSetRequest(
            enabled=False,
            dry_run=True,
            source="operator_test",
        ),
        response,
    )

    assert response.status_code == 200
    assert result["action_type"] == "circuit_breaker_set"
    assert result["status"] == "validated"
    assert result["executed"] is False
    assert result["result"]["requested_enabled"] is False
    handler._execute_circuit_breaker_set_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_circuit_breaker_set_requires_stable_follower_lifecycle():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        _follower_state_lock=asyncio.Lock(),
        following_active=True,
    )
    handler._execute_circuit_breaker_set_action = AsyncMock()

    result = await handler.circuit_breaker_set_action(
        APICircuitBreakerSetRequest(
            enabled=False,
            confirm=True,
            idempotency_key="circuit-breaker-live-refused",
            source="operator_test",
        ),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_CIRCUIT_BREAKER_FOLLOWING_ACTIVE"
    assert payload["detail"]["action_type"] == "circuit_breaker_set"
    handler._execute_circuit_breaker_set_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_circuit_breaker_set_executes_once_and_verifies_state():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        _follower_state_lock=asyncio.Lock(),
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler._execute_circuit_breaker_set_action = AsyncMock(
        return_value={
            "status": "success",
            "active": False,
            "persisted": True,
            "runtime_applied": True,
        }
    )
    request = APICircuitBreakerSetRequest(
        enabled=False,
        confirm=True,
        idempotency_key="circuit-breaker-live-confirmed",
        source="operator_test",
    )

    first_response = Response()
    first = await handler.circuit_breaker_set_action(request, first_response)
    second_response = Response()
    second = await handler.circuit_breaker_set_action(request, second_response)

    assert first_response.status_code == 202
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["result"]["requested_enabled"] is False
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    handler._execute_circuit_breaker_set_action.assert_awaited_once_with(False, None)


@pytest.mark.asyncio
async def test_api_v1_circuit_breaker_set_rejects_unverified_success_payload():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        _follower_state_lock=asyncio.Lock(),
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler._execute_circuit_breaker_set_action = AsyncMock(
        return_value={
            "status": "success",
            "active": True,
            "persisted": True,
            "runtime_applied": True,
        }
    )

    result = await handler.circuit_breaker_set_action(
        APICircuitBreakerSetRequest(
            enabled=False,
            confirm=True,
            idempotency_key="circuit-breaker-state-mismatch",
            source="operator_test",
        ),
        Response(),
    )

    assert result["status"] == "failure"
    assert "did not match" in result["error"]


@pytest.mark.asyncio
async def test_api_v1_tracking_start_action_dry_run_does_not_execute_legacy_route():
    """Dry-run tracking-start requests must validate without starting tracking."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
    )
    handler._execute_tracking_start_action = AsyncMock()
    response = Response()

    result = await handler.tracking_start_action(
        APITrackingStartRequest(
            dry_run=True,
            source="operator_test",
            bbox={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4},
        ),
        response,
    )

    assert response.status_code == 200
    assert result["action_type"] == "tracking_start"
    assert result["status"] == "validated"
    assert result["accepted"] is True
    assert result["executed"] is False
    assert result["result"]["bbox"] == {
        "coordinate_space": "normalized",
        "x": 0.1,
        "y": 0.2,
        "width": 0.3,
        "height": 0.4,
    }
    assert result["result"]["tracking_active_before"] is False
    assert result["result"]["tracking_active_after"] is False
    handler._execute_tracking_start_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracking_start_action_requires_confirmation_and_idempotency():
    """Confirmed tracking-start mutations must be explicit and idempotent."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
    )
    handler._execute_tracking_start_action = AsyncMock()

    missing_confirmation = await handler.tracking_start_action(
        APITrackingStartRequest(
            source="operator_test",
            bbox={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4},
        ),
        Response(),
    )
    missing_confirmation_payload = json.loads(missing_confirmation.body)

    missing_key = await handler.tracking_start_action(
        APITrackingStartRequest(
            confirm=True,
            source="operator_test",
            bbox={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4},
        ),
        Response(),
    )
    missing_key_payload = json.loads(missing_key.body)

    assert missing_confirmation.status_code == 409
    assert missing_confirmation_payload["code"] == "ACTION_CONFIRMATION_REQUIRED"
    assert missing_confirmation_payload["detail"]["action_type"] == "tracking_start"
    assert missing_key.status_code == 409
    assert missing_key_payload["code"] == "ACTION_IDEMPOTENCY_KEY_REQUIRED"
    assert missing_key_payload["detail"]["action_type"] == "tracking_start"
    handler._execute_tracking_start_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracking_start_action_executes_once_with_idempotency_key():
    """Idempotency keys prevent duplicate tracking-start execution."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
    )
    handler.app_controller = controller

    async def start_tracking(bbox):
        controller.tracking_started = True
        return {
            "status": "Tracking started",
            "bbox": {
                "x": bbox.x,
                "y": bbox.y,
                "width": bbox.width,
                "height": bbox.height,
            },
        }

    handler._execute_tracking_start_action = AsyncMock(side_effect=start_tracking)
    request = APITrackingStartRequest(
        confirm=True,
        idempotency_key="tracking-roi-start",
        source="operator_test",
        bbox={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4},
    )

    first_response = Response()
    first = await handler.tracking_start_action(request, first_response)
    second_response = Response()
    second = await handler.tracking_start_action(request, second_response)

    assert first_response.status_code == 202
    assert first["action_type"] == "tracking_start"
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["result"]["tracking_active_before"] is False
    assert first["result"]["tracking_active_after"] is True
    assert first["result"]["bbox"] == {
        "x": 0.1,
        "y": 0.2,
        "width": 0.3,
        "height": 0.4,
    }
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert handler._execute_tracking_start_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_tracking_stop_action_executes_once_with_idempotency_key():
    """Idempotency keys prevent duplicate tracking-stop execution."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(
        following_active=False,
        tracking_started=True,
    )
    handler.app_controller = controller

    async def stop_tracking():
        controller.tracking_started = False
        return {"status": "Tracking stopped", "result": {"errors": []}}

    handler._execute_tracking_stop_action = AsyncMock(side_effect=stop_tracking)
    request = APIActionRequest(
        confirm=True,
        idempotency_key="tracking-stop",
        source="operator_test",
    )

    first_response = Response()
    first = await handler.tracking_stop_action(request, first_response)
    second_response = Response()
    second = await handler.tracking_stop_action(request, second_response)

    assert first_response.status_code == 202
    assert first["action_type"] == "tracking_stop"
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["result"]["tracking_active_before"] is True
    assert first["result"]["tracking_active_after"] is False
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert handler._execute_tracking_stop_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_tracking_redetect_action_reports_no_target_as_failure():
    """Re-detection should be accepted but recorded failed when no target returns."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=True,
        segmentation_active=False,
        smart_mode_active=False,
    )
    handler._execute_tracking_redetect_action = AsyncMock(return_value={
        "status": "success",
        "detection_result": {"success": False, "message": "no target"},
    })
    response = Response()

    result = await handler.tracking_redetect_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="redetect-no-target",
            source="operator_test",
        ),
        response,
    )

    assert response.status_code == 202
    assert result["action_type"] == "tracking_redetect"
    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["error"] == "no target"
    assert result["result"]["state_before"]["tracking_active"] is True
    assert handler._execute_tracking_redetect_action.await_count == 1


@pytest.mark.asyncio
async def test_segmentation_executor_rejects_enable_while_smart_mode_is_active():
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        segmentation_active=False,
        smart_mode_active=True,
        toggle_segmentation=MagicMock(),
    )

    result = await handler._execute_segmentation_toggle_action()

    assert result == {
        "status": "error",
        "segmentation_active": False,
        "error": (
            "Segmentation overlay cannot be enabled while Smart mode is active. "
            "Disable Smart mode first."
        ),
    }
    handler.app_controller.toggle_segmentation.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_segmentation_toggle_action_executes_once_with_idempotency_key():
    """Idempotency keys prevent duplicate segmentation-toggle execution."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(
        following_active=False,
        tracking_started=True,
        segmentation_active=False,
        smart_mode_active=False,
    )
    handler.app_controller = controller

    async def toggle_segmentation():
        controller.segmentation_active = True
        return {"status": "success", "segmentation_active": True}

    handler._execute_segmentation_toggle_action = AsyncMock(
        side_effect=toggle_segmentation
    )
    request = APIActionRequest(
        confirm=True,
        idempotency_key="segmentation-toggle",
        source="operator_test",
    )

    first_response = Response()
    first = await handler.segmentation_toggle_action(request, first_response)
    second_response = Response()
    second = await handler.segmentation_toggle_action(request, second_response)

    assert first_response.status_code == 202
    assert first["action_type"] == "segmentation_toggle"
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["result"]["state_before"]["segmentation_active"] is False
    assert first["result"]["state_after"]["segmentation_active"] is True
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert handler._execute_segmentation_toggle_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_smart_mode_toggle_action_fails_when_state_does_not_change():
    """Smart-mode toggle should fail closed if the controller cannot change state."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
    )
    handler._execute_smart_mode_toggle_action = AsyncMock(return_value={
        "status": "Smart mode disabled",
    })
    response = Response()

    result = await handler.smart_mode_toggle_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="smart-mode-unavailable",
            source="operator_test",
        ),
        response,
    )

    assert response.status_code == 202
    assert result["action_type"] == "smart_mode_toggle"
    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["error"] == "Smart mode state did not change."
    assert handler._execute_smart_mode_toggle_action.await_count == 1


@pytest.mark.asyncio
async def test_smart_mode_executor_returns_actionable_activation_error():
    """Model-load failures should reach the typed action response."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.model_manager = SimpleNamespace(
        discover_models=MagicMock(return_value={
            "selected": {"smarttracker_supported": True},
        }),
        normalize_model_id=MagicMock(return_value="selected"),
    )
    handler.app_controller = SimpleNamespace(
        following_active=False,
        smart_mode_active=False,
        last_smart_mode_error="Select a trusted compatible model in Models and retry.",
        toggle_smart_mode=MagicMock(return_value=False),
    )

    result = await handler._execute_smart_mode_toggle_action()

    assert result["status"] == "Smart mode disabled"
    assert result["error"] == (
        "Select a trusted compatible model in Models and retry."
    )


@pytest.mark.asyncio
async def test_smart_mode_toggle_reports_no_model_as_precondition_without_stopping_follow():
    """A missing Smart model should be actionable and must not disturb Following."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.model_manager = SimpleNamespace(
        discover_models=MagicMock(return_value={}),
        normalize_model_id=MagicMock(return_value=""),
    )
    handler.app_controller = SimpleNamespace(
        following_active=True,
        tracking_started=True,
        segmentation_active=False,
        smart_mode_active=False,
        last_smart_mode_error=None,
        cancel_activities_async=AsyncMock(),
        toggle_smart_mode=MagicMock(),
    )
    response = Response()

    result = await handler.smart_mode_toggle_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="smart-mode-no-model",
            source="operator_test",
        ),
        response,
    )
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "smart_model_unavailable"
    assert payload["detail"]["message"] == (
        "Smart Tracker needs a compatible model. Open Models, upload a trusted "
        "YOLO detect or OBB .pt model, select it for Smart Mode, then retry."
    )
    assert handler.app_controller.following_active is True
    handler.app_controller.cancel_activities_async.assert_not_awaited()
    handler.app_controller.toggle_smart_mode.assert_not_called()


@pytest.mark.asyncio
async def test_smart_mode_toggle_identifies_unselected_inventory():
    """Existing models should lead operators to select one, not upload another."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.model_manager = SimpleNamespace(
        discover_models=MagicMock(return_value={
            "available": {"smarttracker_supported": True},
        }),
        normalize_model_id=MagicMock(return_value="missing"),
    )
    handler.app_controller = SimpleNamespace(
        following_active=False,
        smart_mode_active=False,
    )

    error = await get_smart_model_activation_error(handler)

    assert error == (
        "No available model is selected for Smart Tracker. Open Models and "
        "choose Select for Smart Mode, then retry."
    )


@pytest.mark.asyncio
async def test_smart_mode_toggle_identifies_unsupported_model_task(monkeypatch):
    """Selected segment/classify models should name the supported task boundary."""
    monkeypatch.setattr(
        Parameters,
        "SmartTracker",
        {
            "SMART_TRACKER_USE_GPU": True,
            "SMART_TRACKER_GPU_MODEL_PATH": "models/segment.pt",
        },
        raising=False,
    )
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.model_manager = SimpleNamespace(
        discover_models=MagicMock(return_value={
            "segment": {
                "display_name": "Segment Model",
                "task": "segment",
                "smarttracker_supported": False,
            },
        }),
        normalize_model_id=MagicMock(return_value="segment"),
    )

    error = await get_smart_model_activation_error(handler)

    assert error == (
        "Segment Model uses the segment task, which Smart Tracker does not "
        "support yet. Select a detect or OBB model in Models and retry."
    )


@pytest.mark.asyncio
async def test_api_v1_smart_click_action_executes_once_with_idempotency_key():
    """Idempotency keys prevent duplicate smart-click execution."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=True,
        segmentation_active=False,
        smart_mode_active=True,
    )

    async def smart_click(click):
        return {
            "status": "Click processed",
            "applied": True,
            "success": True,
            "x": click.x,
            "y": click.y,
        }

    handler._execute_smart_click_action = AsyncMock(side_effect=smart_click)
    request = APITrackingSmartClickRequest(
        confirm=True,
        idempotency_key="smart-click",
        source="operator_test",
        click={"x": 0.25, "y": 0.4},
    )

    first_response = Response()
    first = await handler.smart_click_action(request, first_response)
    second_response = Response()
    second = await handler.smart_click_action(request, second_response)

    assert first_response.status_code == 202
    assert first["action_type"] == "smart_click"
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["result"]["click"] == {
        "coordinate_space": "normalized",
        "x": 0.25,
        "y": 0.4,
    }
    assert first["result"]["legacy_result"] == {
        "status": "Click processed",
        "applied": True,
        "success": True,
        "x": 0.25,
        "y": 0.4,
    }
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert handler._execute_smart_click_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_smart_click_action_records_no_target_as_failure():
    """Smart-click must not report success when no target override was applied."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=True,
        segmentation_active=False,
        smart_mode_active=True,
    )
    handler._execute_smart_click_action = AsyncMock(return_value={
        "status": "Click not applied",
        "applied": False,
        "success": False,
        "message": "No AI detection selected. Override not applied.",
    })
    response = Response()

    result = await handler.smart_click_action(
        APITrackingSmartClickRequest(
            confirm=True,
            idempotency_key="smart-click-no-target",
            source="operator_test",
            click={"x": 0.25, "y": 0.4},
        ),
        response,
    )

    assert response.status_code == 202
    assert result["action_type"] == "smart_click"
    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["error"] == "No AI detection selected. Override not applied."
    assert handler._execute_smart_click_action.await_count == 1


def _patch_tracker_switch_schema(monkeypatch, *, valid=True, message=None):
    class FakeSchemaManager:
        def validate_tracker_for_ui(self, tracker_type):
            if valid:
                return True, None
            return False, message or f"Invalid tracker {tracker_type}"

    monkeypatch.setattr(
        "classes.schema_manager.get_schema_manager",
        lambda: FakeSchemaManager(),
    )


@pytest.mark.asyncio
async def test_api_v1_tracker_restart_action_dry_run_validates_without_mutation(monkeypatch):
    """Dry-run tracker-restart requests validate the configured tracker only."""
    _patch_tracker_switch_schema(monkeypatch)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="Gimbal",
        tracker=None,
    )
    handler._execute_tracker_restart_action = AsyncMock()
    response = Response()

    result = await handler.tracker_restart_action(
        APIActionRequest(
            dry_run=True,
            source="operator_test",
            reason="apply_tracker_config",
        ),
        response,
    )

    assert response.status_code == 200
    assert result["action_type"] == "tracker_restart"
    assert result["status"] == "validated"
    assert result["accepted"] is True
    assert result["executed"] is False
    assert result["result"]["tracker_type"] == "Gimbal"
    assert result["result"]["state_before"]["configured_tracker"] == "Gimbal"
    handler._execute_tracker_restart_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracker_restart_action_accepts_factory_key_default():
    """Existing config defaults such as CSRT must not fail typed restart validation."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler._execute_tracker_restart_action = AsyncMock()
    response = Response()

    result = await handler.tracker_restart_action(
        APIActionRequest(
            dry_run=True,
            source="operator_test",
            reason="apply_tracker_config",
        ),
        response,
    )

    assert response.status_code == 200
    assert result["status"] == "validated"
    assert result["result"]["tracker_type"] == "CSRT"
    assert result["result"]["state_before"]["configured_tracker"] == "CSRT"
    handler._execute_tracker_restart_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracker_restart_action_requires_confirmation_and_idempotency(monkeypatch):
    """Confirmed tracker-restart mutations must be explicit and idempotent."""
    _patch_tracker_switch_schema(monkeypatch)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="Gimbal",
        tracker=None,
    )
    handler._execute_tracker_restart_action = AsyncMock()

    missing_confirmation = await handler.tracker_restart_action(
        APIActionRequest(source="operator_test", reason="apply_tracker_config"),
        Response(),
    )
    missing_confirmation_payload = json.loads(missing_confirmation.body)

    missing_key = await handler.tracker_restart_action(
        APIActionRequest(
            confirm=True,
            source="operator_test",
            reason="apply_tracker_config",
        ),
        Response(),
    )
    missing_key_payload = json.loads(missing_key.body)

    assert missing_confirmation.status_code == 409
    assert missing_confirmation_payload["code"] == "ACTION_CONFIRMATION_REQUIRED"
    assert missing_confirmation_payload["detail"]["action_type"] == "tracker_restart"
    assert missing_key.status_code == 409
    assert missing_key_payload["code"] == "ACTION_IDEMPOTENCY_KEY_REQUIRED"
    assert missing_key_payload["detail"]["action_type"] == "tracker_restart"
    handler._execute_tracker_restart_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracker_restart_action_executes_once_with_idempotency_key(monkeypatch):
    """Idempotency keys prevent duplicate tracker-restart execution."""
    _patch_tracker_switch_schema(monkeypatch)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="Gimbal",
        tracker=None,
    )
    handler.app_controller = controller
    handler._execute_tracker_restart_action = AsyncMock(
        return_value={
            "success": True,
            "action": "tracker_restarted",
            "tracker_type": "Gimbal",
            "config_reloaded": True,
        }
    )
    request = APIActionRequest(
        confirm=True,
        idempotency_key="tracker-restart-gimbal",
        source="operator_test",
        reason="apply_tracker_config",
    )

    first_response = Response()
    first = await handler.tracker_restart_action(request, first_response)
    second_response = Response()
    second = await handler.tracker_restart_action(request, second_response)

    assert first_response.status_code == 202
    assert first["action_type"] == "tracker_restart"
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["result"]["tracker_type"] == "Gimbal"
    assert first["result"]["state_before"]["configured_tracker"] == "Gimbal"
    assert first["result"]["state_after"]["configured_tracker"] == "Gimbal"
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert handler._execute_tracker_restart_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_tracker_restart_action_rejects_invalid_configured_tracker(monkeypatch):
    """Invalid configured tracker types fail closed before restart execution."""
    _patch_tracker_switch_schema(monkeypatch, valid=False, message="bad tracker")
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="BadTracker",
        tracker=None,
    )
    handler._execute_tracker_restart_action = AsyncMock()

    result = await handler.tracker_restart_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="invalid-tracker-restart",
            source="operator_test",
            reason="apply_tracker_config",
        ),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_TRACKER_RESTART_INVALID"
    assert payload["detail"]["tracker_type"] == "BadTracker"
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["status"] == "failure"
    assert action["accepted"] is False
    assert action["executed"] is False
    handler._execute_tracker_restart_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracker_restart_action_reports_legacy_failure(monkeypatch):
    """Legacy restart failures are captured as failed typed action resources."""
    _patch_tracker_switch_schema(monkeypatch)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="Gimbal",
        tracker=None,
    )
    handler._execute_tracker_restart_action = AsyncMock(
        return_value={
            "success": False,
            "action": "restart_failed",
            "tracker_type": "Gimbal",
            "error": "reload failed",
            "config_reloaded": True,
        }
    )

    result = await handler.tracker_restart_action(
        APIActionRequest(
            confirm=True,
            idempotency_key="tracker-restart-failure",
            source="operator_test",
            reason="apply_tracker_config",
        ),
        Response(),
    )

    assert result["action_type"] == "tracker_restart"
    assert result["status"] == "failure"
    assert result["executed"] is True
    assert result["error"] == "reload failed"
    assert handler._execute_tracker_restart_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_tracker_switch_action_dry_run_validates_without_mutation(monkeypatch):
    """Dry-run tracker-switch requests validate the selected tracker only."""
    _patch_tracker_switch_schema(monkeypatch)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler._execute_tracker_switch_action = AsyncMock()
    response = Response()

    result = await handler.tracker_switch_action(
        APITrackerSwitchRequest(
            dry_run=True,
            source="operator_test",
            tracker_type="Gimbal",
        ),
        response,
    )

    assert response.status_code == 200
    assert result["action_type"] == "tracker_switch"
    assert result["status"] == "validated"
    assert result["accepted"] is True
    assert result["executed"] is False
    assert result["result"]["requested_tracker"] == "Gimbal"
    assert result["result"]["state_before"]["configured_tracker"] == "CSRT"
    handler._execute_tracker_switch_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracker_switch_action_requires_confirmation_and_idempotency(monkeypatch):
    """Confirmed tracker-switch mutations must be explicit and idempotent."""
    _patch_tracker_switch_schema(monkeypatch)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler._execute_tracker_switch_action = AsyncMock()

    missing_confirmation = await handler.tracker_switch_action(
        APITrackerSwitchRequest(source="operator_test", tracker_type="Gimbal"),
        Response(),
    )
    missing_confirmation_payload = json.loads(missing_confirmation.body)

    missing_key = await handler.tracker_switch_action(
        APITrackerSwitchRequest(
            confirm=True,
            source="operator_test",
            tracker_type="Gimbal",
        ),
        Response(),
    )
    missing_key_payload = json.loads(missing_key.body)

    assert missing_confirmation.status_code == 409
    assert missing_confirmation_payload["code"] == "ACTION_CONFIRMATION_REQUIRED"
    assert missing_confirmation_payload["detail"]["action_type"] == "tracker_switch"
    assert missing_key.status_code == 409
    assert missing_key_payload["code"] == "ACTION_IDEMPOTENCY_KEY_REQUIRED"
    assert missing_key_payload["detail"]["action_type"] == "tracker_switch"
    handler._execute_tracker_switch_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracker_switch_action_executes_once_with_idempotency_key(monkeypatch):
    """Idempotency keys prevent duplicate tracker-switch execution."""
    _patch_tracker_switch_schema(monkeypatch)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler.app_controller = controller

    async def switch_tracker(tracker_type, *, persist=False):
        controller.current_tracker_type = tracker_type
        return {
            "status": "success",
            "action": "tracker_switched",
            "old_tracker": "CSRT",
            "new_tracker": tracker_type,
            "requires_restart": False,
            "persist": persist,
        }

    handler._execute_tracker_switch_action = AsyncMock(side_effect=switch_tracker)
    request = APITrackerSwitchRequest(
        confirm=True,
        idempotency_key="tracker-switch-gimbal",
        source="operator_test",
        tracker_type="Gimbal",
        persist=True,
    )

    first_response = Response()
    first = await handler.tracker_switch_action(request, first_response)
    second_response = Response()
    second = await handler.tracker_switch_action(request, second_response)

    assert first_response.status_code == 202
    assert first["action_type"] == "tracker_switch"
    assert first["status"] == "success"
    assert first["executed"] is True
    assert first["result"]["requested_tracker"] == "Gimbal"
    assert first["result"]["persist"] is True
    assert first["result"]["state_before"]["configured_tracker"] == "CSRT"
    assert first["result"]["state_after"]["configured_tracker"] == "Gimbal"
    assert second_response.status_code == 200
    assert second["action_id"] == first["action_id"]
    assert second["idempotent_replay"] is True
    assert handler._execute_tracker_switch_action.await_count == 1
    handler._execute_tracker_switch_action.assert_awaited_once_with(
        "Gimbal",
        persist=True,
    )


@pytest.mark.asyncio
async def test_app_controller_tracker_switch_canonicalizes_factory_key(monkeypatch):
    """Switching with a factory key records the canonical schema tracker name."""
    monkeypatch.setattr(Parameters, "DEFAULT_TRACKING_ALGORITHM", "CSRT", raising=False)

    class FakeTracker:
        pass

    created = {}

    def fake_create_tracker(factory_key, video_handler, detector, controller):
        created["factory_key"] = factory_key
        created["video_handler"] = video_handler
        created["detector"] = detector
        created["controller"] = controller
        return FakeTracker()

    monkeypatch.setattr(
        "classes.app_controller.create_tracker",
        fake_create_tracker,
    )

    controller = object.__new__(AppController)
    controller.current_tracker_type = "CSRT"
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.following_active = False
    controller.tracking_started = False
    controller.tracker = None
    controller.video_handler = object()
    controller.detector = object()

    result = await controller.switch_tracker_type("KCF")

    assert result["success"] is True
    assert result["requested_tracker"] == "KCF"
    assert result["new_tracker"] == "KCFKalmanTracker"
    assert result["factory_key"] == "KCF"
    assert controller.current_tracker_type == "KCFKalmanTracker"
    assert Parameters.DEFAULT_TRACKING_ALGORITHM == "KCF"
    assert created["factory_key"] == "KCF"
    assert created["controller"] is controller


@pytest.mark.asyncio
async def test_app_controller_tracker_switch_starts_external_monitoring(monkeypatch):
    """A live external-tracker switch must start its provider lifecycle."""
    monkeypatch.setattr(Parameters, "DEFAULT_TRACKING_ALGORITHM", "CSRT", raising=False)

    class FakeExternalTracker:
        is_external_tracker = True

        def __init__(self):
            self.monitoring_active = False
            self.start_calls = []

        def start_tracking(self, frame, bbox):
            self.start_calls.append((frame, bbox))
            self.monitoring_active = True

    external_tracker = FakeExternalTracker()
    monkeypatch.setattr(
        "classes.app_controller.create_tracker",
        lambda *_args, **_kwargs: external_tracker,
    )

    controller = object.__new__(AppController)
    controller.current_tracker_type = "CSRT"
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.following_active = False
    controller.tracking_started = False
    controller.tracker = None
    controller.video_handler = object()
    controller.detector = object()

    result = await controller.switch_tracker_type("Gimbal")

    assert result["success"] is True
    assert result["new_tracker"] == "GimbalTracker"
    assert result["requires_restart"] is False
    assert "monitoring is active" in result["message"]
    assert external_tracker.monitoring_active is True
    assert external_tracker.start_calls == [(None, (0, 0, 0, 0))]


@pytest.mark.asyncio
async def test_app_controller_tracker_switch_rolls_back_failed_external_monitoring(
    monkeypatch,
):
    """Provider activation failure must not publish a broken tracker switch."""
    monkeypatch.setattr(Parameters, "DEFAULT_TRACKING_ALGORITHM", "CSRT", raising=False)

    class FailingExternalTracker:
        is_external_tracker = True
        monitoring_active = False

        def __init__(self):
            self.stopped = False

        def start_tracking(self, _frame, _bbox):
            return None

        def stop_tracking(self):
            self.stopped = True

    class RestoredClassicTracker:
        is_external_tracker = False

    failed_tracker = FailingExternalTracker()
    created_keys = []

    def fake_create_tracker(factory_key, *_args, **_kwargs):
        created_keys.append(factory_key)
        if factory_key == "Gimbal":
            return failed_tracker
        return RestoredClassicTracker()

    monkeypatch.setattr(
        "classes.app_controller.create_tracker",
        fake_create_tracker,
    )

    controller = object.__new__(AppController)
    controller.current_tracker_type = "CSRT"
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.following_active = False
    controller.tracking_started = False
    controller.tracker = None
    controller.video_handler = object()
    controller.detector = object()

    result = await controller.switch_tracker_type("Gimbal")

    assert result["success"] is False
    assert "did not become active" in result["error"]
    assert created_keys == ["Gimbal", "CSRT"]
    assert failed_tracker.stopped is True
    assert isinstance(controller.tracker, RestoredClassicTracker)
    assert controller.current_tracker_type == "CSRT"
    assert Parameters.DEFAULT_TRACKING_ALGORITHM == "CSRT"
    assert result["rollback_restored"] is True
    assert result["active_tracker"] == "RestoredClassicTracker"
    assert "rollback_error" not in result


@pytest.mark.asyncio
async def test_app_controller_tracker_switch_reports_failed_external_rollback(
    monkeypatch,
):
    """A failed rollback must clean up and report that no tracker is active."""
    monkeypatch.setattr(Parameters, "DEFAULT_TRACKING_ALGORITHM", "Gimbal", raising=False)

    class FailingRollbackExternalTracker:
        is_external_tracker = True

        def __init__(self):
            self.monitoring_active = False
            self.stopped = False

        def start_tracking(self, _frame, _bbox):
            return None

        def stop_tracking(self):
            self.stopped = True

    rollback_tracker = FailingRollbackExternalTracker()

    def fake_create_tracker(factory_key, *_args, **_kwargs):
        if factory_key == "KCF":
            raise RuntimeError("new tracker construction failed")
        if factory_key == "Gimbal":
            return rollback_tracker
        raise AssertionError(f"Unexpected factory key: {factory_key}")

    monkeypatch.setattr(
        "classes.app_controller.create_tracker",
        fake_create_tracker,
    )

    controller = object.__new__(AppController)
    controller.current_tracker_type = "GimbalTracker"
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.following_active = False
    controller.tracking_started = False
    controller.tracker = None
    controller.video_handler = object()
    controller.detector = object()

    result = await controller.switch_tracker_type("KCF")

    assert result["success"] is False
    assert result["rollback_restored"] is False
    assert result["active_tracker"] is None
    assert "did not become active" in result["rollback_error"]
    assert rollback_tracker.stopped is True
    assert controller.tracker is None
    assert controller.current_tracker_type == "GimbalTracker"
    assert Parameters.DEFAULT_TRACKING_ALGORITHM == "Gimbal"


@pytest.mark.asyncio
async def test_app_controller_tracker_switch_blocks_live_following(monkeypatch):
    """A live PX4 session may retarget but cannot replace its tracker implementation."""
    monkeypatch.setattr(Parameters, "DEFAULT_TRACKING_ALGORITHM", "CSRT", raising=False)
    controller = object.__new__(AppController)
    controller.current_tracker_type = "CSRT"
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.following_active = True
    controller.following_execution_mode = "PX4"
    controller.tracking_started = False
    controller.tracker = None

    result = await controller.switch_tracker_type("KCF")

    assert result["success"] is False
    assert result["requires_disconnect"] is True
    assert "live PX4 following" in result["error"]
    assert controller.following_active is True


@pytest.mark.asyncio
async def test_app_controller_tracker_switch_allows_command_preview_hold(
    monkeypatch,
):
    """Local preview may replace its tracker while recorded output remains held."""
    monkeypatch.setattr(Parameters, "DEFAULT_TRACKING_ALGORITHM", "CSRT", raising=False)

    class FakeTracker:
        pass

    monkeypatch.setattr(
        "classes.app_controller.create_tracker",
        lambda *_args, **_kwargs: FakeTracker(),
    )
    prepare = MagicMock(return_value=True)
    activate_defaults = MagicMock()
    controller = object.__new__(AppController)
    controller.current_tracker_type = "CSRT"
    controller._follower_state_lock = asyncio.Lock()
    controller._tracker_model_state_lock = threading.RLock()
    controller.following_active = True
    controller.following_execution_mode = "COMMAND_PREVIEW"
    controller.follower = SimpleNamespace(
        prepare_for_target_transition=prepare,
    )
    controller.offboard_commander = SimpleNamespace(
        activate_failsafe_defaults=activate_defaults,
        get_status=MagicMock(return_value={"failsafe_defaults_active": True}),
    )
    controller.tracking_started = False
    controller.tracker = None
    controller.video_handler = object()
    controller.detector = object()

    bind_image_source(controller, active=True)
    result = await controller.switch_tracker_type("KCF")

    assert result["success"] is True
    assert result["target_transition"]["command_hold_applied"] is True
    assert result["target_transition"]["following_continued"] is True
    assert controller.following_active is True
    prepare.assert_called_once_with("command_preview_tracker_switch")
    activate_defaults.assert_called_once_with("command_preview_tracker_switch")


@pytest.mark.asyncio
async def test_api_v1_tracker_switch_action_rejects_invalid_tracker_before_mutation(monkeypatch):
    """Invalid tracker selections fail closed before route execution."""
    _patch_tracker_switch_schema(monkeypatch, valid=False, message="bad tracker")
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler._execute_tracker_switch_action = AsyncMock()

    result = await handler.tracker_switch_action(
        APITrackerSwitchRequest(
            confirm=True,
            idempotency_key="invalid-tracker-switch",
            source="operator_test",
            tracker_type="BadTracker",
        ),
        Response(),
    )
    payload = json.loads(result.body)

    assert result.status_code == 409
    assert payload["code"] == "ACTION_TRACKER_SWITCH_INVALID"
    assert payload["detail"]["requested_tracker"] == "BadTracker"
    action = await handler.get_action_resource(payload["detail"]["action_id"])
    assert action["status"] == "failure"
    assert action["accepted"] is False
    assert action["executed"] is False
    handler._execute_tracker_switch_action.assert_not_called()


@pytest.mark.asyncio
async def test_api_v1_tracker_switch_action_fails_when_configured_state_does_not_change(monkeypatch):
    """A legacy success payload is not enough if local configured state is unchanged."""
    _patch_tracker_switch_schema(monkeypatch)
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        tracking_started=False,
        segmentation_active=False,
        smart_mode_active=False,
        current_tracker_type="CSRT",
        tracker=None,
    )
    handler._execute_tracker_switch_action = AsyncMock(return_value={
        "status": "success",
        "action": "tracker_switched",
        "old_tracker": "CSRT",
        "new_tracker": "Gimbal",
    })

    result = await handler.tracker_switch_action(
        APITrackerSwitchRequest(
            confirm=True,
            idempotency_key="tracker-switch-mismatch",
            source="operator_test",
            tracker_type="Gimbal",
        ),
        Response(),
    )

    assert result["status"] == "failure"
    assert result["executed"] is True
    assert "configured tracker is 'CSRT'" in result["error"]
    assert handler._execute_tracker_switch_action.await_count == 1


@pytest.mark.asyncio
async def test_api_v1_runtime_action_replay_requires_confirmation():
    """A reused idempotency key must not bypass explicit confirmation."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    controller = SimpleNamespace(
        following_active=False,
        tracking_started=True,
        segmentation_active=False,
        smart_mode_active=False,
    )
    handler.app_controller = controller

    async def toggle_segmentation():
        controller.segmentation_active = True
        return {"status": "success", "segmentation_active": True}

    handler._execute_segmentation_toggle_action = AsyncMock(
        side_effect=toggle_segmentation
    )
    confirmed_request = APIActionRequest(
        confirm=True,
        idempotency_key="segmentation-confirmation-order",
        source="operator_test",
    )
    first = await handler.segmentation_toggle_action(confirmed_request, Response())

    replay_without_confirmation = await handler.segmentation_toggle_action(
        APIActionRequest(
            idempotency_key="segmentation-confirmation-order",
            source="operator_test",
        ),
        Response(),
    )
    payload = json.loads(replay_without_confirmation.body)

    assert first["status"] == "success"
    assert replay_without_confirmation.status_code == 409
    assert payload["code"] == "ACTION_CONFIRMATION_REQUIRED"
    assert payload["detail"]["action_type"] == "segmentation_toggle"
    assert handler._execute_segmentation_toggle_action.await_count == 1


@pytest.mark.asyncio
async def test_setpoints_status_uses_concrete_handler_and_commander_publication():
    """Setpoint status should unwrap the concrete follower and expose commander truth."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    setpoint_handler = SimpleNamespace(
        get_fields_with_status=MagicMock(return_value={
            "setpoints": {"vel_body_fwd": 1.0},
            "profile": "gm_velocity_vector",
            "control_type": "velocity_body_offboard",
            "circuit_breaker": {"active": False, "status": "LIVE_MODE"},
        })
    )
    commander = SimpleNamespace(
        get_status=MagicMock(return_value={
            "exists": True,
            "running": True,
            "successful_publishes": 3,
            "last_intent_fresh": True,
            "failsafe_defaults_active": False,
        })
    )
    handler.app_controller = SimpleNamespace(
        following_active=True,
        follower=SimpleNamespace(follower=SimpleNamespace(setpoint_handler=setpoint_handler)),
        offboard_commander=commander,
    )

    response = await handler.get_follower_setpoints_with_status()
    data = response.body.decode()

    assert '"command_publication"' in data
    assert '"commands_sent_to_px4":true' in data.replace(" ", "")
    assert '"follower_type":"SimpleNamespace"' in data.replace(" ", "")


@pytest.mark.asyncio
async def test_status_exposes_mavlink_telemetry_freshness():
    """Top-level status should expose typed MAVLink telemetry freshness state."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.video_handler = SimpleNamespace(
        get_connection_health=MagicMock(return_value={"status": "connected"})
    )
    handler.app_controller = SimpleNamespace(
        smart_mode_active=False,
        tracking_started=False,
        segmentation_active=False,
        following_active=False,
        smart_tracker=None,
        offboard_commander=None,
        last_offboard_commander_failure={"health_state": "failed"},
        mavlink_data_manager=SimpleNamespace(
            get_connection_status=MagicMock(return_value={
                "status": "stale",
                "fresh": False,
                "stale_timeout_s": 2.0,
            })
        ),
    )

    status = await handler.get_status()

    assert status["mavlink_telemetry"]["status"] == "stale"
    assert status["mavlink_telemetry"]["fresh"] is False
    assert status["offboard_commander_failure"]["health_state"] == "failed"


@pytest.mark.asyncio
async def test_typed_runtime_status_wraps_process_local_status_snapshot():
    """Typed runtime status should expose mode flags without making PX4 claims."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.video_handler = SimpleNamespace(
        get_connection_health=MagicMock(return_value={"status": "connected"})
    )
    handler.app_controller = SimpleNamespace(
        smart_mode_active=True,
        tracking_started=True,
        segmentation_active=False,
        segmentor=SimpleNamespace(
            get_capability_status=MagicMock(
                return_value={
                    "available": True,
                    "active_algorithm": "yolo11n-seg",
                    "unavailable_reason": None,
                }
            )
        ),
        following_active=False,
        smart_tracker=SimpleNamespace(
            get_runtime_info=MagicMock(return_value={"mode": "hybrid"})
        ),
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(return_value={"health_state": "healthy"})
        ),
        last_offboard_commander_failure=None,
        px4_interface=SimpleNamespace(
            get_connection_status=MagicMock(return_value={"connected": True})
        ),
        mavlink_data_manager=SimpleNamespace(
            get_connection_status=MagicMock(return_value={"status": "healthy"})
        ),
    )

    result = await handler.get_runtime_status()

    assert result["schema_version"] == 1
    assert result["source"] == "pixeagle_runtime"
    assert result["status"] == "active"
    assert result["consumer_guidance"] == "vision_active"
    assert result["modes"] == {
        "smart_mode_active": True,
        "tracking_started": True,
        "segmentation_active": False,
        "following_active": False,
    }
    assert result["subsystems"]["video_status"] == "connected"
    assert result["subsystems"]["smart_tracker_runtime"]["mode"] == "hybrid"
    assert result["subsystems"]["mavlink_telemetry"]["status"] == "healthy"
    assert result["subsystems"]["segmentation_capability"] == {
        "available": True,
        "active_algorithm": "yolo11n-seg",
        "unavailable_reason": None,
    }
    assert "not PX4, SITL, HIL" in result["claim_boundary"]


@pytest.mark.asyncio
async def test_typed_runtime_status_degrades_on_commander_failure():
    """Commander failures should be visible in the typed runtime contract."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.video_handler = None
    handler.app_controller = SimpleNamespace(
        smart_mode_active=False,
        tracking_started=False,
        segmentation_active=False,
        following_active=True,
        smart_tracker=None,
        offboard_commander=None,
        last_offboard_commander_failure={"health_state": "failed"},
        px4_interface=None,
        mavlink_data_manager=None,
    )

    result = await handler.get_runtime_status()

    assert result["status"] == "degraded"
    assert result["consumer_guidance"] == "operator_attention"
    assert result["reason"] == "offboard_commander_failure_present"
    assert result["modes"]["following_active"] is True
    assert result["subsystems"]["offboard_commander_failure"]["health_state"] == "failed"


@pytest.mark.asyncio
async def test_typed_runtime_status_degrades_when_following_without_running_commander():
    """Local following must not look healthy when command publication is stopped."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.video_handler = None
    handler.app_controller = SimpleNamespace(
        smart_mode_active=False,
        tracking_started=False,
        segmentation_active=False,
        following_active=True,
        smart_tracker=None,
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(return_value={
                "running": False,
                "task_active": False,
                "health_state": "stopped",
                "last_intent_fresh": False,
                "failsafe_defaults_active": True,
            })
        ),
        last_offboard_commander_failure=None,
        px4_interface=None,
        mavlink_data_manager=None,
    )

    result = await handler.get_runtime_status()

    assert result["status"] == "degraded"
    assert result["consumer_guidance"] == "operator_attention"
    assert result["reason"] == "offboard_commander_not_running"
    assert result["modes"]["following_active"] is True
    assert result["subsystems"]["offboard_commander"]["health_state"] == "stopped"


@pytest.mark.asyncio
async def test_typed_runtime_status_degrades_on_stale_commander_intent():
    """Following with a stale OffboardCommander intent should require attention."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.video_handler = None
    handler.app_controller = SimpleNamespace(
        smart_mode_active=False,
        tracking_started=False,
        segmentation_active=False,
        following_active=True,
        smart_tracker=None,
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(return_value={
                "running": True,
                "task_active": True,
                "health_state": "running",
                "last_intent_fresh": False,
                "failsafe_defaults_active": False,
            })
        ),
        last_offboard_commander_failure=None,
        px4_interface=None,
        mavlink_data_manager=None,
    )

    result = await handler.get_runtime_status()

    assert result["status"] == "degraded"
    assert result["consumer_guidance"] == "operator_attention"
    assert result["reason"] == "offboard_commander_intent_stale"


@pytest.mark.asyncio
async def test_typed_runtime_status_degrades_on_incomplete_commander_snapshot():
    """Following with unknown command-publication fields should fail closed."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.video_handler = None
    handler.app_controller = SimpleNamespace(
        smart_mode_active=False,
        tracking_started=False,
        segmentation_active=False,
        following_active=True,
        smart_tracker=None,
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(return_value={"health_state": "running"})
        ),
        last_offboard_commander_failure=None,
        px4_interface=None,
        mavlink_data_manager=None,
    )

    result = await handler.get_runtime_status()

    assert result["status"] == "degraded"
    assert result["consumer_guidance"] == "operator_attention"
    assert result["reason"] == "offboard_commander_running_unknown"


@pytest.mark.asyncio
async def test_typed_runtime_status_returns_structured_error():
    """A failure of the typed snapshot boundary uses the /api/v1 error envelope."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler._get_runtime_status_snapshot = MagicMock(
        side_effect=RuntimeError("runtime snapshot failed")
    )

    response = await handler.get_runtime_status()
    payload = json.loads(response.body.decode())

    assert response.status_code == 500
    assert payload["code"] == "runtime_status_error"
    assert payload["detail"] == "runtime snapshot failed"
    assert payload["path"] == "/api/v1/runtime/status"
    assert payload["request_id"].startswith("pixeagle-api-")


@pytest.mark.asyncio
async def test_typed_following_status_reports_inactive_without_commander():
    """Inactive local following should expose an explicit typed status."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        follower=None,
        offboard_commander=None,
        last_offboard_commander_failure=None,
    )

    with patch('classes.fastapi_handler.Parameters.FOLLOWER_MODE', 'gm_velocity_vector'):
        result = await handler.get_following_status()

    assert result["schema_version"] == 1
    assert result["source"] == "following_runtime"
    assert result["status"] == "inactive"
    assert result["consumer_guidance"] == "inactive"
    assert result["following_active"] is False
    assert result["profile"]["configured_mode"] == "gm_velocity_vector"
    assert result["profile"]["profile_valid"] is True
    assert result["command_publication"]["exists"] is False
    assert "not PX4, SITL, HIL" in result["claim_boundary"]


@pytest.mark.asyncio
async def test_typed_following_status_reports_active_with_healthy_commander():
    """Active local following requires a healthy command-publication owner."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    follower = SimpleNamespace(
        mode="gm_velocity_vector",
        follower=SimpleNamespace(),
        get_display_name=MagicMock(return_value="Gimbal Velocity Vector"),
        get_control_type=MagicMock(return_value="velocity_body_offboard"),
        get_available_fields=MagicMock(return_value=[
            "vel_body_fwd",
            "vel_body_right",
            "vel_body_down",
            "yawspeed_deg_s",
        ]),
    )
    handler.app_controller = SimpleNamespace(
        following_active=True,
        follower=follower,
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(return_value={
                "exists": True,
                "running": True,
                "task_active": True,
                "health_state": "running",
                "sends_mavsdk_commands": True,
                "command_publication_source": "offboard_commander",
                "last_intent_fresh": True,
                "failsafe_defaults_active": False,
                "successful_publishes": 3,
                "failed_publishes": 0,
                "consecutive_failures": 0,
            })
        ),
        last_offboard_commander_failure=None,
    )

    with patch('classes.fastapi_handler.Parameters.FOLLOWER_MODE', 'gm_velocity_vector'):
        result = await handler.get_following_status()

    assert result["status"] == "active"
    assert result["consumer_guidance"] == "following_active"
    assert result["following_active"] is True
    assert result["profile"]["current_mode"] == "gm_velocity_vector"
    assert result["profile"]["control_type"] == "velocity_body_offboard"
    assert result["command_publication"]["running"] is True
    assert result["command_publication"]["last_intent_fresh"] is True
    assert result["command_publication"]["local_successful_publish_observed"] is True
    assert result["reason"] is None


@pytest.mark.asyncio
async def test_typed_following_status_degrades_when_following_without_running_commander():
    """Following cannot look active when command publication is stopped."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=True,
        follower=SimpleNamespace(
            mode="gm_velocity_vector",
            follower=SimpleNamespace(),
            get_display_name=MagicMock(return_value="Gimbal Velocity Vector"),
            get_control_type=MagicMock(return_value="velocity_body_offboard"),
            get_available_fields=MagicMock(return_value=[]),
        ),
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(return_value={
                "exists": True,
                "running": False,
                "task_active": False,
                "health_state": "stopped",
                "last_intent_fresh": False,
                "failsafe_defaults_active": True,
                "successful_publishes": 0,
            })
        ),
        last_offboard_commander_failure=None,
    )

    with patch('classes.fastapi_handler.Parameters.FOLLOWER_MODE', 'gm_velocity_vector'):
        result = await handler.get_following_status()

    assert result["status"] == "degraded"
    assert result["consumer_guidance"] == "operator_attention"
    assert result["reason"] == "offboard_commander_not_running"
    assert result["following_active"] is True
    assert result["command_publication"]["local_successful_publish_observed"] is False


@pytest.mark.asyncio
async def test_typed_following_status_degrades_when_commander_runs_while_inactive():
    """Stopped local following should still flag a live command publication task."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        follower=None,
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(return_value={
                "exists": True,
                "running": True,
                "task_active": True,
                "health_state": "running",
                "successful_publishes": 1,
            })
        ),
        last_offboard_commander_failure=None,
    )

    with patch('classes.fastapi_handler.Parameters.FOLLOWER_MODE', 'gm_velocity_vector'):
        result = await handler.get_following_status()

    assert result["status"] == "degraded"
    assert result["consumer_guidance"] == "operator_attention"
    assert result["reason"] == "offboard_commander_running_while_inactive"
    assert result["following_active"] is False


@pytest.mark.asyncio
async def test_typed_following_status_returns_structured_error():
    """Typed following-status failures should use the /api/v1 error envelope."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=True,
        follower=None,
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(side_effect=RuntimeError("commander failed"))
        ),
        last_offboard_commander_failure=None,
    )

    with patch('classes.fastapi_handler.Parameters.FOLLOWER_MODE', 'gm_velocity_vector'):
        response = await handler.get_following_status()
    payload = json.loads(response.body.decode())

    assert response.status_code == 500
    assert payload["code"] == "following_status_error"
    assert payload["detail"] == "commander failed"
    assert payload["path"] == "/api/v1/following/status"
    assert payload["request_id"].startswith("pixeagle-api-")


@pytest.mark.asyncio
async def test_typed_following_telemetry_reports_active_fields_and_diagnostics():
    """Typed following telemetry should expose live fields without PX4 proof claims."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    setpoint_handler = SimpleNamespace(
        get_fields=MagicMock(return_value={
            "vel_body_fwd": 1.25,
            "vel_body_right": -0.5,
            "vel_body_down": 0.0,
            "yawspeed_deg_s": 3.0,
        })
    )
    follower = SimpleNamespace(
        mode="gm_velocity_vector",
        follower=SimpleNamespace(setpoint_handler=setpoint_handler),
        get_display_name=MagicMock(return_value="Gimbal Velocity Vector"),
        get_control_type=MagicMock(return_value="velocity_body_offboard"),
        get_available_fields=MagicMock(return_value=[
            "vel_body_fwd",
            "vel_body_right",
            "vel_body_down",
            "yawspeed_deg_s",
        ]),
        get_last_command_intent=MagicMock(return_value=_command_intent()),
    )
    handler.app_controller = SimpleNamespace(
        following_active=True,
        follower=follower,
        get_target_continuity_status=MagicMock(return_value={
            "schema_version": 1,
            "source": "target_continuity_supervisor",
            "authority_state": "ACTIVE",
            "policy_mode": "immediate_handoff",
            "terminal_action": "hold",
            "session_epoch": 4,
            "episode_id": 0,
            "authority_fraction": 1.0,
            "loss_elapsed_s": 0.0,
            "coast_distance_m": 0.0,
            "reason_code": "confirmed_target_authority",
            "handoff_pending": False,
            "handoff_request": None,
            "last_handoff_result": None,
            "claim_boundary": "Process-local decision only.",
        }),
        offboard_commander=SimpleNamespace(
            get_status=MagicMock(return_value={
                "exists": True,
                "running": True,
                "task_active": True,
                "health_state": "running",
                "sends_mavsdk_commands": True,
                "command_publication_source": "offboard_commander",
                "last_intent_fresh": True,
                "failsafe_defaults_active": False,
                "successful_publishes": 4,
                "failed_publishes": 0,
                "consecutive_failures": 0,
            })
        ),
        last_offboard_commander_failure=None,
    )
    handler.telemetry_handler = SimpleNamespace(
        get_follower_data=MagicMock(return_value={
            "fields": {"legacy": 9.0},
            "safety_systems": {"safety_violations_count": 0},
            "performance": {"success_rate_percent": 100.0},
            "circuit_breaker": {"active": False, "status": "LIVE_MODE"},
            "flight_mode": 393216,
            "flight_mode_text": "Offboard",
            "is_offboard": True,
        })
    )

    with patch('classes.fastapi_handler.Parameters.FOLLOWER_MODE', 'gm_velocity_vector'):
        result = await handler.get_following_telemetry()

    assert result["schema_version"] == 2
    assert result["source"] == "following_telemetry"
    assert result["status"] == "active"
    assert result["consumer_guidance"] == "following_active"
    assert result["following_active"] is True
    assert result["fields"]["vel_body_fwd"] == 1.25
    assert "legacy" not in result["fields"]
    assert result["field_source"] == "active_follower"
    assert result["continuity"]["authority_state"] == "ACTIVE"
    assert result["safety_systems"]["safety_violations_count"] == 0
    assert result["performance"]["success_rate_percent"] == 100.0
    assert result["circuit_breaker_active"] is False
    assert result["flight_mode"] == 393216
    assert result["is_offboard"] is True
    assert result["command_publication"]["local_successful_publish_observed"] is True
    assert result["last_command_intent"]["source"] == "unit_test"
    assert "not PX4-observed Offboard" in result["claim_boundary"]


@pytest.mark.asyncio
async def test_typed_following_telemetry_falls_back_to_legacy_fields():
    """Typed telemetry can preserve legacy field values when no live handler exists."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        follower=None,
        offboard_commander=None,
        last_offboard_commander_failure=None,
    )
    handler.telemetry_handler = SimpleNamespace(
        get_follower_data=MagicMock(return_value={
            "fields": {"vel_body_fwd": 0.0},
            "profile_name": "Gimbal Velocity Vector",
        })
    )

    with patch('classes.fastapi_handler.Parameters.FOLLOWER_MODE', 'gm_velocity_vector'):
        result = await handler.get_following_telemetry()

    assert result["status"] == "inactive"
    assert result["consumer_guidance"] == "inactive"
    assert result["fields"] == {"vel_body_fwd": 0.0}
    assert result["field_source"] == "legacy_telemetry"
    assert result["command_publication"]["exists"] is False


@pytest.mark.asyncio
async def test_typed_following_telemetry_returns_structured_error():
    """Typed following telemetry failures should use the /api/v1 error envelope."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(
        following_active=False,
        follower=None,
        offboard_commander=None,
        last_offboard_commander_failure=None,
    )
    handler.telemetry_handler = SimpleNamespace(
        get_follower_data=MagicMock(side_effect=RuntimeError("telemetry failed"))
    )

    with patch('classes.fastapi_handler.Parameters.FOLLOWER_MODE', 'gm_velocity_vector'):
        response = await handler.get_following_telemetry()
    payload = json.loads(response.body.decode())

    assert response.status_code == 500
    assert payload["code"] == "following_telemetry_error"
    assert payload["detail"] == "telemetry failed"
    assert payload["path"] == "/api/v1/following/telemetry"
    assert payload["request_id"].startswith("pixeagle-api-")


@pytest.mark.asyncio
async def test_typed_telemetry_health_endpoint_forwards_manager_snapshot():
    """Typed telemetry health should use the manager's structured contract."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    expected_health = {
        "schema_version": 1,
        "source": "mavlink2rest",
        "enabled": True,
        "status": "degraded",
        "consumer_guidance": "degraded_latest_request_failed",
        "transport": {
            "state": "error",
            "latest_request_ok": False,
            "latest_request_result": "failure",
            "latest_request_age_s": 0.1,
            "last_error": "Connection timeout - simulated",
            "error_count": 1,
            "validation_timeout_active": False,
            "request_timeout_s": 5.0,
            "request_retries": 0,
            "endpoint": "http://127.0.0.1:8088",
        },
        "request_freshness": {
            "fresh": True,
            "last_success_age_s": 0.2,
            "stale_timeout_s": 2.0,
            "last_success_monotonic_available": True,
        },
        "payload": {
            "has_payload": True,
            "sample_count": 2,
            "available_keys": ["arm_status", "flight_mode"],
            "flight_mode": 393216,
            "arm_status": "Armed",
            "fresh": True,
            "payload_age_s": 0.2,
        },
        "claim_boundary": "PixEagle local MAVLink2REST client health only; not PX4, SITL, HIL, field, or follower-response proof.",
        "timestamp": time.time(),
    }
    manager = SimpleNamespace(get_telemetry_health=MagicMock(return_value=expected_health))
    handler.app_controller = SimpleNamespace(mavlink_data_manager=manager)

    result = await handler.get_telemetry_health()

    assert result == expected_health
    manager.get_telemetry_health.assert_called_once_with()


@pytest.mark.asyncio
async def test_typed_telemetry_health_endpoint_reports_unavailable_without_manager():
    """Typed telemetry health should fail closed when no manager is configured."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    handler.app_controller = SimpleNamespace(mavlink_data_manager=None)

    result = await handler.get_telemetry_health()

    assert result["enabled"] is False
    assert result["status"] == "disconnected"
    assert result["consumer_guidance"] == "unavailable"
    assert result["transport"]["latest_request_result"] == "not_attempted"
    assert result["transport"]["last_error"] == "MAVLink data manager is not configured"
    assert result["request_freshness"]["fresh"] is False
    assert "not PX4, SITL, HIL" in result["claim_boundary"]


@pytest.mark.asyncio
async def test_typed_telemetry_health_endpoint_returns_structured_error():
    """Typed telemetry-health failures should use the /api/v1 error envelope."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    manager = SimpleNamespace(
        get_telemetry_health=MagicMock(side_effect=RuntimeError("health failed"))
    )
    handler.app_controller = SimpleNamespace(mavlink_data_manager=manager)

    response = await handler.get_telemetry_health()
    payload = json.loads(response.body.decode())

    assert response.status_code == 500
    assert payload["code"] == "telemetry_health_error"
    assert payload["detail"] == "health failed"
    assert payload["path"] == "/api/v1/telemetry/health"
    assert payload["request_id"].startswith("pixeagle-api-")


@pytest.mark.asyncio
async def test_follower_health_marks_running_degraded_commander_as_degraded():
    """Follower health should not treat transient commander failures as fully healthy."""
    handler = object.__new__(FastAPIHandler)
    handler.logger = MagicMock()
    commander = SimpleNamespace(
        get_status=MagicMock(return_value={
            "exists": True,
            "running": True,
            "health_state": "degraded",
            "consecutive_failures": 1,
        })
    )
    follower = SimpleNamespace(
        get_display_name=MagicMock(return_value="Unit follower"),
        get_control_type=MagicMock(return_value="velocity_body_offboard"),
        validate_current_mode=MagicMock(return_value=True),
    )
    handler.app_controller = SimpleNamespace(
        following_active=True,
        follower=follower,
        offboard_commander=commander,
        setpoint_sender=None,
        px4_interface=SimpleNamespace(),
        tracker=SimpleNamespace(),
        tracking_started=True,
        _follower_state_lock=asyncio.Lock(),
    )

    response = await handler.get_follower_health()
    data = response.body.decode()

    assert '"overall_status":"degraded"' in data.replace(" ", "")
    assert "transient publish failures" in data


@pytest.mark.asyncio
async def test_stop_tracking_external_tracker_disconnects_following_first():
    """External tracker stop requests must not leave PX4 following active."""
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    ctrl.tracking_started = True
    ctrl.tracker = SimpleNamespace(
        is_external_tracker=True,
        stop_tracking=MagicMock(),
        clear_external_override=MagicMock(),
    )
    ctrl.disconnect_px4 = AsyncMock(side_effect=_set_following_inactive(ctrl))

    result = await ctrl.stop_tracking()

    ctrl.disconnect_px4.assert_awaited_once()
    ctrl.tracker.stop_tracking.assert_not_called()
    assert result["external_tracker"] is True
    assert ctrl.following_active is False


@pytest.mark.asyncio
@pytest.mark.parametrize("tracking_active", [True, False])
async def test_fixed_wing_missing_airspeed_preempts_target_continuity(tracking_active):
    from classes.follower import FollowerFactory
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    px4 = SimpleNamespace(current_airspeed=18.0, current_ground_speed=30.0)
    concrete = FollowerFactory.create_follower("fw_attitude_rate", px4, (0, 0))
    ctrl.follower = _manager_for_concrete_follower(concrete)
    _prepare_dispatch_controller(ctrl)
    ctrl.offboard_commander = _commander_stub()
    ctrl._stop_following_after_continuity_failure = AsyncMock()
    output = _active_position_output()
    output.tracking_active = tracking_active
    assert not await ctrl._dispatch_tracker_output_on_flight_loop(output)
    ctrl.offboard_commander.submit_intent.assert_not_called()
    ctrl._stop_following_after_continuity_failure.assert_awaited_once_with("following_ground_speed_unavailable")


@pytest.mark.asyncio
async def test_fixed_wing_live_start_retains_qualification_refusal_and_airspeed_detail(monkeypatch):
    monkeypatch.setattr(Parameters, "FOLLOWER_MODE", "fw_attitude_rate")
    ctrl = object.__new__(AppController)
    ctrl._is_command_preview_configured = lambda: False
    ctrl.px4_interface = SimpleNamespace(connect=AsyncMock(), start_offboard_mode=AsyncMock())
    result = await ctrl._connect_px4_on_flight_loop()
    assert result["precondition"]["code"] == "continuity_profile_not_live_qualified"
    assert result["precondition"]["airspeed_readiness"]["code"] == "following_ground_speed_unavailable"
    ctrl.px4_interface.connect.assert_not_awaited()
    ctrl.px4_interface.start_offboard_mode.assert_not_awaited()


@pytest.mark.asyncio
async def test_fixed_wing_ground_fallback_does_not_unlock_unqualified_offboard(monkeypatch):
    from tests.unit.followers.test_fixed_wing_guidance_boundary import fresh_ground_speed_controller
    monkeypatch.setattr(Parameters, "FOLLOWER_MODE", "fw_attitude_rate")
    monkeypatch.setattr(Parameters, "FW_ATTITUDE_RATE", {**Parameters.FW_ATTITUDE_RATE, "SPEED_SOURCE_POLICY": "auto"})
    ctrl = object.__new__(AppController)
    ctrl._is_command_preview_configured = lambda: False
    ctrl.px4_interface = fresh_ground_speed_controller()
    ctrl.px4_interface.connect = AsyncMock()
    ctrl.px4_interface.start_offboard_mode = AsyncMock()
    result = await ctrl._connect_px4_on_flight_loop()
    assert result["precondition"]["code"] == "continuity_profile_not_live_qualified"
    assert result["precondition"]["airspeed_readiness"]["speed_observation"]["fallback_active"] is True
    ctrl.px4_interface.connect.assert_not_awaited()
    ctrl.px4_interface.start_offboard_mode.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("tracking_active", [True, False])
async def test_fixed_wing_stale_ground_proxy_preempts_continuity(monkeypatch, tracking_active):
    from tests.unit.followers.test_fixed_wing_guidance_boundary import fresh_ground_speed_controller
    from classes.follower import FollowerFactory
    monkeypatch.setattr(Parameters, "FW_ATTITUDE_RATE", {**Parameters.FW_ATTITUDE_RATE, "SPEED_SOURCE_POLICY": "auto"})
    ctrl = object.__new__(AppController)
    ctrl.following_active = True
    px4 = fresh_ground_speed_controller(last_complete_sample_age_s=2.0)
    ctrl.follower = _manager_for_concrete_follower(FollowerFactory.create_follower("fw_attitude_rate", px4, (0, 0)))
    _prepare_dispatch_controller(ctrl)
    ctrl.offboard_commander = _commander_stub()
    ctrl._stop_following_after_continuity_failure = AsyncMock()
    output = _active_position_output()
    output.tracking_active = tracking_active
    assert not await ctrl._dispatch_tracker_output_on_flight_loop(output)
    ctrl.offboard_commander.submit_intent.assert_not_called()
    ctrl._stop_following_after_continuity_failure.assert_awaited_once_with("following_ground_speed_stale")


@pytest.mark.asyncio
@pytest.mark.parametrize("headers,policy,allowed", [
    ({}, "local_only", False),
    ({"x-forwarded-proto": "https", "x-forwarded-for": "192.0.2.10"}, "local_only", False),
    ({"x-forwarded-proto": "http", "x-forwarded-for": "192.0.2.10"}, "authenticated_admin_https", False),
    ({"x-forwarded-proto": "https", "x-forwarded-for": "192.0.2.10"}, "authenticated_admin_https", True),
])
async def test_system_restart_https_proxy_is_not_loopback(headers, policy, allowed):
    from classes.api_v1_actions import _system_restart_policy_decision
    handler, service, _ = _system_restart_test_handler(policy=policy)
    service.get_startup_effective_config.return_value = {"Streaming": {"API_TRUSTED_HTTPS_PROXY_IPS": ["127.0.0.1"]}}
    principal = APIPrincipal.session(username="admin", session_id="https-admin", role="admin")
    request = _system_restart_http_request(principal=principal)
    request.headers.update(headers)
    request.scope = {"scheme": "http"}
    assert _system_restart_policy_decision(handler, request)[1] is allowed
    request.client.host = "192.0.2.20"
    assert not _system_restart_policy_decision(handler, request)[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["camera", "tracking", "armed"])
async def test_system_restart_reuses_operational_guard(state):
    handler, _, _ = _system_restart_test_handler()
    if state == "camera":
        handler.app_controller.camera_runtime = SimpleNamespace(motion_active=True, busy=False)
    elif state == "tracking":
        handler.app_controller.tracking_started = True
    else:
        handler.app_controller.mavlink_data_manager = SimpleNamespace(
            get_data=lambda key: None, connection_state="connected",
            get_flight_state=lambda: {"fresh": True, "arm_status": "Armed"})
    response = Response()
    result = await handler.system_restart_action(_system_restart_http_request(),
        APIActionRequest(confirm=True, idempotency_key="guard-"+state), response)
    assert result.status_code == 409
    handler._schedule_backend_restart.assert_not_called()
    assert not handler._restart_pending
    assert not getattr(handler.app_controller, "restart_preparing", False)


@pytest.mark.asyncio
async def test_system_restart_stale_native_config_is_rejected(monkeypatch):
    from classes.api_v1_contracts import APISystemRestartRequest
    handler, _, _ = _system_restart_test_handler()
    current = dict(instance_id="instance", runtime_id="runtime", config_generation="a"*64)
    monkeypatch.setattr("classes.api_v1_native_config._snapshot_locked", lambda *args: current)
    response = Response()
    result = await handler.system_restart_action(_system_restart_http_request(),
        APISystemRestartRequest(confirm=True, idempotency_key="stale-restart",
            restart_context={**current, "runtime_id": "previous"}), response)
    assert result.status_code == 409
    assert json.loads(result.body)["code"] == "ACTION_SYSTEM_RESTART_CONTEXT_STALE"
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_freezes_admission_during_audit():
    handler, _, audit = _system_restart_test_handler()
    observed = []
    def record(**kwargs):
        observed.append((handler._restart_pending, handler.app_controller.restart_preparing))
        return True
    audit.record_event.side_effect = record
    response = Response()
    await handler.system_restart_action(_system_restart_http_request(),
        APIActionRequest(confirm=True, idempotency_key="freeze"), response)
    assert observed == [(True, True)]
    assert response.status_code == 202
    assert handler.app_controller.shutdown_flag


@pytest.mark.asyncio
async def test_second_restart_preserves_existing_reservation():
    handler, _, _ = _system_restart_test_handler()
    handler._restart_pending = True
    handler.app_controller.restart_preparing = True
    result = await handler.system_restart_action(_system_restart_http_request(),
        APIActionRequest(confirm=True, idempotency_key="other-restart"), Response())
    assert result.status_code == 409
    assert handler._restart_pending
    assert handler.app_controller.restart_preparing
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_during_shutdown_is_refused():
    handler, _, _ = _system_restart_test_handler()
    handler.app_controller.shutdown_flag = True
    result = await handler.system_restart_action(_system_restart_http_request(),
        APIActionRequest(confirm=True, idempotency_key="shutdown-restart"), Response())
    assert result.status_code == 409
    assert handler.app_controller.shutdown_flag
    assert not handler._restart_pending
    handler._schedule_backend_restart.assert_not_called()


@pytest.mark.asyncio
async def test_system_restart_acquires_contended_barrier_on_flight_loop():
    import threading
    handler, _, audit = _system_restart_test_handler()
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever)
    thread.start()
    async def run(operation):
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(operation(), loop))
    handler.app_controller._run_on_flight_event_loop = run
    async def hold():
        await handler.app_controller._follower_state_lock.acquire()
    await run(hold)
    observed = []
    def schedule(**kwargs):
        observed.append(asyncio.get_running_loop())
        kwargs["state_lock"].release()
    handler._schedule_backend_restart.side_effect = schedule
    try:
        pending = asyncio.create_task(handler.system_restart_action(_system_restart_http_request(),
            APIActionRequest(confirm=True, idempotency_key="owner-loop"), Response()))
        async def release():
            handler.app_controller._follower_state_lock.release()
        async def wait_for_contention():
            while not handler.app_controller._follower_state_lock._waiters:
                await asyncio.sleep(0)
        await asyncio.wait_for(run(wait_for_contention), timeout=3)
        loop.call_soon_threadsafe(lambda: loop.create_task(release()))
        result = await asyncio.wait_for(pending, timeout=3)
        assert result["executed"]
        assert observed == [loop]
        audit.record_event.assert_called_once()
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=3)
        loop.close()


@pytest.mark.asyncio
async def test_native_display_retains_detail_when_analysis_is_preprocessed():
    from classes.video_handler import VideoHandler
    from classes.frame_publisher import FramePublisher

    source = np.arange(192 * 108 * 3, dtype=np.uint8).reshape(108, 192, 3)
    original = source.copy()
    ctrl = _minimal_update_loop_controller(source)
    ctrl.telemetry_handler = SimpleNamespace(should_send_telemetry=lambda: False)
    ctrl.following_active = False
    ctrl.tracking_started = False
    ctrl.tracker = None
    with patch('classes.video_handler.Parameters.NATIVE_CAPTURE_RESOLUTION', True, create=True), \
            patch('classes.video_handler.Parameters.CAPTURE_WIDTH', 64), \
            patch('classes.video_handler.Parameters.CAPTURE_HEIGHT', 48):
        ctrl.video_handler = VideoHandler(initialize_source=False)
        ctrl.video_handler._apply_frame_orientation(source)
        stamp = CaptureStamp(source_epoch='source', capture_id='capture', captured_at=time.monotonic(), state='fresh')
        ctrl.video_handler.get_capture_stamp = lambda frame: stamp
        ctrl.frame_publisher = FramePublisher()
        ctrl.preprocessor = SimpleNamespace(preprocess=lambda pixels: np.zeros_like(pixels))
        ctrl.osd_pipeline = SimpleNamespace(compose=lambda pixels: pixels)
        with patch('classes.app_controller.Parameters.ENABLE_PREPROCESSING', True), \
                patch('classes.app_controller.Parameters.STREAM_WIDTH', 192), \
                patch('classes.app_controller.Parameters.STREAM_HEIGHT', 108), \
                patch('classes.app_controller.Parameters.STREAM_PROCESSED_OSD', True), \
                patch('classes.app_controller.Parameters.ENABLE_GSTREAMER_STREAM', False):
            displayed = await ctrl.update_loop(source)

    np.testing.assert_array_equal(displayed, original)
    np.testing.assert_array_equal(source, original)
    assert ctrl.tracking_input_frame.shape == (48, 64, 3)
    assert not ctrl.tracking_input_frame.any()
    np.testing.assert_array_equal(ctrl.video_handler.current_resized_osd_frame, original)
    published = ctrl.frame_publisher._current_osd
    assert published.capture is stamp
    assert published.selection_geometry['analysis_width'] == 64
    assert published.selection_geometry['encoded_width'] == 192
    assert published.selection_geometry['mapping'] == 'full_frame_scale'
