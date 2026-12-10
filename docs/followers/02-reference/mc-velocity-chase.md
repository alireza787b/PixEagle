# MC Velocity Chase Follower

> Dual-mode lateral guidance with forward velocity ramping

**Profile**: `mc_velocity_chase`
**Control Type**: `velocity_body_offboard`
**Source**: `src/classes/followers/mc_velocity_chase_follower.py`

Evidence and animation: [follower evidence gallery](follower-visual-guide.md).

The shared `mc_yawspeed_deg_s` PID gains are in degrees per second, as in MC
Position. MC Chase converts all three gains to its internal rad/s units on
initialization and live gain updates; the MAVSDK command is converted back once.

---

## Overview

The MC Velocity Chase Follower is designed for pursuit scenarios where the drone chases a moving target from behind. It features:

- Forward velocity ramping with configurable acceleration
- Dual-mode lateral guidance (sideslip vs coordinated turn)
- Adaptive dive/climb control (optional)
- Pitch compensation for camera stabilization
- Shared target-continuity authority and handoff

This is the multicopter profile that ramps forward velocity. The
`mc_velocity_position` profile intentionally holds forward/right velocity at
zero and should not be used to validate pursuit acceleration.

---

## Control Strategy

### Forward Velocity

Uses ramping rather than PID for smooth acceleration:

```
v_fwd(t) = min(v_fwd(t-1) + ramp_rate * dt, max_forward_velocity)
```

Loss and recovery authority is handled after nominal follower math by the
shared target-continuity supervisor.

### Lateral Guidance Modes

**Sideslip Mode**
- Direct lateral velocity (`vel_body_right != 0`)
- Yaw rate = 0
- Best for: hovering, close proximity, confined spaces

**Coordinated Turn Mode**
- Turn-to-track (`yawspeed != 0`)
- Lateral velocity = 0
- Best for: forward flight, efficiency, wind resistance

Normalized image X increases to the right. A target to image-right requests
positive body-right velocity in sideslip mode or positive clockwise MAVSDK yaw
rate in coordinated-turn mode. Camera and gimbal mount transforms must be
applied before this follower contract.

### Fixed-camera roll stabilization

`MC_VELOCITY_CHASE.CHASE_CAMERA_STABILIZATION` accepts `off` (default), `low`,
`medium`, or `high`. The enabled modes remove roll from image X for a forward,
body-aligned camera with square pixels, using fresh aircraft roll and the
measurement's image dimensions. They then filter lateral input with a 50, 100,
or 200 ms time constant. This is separate from pitch/altitude compensation.
Missing attitude or image dimensions leaves the roll correction unused; lateral
filtering continues. Stop and retarget reset the filter history.

Use `off` for rotated, mirrored, oblique or gimballed cameras. The setting is an
experimental tuning option; unit geometry checks alone do not establish closed-loop
stability. Compare image error and aircraft motion in Gazebo before using it on an aircraft.

Camera rotation contributes directly to image-feature motion (the interaction
matrix in [Chaumette and Hutchinson, 2006, equation 9](https://faculty.cc.gatech.edu/~seth/ResPages/pdfs/ChaHut06.pdf)).
PX4 converts velocity error into acceleration and attitude commands through its
[existing controller](https://docs.px4.io/main/en/flight_stack/controller_diagrams).
The compensation above changes the visual input; PX4 retains aircraft control.

### Vertical Control

PID-controlled with optional adaptive dive/climb:

```python
error_y = self.image_axis_error(target_y, self.pid_down.setpoint)
down_velocity = self.positive_error_pid_command(self.pid_down, error_y)
```

After camera/mount compensation, a target below the configured aim point
produces positive body-down velocity. Altitude control remains disabled unless
explicitly configured.

### Native MC session

The profile declares a native MC command adapter for VTOL installations. It
reuses the calculated forward/right/down/yaw fields and the existing speed
control through `PhaseGuidanceSession`; it creates no FW pursuit strategy.
The existing native transport performs the heading-to-NED and yaw-unit conversion.
Phase confirmation holds the original engagement altitude without advancing the
Chase controller. With altitude guidance disabled, pursuit retains that same
frozen reference. A transition, phase change or lost owner ends the session;
returning to MC requires a new explicit Start. This source adapter does not grant
VTOL live admission or establish flight qualification. Ordinary pure-MC sessions
retain their existing MAVSDK path.

---

## Configuration

### Config Section: `MC_VELOCITY_CHASE`

```yaml
MC_VELOCITY_CHASE:
  # Forward Velocity
  INITIAL_FORWARD_VELOCITY: 0.0    # m/s - start stationary
  MAX_FORWARD_VELOCITY: 8.0        # m/s - maximum chase speed
  FORWARD_RAMP_RATE: 2.0           # m/s² - acceleration
  MIN_FORWARD_VELOCITY_THRESHOLD: 0.5  # m/s - minimum in motion

  # Lateral Guidance
  LATERAL_GUIDANCE_MODE: "coordinated_turn"  # or "sideslip"
  ENABLE_AUTO_MODE_SWITCHING: false
  GUIDANCE_MODE_SWITCH_VELOCITY: 3.0  # m/s - switch threshold

  # Vertical Control
  ENABLE_ALTITUDE_CONTROL: false     # public default; explicit altitude profiles opt in

  # Tracking validity (hard motion/altitude protections live in Safety)
  MAX_TRACKING_ERROR: 1.5          # normalized coords

  # Smoothing
  COMMAND_SMOOTHING_ENABLED: true
  SMOOTHING_FACTOR: 0.8            # EMA alpha

  # Adaptive Dive/Climb (Optional)
  ENABLE_ADAPTIVE_DIVE_CLIMB: false
  ADAPTIVE_SMOOTHING_ALPHA: 0.2
  ADAPTIVE_RATE_THRESHOLD: 5.0
  ADAPTIVE_MAX_CORRECTION: 1.0

  # Pitch Compensation (Optional)
  ENABLE_PITCH_COMPENSATION: false
  PITCH_COMPENSATION_MODEL: "linear_velocity"
  PITCH_COMPENSATION_GAIN: 0.05
```

### PID Gains

```yaml
PID_GAINS:
  vel_body_right:        # Sideslip mode
    p: 3.0
    i: 0.1
    d: 0.5
  vel_body_down:         # Vertical control
    p: 2.0
    i: 0.05
    d: 0.3
  yawspeed_deg_s:        # Coordinated turn mode
    p: 45.0
    i: 1.0
    d: 5.0
```

---

## Features

### Velocity Ramping

Smooth acceleration from stationary to chase speed:

```python
# Ramping logic
velocity_error = target_velocity - current_forward_velocity
max_change = ramp_rate * dt
velocity_change = clip(velocity_error, -max_change, max_change)
current_forward_velocity += velocity_change
```

### Auto Mode Switching

When enabled, switches lateral mode based on forward velocity:

- Below `GUIDANCE_MODE_SWITCH_VELOCITY`: Sideslip mode
- Above: Coordinated turn mode

```python
if self.enable_auto_mode_switching:
    if current_forward_velocity >= switch_velocity:
        return 'coordinated_turn'
    else:
        return 'sideslip'
```

### Adaptive Dive/Climb

Observes target vertical rate and adjusts velocity to match:

1. Records target Y coordinates over time
2. Calculates smoothed vertical rate (EMA filter)
3. Compares to expected rate from commanded velocities
4. Applies correction to `vel_body_down`

Safety features:
- Oscillation detection (disables on rapid sign changes)
- Divergence detection (disables if error persists)

### Pitch Compensation

Compensates for camera image shift during forward pitch:

**Models**:
- `linear_velocity`: `compensation = K * pitch * v_fwd`
- `linear_angle`: `compensation = K * pitch`
- `quadratic`: `compensation = K * pitch² * sign(pitch) * v_fwd`

Applied to vertical error before PID processing.

---

## Tracker Requirements

**Required**: `POSITION_2D`
**Optional**: `BBOX_CONFIDENCE`, `VELOCITY_AWARE`

Unusable confidence is normalized as non-confirmed evidence and bypasses
follower command calculation. See
[Target Continuity](../06-safety/target-continuity.md).

---

## Telemetry

```python
status = follower.get_chase_status()
# {
#     'current_forward_velocity': 5.2,
#     'active_lateral_mode': 'coordinated_turn',
#     'target_lost': False,
#     'emergency_stop_active': False,
#     'adaptive_mode': {
#         'active': True,
#         'rate_error': 2.1,
#         'correction_down': 0.05
#     }
# }
```

---

## API Methods

### Core Methods

```python
# Calculate control commands
follower.calculate_control_commands(tracker_data)

# Execute following
success = follower.follow_target(tracker_data)
```

### Mode Control

```python
# Force lateral mode
follower.force_lateral_mode('sideslip')

# Get mode description
desc = follower.get_lateral_mode_description()
```

### Safety Control

```python
# Emergency stop
follower.activate_emergency_stop()
follower.deactivate_emergency_stop()

# Reset state
follower.reset_chase_state()
```

---

## Best Practices

1. **Start with coordinated turn** - More natural for forward flight
2. **Tune vertical PID first** - Most visible effect on tracking
3. **Enable smoothing** - Reduces command jitter
4. **Start with a low ramp rate** - Increase it only from recorded vehicle-response evidence
5. **Test adaptive mode in simulation** - Can be unstable if misconfigured
6. **Keep pitch compensation disabled** unless tracking at high forward speeds

---

## Example Configuration

### Aggressive Chase (Fast Target)

```yaml
MC_VELOCITY_CHASE:
  MAX_FORWARD_VELOCITY: 12.0
  FORWARD_RAMP_RATE: 4.0
  LATERAL_GUIDANCE_MODE: "coordinated_turn"
  ENABLE_AUTO_MODE_SWITCHING: true
  GUIDANCE_MODE_SWITCH_VELOCITY: 2.0
  COMMAND_SMOOTHING_ENABLED: false
```

### Conservative Follow (Slow/Stationary Target)

```yaml
MC_VELOCITY_CHASE:
  MAX_FORWARD_VELOCITY: 3.0
  FORWARD_RAMP_RATE: 1.0
  LATERAL_GUIDANCE_MODE: "sideslip"
  COMMAND_SMOOTHING_ENABLED: true
  SMOOTHING_FACTOR: 0.9
```
