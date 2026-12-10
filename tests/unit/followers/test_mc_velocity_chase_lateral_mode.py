"""
Unit tests for MCVelocityChaseFollower lateral guidance mode selection.

These tests focus on mode-selection logic only and avoid full follower
initialization to keep tests fast and deterministic.
"""

import os
import sys
from unittest.mock import MagicMock, patch

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

from classes.followers.mc_velocity_chase_follower import MCVelocityChaseFollower


def _build_mode_stub(
    configured_mode: str,
    auto_switch: bool = False,
    active_mode: str = None,
    current_forward_velocity: float = 0.0,
    switch_velocity: float = 3.0,
    hysteresis: float = 0.5,
    min_interval: float = 2.0,
    last_switch_time: float = 0.0,
):
    """Create a minimal MCVelocityChaseFollower instance for mode-logic testing."""
    follower = MCVelocityChaseFollower.__new__(MCVelocityChaseFollower)
    follower.lateral_guidance_mode = configured_mode
    follower.enable_auto_mode_switching = auto_switch
    follower.active_lateral_mode = active_mode
    follower.current_forward_velocity = current_forward_velocity
    follower.guidance_mode_switch_velocity = switch_velocity
    follower.mode_switch_hysteresis = hysteresis
    follower.min_mode_switch_interval = min_interval
    follower.last_mode_switch_time = last_switch_time
    follower._sideslip_advisory_logged = False
    return follower


def test_manual_mode_uses_configured_sideslip():
    follower = _build_mode_stub(configured_mode='sideslip', auto_switch=False)
    assert follower._get_active_lateral_mode() == 'sideslip'


def test_manual_mode_uses_configured_coordinated_turn():
    follower = _build_mode_stub(configured_mode='coordinated_turn', auto_switch=False)
    assert follower._get_active_lateral_mode() == 'coordinated_turn'


def test_invalid_configured_mode_falls_back_to_coordinated_turn():
    follower = _build_mode_stub(configured_mode='invalid_mode', auto_switch=False)
    assert follower._get_active_lateral_mode() == 'coordinated_turn'


def test_auto_switch_from_sideslip_to_coordinated_turn():
    follower = _build_mode_stub(
        configured_mode='sideslip',
        auto_switch=True,
        active_mode='sideslip',
        current_forward_velocity=3.7,  # >= 3.0 + 0.5
        last_switch_time=0.0,
    )
    with patch('classes.followers.mc_velocity_chase_follower.time.time', return_value=100.0):
        assert follower._get_active_lateral_mode() == 'coordinated_turn'


def test_auto_switch_from_coordinated_turn_to_sideslip():
    follower = _build_mode_stub(
        configured_mode='coordinated_turn',
        auto_switch=True,
        active_mode='coordinated_turn',
        current_forward_velocity=2.3,  # <= 3.0 - 0.5
        last_switch_time=0.0,
    )
    with patch('classes.followers.mc_velocity_chase_follower.time.time', return_value=100.0):
        assert follower._get_active_lateral_mode() == 'sideslip'


def test_forward_velocity_ramps_toward_chase_speed():
    """The chase profile, unlike the stationary position profile, commands forward motion."""
    follower = MCVelocityChaseFollower.__new__(MCVelocityChaseFollower)
    follower.emergency_stop_active = False
    follower.max_forward_velocity = 8.0
    follower.forward_ramp_rate = 2.0
    follower.forward_velocity_deadzone = 0.01
    follower.current_forward_velocity = 0.0

    assert follower._update_forward_velocity(0.5) == 1.0
    assert follower._update_forward_velocity(0.5) == 2.0


def test_mode_switch_clears_inactive_axis_and_controller_history():
    follower = MCVelocityChaseFollower.__new__(MCVelocityChaseFollower)
    follower.active_lateral_mode = 'sideslip'
    follower.initial_target_coords = (0.0, 0.0)
    follower.pid_right = MagicMock()
    follower.pid_yaw_speed = MagicMock()
    follower.smoothed_right_velocity = 0.8
    follower.smoothed_yaw_speed = 12.0
    follower.yaw_smoother = MagicMock()
    follower.current_forward_velocity = 4.0
    follower.update_telemetry_metadata = MagicMock()

    follower._switch_lateral_mode('coordinated_turn')

    assert follower.active_lateral_mode == 'coordinated_turn'
    assert follower.smoothed_right_velocity == 0.0
    assert follower.smoothed_yaw_speed == 0.0
    follower.pid_right.reset.assert_called_once_with()
    follower.pid_yaw_speed.reset.assert_called_once_with()
    follower.yaw_smoother.reset.assert_called_once_with()


def _camera_stabilizer(level, roll=0., age=0.):
    import time
    from types import SimpleNamespace
    follower = MCVelocityChaseFollower.__new__(MCVelocityChaseFollower)
    follower._camera_filter_time_s = {'off': 0., 'low': .05, 'medium': .1, 'high': .2}[level]
    follower.initial_target_coords = (0., 0.)
    follower._stabilized_lateral_error = None
    follower.px4_controller = SimpleNamespace(current_roll=roll, _attitude_receipt_monotonic_s=time.monotonic() - age,
                                            get_telemetry_stale_timeout_s=lambda: .5)
    output = SimpleNamespace(image_measurement=SimpleNamespace(image_size_px=(1280, 720)))
    return follower, output


def test_forward_camera_deroll_removes_roll_induced_lateral_error():
    import math
    import pytest
    for roll in (-45., -20., 0., 20., 45.):
        follower, output = _camera_stabilizer('medium', roll)
        angle = math.radians(roll)
        # Project one fixed ray into an image rotated with the aircraft.
        x = .2 * math.cos(angle) + .6 * (720 / 1280) * math.sin(angle)
        y = -.2 * (1280 / 720) * math.sin(angle) + .6 * math.cos(angle)
        result = follower._stabilize_camera_target((x, y), output, .05)
        assert result[0] == pytest.approx(.2)
        assert result[1] == y


def test_camera_filter_is_independent_of_control_frequency():
    import pytest
    slow, output = _camera_stabilizer('high')
    fast, _ = _camera_stabilizer('high')
    slow._stabilized_lateral_error = fast._stabilized_lateral_error = 0.
    expected = slow._stabilize_camera_target((1., 0.), output, .1)
    for _ in range(10):
        actual = fast._stabilize_camera_target((1., 0.), output, .01)
    assert actual == pytest.approx(expected)


def test_camera_stabilization_keeps_a_noncentral_aim_at_zero_error():
    for level in ('low', 'medium', 'high'):
        for aim in ((0., .5), (.2, -.4)):
            follower, output = _camera_stabilizer(level, 30.)
            follower.initial_target_coords = aim
            for _ in range(3):
                assert follower._stabilize_camera_target(aim, output, .05) == aim


def test_camera_stabilization_off_or_old_attitude_preserves_image_geometry():
    for level, age in [('off', 0.), ('medium', 1.)]:
        follower, output = _camera_stabilizer(level, 45., age)
        assert follower._stabilize_camera_target((.2, .5), output, .05) == (.2, .5)
