"""Canonical live tracker/video readiness for autonomous Following startup."""

from __future__ import annotations

import inspect
import re
from typing import Any, Dict, Mapping, Optional

from classes.circuit_breaker import FollowerCircuitBreaker
from classes.command_preview import (
    COMMAND_PREVIEW_EXECUTION_MODE,
    PX4_EXECUTION_MODE,
    normalize_follower_execution_mode,
)
from classes.parameters import Parameters
from classes.phase_guidance_session import PhaseGuidanceSession
from classes.safety_types import AltitudeLimits
from classes.safety_manager import SafetyManager
from classes.tracker_runtime_status import (
    evaluate_tracker_runtime_status,
    tracker_runtime_unavailable_status,
)


START_WAIT_REASONS = frozenset({"vehicle_not_armed", "vehicle_not_airborne", "target_not_tracking"})


def _mapping(value: Any) -> Dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


_TRACKER_OUTPUT_UNSET = object()


def evaluate_follower_guidance_input(
    app_controller: Any, tracker_output: Any = _TRACKER_OUTPUT_UNSET,
) -> Dict[str, Any]:
    """Read one follower's optional input requirement; acquire no authority."""
    source_check = getattr(app_controller, "_guidance_source_readiness", None)
    if callable(source_check):
        if tracker_output is _TRACKER_OUTPUT_UNSET:
            getter = getattr(app_controller, "get_tracker_output", None)
            tracker_output = getter() if callable(getter) else None
        try:
            source = source_check(tracker_output)
            if not source["ready"]:
                return source
        except Exception:
            return {"ready": False, "reason_code": "following_observation_source_unavailable"}
    concrete = getattr(getattr(app_controller, "follower", None), "follower", None)
    hook = getattr(concrete, "require_guidance_input", None)
    if hook is None:
        return {"ready": True, "reason_code": None}
    if not callable(hook):
        return {"ready": False, "reason_code": "guidance_input_contract_invalid"}
    try:
        if tracker_output is _TRACKER_OUTPUT_UNSET:
            getter = getattr(app_controller, "get_tracker_output", None)
            tracker_output = getter() if callable(getter) else None
        session = getattr(concrete, "_airframe_session", None)
        if isinstance(session, PhaseGuidanceSession) and getattr(concrete, "_airframe_session_bound", False) is True:
            # Validation and calculation share the command owner's snapshot.
            # A status reader must not advance association beyond that owner.
            state = session.require_state()
        else:
            state_getter = getattr(getattr(app_controller, "px4_interface", None), "get_aircraft_state", None)
            state = state_getter() if callable(state_getter) else None
        result = hook(tracker_output, state)
        if result is not None:
            if inspect.iscoroutine(result):
                result.close()
            return {"ready": False, "reason_code": "guidance_input_contract_invalid"}
    except ValueError as exc:
        code = str(exc)
        if re.fullmatch(r"[a-z][a-z0-9_]{0,127}", code) is None:
            code = "guidance_input_invalid"
        return {"ready": False, "reason_code": code}
    except Exception:
        return {"ready": False, "reason_code": "guidance_input_readiness_failed"}
    return {"ready": True, "reason_code": None}


def evaluate_following_start_altitude(app_controller: Any, *, limits: Any = None) -> Dict[str, Any]:
    """Check the live relative altitude before handing control to Offboard."""
    if limits is None:
        limits = SafetyManager.get_instance().get_altitude_limits(str(Parameters.FOLLOWER_MODE).upper())
    if not limits.safety_enabled:
        return {"ready": True}
    value = getattr(getattr(app_controller, "px4_interface", None), "current_altitude", None)
    if not AltitudeLimits.is_valid_altitude(value):
        return {"ready": False, "code": "following_altitude_unavailable",
                "message": "Fresh relative altitude is required before aircraft following."}
    lower = limits.min_altitude + limits.warning_buffer
    if value < lower:
        return {"ready": False, "code": "following_altitude_below_start_margin",
                "message": f"Climb above {lower:.1f} m before aircraft following (currently {value:.1f} m)."}
    if AltitudeLimits.above(value, limits.max_altitude, buffer=limits.warning_buffer):
        upper = limits.max_altitude - limits.warning_buffer
        return {"ready": False, "code": "following_altitude_above_start_margin",
                "message": f"Descend below {upper:.1f} m before aircraft following (currently {value:.1f} m)."}
    return {"ready": True}


def get_controller_tracker_runtime_status(app_controller: Any) -> Dict[str, Any]:
    """Evaluate the controller's current tracker output without API-layer state."""
    configured_tracker = getattr(
        app_controller,
        "current_tracker_type",
        getattr(Parameters, "DEFAULT_TRACKING_ALGORITHM", None),
    )
    tracker = getattr(app_controller, "tracker", None)
    tracker_type = tracker.__class__.__name__ if tracker is not None else None
    smart_mode_active = bool(getattr(app_controller, "smart_mode_active", False))
    following_active = bool(getattr(app_controller, "following_active", False))
    output_getter = getattr(app_controller, "get_tracker_output", None)
    if not callable(output_getter):
        return tracker_runtime_unavailable_status(
            "Tracker output API not available.",
            configured_tracker=configured_tracker,
            tracker_type=tracker_type,
            smart_mode_active=smart_mode_active,
            following_active=following_active,
        )

    try:
        tracker_output = output_getter()
    except Exception as exc:
        return tracker_runtime_unavailable_status(
            f"Tracker output unavailable: {type(exc).__name__}: {exc}",
            configured_tracker=configured_tracker,
            tracker_type=tracker_type,
            smart_mode_active=smart_mode_active,
            following_active=following_active,
        )

    return evaluate_tracker_runtime_status(
        tracker_output,
        configured_tracker=configured_tracker,
        tracker_type=tracker_type,
        smart_mode_active=smart_mode_active,
        following_active=following_active,
    )


def evaluate_following_start_readiness(
    app_controller: Any,
    *,
    runtime_status: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Return one fail-closed live readiness result for Following startup."""
    if app_controller is None:
        runtime_status = tracker_runtime_unavailable_status(
            "Application controller is unavailable.",
            configured_tracker=None,
            tracker_type=None,
            smart_mode_active=False,
            following_active=False,
        )
    elif not isinstance(runtime_status, dict):
        runtime_status = get_controller_tracker_runtime_status(app_controller)
    else:
        runtime_status = dict(runtime_status)

    requires_video_getter = getattr(
        app_controller,
        "_tracker_requires_video_for_following",
        None,
    )
    video_handler = getattr(app_controller, "video_handler", None)
    frame_status_getter = getattr(video_handler, "get_frame_status", None)

    tracker_requires_video = True
    if callable(requires_video_getter):
        try:
            tracker_requires_video = bool(requires_video_getter())
        except Exception:
            tracker_requires_video = True

    frame_status: Dict[str, Any] = {}
    frame_status_available = callable(frame_status_getter)
    if frame_status_available:
        try:
            from classes.sih_replay import following_video_frame_status
            qualified = getattr(app_controller, '_get_video_frame_status_for_following', None)
            frame_status = (qualified() if callable(qualified)
                            else following_video_frame_status(app_controller, _mapping(frame_status_getter())))
        except Exception:
            frame_status_available = False

    readiness = {
        **runtime_status,
        "tracking_active": bool(runtime_status.get("active_tracking", False)),
        "tracker_requires_video": tracker_requires_video,
        "video_frame_status": frame_status,
    }

    if not runtime_status.get("usable_for_following", False):
        return readiness
    if tracker_requires_video and not frame_status_available:
        return {
            **readiness,
            "status": "not_usable",
            "consumer_guidance": "not_usable",
            "usable_for_following": False,
            "reason": "Video frame readiness is unavailable",
        }
    if tracker_requires_video and frame_status.get("replay_source") is True and not frame_status.get("sih_replay_authorized"):
        return {
            **readiness,
            "status": "not_usable",
            "consumer_guidance": "not_usable",
            "usable_for_following": False,
            "reason": "Video-file replay is not authorized for autonomous following",
        }
    if (tracker_requires_video and frame_status.get("usable_for_following") is not True
            and frame_status.get('retained_measurement_usable') is not True):
        frame_reason = frame_status.get("reason")
        return {
            **readiness,
            "status": "not_usable",
            "consumer_guidance": "not_usable",
            "usable_for_following": False,
            "reason": (
                f"Video frame is not usable for following: {frame_reason}"
                if frame_reason
                else "Video frame is not fresh and usable for following"
            ),
        }
    guidance_input = evaluate_follower_guidance_input(app_controller)
    readiness["guidance_input_readiness"] = guidance_input
    if not guidance_input["ready"]:
        return {
            **readiness,
            "status": "not_usable",
            "consumer_guidance": "not_usable",
            "usable_for_following": False,
            "reason": f"Follower guidance input is unavailable: {guidance_input['reason_code']}",
        }
    return readiness


def following_readiness_failure_code(readiness: Mapping[str, Any]) -> str:
    """Distinguish input authorization from a lost/prediction-only target."""
    guidance_input = readiness.get("guidance_input_readiness") or {}
    if guidance_input.get("ready") is False:
        return guidance_input["reason_code"]
    frame = readiness.get("video_frame_status") or {}
    if readiness.get("tracker_requires_video"):
        if frame.get("replay_source") is True and not frame.get("sih_replay_authorized"):
            return "video_replay_not_authorized"
        if frame.get("usable_for_following") is not True and frame.get('retained_measurement_usable') is not True:
            return "video_or_tracker_not_fresh"
    return "tracker_not_usable"


def get_configured_follower_execution_mode() -> str:
    """Return the validated configured follower execution mode."""
    return normalize_follower_execution_mode(
        getattr(Parameters, "FOLLOWER_EXECUTION_MODE", PX4_EXECUTION_MODE)
    )


def evaluate_command_preview_start_readiness(
    app_controller: Any,
    *,
    runtime_status: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate the explicit local tracker-to-intent preview contract.

    Preview accepts a fresh live or replay frame and an active, measured target.
    It bypasses operational envelope checks only inside a controller with no
    PX4/MAVSDK publisher.  Target freshness, schema, and finite-value validation
    remain mandatory.
    """
    if app_controller is None:
        return {
            "execution_mode": COMMAND_PREVIEW_EXECUTION_MODE,
            "configured": False,
            "ready": False,
            "usable_for_command_preview": False,
            "autonomous_following_authorized": False,
            "commands_sent_to_px4": False,
            "operational_limits_enforced": False,
            "target_freshness_required": True,
            "finite_validation_required": True,
            "warnings": [],
            "reason": "Application controller is unavailable.",
            "circuit_breaker": None,
            "video_frame_status": {},
        }

    execution_mode = get_configured_follower_execution_mode()
    base_runtime = (
        dict(runtime_status)
        if isinstance(runtime_status, dict)
        else get_controller_tracker_runtime_status(app_controller)
    )
    requires_video_getter = getattr(
        app_controller,
        "_tracker_requires_video_for_following",
        None,
    )
    tracker_requires_video = True
    if callable(requires_video_getter):
        try:
            tracker_requires_video = bool(requires_video_getter())
        except Exception:
            tracker_requires_video = True

    video_handler = getattr(app_controller, "video_handler", None)
    frame_status_getter = getattr(video_handler, "get_frame_status", None)
    frame_status: Dict[str, Any] = {}
    if callable(frame_status_getter):
        try:
            frame_status = _mapping(frame_status_getter())
        except Exception:
            frame_status = {}

    try:
        circuit_state = dict(FollowerCircuitBreaker.get_activation_state())
    except Exception as exc:
        circuit_state = {
            "available": False,
            "active": True,
            "reason": f"circuit_breaker_state_unavailable:{exc}",
        }

    result: Dict[str, Any] = {
        **base_runtime,
        "execution_mode": execution_mode,
        "configured": execution_mode == COMMAND_PREVIEW_EXECUTION_MODE,
        "ready": False,
        "usable_for_command_preview": False,
        "autonomous_following_authorized": False,
        "commands_sent_to_px4": False,
        "tracker_requires_video": tracker_requires_video,
        "video_frame_status": frame_status,
        "circuit_breaker": circuit_state,
        "operational_limits_enforced": False,
        "target_freshness_required": True,
        "finite_validation_required": True,
        "warnings": [],
    }

    if execution_mode != COMMAND_PREVIEW_EXECUTION_MODE:
        result["reason"] = (
            "Command preview is disabled; set "
            "Follower.FOLLOWER_EXECUTION_MODE=COMMAND_PREVIEW explicitly."
        )
        return result

    if circuit_state.get("available") is not True:
        result["reason"] = (
            "Command preview requires an available circuit breaker; "
            "PX4 command dispatch remains fail-closed."
        )
        return result
    if circuit_state.get("active") is not True:
        result["reason"] = (
            "Command preview requires the circuit breaker to remain active."
        )
        return result
    from classes.follower_catalog import get_follower_profile

    try:
        profile = get_follower_profile(str(Parameters.FOLLOWER_MODE))
        preview = profile.preview_eligibility
    except Exception:
        result["reason_code"] = "command_preview_contract_unavailable"
        result["reason"] = "The selected follower's command-preview contract is unavailable."
        return result
    if not preview.eligible:
        result["reason_code"] = preview.reason_code
        result["reason"] = (
            "Local command preview is unavailable for this follower; native guidance "
            "requires the separate qualified native simulation workflow."
            if profile.command_transport == "px4_native"
            else "The selected follower implementation is unavailable for local command preview."
        )
        return result
    if not base_runtime.get("usable_for_following", False):
        result["reason"] = str(
            base_runtime.get("reason")
            or "Tracker output is not active and usable for command preview."
        )
        return result

    if not frame_status_getter or not frame_status:
        result["reason"] = "Video frame readiness is unavailable."
        return result
    if frame_status.get("source") != "fresh":
        result["reason"] = (
            "The video source has not produced a fresh frame; cached or EOF "
            "frames cannot drive command preview."
        )
        return result
    if frame_status.get("connection_open") is not True:
        result["reason"] = "The configured video-file source is not open."
        return result

    guidance_input = evaluate_follower_guidance_input(app_controller)
    result["guidance_input_readiness"] = guidance_input
    if not guidance_input["ready"]:
        result["reason_code"] = guidance_input["reason_code"]
        result["reason"] = f"Follower guidance input is unavailable: {guidance_input['reason_code']}"
        return result
    result.update(
        {
            "ready": True,
            "usable_for_command_preview": True,
            "reason": "Fresh target input is ready for local follower intent testing.",
        }
    )
    return result


__all__ = [
    "COMMAND_PREVIEW_EXECUTION_MODE",
    "evaluate_following_start_readiness",
    "evaluate_command_preview_start_readiness",
    "get_configured_follower_execution_mode",
    "get_controller_tracker_runtime_status",
]
