"""
Unit tests for GMVelocityVectorFollower vector projection and guidance.

Tests exercise the REAL production code path through calculate_control_commands()
using a minimal stub that bypasses __init__ while providing all attributes
required by the normalization and velocity command blocks.

Altitude-disabled mode preserves the body-ray projection and does not silently
redirect vertical demand into horizontal flight.
"""

import math
import os
import sys
import time
from types import SimpleNamespace

import pytest

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

from unittest.mock import MagicMock
from classes.followers.gm_velocity_vector_follower import GMVelocityVectorFollower, Vector3D
from classes.aircraft_state import Quaternion
from classes.gimbal_guidance import GimbalManoeuvreSupport, GimbalObservationLimits, VECTOR_MC_MANOEUVRES, GimbalGuidanceClassifier, GimbalGuidancePolicy, GuidanceState
from classes.tracker_output import TrackerOutput, TrackerDataType
from tests.unit.followers import test_gimbal_retarget_reset as retarget_fixtures
from tools.sitl_gimbal_geometry_fixture import camera_angles_for_world_target


real_gimbal_environment = retarget_fixtures.environment


# ---------------------------------------------------------------------------
# Gimbal angles for HORIZONTAL mount that produce the 3D diagonal unit vector
# [1/√3, 1/√3, 1/√3].  With HORIZONTAL mount geometry:
#   fwd   = cos(pitch) * cos(yaw)
#   right = sin(yaw)   * cos(pitch)
#   down  = sin(pitch)
# yaw=45° → fwd==right; pitch=arctan(1/√2)≈35.26° → all three components equal.
_DIAGONAL_YAW_DEG = 45.0
_DIAGONAL_PITCH_DEG = math.degrees(math.atan(1.0 / math.sqrt(2.0)))   # ≈35.26°


# ---------------------------------------------------------------------------
# Stub builder
# ---------------------------------------------------------------------------

def _build_follower_stub(
    enable_altitude_control: bool,
    current_velocity_magnitude: float,
    min_velocity: float = 0.0,
) -> GMVelocityVectorFollower:
    """
    Create a fully-attributed GMVelocityVectorFollower stub for production-code testing.

    All attributes consumed by calculate_control_commands() are populated.
    set_command_fields is replaced with MagicMock() to capture atomic velocity
    command intents.
    Uses HORIZONTAL mount (project default) with no filtering/offsets for determinism.
    """
    follower = GMVelocityVectorFollower.__new__(GMVelocityVectorFollower)
    follower.guidance_policy = GimbalGuidancePolicy()
    follower.guidance_manoeuvres = VECTOR_MC_MANOEUVRES
    follower.observation_limits = GimbalObservationLimits()
    follower.guidance_classifier = GimbalGuidanceClassifier(follower.guidance_policy, follower.guidance_manoeuvres)

    # --- _filter_body_ray() ---
    follower.filtered_body_ray = None    # first observation is unfiltered
    follower._guidance_state_identity = None
    follower.angle_deadzone = 0.0         # no deadzone → deterministic pass-through
    follower.angle_smoothing_alpha = 1.0  # alpha=1 → no EMA smoothing

    # --- adaptive vertical closure & final-approach capture (new) ---
    follower.vertical_gain = 1.0           # preserve pure-projection semantics in these tests
    follower.capture_depression_deg = 90.0  # effectively off for the projection fixtures
    follower._capture_active = False

    # --- _gimbal_to_body_vector() ---
    follower.mount_type = 'HORIZONTAL'

    # --- _update_velocity_magnitude() ---
    follower.max_velocity = current_velocity_magnitude   # already at target → no ramp
    follower.ramp_acceleration = 1e9                     # instantaneous ramp (irrelevant)

    # --- altitude normalization block ---
    follower.enable_altitude_control = enable_altitude_control
    follower.current_velocity_magnitude = current_velocity_magnitude

    # --- min-velocity threshold ---
    follower.min_velocity = min_velocity

    # --- lateral mode (sideslip → no yaw_smoother needed) ---
    follower.enable_auto_mode_switching = False
    follower.active_lateral_mode = 'sideslip'

    # --- command smoothing ---
    follower.command_smoothing_enabled = False
    follower.last_command_vector = None

    # --- misc state ---
    follower.last_update_time = time.time()
    follower.last_velocity_vector = None
    follower.px4_controller = SimpleNamespace(
        current_altitude=20.0,
        is_command_connection_ready=lambda **_: True,
        get_guidance_attitude=lambda: (Quaternion(1., 0., 0., 0.), 0.),
    )
    follower._follower_config_name = "GM_VELOCITY_VECTOR"
    follower.safety_manager = SimpleNamespace(
        allows_session_velocity_override=lambda: True,
        get_altitude_limits=lambda _: SimpleNamespace(
            min_altitude=3.0, max_altitude=120.0, warning_buffer=2.0,
        ),
    )

    # --- capture output ---
    follower.set_command_fields = MagicMock(return_value=True)

    return follower


@pytest.mark.parametrize("angles", [(0., 0., 0.), (0., 90., 0.), (180., 0., 0.)])
@pytest.mark.parametrize("initialization", ["absent", "none", "invalid"])
def test_uninitialized_classifier_never_invents_provider_authority_or_nominal_command(angles, initialization):
    follower = _build_follower_stub(True, 2.)
    invalid = SimpleNamespace(update=MagicMock())
    if initialization == "absent":
        del follower.guidance_classifier
    else:
        follower.guidance_classifier = None if initialization == "none" else invalid
    with pytest.raises(RuntimeError, match="gimbal_guidance_classifier_unavailable"):
        _run_normalization(follower, *angles)
    follower.set_command_fields.assert_not_called()
    invalid.update.assert_not_called()
    if initialization == "absent":
        assert "guidance_classifier" not in vars(follower)
    else:
        assert follower.guidance_classifier is (None if initialization == "none" else invalid)


@pytest.mark.parametrize("ray", [Vector3D(0., 0., 1.), Vector3D(0., 0., -1.), Vector3D(-1., .01, 0.)])
def test_unimplemented_manoeuvres_never_gain_vertical_reverse_or_yaw_authority(ray):
    follower = GMVelocityVectorFollower.__new__(GMVelocityVectorFollower)
    now = [100.]
    capabilities = GimbalManoeuvreSupport()
    follower.guidance_classifier = GimbalGuidanceClassifier(GimbalGuidancePolicy(), capabilities, clock=lambda: now[0])
    for elapsed in (0., .31, .9):
        now[0] = 100.+elapsed
        decision = follower._classify_guidance(ray, observation_time=now[0])
        assert decision.state is GuidanceState.UNREACHABLE
        assert follower.guidance_classifier.manoeuvres is capabilities
        assert not capabilities.supports_vertical
    assert "guidance_capabilities" not in vars(follower)


@pytest.mark.parametrize("mount", ["HORIZONTAL", "VERTICAL"])
def test_real_constructor_keeps_explicit_classifier_and_forward_guidance(real_gimbal_environment, mount):
    build, _ = real_gimbal_environment
    follower = build(GMVelocityVectorFollower, mount)
    classifier = follower.guidance_classifier
    assert isinstance(classifier, GimbalGuidanceClassifier)
    assert classifier.policy is follower.guidance_policy
    assert classifier.manoeuvres is follower.guidance_manoeuvres
    decision = follower._classify_guidance(Vector3D(1., 0., 0.))
    assert decision.state is GuidanceState.FORWARD
    assert follower.guidance_classifier is classifier


@pytest.mark.parametrize('mount', ['HORIZONTAL', 'VERTICAL'])
@pytest.mark.parametrize('provider_metadata', [None, {}, {
    'known': True, 'supports_vertical': True, 'supports_reverse': True,
    'supports_yaw_fallback': True, 'azimuth_limits_deg': [-180., 180.],
    'depression_limits_deg': [-90., 90.],
}])
def test_provider_cannot_grant_manoeuvres_or_widen_observed_ray_limits(real_gimbal_environment, mount, provider_metadata):
    from classes.parameters import Parameters
    build, _ = real_gimbal_environment
    original = build(GMVelocityVectorFollower, mount)
    config = Parameters.get_runtime_config_snapshot()
    config['GimbalTracker']['GUIDANCE']['ALLOWED_MANOEUVRES'] = []
    config['GimbalTracker']['GUIDANCE']['OBSERVATION_LIMITS'] = {
        'AZIMUTH_LIMITS_DEG': [-10., 10.], 'DEPRESSION_LIMITS_DEG': None,
    }
    Parameters.publish_config_mapping(config)
    follower = GMVelocityVectorFollower(original.px4_controller, (0., 0.))
    data = retarget_fixtures.observation(mount)
    if provider_metadata is not None:
        data.metadata = {'guidance_capabilities': provider_metadata}
    follower.set_command_fields = MagicMock(return_value=True)
    with pytest.raises(RuntimeError, match='gimbal_observation_limit'):
        follower.calculate_control_commands(data)
    assert follower.guidance_manoeuvres.to_mapping()['special_manoeuvres'] == []
    assert follower.observation_limits.azimuth_limits_deg == (-10., 10.)
    follower.set_command_fields.assert_not_called()


def test_only_custom_legacy_vector_start_requires_migration_review(real_gimbal_environment, monkeypatch):
    from classes.config_service import ConfigService
    build, _ = real_gimbal_environment
    pending = {'review_required': True, 'reason_code': 'gimbal_guidance_config_review_required'}
    monkeypatch.setattr(ConfigService, 'get_gimbal_guidance_migration', lambda self: pending)
    follower = build(GMVelocityVectorFollower)
    with pytest.raises(ValueError, match='gimbal_guidance_config_review_required'):
        follower.require_guidance_input(retarget_fixtures.observation('HORIZONTAL'), None)
    pending = None
    reviewed = build(GMVelocityVectorFollower)
    reviewed.require_guidance_input(retarget_fixtures.observation('HORIZONTAL'), None)


def _run_normalization(
    follower: GMVelocityVectorFollower,
    yaw_deg: float,
    pitch_deg: float,
    roll_deg: float = 0.0,
) -> dict:
    """
    Drive the real calculate_control_commands() with given gimbal angles.

    Returns the atomic command field dict passed to set_command_fields().
    """
    tracker_data = TrackerOutput(
        data_type=TrackerDataType.GIMBAL_ANGLES,
        timestamp=time.time(),
        tracking_active=True,
        angular=(yaw_deg, pitch_deg, roll_deg),
    )
    follower.calculate_control_commands(tracker_data)

    return follower.set_command_fields.call_args.args[0]


# ---------------------------------------------------------------------------
# Tests: horizontal-only mode (enable_altitude_control=False)
# ---------------------------------------------------------------------------

def test_horizontal_only_maintains_speed_from_3d_unit_vector():
    """
    When enable_altitude_control=False, vertical demand is removed without
    redistributing its magnitude into forward/right speed.
    """
    speed = 3.0
    follower = _build_follower_stub(enable_altitude_control=False,
                                    current_velocity_magnitude=speed)

    cmds = _run_normalization(follower, _DIAGONAL_YAW_DEG, _DIAGONAL_PITCH_DEG)

    fwd = cmds.get("vel_body_fwd", float("nan"))
    right = cmds.get("vel_body_right", float("nan"))
    horiz_magnitude = math.sqrt(fwd ** 2 + right ** 2)
    assert horiz_magnitude == pytest.approx(speed * math.sqrt(2.0 / 3.0))


def test_vertical_sideslip_uses_reported_roll_for_rightward_body_velocity():
    follower = _build_follower_stub(enable_altitude_control=False, current_velocity_magnitude=2.0)
    follower.mount_type = 'VERTICAL'

    commands = _run_normalization(follower, yaw_deg=-30.0, pitch_deg=90.0, roll_deg=-30.0)

    assert commands['vel_body_fwd'] == pytest.approx(math.sqrt(3.0))
    assert commands['vel_body_right'] == pytest.approx(1.0)
    assert commands['vel_body_down'] == 0.0


def test_vertical_pitch_up_commands_body_up_when_altitude_control_enabled():
    follower = _build_follower_stub(enable_altitude_control=True, current_velocity_magnitude=2.0)
    follower.mount_type = 'VERTICAL'

    commands = _run_normalization(follower, yaw_deg=0.0, pitch_deg=60.0, roll_deg=0.0)

    assert commands['vel_body_fwd'] == pytest.approx(math.sqrt(3.0))
    assert commands['vel_body_down'] == pytest.approx(-1.0)


@pytest.mark.parametrize(
    ("mount", "angles", "component", "direction"),
    [
        ("HORIZONTAL", (-30, 0, 0), "vel_body_right", -1),
        ("HORIZONTAL", (30, 0, 0), "vel_body_right", 1),
        ("HORIZONTAL", (0, -30, 0), "vel_body_down", -1),
        ("HORIZONTAL", (0, 30, 0), "vel_body_down", 1),
        ("VERTICAL", (0, 90, 30), "vel_body_right", -1),
        ("VERTICAL", (0, 90, -30), "vel_body_right", 1),
        ("VERTICAL", (0, 60, 0), "vel_body_down", -1),
        ("VERTICAL", (0, 120, 0), "vel_body_down", 1),
    ],
)
def test_mount_direction_matrix_reaches_bounded_body_commands(
    mount, angles, component, direction
):
    follower = _build_follower_stub(enable_altitude_control=True, current_velocity_magnitude=2.0)
    follower.mount_type = mount

    commands = _run_normalization(follower, *angles)

    assert direction * commands[component] > 0
    assert all(math.isfinite(value) for value in commands.values())
    speed = math.sqrt(sum(commands[name] ** 2 for name in (
        "vel_body_fwd", "vel_body_right", "vel_body_down"
    )))
    assert speed <= 2.0 + 1e-6


@pytest.mark.parametrize("mount", ["HORIZONTAL", "VERTICAL"])
@pytest.mark.parametrize(
    ("world_target", "component", "direction"),
    [
        ((20, -10, 0), "vel_body_right", -1),
        ((20, 10, 0), "vel_body_right", 1),
        ((20, 0, -10), "vel_body_down", -1),
        ((20, 0, 10), "vel_body_down", 1),
    ],
)
def test_world_target_direction_reaches_vector_follower_intent(
    mount, world_target, component, direction
):
    follower = _build_follower_stub(enable_altitude_control=True, current_velocity_magnitude=2.0)
    follower.mount_type = mount
    angles = camera_angles_for_world_target(
        (0, 0, 0), world_target, (1, 0, 0, 0), mount
    )

    commands = _run_normalization(follower, *angles)

    assert direction * commands[component] > 0
    speed = math.sqrt(sum(commands[name] ** 2 for name in (
        "vel_body_fwd", "vel_body_right", "vel_body_down"
    )))
    assert speed <= 2.0 + 1e-6


def test_vertical_coordinated_turn_uses_target_bearing_not_optical_roll():
    follower = _build_follower_stub(enable_altitude_control=False, current_velocity_magnitude=2.0)
    follower.mount_type = 'VERTICAL'
    follower.active_lateral_mode = 'coordinated_turn'
    follower._calculate_yaw_rate = MagicMock(side_effect=lambda bearing: bearing)
    follower.yaw_smoother = MagicMock()
    follower.yaw_smoother.apply.side_effect = lambda rate, _dt, _speed: rate

    commands = _run_normalization(follower, yaw_deg=-30.0, pitch_deg=90.0, roll_deg=-30.0)

    assert commands['vel_body_right'] == 0.0
    assert commands['yawspeed_deg_s'] == pytest.approx(30.0)
    follower._calculate_yaw_rate.assert_called_once_with(pytest.approx(30.0))


def test_horizontal_only_zeroes_z_component():
    """
    When enable_altitude_control=False, vel_body_down must always be 0.0,
    regardless of the original vertical component.
    """
    speed = 5.0
    follower = _build_follower_stub(enable_altitude_control=False,
                                    current_velocity_magnitude=speed)

    cmds = _run_normalization(follower, _DIAGONAL_YAW_DEG, _DIAGONAL_PITCH_DEG)

    down = cmds.get("vel_body_down", float("nan"))
    assert down == 0.0, (
        f"Expected vel_body_down=0.0 in horizontal-only mode, got {down!r}"
    )


def test_horizontal_only_no_division_by_zero_when_target_directly_above():
    """
    When the gimbal points straight up (pitch=90°), both horizontal velocity
    components are zero (horiz_mag = 0 ≤ 1e-6). The branch must handle this
    without raising ZeroDivisionError or producing NaN/Inf values.

    vel_body_down is still zeroed; forward and right remain at ≈0.
    """
    speed = 4.0
    follower = _build_follower_stub(enable_altitude_control=False,
                                    current_velocity_magnitude=speed)

    # pitch=90° → HORIZONTAL mount gives fwd=0, right=0, down=1 → horiz_mag=0
    cmds = _run_normalization(follower, 0.0, 90.0)

    fwd = cmds.get("vel_body_fwd", float("nan"))
    right = cmds.get("vel_body_right", float("nan"))
    down = cmds.get("vel_body_down", float("nan"))

    assert math.isfinite(fwd), f"vel_body_fwd is not finite: {fwd!r}"
    assert math.isfinite(right), f"vel_body_right is not finite: {right!r}"
    assert down == 0.0, (
        f"Expected vel_body_down=0.0 even when horizontal is zero, got {down!r}"
    )
    # horizontal components stay at near-zero (no scaling applied)
    assert abs(fwd) < 1e-9, f"Expected forward≈0 for straight-up target, got {fwd!r}"
    assert abs(right) < 1e-9, f"Expected right≈0 for straight-up target, got {right!r}"


# ---------------------------------------------------------------------------
# Tests: 3D mode (enable_altitude_control=True)
# ---------------------------------------------------------------------------

def test_altitude_control_enabled_preserves_z_component():
    """
    When enable_altitude_control=True, the normalization block must NOT execute.
    vel_body_down must be non-zero (≈speed/√3 for the diagonal unit vector).
    """
    speed = 3.0
    follower = _build_follower_stub(enable_altitude_control=True,
                                    current_velocity_magnitude=speed)

    cmds = _run_normalization(follower, _DIAGONAL_YAW_DEG, _DIAGONAL_PITCH_DEG)

    down = cmds.get("vel_body_down", float("nan"))
    expected_down = speed / math.sqrt(3.0)
    assert abs(down - expected_down) < 1e-3, (
        f"3D mode should preserve z component. Expected down≈{expected_down:.4f}, got {down:.4f}."
    )


def test_altitude_control_enabled_preserves_x_and_y():
    """
    When enable_altitude_control=True, horizontal commands must not be re-scaled.
    Forward and right should each equal speed/√3 for the diagonal unit vector.
    """
    speed = 6.0
    follower = _build_follower_stub(enable_altitude_control=True,
                                    current_velocity_magnitude=speed)

    cmds = _run_normalization(follower, _DIAGONAL_YAW_DEG, _DIAGONAL_PITCH_DEG)

    fwd = cmds.get("vel_body_fwd", float("nan"))
    right = cmds.get("vel_body_right", float("nan"))
    expected = speed / math.sqrt(3.0)

    assert abs(fwd - expected) < 1e-3 and abs(right - expected) < 1e-3, (
        f"3D mode should not modify x or y. "
        f"Expected fwd≈{expected:.4f} right≈{expected:.4f}, "
        f"got fwd={fwd:.4f} right={right:.4f}."
    )


# ---------------------------------------------------------------------------
# Tests: adaptive vertical closure and final-approach capture
# ---------------------------------------------------------------------------

def test_adaptive_vertical_gain_scales_only_the_vertical_component():
    """VERTICAL_GAIN steepens descent without redistributing horizontal speed."""
    follower = _build_follower_stub(enable_altitude_control=True, current_velocity_magnitude=3.0)
    follower.vertical_gain = 3.0

    commands = _run_normalization(follower, _DIAGONAL_YAW_DEG, _DIAGONAL_PITCH_DEG)

    assert commands['vel_body_down'] == pytest.approx(3.0 * math.sqrt(3.0))
    horizontal = math.hypot(commands['vel_body_fwd'], commands['vel_body_right'])
    assert horizontal == pytest.approx(3.0 * math.sqrt(2.0 / 3.0))


def test_capture_stops_horizontal_pursuit_and_descends_vertically_without_yaw():
    """Inside the capture band the follower descends on Z and stops orbiting."""
    follower = _build_follower_stub(enable_altitude_control=True, current_velocity_magnitude=4.0)
    follower.mount_type = 'VERTICAL'
    follower.capture_depression_deg = 30.0
    follower.active_lateral_mode = 'coordinated_turn'
    follower._calculate_yaw_rate = MagicMock(side_effect=lambda bearing: bearing)
    follower.yaw_smoother = MagicMock()
    follower.yaw_smoother.apply.side_effect = lambda rate, _dt, _speed: rate

    # VERTICAL pitch=135 -> depression=+45 (clearly inside the capture band).
    commands = _run_normalization(follower, yaw_deg=0.0, pitch_deg=135.0, roll_deg=0.0)

    assert commands['vel_body_fwd'] == 0.0
    assert commands['vel_body_right'] == 0.0
    assert commands['vel_body_down'] == pytest.approx(4.0)
    assert commands['yawspeed_deg_s'] == 0.0


def test_capture_requires_altitude_control():
    """Public horizontal-only profiles must never enter vertical capture."""
    follower = _build_follower_stub(enable_altitude_control=False, current_velocity_magnitude=4.0)
    follower.mount_type = 'VERTICAL'
    follower.capture_depression_deg = 30.0

    commands = _run_normalization(follower, yaw_deg=0.0, pitch_deg=120.0, roll_deg=0.0)

    assert commands['vel_body_down'] == 0.0
    assert commands['vel_body_fwd'] > 0.0


def test_approach_simulation_descends_then_captures_without_orbit():
    """Simulated closing approach: descending throughout, then horizontal freezes.

    This reproduces the reported defect geometry (vertical mount, target
    transitioning from ahead-and-level to below) and asserts the follower
    descends monotonically during the approach and stops translating once the
    depression enters the capture band, instead of orbiting the target.
    """
    follower = _build_follower_stub(enable_altitude_control=True, current_velocity_magnitude=4.0)
    follower.mount_type = 'VERTICAL'
    follower.vertical_gain = 2.0
    follower.capture_depression_deg = 70.0
    follower.active_lateral_mode = 'sideslip'

    down_sequence = []
    for pitch_deg in (105.0, 120.0, 135.0, 150.0):  # depression 15..60 deg
        commands = _run_normalization(follower, yaw_deg=0.0, pitch_deg=pitch_deg, roll_deg=0.0)
        assert commands['vel_body_down'] > 0.0
        down_sequence.append(commands['vel_body_down'])
    assert down_sequence == sorted(down_sequence)

    # depression = 80 deg -> inside the capture band -> no horizontal pursuit
    commands = _run_normalization(follower, yaw_deg=0.0, pitch_deg=170.0, roll_deg=0.0)
    assert commands['vel_body_fwd'] == 0.0
    assert commands['vel_body_right'] == 0.0
    assert commands['vel_body_down'] > 0.0


# ---------------------------------------------------------------------------
# Tests: Vector3D helper (sanity checks for the dataclass)
# ---------------------------------------------------------------------------

def test_vector3d_magnitude_calculation():
    """Vector3D.magnitude() must return the Euclidean norm."""
    v = Vector3D(x=3.0, y=4.0, z=0.0)
    assert abs(v.magnitude() - 5.0) < 1e-9


def test_vector3d_normalize_unit_length():
    """Vector3D.normalize() must return a unit vector (magnitude == 1)."""
    v = Vector3D(x=2.0, y=3.0, z=6.0)  # magnitude = 7
    n = v.normalize()
    assert abs(n.magnitude() - 1.0) < 1e-9


def test_vector3d_normalize_zero_vector_returns_zero():
    """Vector3D.normalize() on a zero vector must return (0, 0, 0) without error."""
    v = Vector3D(x=0.0, y=0.0, z=0.0)
    n = v.normalize()
    assert n.x == 0.0 and n.y == 0.0 and n.z == 0.0


def test_horizontal_only_exact_speed_symmetric_vector():
    """
    For the equal 3D diagonal, the horizontal projection has magnitude
    speed*sqrt(2/3) when altitude guidance is disabled.
    """
    speed = 7.5
    follower = _build_follower_stub(enable_altitude_control=False,
                                    current_velocity_magnitude=speed)

    cmds = _run_normalization(follower, _DIAGONAL_YAW_DEG, _DIAGONAL_PITCH_DEG)

    fwd = cmds.get("vel_body_fwd", float("nan"))
    right = cmds.get("vel_body_right", float("nan"))
    horiz_mag = math.sqrt(fwd ** 2 + right ** 2)
    assert horiz_mag == pytest.approx(speed * math.sqrt(2.0 / 3.0))


def test_unusable_external_gimbal_output_produces_no_nominal_command():
    """Stale evidence is rejected for the shared authority owner to handle."""
    follower = _build_follower_stub(
        enable_altitude_control=False,
        current_velocity_magnitude=4.0,
    )
    follower.total_follow_calls = 0
    follower.successful_updates = 0
    follower.failed_updates = 0
    follower.following_active = True
    follower.last_valid_time = time.time()
    follower.last_velocity_vector = Vector3D(4.0, 0.0, 0.0)
    follower._perform_safety_checks = MagicMock(
        return_value={'safe_to_proceed': True, 'reason': 'test'}
    )
    follower.set_command_fields = MagicMock(return_value=True)
    follower.log_follower_event = MagicMock()

    tracker_data = TrackerOutput(
        data_type=TrackerDataType.GIMBAL_ANGLES,
        timestamp=time.time(),
        tracking_active=False,
        angular=(10.0, -5.0, 0.0),
        raw_data={
            'data_is_stale': True,
            'usable_for_following': False,
            'tracking_status': 'TRACKING_ACTIVE',
        },
        metadata={'usable_for_following': False},
    )

    assert follower.follow_target(tracker_data) is False
    follower.set_command_fields.assert_not_called()
    assert follower.current_velocity_magnitude == 4.0
    assert follower.last_velocity_vector == Vector3D(4.0, 0.0, 0.0)
    assert follower.following_active is True
