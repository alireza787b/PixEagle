#!/usr/bin/env python3
"""
Schema Generation Tool for PixEagle Configuration
==================================================

Parses config_default.yaml and generates config_schema.yaml with:
- Type inference from values
- Description extraction from comments
- Constraint inference (min/max for numbers, options for enums)
- Grouping by category
- reboot_required flag from pattern matching
- Dropdown options from comment patterns (Options:, Allowed:, or-separated, pipe-separated)
- Recommended ranges (soft validation limits) from RECOMMENDED_RANGES dict
- Manual overrides from SCHEMA_OVERRIDES dict (highest priority)

Usage:
    python3 scripts/generate_schema.py

Output:
    configs/config_schema.yaml
"""

import copy
import json
import re
import yaml
from pathlib import Path
from typing import Any, Dict, List, Tuple, Optional

from ruamel.yaml import YAML as RuamelYAML
from ruamel.yaml.comments import CommentedMap as RuamelCommentedMap


CONFIG_SCHEMA_VERSION = '1.11.0'


# Define categories for sections
SECTION_CATEGORIES = {
    # Video & Input
    'VideoSource': {'category': 'video', 'display_name': 'Video Source', 'icon': 'videocam'},
    'USBCamera': {'category': 'video', 'display_name': 'USB Camera', 'icon': 'usb'},
    'CSICamera': {'category': 'video', 'display_name': 'CSI Camera', 'icon': 'camera'},

    # Recording
    'Recording': {'category': 'video', 'display_name': 'Video Recording', 'icon': 'fiber_manual_record'},

    # Network
    'PX4': {'category': 'network', 'display_name': 'PX4 Connection', 'icon': 'flight'},
    'MAVLink': {'category': 'network', 'display_name': 'MAVLink Telemetry', 'icon': 'router'},
    'Streaming': {'category': 'network', 'display_name': 'Video Streaming', 'icon': 'stream'},
    'GStreamer': {'category': 'network', 'display_name': 'GStreamer Output', 'icon': 'play_circle'},
    'GStreamerPipelines': {'category': 'network', 'display_name': 'GStreamer Pipelines', 'icon': 'code'},
    'Telemetry': {'category': 'network', 'display_name': 'Telemetry', 'icon': 'analytics'},

    # Tracking
    'Tracking': {'category': 'tracking', 'display_name': 'Tracking Settings', 'icon': 'gps_fixed'},
    'TrackerSafety': {'category': 'tracking', 'display_name': 'Tracker Safety', 'icon': 'security'},
    'CSRT_Tracker': {'category': 'tracking', 'display_name': 'CSRT Tracker', 'icon': 'track_changes'},
    'KCF_Tracker': {'category': 'tracking', 'display_name': 'KCF Tracker', 'icon': 'track_changes'},
    'DLIB_Tracker': {'category': 'tracking', 'display_name': 'dlib Tracker', 'icon': 'track_changes'},
    'SparseFlow_Tracker': {'category': 'tracking', 'display_name': 'Sparse Flow Tracker', 'icon': 'track_changes'},
    'VitTrack_Tracker': {'category': 'tracking', 'display_name': 'VitTrack Tracker', 'icon': 'track_changes'},
    'DaSiamRPN_Tracker': {'category': 'tracking', 'display_name': 'DaSiamRPN Tracker', 'icon': 'track_changes'},
    'ClassicTracker_Common': {'category': 'tracking', 'display_name': 'Classic Tracker Common', 'icon': 'tune'},
    'SmartTracker': {'category': 'tracking', 'display_name': 'Smart Tracker (YOLO)', 'icon': 'smart_toy'},
    'GimbalTracker': {'category': 'tracking', 'display_name': 'Gimbal Tracker', 'icon': 'control_camera'},
    'GimbalTrackerSettings': {'category': 'tracking', 'display_name': 'Gimbal Tracker Settings', 'icon': 'settings'},

    # Detection
    'Detector': {'category': 'detection', 'display_name': 'Object Detector', 'icon': 'search'},

    # Followers
    'Follower': {'category': 'follower', 'display_name': 'Follower Config', 'icon': 'flight_takeoff'},
    'MC_VELOCITY_CHASE': {'category': 'follower', 'display_name': 'MC Velocity Chase', 'icon': 'sports_motorsports'},
    'MC_VELOCITY_POSITION': {'category': 'follower', 'display_name': 'MC Velocity Position', 'icon': 'place'},
    'MC_VELOCITY_DISTANCE': {'category': 'follower', 'display_name': 'MC Velocity Distance', 'icon': 'straighten'},
    'MC_VELOCITY_GROUND': {'category': 'follower', 'display_name': 'MC Velocity Ground', 'icon': 'terrain'},
    'MC_ATTITUDE_RATE': {'category': 'follower', 'display_name': 'MC Attitude Rate', 'icon': 'rotate_right'},
    'GM_VELOCITY_CHASE': {'category': 'follower', 'display_name': 'Gimbal Velocity Chase', 'icon': 'control_camera'},
    'GM_VELOCITY_VECTOR': {'category': 'follower', 'display_name': 'Gimbal Velocity Vector', 'icon': 'control_camera'},
    'FW_ATTITUDE_RATE': {'category': 'follower', 'display_name': 'Fixed-Wing Attitude Rate', 'icon': 'flight'},
    'FW_NAVIGATION_CHASE': {'category': 'follower', 'display_name': 'FW Navigation Chase (experimental)', 'icon': 'flight'},
    'FixedWingGuidance': {'category': 'follower', 'display_name': 'Fixed-Wing Guidance', 'icon': 'flight'},

    # Safety & Control
    'Safety': {'category': 'safety', 'display_name': 'Safety Limits', 'icon': 'shield'},
    'TargetContinuity': {
        'category': 'safety',
        'display_name': 'Target Continuity',
        'icon': 'shield',
    },
    'PID': {'category': 'control', 'display_name': 'PID Controller', 'icon': 'tune'},

    # Processing
    'FrameEstimation': {'category': 'processing', 'display_name': 'Frame Display', 'icon': 'picture_in_picture'},
    'Estimator': {'category': 'processing', 'display_name': 'State Estimator', 'icon': 'insights'},
    'FramePreprocessor': {'category': 'processing', 'display_name': 'Frame Preprocessor', 'icon': 'auto_fix_high'},
    'Segmentation': {
        'category': 'processing',
        'display_name': 'Selection Assist',
        'icon': 'crop',
    },
    'Setpoint': {'category': 'processing', 'display_name': 'Setpoint Config', 'icon': 'my_location'},

    # Display
    'OperatorUI': {'category': 'display', 'display_name': 'Operator Interface', 'icon': 'dashboard'},
    'OSD': {'category': 'display', 'display_name': 'On-Screen Display', 'icon': 'tv'},
    'Debugging': {'category': 'display', 'display_name': 'Debugging', 'icon': 'bug_report'},
}

# Category definitions
CATEGORIES = {
    'video': {'display_name': 'Video Input', 'icon': 'videocam', 'order': 1},
    'network': {'display_name': 'Network & Streaming', 'icon': 'router', 'order': 2},
    'tracking': {'display_name': 'Tracking', 'icon': 'gps_fixed', 'order': 3},
    'detection': {'display_name': 'Detection', 'icon': 'search', 'order': 4},
    'follower': {'display_name': 'Followers', 'icon': 'navigation', 'order': 5},
    'safety': {'display_name': 'Safety', 'icon': 'shield', 'order': 6},
    'control': {'display_name': 'Control', 'icon': 'tune', 'order': 7},
    'processing': {'display_name': 'Processing', 'icon': 'auto_fix_high', 'order': 8},
    'display': {'display_name': 'Display & Debug', 'icon': 'tv', 'order': 9},
}


def load_segmentation_schema_options() -> List[Dict[str, str]]:
    """Build UI options from the canonical implemented-model catalog."""
    catalog_path = (
        Path(__file__).resolve().parents[1]
        / 'configs'
        / 'segmentation_models.yaml'
    )
    loaded = yaml.safe_load(catalog_path.read_text(encoding='utf-8')) or {}
    models = loaded.get('models')
    if not isinstance(models, dict) or 'disabled' not in models:
        raise ValueError('segmentation_models.yaml must define models.disabled')

    options = []
    for value, metadata in models.items():
        if not isinstance(value, str) or not isinstance(metadata, dict):
            raise ValueError('segmentation model entries must be named objects')
        label = metadata.get('label')
        description = metadata.get('description')
        if not isinstance(label, str) or not isinstance(description, str):
            raise ValueError(
                f'segmentation model {value!r} requires label and description'
            )
        options.append({
            'value': value,
            'label': label,
            'description': description,
        })
    return options


def load_tracker_config_options() -> List[Dict[str, str]]:
    """Build persisted tracker choices from the canonical tracker catalog."""
    catalog_path = (
        Path(__file__).resolve().parents[1]
        / 'configs'
        / 'tracker_schemas.yaml'
    )
    loaded = yaml.safe_load(catalog_path.read_text(encoding='utf-8')) or {}
    tracker_types = loaded.get('tracker_types')
    if not isinstance(tracker_types, dict):
        raise ValueError('tracker_schemas.yaml must define tracker_types')

    options = []
    for tracker_name, metadata in tracker_types.items():
        if not isinstance(metadata, dict):
            raise ValueError(f'tracker catalog entry {tracker_name!r} must be an object')
        ui_metadata = metadata.get('ui_metadata')
        if not isinstance(ui_metadata, dict):
            continue
        if ui_metadata.get('exclude_from_ui') is True:
            continue
        factory_key = ui_metadata.get('factory_key')
        if not isinstance(factory_key, str) or not factory_key:
            continue
        label = ui_metadata.get('display_name') or metadata.get('name')
        description = (
            ui_metadata.get('short_description')
            or metadata.get('description')
        )
        if not isinstance(label, str) or not isinstance(description, str):
            raise ValueError(
                f'tracker catalog entry {tracker_name!r} requires UI label and description'
            )
        options.append({
            'value': factory_key,
            'label': label,
            'description': description,
        })

    if not options:
        raise ValueError('tracker_schemas.yaml exposes no selectable factory trackers')
    return options


def load_canonical_follower_profiles(
    repo_root: Optional[Path] = None,
) -> Dict[str, Dict[str, Any]]:
    """Load active follower profiles from the command-contract source of truth."""
    root = repo_root or Path(__file__).resolve().parents[1]
    catalog_path = root / 'configs' / 'follower_commands.yaml'
    loaded = yaml.safe_load(catalog_path.read_text(encoding='utf-8')) or {}
    profiles = loaded.get('follower_profiles')
    if not isinstance(profiles, dict) or not profiles:
        raise ValueError('follower_commands.yaml must define canonical profiles')

    validated = {}
    for profile_name, metadata in profiles.items():
        if (
            not isinstance(profile_name, str)
            or not profile_name.strip()
            or not isinstance(metadata, dict)
        ):
            raise ValueError(
                'follower_commands.yaml profiles must be named contract objects'
            )
        validated[profile_name] = metadata
    return validated


def load_follower_config_options() -> List[Dict[str, str]]:
    """Build persisted follower choices from the canonical command contract."""
    options = []
    for profile_name, metadata in load_canonical_follower_profiles().items():
        label = metadata.get('display_name')
        description = metadata.get('description')
        if not isinstance(label, str) or not isinstance(description, str):
            raise ValueError(
                f'follower profile {profile_name!r} requires display_name and description'
            )
        options.append({
            'value': profile_name,
            'label': label,
            'description': description,
        })
    return options


def load_tracker_artifact_options(
    *, tracker: str, role: str
) -> List[Dict[str, str]]:
    """Build tracker-model choices from the checked-in artifact registry."""
    repo_root = Path(__file__).resolve().parents[1]
    manifest_path = repo_root / 'configs' / 'tracker_artifacts.json'
    payload = json.loads(manifest_path.read_text(encoding='utf-8'))
    artifacts = payload.get('artifacts')
    if payload.get('schema_version') != 1 or not isinstance(artifacts, dict):
        raise ValueError('tracker_artifacts.json has an unsupported schema')
    options = []
    for artifact_id, record in artifacts.items():
        if not isinstance(record, dict) or not isinstance(record.get('name'), str):
            raise ValueError(f'Invalid tracker artifact record: {artifact_id!r}')
        if record.get('tracker') != tracker or record.get('role') != role:
            continue
        options.append({
            'value': artifact_id,
            'label': record['name'],
            'description': (
                f"{record.get('publisher', 'Unknown publisher')}; "
                f"{record.get('license', 'license not recorded')}"
            ),
        })
    return options


# Manual schema overrides for parameters where comment parsing is ambiguous.
# Applied AFTER auto-generation. Keys are "SectionName.PARAM_NAME".
SCHEMA_OVERRIDES = {
    'FW_NAVIGATION_CHASE.VERTICAL_ENTER_HORIZONTAL_NORM': {
        'type': 'float', 'min': 0.0, 'max': 1.0, 'step': 0.01,
        'description': 'Near-vertical enter threshold on the unit NED ray horizontal magnitude; must be lower than exit.'},
    'FW_NAVIGATION_CHASE.VERTICAL_EXIT_HORIZONTAL_NORM': {
        'type': 'float', 'min': 0.0, 'max': 1.0, 'step': 0.01,
        'description': 'Near-vertical exit threshold; must be higher than enter.'},
    'FW_NAVIGATION_CHASE.REARWARD_ENTRY_BEARING_DEG': {
        'type': 'float', 'min': 0.0, 'max': 180.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Absolute bearing at which coordinated-turn direction latches; must exceed forward re-entry.'},
    'FW_NAVIGATION_CHASE.FORWARD_REENTRY_BEARING_DEG': {
        'type': 'float', 'min': 0.0, 'max': 180.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Absolute bearing within which the turn-direction latch clears; must be below rearward entry.'},
    'GimbalTracker.GAZEBO_INPUT': {
        'type': 'object', 'nullable': True, 'reload_tier': 'system_restart',
        'description': 'Private isolated simulator SIP source; null keeps normal camera UDP. Launcher managed; camera controls disabled.',
        'properties': {
            'socket_path': {'type': 'string'},
            'source_clock_id': {'type': 'string'},
            'world': {'type': 'string'},
            'max_attitude_skew_s': {'type': 'number', 'min': 0.000001, 'unit': 'seconds'},
            'control_contract': {'type': 'string', 'nullable': True, 'enum': ['rendered_scene_v1'],
                                 'description': 'Private rendered scene control contract; absent/null is input-only.'},
        },
        'required': ['socket_path', 'source_clock_id', 'world', 'max_attitude_skew_s'],
        'additional_properties': False,
    },
    'VideoSource.GAZEBO_CAMERA': {
        'type': 'object', 'nullable': True, 'reload_tier': 'system_restart',
        'description': 'Private isolated simulator image source and declared sample-clock identity; launcher managed.',
        'properties': {
            'socket_path': {'type': 'string'},
            'source_clock_id': {'type': 'string'},
            'world': {'type': 'string'},
            'image_topic': {'type': 'string'},
            'max_attitude_skew_s': {'type': 'number', 'min': 0.000001, 'unit': 'seconds'},
        },
        'required': ['socket_path', 'source_clock_id', 'world', 'image_topic', 'max_attitude_skew_s'],
        'additional_properties': False,
    },
    'VideoSource.FIXED_CAMERA_CALIBRATION': {
        'type': 'object',
        'nullable': True,
        'reload_tier': 'system_restart',
        'description': (
            'Optional measured fixed-camera calibration for the exact selected '
            'decoder output before application orientation. Null remains '
            'uncalibrated; this does not enable following or qualify timing.'
        ),
        'properties': {
            'source_signature': {'type': 'string'},
            'revision': {'type': 'string'},
            'pixel_grid': {'type': 'string', 'options': ['decoder_pre_orientation']},
            'image_size_px': {'type': 'array', 'item_type': 'integer', 'min_items': 2, 'max_items': 2},
            'focal_length_px': {'type': 'array', 'item_type': 'number', 'min_items': 2, 'max_items': 2},
            'principal_point_px': {'type': 'array', 'item_type': 'number', 'min_items': 2, 'max_items': 2},
            'optical_to_body_frd_wxyz': {'type': 'array', 'item_type': 'number', 'min_items': 4, 'max_items': 4},
            'distortion_model': {'type': 'string', 'options': ['none']},
            'mount_kind': {'type': 'string', 'options': ['fixed']},
        },
        'required': [
            'source_signature', 'revision', 'pixel_grid', 'image_size_px',
            'focal_length_px', 'principal_point_px', 'optical_to_body_frd_wxyz',
            'distortion_model', 'mount_kind',
        ],
        'additional_properties': False,
    },
    'VitTrack_Tracker.artifact_id': {
        'options': load_tracker_artifact_options(tracker='VitTrack', role='model'),
        'description': 'Checksum-pinned model entry from configs/tracker_artifacts.json',
    },
    'VitTrack_Tracker.model_path_override': {
        'description': (
            'Optional custom ONNX path under models/; also set its SHA-256 override'
        ),
    },
    'VitTrack_Tracker.model_sha256_override': {
        'description': (
            'Required SHA-256 when a custom VitTrack model path is configured'
        ),
    },
    'VitTrack_Tracker.model_max_bytes': {
        'min': 1024,
        'max': 67108864,
        'unit': 'bytes',
        'description': 'Maximum accepted custom VitTrack ONNX artifact size',
    },
    'VitTrack_Tracker.backend_id': {
        'min': 0,
        'max': 100,
        'description': 'OpenCV DNN backend numeric ID; zero selects the portable default',
    },
    'VitTrack_Tracker.target_id': {
        'min': 0,
        'max': 100,
        'description': 'OpenCV DNN target numeric ID; zero selects CPU',
    },
    'DaSiamRPN_Tracker.model_artifact_id': {
        'options': load_tracker_artifact_options(tracker='DaSiamRPN', role='model'),
        'description': 'Checksum-pinned DaSiamRPN network artifact',
    },
    'DaSiamRPN_Tracker.kernel_r1_artifact_id': {
        'options': load_tracker_artifact_options(tracker='DaSiamRPN', role='kernel_r1'),
        'description': 'Checksum-pinned DaSiamRPN regression-kernel artifact',
    },
    'DaSiamRPN_Tracker.kernel_cls1_artifact_id': {
        'options': load_tracker_artifact_options(tracker='DaSiamRPN', role='kernel_cls1'),
        'description': 'Checksum-pinned DaSiamRPN classification-kernel artifact',
    },
    'DaSiamRPN_Tracker.model_path_override': {
        'description': 'Optional custom network path under models/; also set its SHA-256',
    },
    'DaSiamRPN_Tracker.kernel_r1_path_override': {
        'description': 'Optional custom regression-kernel path under models/; also set its SHA-256',
    },
    'DaSiamRPN_Tracker.kernel_cls1_path_override': {
        'description': 'Optional custom classification-kernel path under models/; also set its SHA-256',
    },
    'DaSiamRPN_Tracker.model_sha256_override': {
        'description': 'Required SHA-256 for a custom DaSiamRPN network path',
    },
    'DaSiamRPN_Tracker.kernel_r1_sha256_override': {
        'description': 'Required SHA-256 for a custom regression-kernel path',
    },
    'DaSiamRPN_Tracker.kernel_cls1_sha256_override': {
        'description': 'Required SHA-256 for a custom classification-kernel path',
    },
    'DaSiamRPN_Tracker.model_max_bytes': {
        'min': 1024,
        'max': 268435456,
        'unit': 'bytes',
    },
    'DaSiamRPN_Tracker.kernel_r1_max_bytes': {
        'min': 1024,
        'max': 268435456,
        'unit': 'bytes',
    },
    'DaSiamRPN_Tracker.kernel_cls1_max_bytes': {
        'min': 1024,
        'max': 268435456,
        'unit': 'bytes',
    },
    'DaSiamRPN_Tracker.backend_id': {
        'min': 0,
        'max': 100,
        'description': 'OpenCV DNN backend numeric ID; zero selects the portable default',
    },
    'DaSiamRPN_Tracker.target_id': {
        'min': 0,
        'max': 100,
        'description': 'OpenCV DNN target numeric ID; zero selects CPU',
    },
    'FOLLOWER_CIRCUIT_BREAKER': {
        'reload_tier': 'immediate',
        'reboot_required': False,
        'description': (
            'PX4 command-dispatch inhibit: true blocks Following startup and '
            'PX4 dispatch; false permits the reviewed command path'
        ),
    },
    'Debugging.ENABLE_MANAGED_SIH': {
        'reload_tier': 'system_restart',
        'reboot_required': True,
        'description': (
            'Allow authenticated administrators to start or stop only the '
            'pinned, PixEagle-owned official PX4 SIH container from the '
            'Validation page; disabled by default'
        ),
    },
    'OperatorUI.REQUIRE_FOLLOW_START_CONFIRMATION': {
        'reload_tier': 'immediate',
        'reboot_required': False,
        'description': (
            'Show a dashboard confirmation dialog before starting Following or '
            'Follower Test; backend authorization, action confirmation, '
            'readiness checks, and command safety remain enforced when disabled'
        ),
    },
    'Estimator.ESTIMATOR_MIN_DT_SECONDS': {
        'type': 'number',
        'min': 0.0001,
        'max': 0.1,
        'step': 0.001,
        'unit': 'seconds',
        'description': 'Minimum measured frame interval accepted by the target estimator',
    },
    'Estimator.ESTIMATOR_MAX_DT_SECONDS': {
        'type': 'number',
        'min': 0.01,
        'max': 2.0,
        'step': 0.01,
        'unit': 'seconds',
        'description': (
            'Maximum measured frame interval accepted before estimator '
            'propagation is clamped'
        ),
    },
    'Estimator.ESTIMATOR_MAX_PREDICTION_SECONDS': {
        'type': 'number',
        'min': 0.05,
        'max': 10.0,
        'step': 0.05,
        'unit': 'seconds',
        'description': (
            'Maximum measurement-free prediction horizon; predicted output '
            'remains diagnostic only'
        ),
    },
    'VideoSource.VIDEO_FILE_PATH': {
        'description': 'Path to the local video replay file',
    },
    'VideoSource.VIDEO_SOURCE_TYPE': {
        'options': [
            {'value': 'VIDEO_FILE', 'label': 'Video file',
             'description': 'Read frames from a local video file'},
            {'value': 'USB_CAMERA', 'label': 'USB camera',
             'description': 'Read frames from a local USB/V4L camera'},
            {'value': 'RTSP_OPENCV', 'label': 'RTSP via OpenCV',
             'description': 'Open an RTSP stream through OpenCV capture'},
            {'value': 'RTSP_STREAM', 'label': 'RTSP stream',
             'description': 'Open an RTSP stream with the configured stream backend'},
            {'value': 'UDP_STREAM', 'label': 'UDP stream',
             'description': 'Read a configured UDP video stream'},
            {'value': 'HTTP_STREAM', 'label': 'HTTP stream',
             'description': 'Read a configured HTTP video stream'},
            {'value': 'CSI_CAMERA', 'label': 'CSI camera',
             'description': 'Read frames from a Raspberry Pi or Jetson CSI camera'},
            {'value': 'CUSTOM_GSTREAMER', 'label': 'Custom GStreamer',
             'description': 'Use the advanced custom GStreamer input pipeline'},
            {'value': 'GAZEBO_CAMERA', 'label': 'Gazebo training camera',
             'description': 'Actual stamped images from the isolated simulator provider'},
        ],
        'description': 'Primary video input source type',
    },
    'Tracking.DEFAULT_TRACKING_ALGORITHM': {
        'options': load_tracker_config_options(),
        'description': (
            'Saved tracker used at process startup and by tracker restart; '
            'the Dashboard Tracker control applies and saves it without a '
            'process reboot'
        ),
    },
    'SparseFlow_Tracker.feature_strategy': {
        'options': [
            {
                'value': 'auto',
                'label': 'Auto',
                'description': 'Prefer corner features and fill sparse regions with a grid',
            },
            {
                'value': 'gftt',
                'label': 'Corners',
                'description': 'Use Shi-Tomasi corner features only',
            },
            {
                'value': 'grid',
                'label': 'Grid',
                'description': 'Use evenly spaced target points only',
            },
        ],
    },
    'SparseFlow_Tracker.max_points': {'min': 4, 'max': 2000},
    'SparseFlow_Tracker.min_points': {'min': 3, 'max': 2000},
    'SparseFlow_Tracker.quality_level': {
        'min': 0.000001,
        'max': 1.0,
        'step': 0.001,
    },
    'SparseFlow_Tracker.roi_inset_ratio': {
        'min': 0.0,
        'max': 0.45,
        'step': 0.01,
    },
    'SparseFlow_Tracker.lk_window_size': {
        'min': 5,
        'max': 101,
        'step': 2,
    },
    'SparseFlow_Tracker.lk_max_level': {'min': 0, 'max': 8},
    'SparseFlow_Tracker.lk_max_iterations': {'min': 1, 'max': 200},
    'SparseFlow_Tracker.lk_epsilon': {
        'min': 0.000001,
        'max': 1.0,
        'step': 0.001,
    },
    'SparseFlow_Tracker.fb_error_min_px': {
        'min': 0.0,
        'max': 100.0,
        'step': 0.1,
        'unit': 'px',
    },
    'SparseFlow_Tracker.fb_error_max_px': {
        'min': 0.0,
        'max': 500.0,
        'step': 0.5,
        'unit': 'px',
    },
    'SparseFlow_Tracker.ransac_reproj_min_px': {
        'min': 0.01,
        'max': 100.0,
        'step': 0.1,
        'unit': 'px',
    },
    'SparseFlow_Tracker.ransac_reproj_max_px': {
        'min': 0.01,
        'max': 500.0,
        'step': 0.5,
        'unit': 'px',
    },
    'SparseFlow_Tracker.ransac_max_iterations': {'min': 1, 'max': 10000},
    'SparseFlow_Tracker.ransac_confidence': {
        'min': 0.5,
        'max': 0.999999,
        'step': 0.001,
    },
    'SparseFlow_Tracker.ransac_refine_iterations': {'min': 0, 'max': 100},
    'SparseFlow_Tracker.max_scale_change_per_frame': {
        'min': 0.0,
        'max': 2.0,
        'step': 0.01,
    },
    'SparseFlow_Tracker.max_rotation_degrees_per_frame': {
        'min': 0.0,
        'max': 180.0,
        'step': 1.0,
        'unit': 'deg',
    },
    'SparseFlow_Tracker.template_size': {'min': 8, 'max': 256},
    'SparseFlow_Tracker.reseed_interval_frames': {'min': 0, 'max': 10000},
    'SparseFlow_Tracker.failure_threshold': {'min': 1, 'max': 1000},
    'VideoSource.VIDEO_FILE_EOF_POLICY': {
        'options': [
            {'value': 'LOOP', 'label': 'Loop',
             'description': 'Rewind at EOF with an explicit unusable boundary frame'},
            {'value': 'STOP', 'label': 'Stop',
             'description': 'Hold the final cached frame without reconnect attempts'},
        ],
        'description': (
            'End-of-file behavior for VIDEO_FILE; ordinary replay is not authorized for '
            'PX4 following. The explicit owned-SIH setting retains replay provenance '
            'and still requires current decoded frames.'
        ),
    },
    'Detector.DETECTION_ALGORITHM': {
        'options': [
            {
                'value': 'TemplateMatching',
                'label': 'Template matching',
                'description': 'Maintained classic-tracker recovery detector',
            },
        ],
        'description': 'Classic-tracker recovery detector implementation',
    },
    'Detector.TEMPLATE_MATCHING_METHOD': {
        'options': [
            {'value': 'TM_CCOEFF_NORMED', 'label': 'Normalized coefficient'},
            {'value': 'TM_CCORR_NORMED', 'label': 'Normalized correlation'},
            {'value': 'TM_SQDIFF_NORMED', 'label': 'Normalized square difference'},
            {'value': 'TM_CCOEFF', 'label': 'Raw coefficient'},
            {'value': 'TM_CCORR', 'label': 'Raw correlation'},
            {'value': 'TM_SQDIFF', 'label': 'Raw square difference'},
        ],
        'description': 'OpenCV template-matching score method; normalized methods are recommended',
    },
    'Detector.AUTO_REDETECT': {
        'description': 'Enable bounded detector-assisted recovery for classic visual trackers',
    },
    'Detector.REDETECTION_SEARCH_RADIUS': {
        'min': 1,
        'max': 10000,
        'unit': 'px',
        'description': 'Maximum radius reached by expanding local recovery searches',
    },
    'Detector.MIN_SEARCH_RADIUS': {
        'min': 1,
        'max': 10000,
        'unit': 'px',
        'description': 'Minimum radius for a local recovery search',
    },
    'Detector.UNCERTAINTY_SCALE_FACTOR': {
        'min': 0.0,
        'max': 20.0,
        'step': 0.1,
        'description': 'Target-extent multiplier used to size the first local recovery search',
    },
    'Detector.ESTIMATOR_UNCERTAINTY_THRESHOLD': {
        'min': 0.0,
        'max': 1000000000.0,
        'step': 1.0,
        'description': 'Maximum estimator covariance trace accepted for local search guidance',
    },
    'Detector.REDETECTION_GLOBAL_SEARCH_ATTEMPTS': {
        'min': 0,
        'max': 100,
        'description': 'Final recovery attempts reserved for full-frame search',
    },
    'Detector.REDETECTION_MAX_CANDIDATES': {
        'min': 1,
        'max': 50,
        'description': 'Maximum spatially distinct recovery candidates evaluated per attempt',
    },
    'Detector.REDETECTION_CANDIDATE_NMS_IOU': {
        'min': 0.0,
        'max': 1.0,
        'step': 0.01,
        'description': 'IoU threshold for merging duplicate multi-scale recovery proposals',
    },
    'Detector.REDETECTION_MIN_CONFIDENCE_MARGIN': {
        'min': 0.0,
        'max': 1.0,
        'step': 0.01,
        'description': 'Minimum identity-score lead required over a similar recovery candidate',
    },
    'Segmentation.DEFAULT_SEGMENTATION_ALGORITHM': {
        'options': load_segmentation_schema_options(),
        'description': (
            'AI segmentation model used for click-assisted target selection; '
            'requires the optional AI runtime and a system restart'
        ),
        'legacy_value_aliases': [
            {
                'value': 'yolov11n.pt',
                'replacement': 'disabled',
                'reason': (
                    'The former default was not connected to an implemented '
                    'segmentation inference path'
                ),
            },
        ],
    },
    'Safety.ALLOW_SESSION_VELOCITY_OVERRIDE': {
        'description': (
            'Advanced: allow supported MC session controls to replace saved velocity caps. '
            'Off for new installations. Missing legacy values retain compatibility until Config Sync applies this choice. '
            'Altitude, rate and authority guards are unchanged; fixed-wing policy is configured separately.'
        ),
        'reload_tier': 'follower_restart',
    },
    'Safety.GlobalLimits': {
        'description': (
            'Complete saved safety envelope; every canonical field is required '
            'and follower profiles may only tighten it. Explicitly permitted '
            'session velocity overrides affect velocity caps only.'
        ),
        'required': [
            'MIN_ALTITUDE',
            'MAX_ALTITUDE',
            'ALTITUDE_WARNING_BUFFER',
            'ALTITUDE_SAFETY_ENABLED',
            'MAX_VELOCITY',
            'MAX_VELOCITY_FORWARD',
            'MAX_VELOCITY_LATERAL',
            'MAX_VELOCITY_VERTICAL',
            'MAX_YAW_RATE',
            'MAX_PITCH_RATE',
            'MAX_ROLL_RATE',
            'EMERGENCY_STOP_ENABLED',
            'RTL_ON_VIOLATION',
            'MAX_SAFETY_VIOLATIONS',
        ],
        'additional_properties': False,
    },
    'Safety.GlobalLimits.MIN_ALTITUDE': {
        'min': -10.0,
        'max': 100.0,
        'unit': 'm',
        'description': 'Absolute minimum permitted altitude above the configured reference',
    },
    'Safety.GlobalLimits.MAX_ALTITUDE': {
        'nullable': True,
        'null_label': 'No mission ceiling',
        'min': 0.000001,
        'max': 500.0,
        'unit': 'm',
        'description': 'Maximum permitted relative altitude; null means no mission ceiling, while omission inherits the default',
    },
    'Safety.GlobalLimits.ALTITUDE_WARNING_BUFFER': {
        'min': 0.0,
        'max': 100.0,
        'unit': 'm',
        'description': 'Warning distance inside the hard altitude envelope',
    },
    'Safety.GlobalLimits.ALTITUDE_SAFETY_ENABLED': {
        'description': 'Enforce the configured altitude envelope',
    },
    'Safety.GlobalLimits.MAX_VELOCITY': {
        'min': 0.000001,
        'max': 30.0,
        'unit': 'm/s',
        'description': 'Maximum overall velocity magnitude',
    },
    'Safety.GlobalLimits.MAX_VELOCITY_FORWARD': {
        'min': 0.000001,
        'max': 30.0,
        'unit': 'm/s',
        'description': 'Maximum forward velocity magnitude',
    },
    'Safety.GlobalLimits.MAX_VELOCITY_LATERAL': {
        'min': 0.000001,
        'max': 30.0,
        'unit': 'm/s',
        'description': 'Maximum lateral velocity magnitude',
    },
    'Safety.GlobalLimits.MAX_VELOCITY_VERTICAL': {
        'min': 0.000001,
        'max': 30.0,
        'unit': 'm/s',
        'description': 'Maximum vertical velocity magnitude',
    },
    'Safety.GlobalLimits.MAX_YAW_RATE': {
        'min': 0.000001,
        'max': 360.0,
        'unit': 'deg/s',
        'description': 'Maximum yaw-rate magnitude',
    },
    'Safety.GlobalLimits.MAX_PITCH_RATE': {
        'min': 0.000001,
        'max': 360.0,
        'unit': 'deg/s',
        'description': 'Maximum pitch-rate magnitude',
    },
    'Safety.GlobalLimits.MAX_ROLL_RATE': {
        'min': 0.000001,
        'max': 360.0,
        'unit': 'deg/s',
        'description': 'Maximum roll-rate magnitude',
    },
    'Safety.GlobalLimits.EMERGENCY_STOP_ENABLED': {
        'description': 'Allow the safety supervisor to request an emergency stop',
    },
    'Safety.GlobalLimits.RTL_ON_VIOLATION': {
        'description': 'Request return-to-launch for configured safety violations',
    },
    'Safety.GlobalLimits.MAX_SAFETY_VIOLATIONS': {
        'min': 1,
        'max': 1000,
        'description': 'Maximum counted safety violations before escalation',
    },
    'Streaming.API_EXPOSURE_MODE': {
        'options': [
            {'value': 'local_only', 'label': 'Local only',
             'description': 'Require an explicit loopback bind and loopback CORS origins'},
            {'value': 'trusted_lan_legacy', 'label': 'Trusted LAN (legacy)',
             'description': (
                 'Temporary LAN compatibility; use bearer tokens for machine clients '
                 'or explicit browser_session auth for browser clients'
             )},
        ],
        'description': 'API exposure boundary; wildcard origins are prohibited in every mode',
    },
    'Streaming.HTTP_STREAM_HOST': {
        'description': 'Backend bind host; local_only requires 127.0.0.1, ::1, or localhost',
    },
    'Streaming.HTTP_STREAM_PORT': {
        'description': 'Backend API and streaming port',
    },
    'Streaming.API_CORS_ALLOWED_ORIGINS': {
        'description': 'Explicit browser origins allowed to call the backend; wildcard origins are prohibited',
    },
    'Streaming.API_ALLOWED_HOSTS': {
        'description': (
            'Exact backend Host authorities for reviewed non-loopback profiles; '
            'an optional port supports reverse proxies; never use wildcards, URLs, or credentials'
        ),
    },
    'Streaming.API_AUTH_MODE': {
        'options': [
            {'value': 'local_compat', 'label': 'Local compatibility',
             'description': (
                 'Allow same-host loopback socket clients without credentials; '
                 'non-loopback clients need bearer tokens'
             )},
            {'value': 'machine_bearer', 'label': 'Machine bearer only',
             'description': (
                 'Require scoped bearer tokens for machine API clients'
             )},
            {'value': 'browser_session', 'label': 'Browser sessions',
             'description': (
                 'Require an external hashed user file and use HttpOnly cookies '
                 'with CSRF for browser/operator API access'
             )},
        ],
        'description': 'Runtime API authorization mode',
    },
    'Streaming.API_TRUSTED_HTTPS_PROXY_IPS': {
        'description': 'Exact trusted HTTPS proxy socket IPs. The proxy must overwrite X-Forwarded-Proto and X-Forwarded-For; empty disables proxy trust.',
    },
    'Streaming.API_SYSTEM_RESTART_POLICY': {
        'options': [
            {'value': 'local_only', 'label': 'Local only',
             'description': 'Allow typed process restart only from a verified loopback transport'},
            {'value': 'authenticated_admin_https', 'label': 'Authenticated administrator over HTTPS',
             'description': 'Allow scoped administrators through a configured trusted TLS proxy'},
            {'value': 'lab_admin_browser', 'label': 'Lab admin browser',
             'description': (
                 'Also allow a remote authenticated admin browser session; '
                 'reserved for the beginner LAN demo profile'
             )},
        ],
        'description': (
            'Process-start policy for the typed backend restart action; '
            'changes require a process restart before taking effect'
        ),
    },
    'Streaming.ALLOW_UNAUTHENTICATED_MEDIA_STREAMING': {
        'type': 'boolean',
        'default': False,
        'description': (
            'Unsafe lab-only exception that allows anonymous access only to '
            'GET /video_feed and WS /ws/video_feed; never enables dashboard, '
            'control, config, logs, WebRTC signaling, or media-health APIs'
        ),
    },
    'VideoSource.RTSP_PROTOCOL': {
        'description': 'RTSP transport protocol for supported sources (tcp or udp).',
        'reload_tier': 'system_restart', 'reboot_required': True,
    },
    'VideoSource.RTSP_LATEST_FRAME': {
        'description': ('Continuously decode live RTSP_OPENCV input and keep only the '
                        'newest frame. Enable for X-Plane Stream. Leave off for replay.'),
        'reload_tier': 'system_restart', 'reboot_required': True,
    },
    'VideoSource.NATIVE_CAPTURE_RESOLUTION': {
        'description': ('Keep native file/RTSP pixels for display. CAPTURE_WIDTH and '
                        'CAPTURE_HEIGHT remain the analysis size. Other camera inputs '
                        'keep their explicitly negotiated capture size.'),
        'reload_tier': 'system_restart', 'reboot_required': True,
    },
    'Streaming.STREAM_PROFILE': {
        'description': 'Delivery policy within the configured resolution, FPS and bandwidth limits',
        'options': [
            {'value': 'automatic', 'label': 'Automatic',
             'description': 'Adapt detail and cadence to measured delivery capacity'},
            {'value': 'high_quality', 'label': 'High quality',
             'description': 'Prefer detail while respecting delivery latency and bandwidth limits'},
            {'value': 'low_bandwidth', 'label': 'Low bandwidth',
             'description': 'Start with smaller frames and lower cadence for constrained links'},
        ],
        'reload_tier': 'system_restart', 'reboot_required': True,
    },
    'Streaming.STREAM_MAX_BITRATE_KBPS': {
        'description': 'Shared JPEG/native encoder payload allocation; excludes browser aiortc and network overhead. Reserve link capacity for controls.',
        'min': 100, 'max': 100000, 'unit': 'kbps',
        'reload_tier': 'system_restart', 'reboot_required': True,
    },
    'Streaming.WS_FRAME_ACK_TIMEOUT_SECONDS': {
        'description': 'Retire a stalled frame connection after this interval; ACK is admission, not presentation',
        'min': 0.5, 'max': 10.0, 'unit': 's',
        'reload_tier': 'system_restart', 'reboot_required': True,
    },
    'Streaming.STREAM_FPS': {
        'type': 'integer',
        'default': 20,
        'min': 1,
        'max': 60,
        'unit': 'fps',
        'description': (
            'Browser transport frame-rate ceiling; only fresh publisher frames '
            'are sent, so the actual rate may be lower'
        ),
    },
    'Streaming.API_BEARER_TOKEN_FILE': {
        'description': 'Optional external JSON file containing hashed, named, revocable machine bearer token records',
    },
    'Streaming.API_SESSION_USER_FILE': {
        'description': 'Optional external JSON file containing hashed browser/operator session user records',
    },
    'Streaming.API_SESSION_TTL_SECONDS': {
        'type': 'integer', 'default': 28800, 'min': 60, 'max': 604800,
        'unit': 's',
        'description': 'Browser session lifetime in seconds for API_AUTH_MODE=browser_session',
    },
    'Streaming.API_SESSION_COOKIE_NAME': {
        'description': 'HttpOnly browser session cookie name for API_AUTH_MODE=browser_session',
    },
    'Streaming.API_SESSION_COOKIE_SECURE': {
        'description': 'Require HTTPS for the browser session cookie; enable when serving PixEagle over TLS',
    },
    'Streaming.API_CSRF_HEADER_NAME': {
        'description': 'Header name carrying the session-bound CSRF token for browser mutations',
    },
    'Streaming.API_SECURITY_AUDIT_ENABLED': {
        'description': 'Write durable JSONL API security audit events for auth, denial, sensitive read, mutation, and security-critical routes',
    },
    'Streaming.API_SECURITY_AUDIT_LOG_PATH': {
        'description': 'Local append-only JSONL path for sanitized API security audit events; do not store credentials here',
    },
    'Streaming.API_SECURITY_AUDIT_MAX_BYTES': {
        'type': 'integer', 'default': 5000000, 'min': 1024, 'max': 100000000,
        'unit': 'bytes',
        'description': 'Maximum security audit JSONL file size before rotation',
    },
    'Streaming.API_SECURITY_AUDIT_BACKUP_COUNT': {
        'type': 'integer', 'default': 5, 'min': 0, 'max': 20,
        'description': 'Number of rotated security audit JSONL files to retain locally',
    },
    'FramePreprocessor.ENABLE_PREPROCESSING': {
        'description': (
            'Opt-in image enhancement; disabled keeps the shared capture frame '
            'on the low-CPU BGR baseline'
        ),
    },
    'FramePreprocessor.PREPROCESSING_USE_BLUR': {
        'description': 'Apply Gaussian filtering for a measured sensor-noise problem',
    },
    'FramePreprocessor.PREPROCESSING_USE_MEDIAN_BLUR': {
        'description': 'Apply median filtering for a measured salt-and-pepper noise problem',
    },
    'FramePreprocessor.PREPROCESSING_BLUR_KERNEL_SIZE': {
        'min': 3, 'max': 99, 'step': 2,
        'description': 'Odd Gaussian kernel size; larger values cost more and remove more texture',
    },
    'FramePreprocessor.PREPROCESSING_MEDIAN_BLUR_KERNEL_SIZE': {
        'min': 3, 'max': 99, 'step': 2,
        'description': 'Odd median kernel size; larger values cost more and remove more texture',
    },
    'FramePreprocessor.PREPROCESSING_USE_CLAHE': {
        'description': 'Apply luminance-only CLAHE for a measured low-contrast scene',
    },
    'FramePreprocessor.PREPROCESSING_CLAHE_CLIP_LIMIT': {
        'min': 0.1, 'max': 40.0, 'step': 0.1,
        'description': 'CLAHE contrast limit; higher values can amplify noise',
    },
    'FramePreprocessor.PREPROCESSING_CLAHE_TILE_GRID_SIZE': {
        'min': 1, 'max': 32,
        'description': 'Positive CLAHE tile-grid dimension',
    },
    'VideoSource.FRAME_ROTATION_DEG': {
        'options': [
            {'value': 0, 'label': '0\u00b0'},
            {'value': 90, 'label': '90\u00b0'},
            {'value': 180, 'label': '180\u00b0'},
            {'value': 270, 'label': '270\u00b0'},
        ],
        'min': 0, 'max': 270, 'unit': 'deg',
        'description': 'Frame rotation angle (must match cv2.rotate preset)',
    },
    'VideoSource.FRAME_FLIP_MODE': {
        'options': [
            {'value': 'none', 'label': 'None'},
            {'value': 'horizontal', 'label': 'Horizontal'},
            {'value': 'vertical', 'label': 'Vertical'},
            {'value': 'both', 'label': 'Both'},
        ],
        'description': 'Frame flip mode applied after rotation',
    },
    'SmartTracker.TRACKER_TYPE': {
        'options': [
            {'value': 'bytetrack', 'label': 'ByteTrack',
             'description': 'Fast, no ReID, geometric matching only'},
            {'value': 'botsort', 'label': 'BoT-SORT',
             'description': 'Installed Ultralytics BoT-SORT defaults without native ReID'},
            {'value': 'custom_reid', 'label': 'Custom ReID',
             'description': (
                 "ByteTrack plus PixEagle's local histogram/HOG appearance matching"
             )},
        ],
        'legacy_value_aliases': [
            {
                'value': 'botsort_reid',
                'replacement': 'botsort',
                'reason': (
                    'Native BoT-SORT ReID was advertised but never enabled by '
                    'the runtime backend'
                ),
            },
        ],
        'description': (
            'Supported multi-object tracker and optional PixEagle '
            'appearance-matching mode'
        ),
    },
    'SmartTracker.SMART_TRACKER_ENABLED': {
        'description': (
            'Schema compatibility flag; Smart Mode activation remains an '
            'explicit operator action'
        ),
    },
    'SmartTracker.DETECTION_BACKEND': {
        'options': [
            {
                'value': 'ultralytics',
                'label': 'Ultralytics',
                'description': 'The only currently registered detection backend',
            },
        ],
        'description': 'Detection backend implementation used by SmartTracker',
    },
    'SmartTracker.SMART_TRACKER_GPU_MODEL_PATH': {
        'description': (
            'Trusted direct-child PyTorch model registered in the adjacent '
            'model provenance store'
        ),
    },
    'SmartTracker.SMART_TRACKER_CPU_MODEL_PATH': {
        'description': (
            'Trusted direct-child NCNN export or PyTorch model registered in '
            'the adjacent model provenance store'
        ),
    },
    'SmartTracker.SMART_TRACKER_MODEL_MAX_BYTES': {
        'type': 'integer',
        'default': 268435456,
        'min': 1048576,
        'max': 536870912,
        'unit': 'bytes',
        'description': (
            'Maximum accepted PyTorch checkpoint size for upload and local '
            'registration; multipart overhead and disk headroom are enforced separately'
        ),
    },
    'SmartTracker.SMART_TRACKER_MODEL_TRUST_POLICY': {
        'options': [
            {
                'value': 'operator_ack_or_digest',
                'label': 'Operator acknowledgement or digest',
                'description': (
                    'Lab/development policy requiring explicit checkpoint trust; '
                    'a publisher SHA-256 remains recommended'
                ),
            },
            {
                'value': 'digest_required',
                'label': 'Publisher digest required',
                'description': (
                    'Deployment policy refusing registration without an expected SHA-256'
                ),
            },
        ],
        'description': 'Executable checkpoint admission policy',
    },
    'SmartTracker.SMART_TRACKER_NCNN_EXPORT_TIMEOUT_SECONDS': {
        'type': 'number',
        'default': 900,
        'min': 30,
        'max': 3600,
        'unit': 'seconds',
        'description': (
            'Hard wall-clock limit for the isolated NCNN export worker; '
            'timeout terminates the worker process group and discards staging'
        ),
    },
    'SmartTracker.SMART_TRACKER_SELECTION_TOLERANCE_RATIO': {
        'type': 'number',
        'default': 0.025,
        'min': 0.0,
        'max': 0.25,
        'unit': 'ratio',
        'description': (
            'Frame-relative fallback distance for operator clicks when the '
            'stream frame and detector frame differ slightly'
        ),
    },
    'SmartTracker.SMART_TRACKER_SELECTION_TOLERANCE_MAX_PIXELS': {
        'type': 'number',
        'default': 64,
        'min': 0,
        'max': 512,
        'unit': 'pixels',
        'description': (
            'Upper bound for tolerant SmartTracker click matching; zero uses '
            'the frame-relative ratio without a pixel cap'
        ),
    },
    'SmartTracker.SMART_TRACKER_SELECTION_SNAPSHOT_MAX_AGE_SECONDS': {
        'type': 'number',
        'default': 0.75,
        'min': 0.0,
        'max': 2.0,
        'step': 0.05,
        'unit': 'seconds',
        'description': (
            'Maximum age of the latest non-empty detector snapshot used only '
            'to absorb operator click and stream latency; cached selections '
            'remain tentative until a current measurement confirms them'
        ),
    },
    'SmartTracker.TRACKING_STRATEGY': {
        'options': [
            {'value': 'id_only', 'label': 'ID only'},
            {'value': 'hybrid', 'label': 'Hybrid'},
            {'value': 'spatial_only', 'label': 'Spatial only'},
        ],
        'description': 'Selected-target continuity strategy after initial selection',
    },
    'GimbalTracker.PROVIDER': {
        'options': [
            {'value': 'topotek_sip_udp', 'label': 'Topotek SIP UDP',
             'description': 'Topotek SIP-series UDP frames using GAC, GIC, TRC, and OFT'},
        ],
        'description': 'External gimbal input provider implementation',
    },
    'GimbalTracker.MOUNT_TYPE': {
        'options': [
            {'value': 'HORIZONTAL', 'label': 'Horizontal',
             'description': 'Camera base mounted level with the aircraft'},
            {'value': 'VERTICAL', 'label': 'Vertical',
             'description': 'Camera base pitched upward by 90 degrees'},
        ],
        'description': 'Camera installation relative to aircraft forward/right/down; separate from video display rotation',
    },
    'GimbalTracker.GEOMETRY_OVERRIDE': {
        'description': 'Expert-only corrections to the provider and installation preset; AUTO uses the tested preset',
    },
    'GimbalTracker.HOME_AFTER_TRANSITION': {
        'description': 'Use camera Home after fresh PX4 tailsitter phase confirmation; manual input and tracking take priority',
    },
    'GimbalTracker.GUIDANCE': {
        'description': 'Advanced MC Vector direction policy and optional observed-ray restrictions; no mechanical qualification or second transform',
        'required': ['POLICY', 'VERTICAL_ENTER_HORIZONTAL_NORM', 'VERTICAL_EXIT_HORIZONTAL_NORM',
                     'REARWARD_ENTRY_BEARING_DEG', 'FORWARD_REENTRY_BEARING_DEG',
                     'TRANSITION_DWELL_MS', 'REARWARD_GRACE_MS'],
    },
    'GimbalTracker.GUIDANCE.POLICY': {
        'options': [
            {'value': 'reverse_then_yaw', 'label': 'Reverse grace then yaw'},
            {'value': 'forward_only', 'label': 'Forward only'},
        ],
        'description': 'How a target which crosses behind the aircraft is handled',
    },
    'GimbalTracker.GUIDANCE.VERTICAL_ENTER_HORIZONTAL_NORM': {
        'min': 0.0, 'max': 1.0, 'step': 0.01,
        'description': 'Enter pure vertical guidance when the horizontal body-ray magnitude is at or below this value',
    },
    'GimbalTracker.GUIDANCE.VERTICAL_EXIT_HORIZONTAL_NORM': {
        'min': 0.0, 'max': 1.0, 'step': 0.01,
        'description': 'Leave pure vertical guidance when the horizontal body-ray magnitude reaches this value',
    },
    'GimbalTracker.GUIDANCE.REARWARD_ENTRY_BEARING_DEG': {
        'min': 0.0, 'max': 180.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Absolute body bearing at which reverse grace may begin',
    },
    'GimbalTracker.GUIDANCE.FORWARD_REENTRY_BEARING_DEG': {
        'min': 0.0, 'max': 180.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Absolute body bearing at or below which yaw-first guidance may resume pursuit',
    },
    'GimbalTracker.GUIDANCE.TRANSITION_DWELL_MS': {
        'min': 0.0, 'max': 5000.0, 'step': 10.0, 'unit': 'ms',
        'description': 'Fresh-observation dwell required before changing guidance state',
    },
    'GimbalTracker.GUIDANCE.REARWARD_GRACE_MS': {
        'min': 0.0, 'max': 10000.0, 'step': 10.0, 'unit': 'ms',
        'description': 'Maximum bounded reverse grace before yaw-first guidance',
    },
    'GimbalTracker.GUIDANCE.ALLOWED_MANOEUVRES': {
        'type': 'array', 'nullable': True, 'item_type': 'string', 'max_items': 3,
        'description': 'Optional subset of vertical, reverse_translation and yaw_recovery; null keeps implemented states, [] restricts all special states',
        'reload_tier': 'follower_restart',
    },
    'GimbalTracker.GUIDANCE.OBSERVATION_LIMITS': {
        'description': 'Optional measured physical-FRD boresight windows, not vendor joint reachability or camera-aim authority',
        'required': [],
        'reload_tier': 'follower_restart',
    },
    'GimbalTracker.GUIDANCE.OBSERVATION_LIMITS.AZIMUTH_LIMITS_DEG': {
        'type': 'array', 'nullable': True, 'item_type': 'number', 'min_items': 2, 'max_items': 2,
        'description': 'Inclusive physical-body azimuth acceptance window in [-180,180] deg; null adds no restriction',
        'reload_tier': 'follower_restart',
    },
    'GimbalTracker.GUIDANCE.OBSERVATION_LIMITS.DEPRESSION_LIMITS_DEG': {
        'type': 'array', 'nullable': True, 'item_type': 'number', 'min_items': 2, 'max_items': 2,
        'description': 'Inclusive physical-body depression acceptance window in [-90,90] deg; null adds no restriction',
        'reload_tier': 'follower_restart',
    },
    'GimbalTracker.GEOMETRY_OVERRIDE.AZIMUTH_ZERO_ADJUST_DEG': {
        'min': -180.0, 'max': 180.0, 'step': 0.5, 'unit': 'deg',
    },
    'GimbalTracker.GEOMETRY_OVERRIDE.DEPRESSION_ZERO_ADJUST_DEG': {
        'min': -180.0, 'max': 180.0, 'step': 0.5, 'unit': 'deg',
    },
    'GimbalTracker.UDP_PORT': {
        'min': 1, 'max': 65535,
        'description': 'Provider UDP command/query port for topotek_sip_udp',
    },
    'GimbalTracker.LISTEN_PORT': {
        'min': 1, 'max': 65535,
        'description': 'Local UDP listen port for gimbal responses/broadcasts',
    },
    'GimbalTracker.CONNECTION_TIMEOUT': {
        'min': 0.1, 'max': 30.0, 'step': 0.1, 'unit': 's',
        'description': 'Freshness timeout for provider data and tracking state',
    },
    'GStreamerPipelines.CSI_RPI': {
        'description': 'auto selects direct BGR with NV12 fallback on Raspberry Pi; an explicit GStreamer template is used unchanged',
    },
    'GStreamer.ENABLE_GSTREAMER_STREAM': {
        'description': 'Enable the independent H.264/RTP/UDP output for QGC/GCS receivers',
    },
    'GStreamer.ENABLE_HARDWARE_ENCODING': {
        'description': 'Try supported hardware H.264 encoders before the x264 software fallback',
    },
    'GStreamer.GSTREAMER_HOST': {
        'description': 'Single QGC/GCS UDP destination hostname or IP address; do not include a scheme, port, or path',
    },
    'GStreamer.GSTREAMER_PORT': {
        'min': 1, 'max': 65535,
        'description': 'QGC/GCS H.264/RTP/UDP destination port',
    },
    'GStreamer.GSTREAMER_BITRATE': {
        'min': 100, 'max': 100000, 'unit': 'kbps',
        'description': 'Target H.264 encoder bitrate in kilobits per second',
    },
    'GStreamer.GSTREAMER_WIDTH': {
        'min': 16, 'max': 3840, 'unit': 'px',
        'description': 'Even QGC/GCS output width; frames are aspect-preserving letterboxed to this value',
    },
    'GStreamer.GSTREAMER_HEIGHT': {
        'min': 16, 'max': 2160, 'unit': 'px',
        'description': 'Even QGC/GCS output height; frames are aspect-preserving letterboxed to this value',
    },
    'GStreamer.GSTREAMER_FRAMERATE': {
        'min': 1, 'max': 60, 'unit': 'fps',
        'description': 'QGC/GCS submission cadence and raw-video caps frame rate; the combined pixel rate is runtime-validated',
    },
    'GStreamer.GSTREAMER_BUFFER_SIZE': {
        'min': 65536, 'max': 100000000, 'unit': 'bytes',
        'description': 'UDP socket send-buffer size in bytes',
    },
    'GStreamer.GSTREAMER_INCLUDE_OSD': {
        'description': 'Include processed PixEagle OSD in QGC/GCS output independently of browser stream OSD',
    },
    'GStreamer.GSTREAMER_SPEED_PRESET': {
        'options': [
            {'value': 'ultrafast', 'label': 'Ultra fast'},
            {'value': 'superfast', 'label': 'Super fast'},
            {'value': 'veryfast', 'label': 'Very fast'},
            {'value': 'faster', 'label': 'Faster'},
            {'value': 'fast', 'label': 'Fast'},
        ],
        'description': 'x264 software encoder speed/quality preset',
    },
    'GStreamer.GSTREAMER_KEY_INT_MAX': {
        'min': 1, 'max': 1000, 'unit': 'frames',
        'description': 'Maximum H.264 keyframe interval in frames',
    },
    'GStreamer.GSTREAMER_TUNE': {
        'options': [
            {'value': 'zerolatency', 'label': 'Zero latency'},
            {'value': 'fastdecode', 'label': 'Fast decode'},
            {'value': 'stillimage', 'label': 'Still image'},
        ],
        'description': 'x264 software encoder tuning mode; zero latency is recommended for live video',
    },

    # =========================================================
    # FOLLOWER / SAFETY SCHEMA OVERRIDES
    # These fix auto-generator limitations: wrong type inference,
    # over-restrictive max values, missing units, better descriptions.
    # WORKFLOW: always add fixes here (not directly to config_schema.yaml)
    # then run: python3 scripts/generate_schema.py
    # =========================================================

    # VideoSource — RTSP backoff base is in seconds, not 0-1
    'VideoSource.RTSP_RECOVERY_BACKOFF_BASE': {'max': 30.0, 'unit': 's',
        'description': 'Exponential backoff base interval for RTSP reconnect (seconds)'},

    # Runtime cadence knobs: keep config units explicit and bounded.
    'Follower.FOLLOWER_MODE': {
        'options': load_follower_config_options(),
        'description': (
            'Saved follower profile selected from the maintained command contract; '
            'Dashboard Follower control applies and saves it without a process reboot'
        ),
    },
    'Follower.FOLLOWER_DATA_REFRESH_RATE': {
        'type': 'float', 'default': 5.0, 'min': 0.1, 'max': 100.0,
        'step': 0.1, 'unit': 'hz',
        'description': 'Telemetry refresh rate in Hz; runtime sleeps 1/rate between polling iterations'},
    'Follower.FOLLOWER_EXECUTION_MODE': {
        'type': 'string', 'default': 'PX4',
        'reload_tier': 'immediate', 'reboot_required': False,
        'options': [
            {'value': 'PX4', 'label': 'PX4 live command path'},
            {'value': 'COMMAND_PREVIEW', 'label': 'Local follower test (no PX4)'},
        ],
        'description': (
            'Follower command boundary: PX4 requires live input or explicitly authorized isolated SIH replay; '
            'COMMAND_PREVIEW records replay-driven intents locally while the '
            'circuit breaker remains active and never sends MAVSDK/PX4 commands. '
            'A change selects the next session and never changes an active session'
        ),
    },
    'Follower.SIH_RECORDED_VIDEO_FOLLOWING': {
        'type': 'boolean', 'default': False,
        'label': 'Allow recorded video for isolated SIH following',
        'description': (
            'Advanced simulation only. Sends commands through the existing PX4 path only in a '
            'launcher-owned isolated SIH stack with matching command and telemetry identities. '
            'Hardware replay remains blocked; circuit breaker, aircraft and freshness guards still apply. '
            'Dashboard Follower Test remains local command preview without PX4 movement.'
        ),
        'reload_tier': 'system_restart', 'reboot_required': True,
    },
    'MAVLink.MAVLINK_SYSTEM_ID': {
        'type': 'integer', 'default': 1, 'min': 1, 'max': 255,
        'description': 'Explicit MAVLink2REST aircraft route; observed UID is still required for native association'},
    'MAVLink.MAVLINK_COMPONENT_ID': {
        'type': 'integer', 'default': 1, 'min': 1, 'max': 255,
        'description': 'Explicit MAVLink2REST autopilot component for all telemetry reads'},
    'MAVLink.MAVLINK_POLLING_INTERVAL': {
        'type': 'float', 'default': 0.5, 'min': 0.1, 'max': 10.0,
        'step': 0.1, 'unit': 's',
        'description': 'MavlinkDataManager polling interval for the MAVLink2REST aggregate endpoint'},
    'MAVLink.MAVLINK_REQUEST_TIMEOUT_S': {
        'type': 'float', 'default': 5.0, 'min': 0.1, 'max': 30.0,
        'step': 0.1, 'unit': 's',
        'description': 'HTTP timeout for each MAVLink2REST request before telemetry is marked degraded'},
    'MAVLink.MAVLINK_REQUEST_RETRIES': {
        'type': 'integer', 'default': 0, 'min': 0, 'max': 5,
        'description': 'Additional retry attempts after the initial MAVLink2REST request fails'},
    'MAVLink.MAVLINK_STALE_TIMEOUT_S': {
        'type': 'float', 'default': 2.0, 'min': 0.1, 'max': 5.0,
        'step': 0.1, 'unit': 's',
        'description': 'Maximum age since the last successful MAVLink2REST request before telemetry is reported stale'},
    'PX4.EXTERNAL_MAVSDK_SERVER': {
        'description': 'Use a gRPC mavsdk_server process instead of the Python client spawning an embedded child process'},
    'PX4.MAVSDK_SERVER_ADDRESS': {
        'type': 'string', 'default': '127.0.0.1',
        'description': 'Host or IP address of the external MAVSDK gRPC server'},
    'PX4.MAVSDK_SERVER_PORT': {
        'type': 'integer', 'default': 50051, 'min': 1, 'max': 65535,
        'description': 'TCP port of the external MAVSDK gRPC server'},
    'PX4.SYSTEM_ADDRESS': {
        'description': 'Vehicle link URI used by an embedded server or passed to the PixEagle-managed external mavsdk_server process'},
    'PX4.MAVSDK_CONNECTION_TIMEOUT_S': {
        'type': 'float', 'default': 15.0, 'min': 0.1, 'max': 120.0,
        'step': 0.5, 'unit': 's',
        'description': 'Deadline for MAVSDK to discover a connected PX4 vehicle after opening the configured link'},
    'PX4.MAVSDK_COMMAND_TIMEOUT_S': {
        'type': 'float', 'default': 3.0, 'min': 0.05, 'max': 30.0,
        'step': 0.05, 'unit': 's',
        'description': 'Deadline for one MAVSDK setpoint, Offboard, or action command RPC'},
    'Setpoint.SETPOINT_PUBLISH_RATE_S': {
        'min': 0.001, 'max': 1.0, 'step': 0.01, 'unit': 's',
        'description': 'SetpointSender monitor loop period in seconds; does not publish MAVSDK Offboard commands'},
    'Setpoint.OFFBOARD_COMMAND_RATE_HZ': {
        'type': 'float', 'default': 20.0, 'min': 5.0, 'max': 100.0,
        'step': 1.0, 'unit': 'hz',
        'description': 'OffboardCommander application-level MAVSDK setter refresh rate in Hz; MAVSDK independently retransmits the latest setpoint'},
    'Setpoint.OFFBOARD_COMMAND_TTL_S': {
        'type': 'float', 'default': 0.5, 'min': 0.1, 'max': 2.0,
        'step': 0.1, 'unit': 's',
        'description': 'Maximum age of the latest follower CommandIntent before OffboardCommander publishes default fail-closed setpoints'},
    'Setpoint.OFFBOARD_COMMAND_FAILURE_THRESHOLD': {
        'type': 'integer', 'default': 3, 'min': 1, 'max': 10,
        'description': 'Consecutive OffboardCommander publish failures before local fail-closed follow stop'},
    'Setpoint.OFFBOARD_PUBLISH_TIMEOUT_S': {
        'type': 'float', 'default': 0.25, 'min': 0.05, 'max': 1.0,
        'step': 0.05, 'unit': 's',
        'description': 'Deadline for one application-level Offboard setpoint publication'},

    'TargetContinuity.MODE': {
        'options': [
            {'value': 'immediate_handoff', 'label': 'Immediate handoff'},
            {'value': 'bounded_decay', 'label': 'Bounded decay'},
            {'value': 'bounded_flight', 'label': 'Bounded fixed-wing flight'},
        ],
        'description': (
            'Command-authority policy after confirmed target evidence is lost; '
            'bounded decay supports MC velocity and bounded flight supports native FW '
            'course/airspeed. Both require separate aircraft qualification before field use'
        ),
    },
    'TargetContinuity.MAX_COAST_TIME_S': {
        'min': 0.0, 'max': 10.0, 'step': 0.1, 'unit': 's',
        'description': 'Hard elapsed-time budget for a qualified target-recovery episode',
    },
    'TargetContinuity.MAX_COAST_DISTANCE_M': {
        'min': 0.0, 'max': 100.0, 'step': 0.1, 'unit': 'm',
        'description': 'Hard integrated horizontal-distance budget for bounded decay',
    },
    'TargetContinuity.MAX_RETARGET_TIME_S': {
        'min': 0.1, 'max': 10.0, 'step': 0.1, 'unit': 's',
        'description': 'Bounded-motion deadline for an operator-selected replacement target',
    },
    'TargetContinuity.REACQUIRE_CONFIRMATION_S': {
        'min': 0.0, 'max': 10.0, 'step': 0.1, 'unit': 's',
        'description': 'Continuous confirmed-evidence interval required before authority restoration',
    },
    'TargetContinuity.AUTHORITY_RESTORE_TIME_S': {
        'min': 0.0, 'max': 10.0, 'step': 0.1, 'unit': 's',
        'description': 'Ramp duration from the continuity baseline to the nominal follower intent',
    },
    'TargetContinuity.RETARGET_ANGLE_BLEND_FRACTION': {
        'min': 0.0, 'max': 1.0, 'step': 0.05,
        'description': 'Share of provisional camera-angle guidance during target selection',
    },
    'TargetContinuity.RETARGET_PROVISIONAL_AUTHORITY_FRACTION': {
        'min': 0.0, 'max': 1.0, 'step': 0.05,
        'description': 'Maximum fraction of follower guidance from unconfirmed camera angles',
    },
    'TargetContinuity.RETARGET_RESTORE_TIME_S': {
        'min': 0.0, 'max': 10.0, 'step': 0.1, 'unit': 's',
        'description': 'New-target authority ramp after stable camera confirmation',
    },
    'TargetContinuity.TERMINAL_ACTION': {
        'options': [{'value': 'hold', 'label': 'Hold'}],
        'description': 'Requested PX4 action after command authority is surrendered',
    },

    # GM_VELOCITY_CHASE — degree/angle params wrongly capped at 1.0
    'GM_VELOCITY_CHASE.NEUTRAL_PITCH_ANGLE': {
        'min': -90.0, 'max': 90.0, 'step': 0.5, 'unit': 'deg',
        'description': 'Neutral pitch angle for HORIZONTAL mount only (degrees)'},

    # GM_VELOCITY_VECTOR — mount offset angles wrongly capped at 1.0
    'GM_VELOCITY_VECTOR.MOUNT_ROLL_OFFSET_DEG':  {'min': -180.0, 'max': 180.0, 'step': 0.5, 'unit': 'deg',
        'description': 'Roll offset to correct physical gimbal mount misalignment (degrees)'},
    'GM_VELOCITY_VECTOR.MOUNT_PITCH_OFFSET_DEG': {'min': -180.0, 'max': 180.0, 'step': 0.5, 'unit': 'deg',
        'description': 'Pitch offset to correct physical gimbal mount misalignment (degrees)'},
    'GM_VELOCITY_VECTOR.MOUNT_YAW_OFFSET_DEG':   {'min': -180.0, 'max': 180.0, 'step': 0.5, 'unit': 'deg',
        'description': 'Yaw offset to correct physical gimbal mount misalignment (degrees)'},

    # GM_VELOCITY_VECTOR — velocity/acceleration params wrongly capped at 1.0
    'GM_VELOCITY_VECTOR.RAMP_ACCELERATION':  {'min': 0.0, 'max': 20.0, 'step': 0.05, 'unit': 'm/s²',
        'description': '3D velocity acceleration/deceleration ramp (m/s²)'},
    'GM_VELOCITY_VECTOR.INITIAL_VELOCITY':   {'min': 0.0, 'max': 30.0, 'step': 0.1,  'unit': 'm/s',
        'description': 'Initial 3D speed of the ramp (m/s), not a second cruise request'},
    'GM_VELOCITY_VECTOR.REQUESTED_SPEED': {'type': 'float', 'nullable': True, 'min': 0.0,
        'max': 30.0, 'step': 0.5, 'unit': 'm/s', 'reload_tier': 'follower_restart',
        'description': 'Requested 3D speed at session start; null uses the existing safety ceiling. Session adjustments are temporary.'},
    'FixedWingGuidance.UPPER_SPEED_POLICY': {
        'label': 'Fixed-wing speed policy', 'reload_tier': 'follower_restart',
        'options': [
            {'value': 'px4_configured_max', 'label': 'PX4 limits',
             'description': 'Use the current native PX4 airspeed envelope.'},
            {'value': 'no_upper_speed_bound', 'label': 'Flight-path priority (experimental)',
             'description': 'Requires qualified native firmware; retain underspeed protection and prioritize the requested vertical path above the normal upper speed bound.'},
        ],
        'description': 'One shared policy for native FW guidance. Unsupported direct-rate followers do not inherit this capability.'},
    'FixedWingGuidance.MIN_DIVE_THROTTLE': {
        'type': 'float', 'nullable': True, 'min': 0.0, 'max': 1.0, 'step': 0.01,
        'label': 'Minimum dive throttle', 'reload_tier': 'follower_restart',
        'description': 'Optional normalized throttle floor during flight-path-priority descent; null retains native behavior. Applies within native actuator limits and does not disable underspeed protection.'},
    'Follower.AIRFRAME_LAYOUT': {
        'label': 'Aircraft layout', 'reload_tier': 'follower_restart',
        'options': [
            {'value': 'AUTO', 'label': 'Automatic (PX4)'},
            {'value': 'MULTICOPTER', 'label': 'Multicopter'},
            {'value': 'FIXED_WING', 'label': 'Fixed wing'},
            {'value': 'VTOL', 'label': 'VTOL (standard / tilt)'},
            {'value': 'VTOL_TAILSITTER', 'label': 'VTOL tailsitter'},
        ],
        'description': 'Verify the physical installation against fresh PX4 observations. This choice never forces the active phase or rotates the camera mount.'},
    'Follower.AIRFRAME_PHASE_CONFIRMATION_S': {
        'type': 'float', 'min': 0.0, 'max': 5.0, 'step': 0.1, 'unit': 's',
        'label': 'Aircraft phase confirmation', 'reload_tier': 'follower_restart',
        'description': 'Fresh settled phase observations required before native pursuit starts. A later transition or phase change ends following and requires a new Start.'},
    'GM_VELOCITY_VECTOR.ALTITUDE_CHECK_INTERVAL': {'min': 0.01, 'max': 60.0, 'step': 0.1, 'unit': 's',
        'description': 'How often to check altitude safety (seconds)'},

    # MC_VELOCITY_CHASE — velocity/acceleration params wrongly capped at 1.0
    'MC_VELOCITY_CHASE.CHASE_CAMERA_STABILIZATION': {
        'type': 'string', 'options': [
            {'value': 'off', 'label': 'Off'}, {'value': 'low', 'label': 'Low'},
            {'value': 'medium', 'label': 'Medium'}, {'value': 'high', 'label': 'High'},
        ],
        'description': 'Forward fixed camera roll compensation with lateral filtering: off, 50 ms, 100 ms or 200 ms.',
        'reload_tier': 'follower_restart',
    },
    'MC_VELOCITY_CHASE.REQUESTED_SPEED': {'type': 'float', 'nullable': True, 'min': 0.0,
        'max': 30.0, 'step': 0.5, 'unit': 'm/s', 'reload_tier': 'follower_restart',
        'description': 'Requested 3D speed at session start; null or a missing saved value retains the previous forward target. Session adjustments are temporary.'},
    'MC_VELOCITY_CHASE.FORWARD_RAMP_RATE': {'min': 0.0, 'max': 20.0, 'step': 0.05, 'unit': 'm/s²',
        'description': 'Forward velocity ramp-up acceleration rate (m/s²)'},
    'MC_VELOCITY_CHASE.INITIAL_FORWARD_VELOCITY': {'min': 0.0, 'max': 30.0, 'step': 0.1, 'unit': 'm/s',
        'description': 'Initial forward velocity when target acquired (m/s)'},
    'MC_VELOCITY_CHASE.MIN_FORWARD_VELOCITY_THRESHOLD': {'min': 0.0, 'max': 20.0, 'step': 0.05, 'unit': 'm/s',
        'description': 'Minimum forward velocity to maintain (m/s). Critical for VTOL or fixed-wing configurations.'},

    'FW_ATTITUDE_RATE.SPEED_SOURCE_POLICY': {
        'label': 'Fixed-wing speed source',
        'description': 'Use fresh airspeed first, then fresh ground speed as an explicitly labelled proxy when airspeed is unavailable.',
        'options': [
            {'value': 'auto', 'label': 'Automatic', 'description': 'Prefer fresh airspeed, then use a labelled ground-speed proxy.'},
            {'value': 'airspeed_only', 'label': 'Airspeed only', 'description': 'Refuse following when fresh airspeed is unavailable.'},
            {'value': 'ground_speed_only', 'label': 'Ground speed only', 'description': 'Use fresh ground speed as a labelled proxy.'},
        ],
    },
    'FW_ATTITUDE_RATE.INITIAL_ENGAGING_SPEED': {
        'label': 'Initial engaging speed',
        'description': 'Trim/reference speed used when PX4 speed parameters are unavailable; it is not measured telemetry.',
    },
    'FW_ATTITUDE_RATE.ALLOW_GROUND_SPEED_FALLBACK': {
        'label': 'Deprecated: legacy ground-speed fallback',
        'description': 'Deprecated compatibility key. Use SPEED_SOURCE_POLICY; this is not a measured airspeed setting.',
    },
    # FW_ATTITUDE_RATE — L1 params wrongly capped at 100m
    'FW_ATTITUDE_RATE.L1_MAX_DISTANCE': {'min': 5.0,  'max': 1000.0, 'step': 5.0, 'unit': 'm',
        'description': 'Maximum L1 lookahead distance at high speed (meters)'},

    # FW_ATTITUDE_RATE — pitch/bank angle limits (float in [0,100] auto-infers max=100, wrong)
    'FW_ATTITUDE_RATE.MAX_PITCH_ANGLE': {'min': 0.0, 'max': 90.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Maximum pitch up angle structural limit (degrees)'},
    'FW_ATTITUDE_RATE.MIN_PITCH_ANGLE': {'min': -90.0, 'max': 0.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Maximum pitch down angle structural limit (degrees)'},
    'FW_ATTITUDE_RATE.MAX_BANK_ANGLE': {'min': 0.0, 'max': 90.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Maximum bank angle for coordinated turns (degrees)'},

    'MC_ATTITUDE_RATE.TARGET_ALTITUDE_OFFSET': {
        'min': 0.0, 'max': 100.0, 'step': 0.1, 'unit': 'm',
    },
    # Smaller fresh thrust gains must not invalidate explicit saved tuning.
    'PID.PID_GAINS.mc_att_altitude.p': {
        'min': 0.0, 'max': 100.0, 'step': 0.01,
        'description': 'Normalized thrust correction per metre of relative-height error',
    },
    'PID.PID_GAINS.mc_att_altitude.i': {
        'min': 0.0, 'max': 1.0, 'step': 0.001,
        'description': 'Normalized thrust integral gain per metre-second of relative-height error',
    },
    'PID.PID_GAINS.mc_att_altitude.d': {
        'min': 0.0, 'max': 1.0, 'step': 0.01,
        'description': 'Normalized thrust damping per measured upward metre per second',
    },
    # MC_ATTITUDE_RATE — same issue for pitch/bank/roll angle limits
    'MC_ATTITUDE_RATE.MAX_PITCH_ANGLE': {'min': 1.0, 'max': 89.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Measured pitch envelope (degrees); must stay below the Euler singularity at 90 degrees'},
    'MC_ATTITUDE_RATE.MAX_ROLL_ANGLE': {'min': 1.0, 'max': 90.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Measured roll envelope (degrees); fresh attitude is required for rate publication'},
    'MC_ATTITUDE_RATE.MAX_BANK_ANGLE': {'min': 0.0, 'max': 90.0, 'step': 1.0, 'unit': 'deg',
        'description': 'Maximum bank angle for coordinated turns (degrees)'},

    # FW_ATTITUDE_RATE — keys absent from schema before v6.0.2 audit
    'FW_ATTITUDE_RATE.L1_LATERAL_SCALE': {'type': 'float', 'default': 50.0,
        'min': 0.0, 'max': 500.0, 'step': 1.0, 'unit': 'm',
        'description': 'L1 guidance lateral scale factor (m)'},
    'FW_ATTITUDE_RATE.TECS_ALTITUDE_SCALE': {'type': 'float', 'default': 20.0,
        'min': 0.0, 'max': 200.0, 'step': 1.0, 'unit': 'm',
        'description': 'TECS altitude error scale (m)'},
    'FW_ATTITUDE_RATE.TECS_MAX_INTEGRAL': {'type': 'float', 'default': 50.0,
        'min': 0.0, 'max': 500.0, 'step': 1.0,
        'description': 'TECS maximum integral term'},
    'FW_ATTITUDE_RATE.FALLBACK_ALTITUDE_PITCH_GAIN': {'type': 'float', 'default': 0.5,
        'min': 0.0, 'max': 10.0, 'step': 0.01,
        'description': 'Fallback altitude pitch gain when TECS unavailable'},
}

# Recommended ranges for parameters (soft limits that trigger warnings, not errors).
# Keys are "SectionName.PARAM_NAME".
RECOMMENDED_RANGES = {
    'SmartTracker.SMART_TRACKER_CONFIDENCE_THRESHOLD': {'recommended_min': 0.15, 'recommended_max': 0.7},
    'SmartTracker.SMART_TRACKER_IOU_THRESHOLD': {'recommended_min': 0.2, 'recommended_max': 0.6},
    'SmartTracker.SMART_TRACKER_LABEL_PLATE_OPACITY': {'recommended_min': 0.4, 'recommended_max': 0.9},
    'Streaming.JPEG_QUALITY': {'recommended_min': 50, 'recommended_max': 95},
}

# Reload tier mapping: section-level defaults.
# Tiers: 'immediate', 'follower_restart', 'tracker_restart', 'system_restart'
SECTION_RELOAD_TIERS = {
    # immediate — visual/display settings, read every frame
    'OSD': 'immediate',
    'Debugging': 'immediate',
    'FrameEstimation': 'immediate',
    'OperatorUI': 'immediate',

    # follower_restart — follower/control params, need follower reinit
    'PID': 'follower_restart',
    'Follower': 'follower_restart',
    'Safety': 'follower_restart',
    'TargetContinuity': 'follower_restart',
    'MC_VELOCITY_CHASE': 'follower_restart',
    'MC_VELOCITY_POSITION': 'follower_restart',
    'MC_VELOCITY_DISTANCE': 'follower_restart',
    'MC_VELOCITY_GROUND': 'follower_restart',
    'MC_ATTITUDE_RATE': 'follower_restart',
    'GM_VELOCITY_CHASE': 'follower_restart',
    'GM_VELOCITY_VECTOR': 'follower_restart',
    'FW_ATTITUDE_RATE': 'follower_restart',
    'FW_NAVIGATION_CHASE': 'follower_restart',

    # tracker_restart — tracker/detection params, need tracker reinit
    'Tracking': 'tracker_restart',
    'TrackerSafety': 'tracker_restart',
    'SmartTracker': 'tracker_restart',
    'ClassicTracker_Common': 'tracker_restart',
    'CSRT_Tracker': 'tracker_restart',
    'KCF_Tracker': 'tracker_restart',
    'DLIB_Tracker': 'tracker_restart',
    'SparseFlow_Tracker': 'tracker_restart',
    'VitTrack_Tracker': 'tracker_restart',
    'DaSiamRPN_Tracker': 'tracker_restart',
    'GimbalTracker': 'tracker_restart',
    'GimbalTrackerSettings': 'tracker_restart',
    'Detector': 'tracker_restart',
    'Estimator': 'tracker_restart',
    'FramePreprocessor': 'tracker_restart',
    'Setpoint': 'tracker_restart',

    # system_restart — video/network/hardware, need full restart
    'VideoSource': 'system_restart',
    'USBCamera': 'system_restart',
    'CSICamera': 'system_restart',
    'Recording': 'system_restart',
    'PX4': 'system_restart',
    'MAVLink': 'system_restart',
    'Streaming': 'system_restart',
    'GStreamer': 'system_restart',
    'GStreamerPipelines': 'system_restart',
    'Telemetry': 'system_restart',
    'Segmentation': 'system_restart',
}

# Parameter-level reload tier overrides (highest priority, keyed by "Section.PARAM").
RELOAD_TIER_OVERRIDES = {
    # The application camera owner retains its transport across tracker swaps.
    # Dashboard and native clients must request a process restart for its settings.
    'GimbalTracker.ENABLED': 'system_restart',
    'GimbalTracker.CONTROL_ENABLED': 'system_restart',
    'GimbalTracker.PROVIDER': 'system_restart',
    # Mount geometry is cached by both followers. Recreate the process before
    # admitting aircraft commands after an installation change.
    'GimbalTracker.MOUNT_TYPE': 'system_restart',
    'GimbalTracker.GEOMETRY_OVERRIDE': 'system_restart',
    'GimbalTracker.HOME_AFTER_TRANSITION': 'system_restart',
    'GimbalTracker.UDP_HOST': 'system_restart',
    'GimbalTracker.UDP_PORT': 'system_restart',
    'GimbalTracker.LISTEN_PORT': 'system_restart',
    'GimbalTracker.CONNECTION_TIMEOUT': 'system_restart',
    'GimbalTracker.TRACKING_STATUS_TIMEOUT': 'system_restart',
    'GimbalTracker.GUIDANCE': 'follower_restart',
    'GimbalTracker.GUIDANCE.POLICY': 'follower_restart',
    'GimbalTracker.GUIDANCE.VERTICAL_ENTER_HORIZONTAL_NORM': 'follower_restart',
    'GimbalTracker.GUIDANCE.VERTICAL_EXIT_HORIZONTAL_NORM': 'follower_restart',
    'GimbalTracker.GUIDANCE.REARWARD_ENTRY_BEARING_DEG': 'follower_restart',
    'GimbalTracker.GUIDANCE.FORWARD_REENTRY_BEARING_DEG': 'follower_restart',
    'GimbalTracker.GUIDANCE.TRANSITION_DWELL_MS': 'follower_restart',
    'GimbalTracker.GUIDANCE.REARWARD_GRACE_MS': 'follower_restart',
    'Setpoint.SETPOINT_PUBLISH_RATE_S': 'follower_restart',
    'Setpoint.OFFBOARD_COMMAND_RATE_HZ': 'follower_restart',
    'Setpoint.OFFBOARD_COMMAND_TTL_S': 'follower_restart',
    'Setpoint.OFFBOARD_COMMAND_FAILURE_THRESHOLD': 'follower_restart',
    'Setpoint.OFFBOARD_PUBLISH_TIMEOUT_S': 'follower_restart',
    # SmartTracker model/GPU params require system restart when edited through
    # the generic settings API. The model-selection API owns its narrower,
    # validated live/standby transition.
    'SmartTracker.SMART_TRACKER_USE_GPU': 'system_restart',
    'SmartTracker.SMART_TRACKER_GPU_MODEL_PATH': 'system_restart',
    'SmartTracker.SMART_TRACKER_CPU_MODEL_PATH': 'system_restart',
    'SmartTracker.SMART_TRACKER_MODEL_MAX_BYTES': 'system_restart',
    'SmartTracker.SMART_TRACKER_MODEL_TRUST_POLICY': 'system_restart',
    'SmartTracker.SMART_TRACKER_NCNN_EXPORT_TIMEOUT_SECONDS': 'system_restart',
    'SmartTracker.SMART_TRACKER_MODEL_TASK_POLICY': 'system_restart',
    # SmartTracker display settings can change immediately
    'SmartTracker.SMART_TRACKER_LABEL_PLATE_OPACITY': 'immediate',
    'GStreamer.GSTREAMER_INCLUDE_OSD': 'immediate',
}


def infer_type(value: Any) -> Tuple[str, Dict]:
    """Infer parameter type and constraints from value."""
    constraints = {}

    if isinstance(value, bool):
        return 'boolean', constraints
    elif isinstance(value, int):
        # Determine reasonable constraints based on default value
        if value >= 0:
            constraints['min'] = 0
        # Smarter max inference: avoid blanket max=100 for small defaults
        if value <= 1:
            # Default 0 or 1 — we can't infer intent, use generous range
            constraints['max'] = 10000
        elif value <= 10:
            constraints['max'] = max(value * 20, 100)
        elif value <= 100:
            constraints['max'] = max(value * 5, 1000)
        elif value <= 1000:
            constraints['max'] = 10000
        else:
            constraints['max'] = 1000000
        return 'integer', constraints
    elif isinstance(value, float):
        if 0 <= value <= 1:
            constraints['min'] = 0.0
            constraints['max'] = 1.0
            constraints['step'] = 0.01
        elif 0 <= value <= 100:
            constraints['min'] = 0.0
            constraints['max'] = 100.0
            constraints['step'] = 0.1
        else:
            constraints['min'] = -10000.0
            constraints['max'] = 10000.0
            constraints['step'] = 0.1
        return 'float', constraints
    elif isinstance(value, str):
        return 'string', constraints
    elif isinstance(value, list):
        if value and all(isinstance(x, (int, float)) for x in value):
            constraints['item_type'] = 'number'
            constraints['min_items'] = 0
            constraints['max_items'] = 20
        elif value and all(isinstance(x, str) for x in value):
            constraints['item_type'] = 'string'
        return 'array', constraints
    elif isinstance(value, dict):
        return 'object', constraints
    elif value is None:
        return 'string', {'nullable': True}

    return 'any', constraints


def get_reload_tier(full_path: str) -> str:
    """Determine reload tier for a parameter.

    Resolution order:
    1. Parameter-level override (RELOAD_TIER_OVERRIDES)
    2. Section-level default (SECTION_RELOAD_TIERS)
    3. Safe fallback: 'system_restart'
    """
    if full_path in RELOAD_TIER_OVERRIDES:
        return RELOAD_TIER_OVERRIDES[full_path]
    if full_path.startswith('GimbalTracker.GEOMETRY_OVERRIDE.'):
        return RELOAD_TIER_OVERRIDES['GimbalTracker.GEOMETRY_OVERRIDE']

    section = full_path.split('.')[0] if '.' in full_path else full_path
    return SECTION_RELOAD_TIERS.get(section, 'system_restart')


def extract_unit(description: str) -> Optional[str]:
    """Extract unit from description if present.

    Pattern 1: trailing parenthetical e.g. (m/s), (degrees) — validated to look like a real unit.
    Pattern 2: well-known unit keywords anywhere in the description.

    False positive guard: parenthetical must be short (≤15 chars), contain no '=' sign,
    and start with a letter/°/%. This prevents extracting phrases like '(lower = less CPU)'.
    """
    unit_map = {
        'pixels': 'px',
        'degrees': 'deg',
        'seconds': 's',
        'sec': 's',
        'milliseconds': 'ms',
    }

    # Pattern 1: trailing parenthetical like (m/s), (degrees), (px)
    trail_match = re.search(r'\(([^)]+)\)\s*$', description, re.IGNORECASE)
    if trail_match:
        candidate = trail_match.group(1).strip()
        # Validate: real units are short, have no '=' sign, and use unit-like chars only
        if (len(candidate) <= 15
                and '=' not in candidate
                and re.match(r'^[a-zA-Z°/%²³][a-zA-Z0-9°/%²³·/\- ]{0,14}$', candidate)):
            unit = candidate.lower()
            return unit_map.get(unit, unit)

    # Pattern 2: well-known unit keyword in description (fallback)
    well_known = r'\b(m/s|m/s²|m|ms|px|pixels|fps|Hz|degrees|deg|deg/s|rad|rad/s|seconds|sec|s|%)\b'
    match = re.search(well_known, description, re.IGNORECASE)
    if match:
        unit = match.group(1).lower()
        return unit_map.get(unit, unit)

    return None


def extract_options(description: str) -> Tuple[Optional[List[Dict]], str]:
    """Extract options from various patterns in description.

    Supported patterns:
    - "Options: val1, val2, val3" - comma separated
    - "Options: val1 | val2 | val3" - pipe separated
    - "Allowed: val1, val2, val3" - "Allowed:" prefix (same as Options:)
    - "Options: val1 (description), val2 (fast)" - with parenthetical descriptions
    - "val1 or val2 or val3" - or-separated values
    - '"val1" (desc) or "val2" (desc)' - quoted with or-separator
    - "val1, val2, val3" - trailing comma-separated values (implicit options)
    - '"val1", "val2"' - quoted values

    Returns:
        Tuple of (options_list, cleaned_description)
        options_list: List of {'value': str, 'label': str} or None
        cleaned_description: Description with Options line removed
    """
    if not description:
        return None, description

    options = []
    cleaned = description

    # Unified prefix pattern: recognize both "Options:" and "Allowed:" identically
    PREFIX = r'(?:Options|Allowed)'

    # Pattern 1: "Options:/Allowed: ..." with pipe separator
    pipe_value = r'["\']?[A-Za-z0-9_]+["\']?'
    pipe_match = re.search(
        PREFIX + rf':\s*({pipe_value}(?:\s*\|\s*{pipe_value})+)',
        description,
        re.IGNORECASE,
    )
    if pipe_match:
        options_str = pipe_match.group(1).strip()
        for opt in options_str.split('|'):
            opt = opt.strip().strip('"\'')
            if opt and re.match(r'^[a-zA-Z0-9_]+$', opt):
                options.append({'value': opt, 'label': opt})
        if options:
            # Clean the Options:/Allowed: ... part from description
            cleaned = (
                description[:pipe_match.start()]
                + description[pipe_match.end():]
            )
            cleaned = re.sub(r'\s+', ' ', cleaned).strip()
            cleaned = re.sub(r'^[\s:;,.\-\u2013\u2014]+', '', cleaned).strip()
            if not cleaned or cleaned in [':', '.', '-']:
                cleaned = ''
            return options, cleaned

    # Pattern 1b: Bare pipe-separated options without "Options:" prefix
    # e.g., "sideslip | coordinated_turn"
    bare_pipe_match = re.fullmatch(
        r'["\']?[A-Za-z0-9_]+["\']?(?:\s*\|\s*["\']?[A-Za-z0-9_]+["\']?)+',
        description.strip()
    )
    if bare_pipe_match:
        options_str = bare_pipe_match.group(0).strip()
        for opt in options_str.split('|'):
            opt = opt.strip().strip('"\'')
            if opt and re.match(r'^[a-zA-Z0-9_]+$', opt):
                options.append({'value': opt, 'label': opt})
        if options:
            return options, ''

    # Pattern 2: "Options:/Allowed: val1 (desc), val2 (desc), ..." with parenthetical descriptions
    # Capture everything after prefix that may include parens
    paren_match = re.search(PREFIX + r':\s*([A-Za-z0-9_]+\s*\([^)]+\)(?:\s*,\s*[A-Za-z0-9_]+(?:\s*\([^)]*\))?)+)', description, re.IGNORECASE)
    if paren_match:
        options_str = paren_match.group(1).strip()
        # Extract option names and optional parenthetical descriptions.
        for opt_match in re.finditer(r'([A-Za-z0-9_]+)(?:\s*\(([^)]*)\))?', options_str):
            opt = opt_match.group(1).strip()
            opt_desc = opt_match.group(2).strip() if opt_match.group(2) else None
            if opt:
                opt_entry = {'value': opt, 'label': opt}
                if opt_desc:
                    opt_entry['description'] = opt_desc
                options.append(opt_entry)
        if options:
            cleaned = re.sub(r'\s*(?:Options|Allowed):\s*[A-Za-z0-9_]+\s*\([^)]+\)(?:\s*,\s*[A-Za-z0-9_]+(?:\s*\([^)]*\))?)+', '', description, flags=re.IGNORECASE)
            cleaned = re.sub(r'\s+', ' ', cleaned).strip()
            if not cleaned or cleaned in [':', '.', '-']:
                cleaned = ''
            return options, cleaned

    # Pattern 3: "Options:/Allowed: val1, val2, val3" simple comma separated
    # Also handle quoted values like "HORIZONTAL", "VERTICAL" and numeric values like 0, 90, 180
    simple_match = re.search(PREFIX + r':\s*(["\']?[A-Za-z0-9_]+["\']?(?:\s*,\s*["\']?[A-Za-z0-9_]+["\']?)+)', description, re.IGNORECASE)
    if simple_match:
        options_str = simple_match.group(1).strip()
        for opt in options_str.split(','):
            opt = opt.strip().strip('"\'')
            if opt and re.match(r'^[a-zA-Z0-9_]+$', opt):
                options.append({'value': opt, 'label': opt})
        if options:
            cleaned = re.sub(r'\s*(?:Options|Allowed):\s*["\']?[A-Za-z0-9_]+["\']?(?:\s*,\s*["\']?[A-Za-z0-9_]+["\']?)+', '', description, flags=re.IGNORECASE)
            # Also clean up Deprecated patterns
            cleaned = re.sub(r'\s*Deprecated\s*\([^)]*\)\s*:\s*[a-zA-Z0-9_,\s]+', '', cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r'\s+', ' ', cleaned).strip()
            if not cleaned or cleaned in [':', '.', '-']:
                cleaned = ''
            return options, cleaned

    # Pattern 3b: "or"-separated values (e.g., "MANUAL or AUTO", "center or top or bottom")
    # Also handles: "val1" (desc) or "val2" (desc)
    or_match = re.findall(r'["\']?([A-Za-z0-9_]+)["\']?(?:\s*\([^)]*\))?\s+or\s+', description, re.IGNORECASE)
    if or_match:
        # Get all values including the last one after the final "or"
        # Re-parse to get all values correctly
        or_parts = re.split(r'\s+or\s+', description.strip(), flags=re.IGNORECASE)
        or_options = []
        for part in or_parts:
            # Extract the value: strip quotes and parenthetical descriptions
            val_match = re.match(r'["\']?([A-Za-z0-9_]+)["\']?', part.strip())
            if val_match:
                opt = val_match.group(1)
                if opt and re.match(r'^[a-zA-Z0-9_]+$', opt):
                    or_options.append({'value': opt, 'label': opt})
        if len(or_options) >= 2:
            return or_options, ''

    # Pattern 4: Trailing comma-separated uppercase values (implicit options, no "Options:" prefix)
    # e.g., "# DEBUG, INFO, WARNING, ERROR" at end of description
    trailing_match = re.search(r'([A-Z][A-Z0-9_]*(?:\s*,\s*[A-Z][A-Z0-9_]*){2,})\s*$', description)
    if trailing_match:
        options_str = trailing_match.group(1).strip()
        for opt in options_str.split(','):
            opt = opt.strip()
            if opt and re.match(r'^[A-Z][A-Z0-9_]*$', opt):
                options.append({'value': opt, 'label': opt})
        if options:
            cleaned = description[:trailing_match.start()].strip()
            if not cleaned or cleaned in [':', '.', '-']:
                cleaned = ''
            return options, cleaned

    # Pattern 5: Quoted values followed by dash-descriptions
    # e.g., "fast" - description "balanced" - description "quality" - description
    # Common in performance mode configs
    quoted_matches = re.findall(r'"([a-zA-Z0-9_]+)"\s*-\s*', description)
    if len(quoted_matches) >= 2:  # At least 2 options to be considered a valid option set
        for opt in quoted_matches:
            if opt and re.match(r'^[a-zA-Z0-9_]+$', opt):
                options.append({'value': opt, 'label': opt})
        if options:
            # Keep description but note options are extracted
            return options, description

    return None, description


def _extract_comment_text(ca_item) -> str:
    """Extract inline (EOL) comment string from a ruamel.yaml CommentToken list.

    ruamel.yaml stores comment tokens in a list: [pre_comment, key_comment, eol_comment, post_comment].
    Index 2 is the EOL comment — the inline comment on the same line as the value.
    We use only this token to avoid merging block/pre-comments with inline comments.
    """
    if ca_item is None:
        return ''
    if isinstance(ca_item, list) and len(ca_item) > 2:
        token = ca_item[2]
        if token is not None and hasattr(token, 'value'):
            return token.value.strip().lstrip('#').strip()
        return ''
    # Fallback for non-list (single token)
    if hasattr(ca_item, 'value'):
        return ca_item.value.strip().lstrip('#').strip()
    return ''


def _collect_comments(mapping: RuamelCommentedMap, prefix: str, result: Dict[str, str]) -> None:
    """Recursively collect inline comments from a ruamel.yaml CommentedMap.

    Stores comments keyed by their full dotted path (e.g., 'SmartTracker.CONFIDENCE_THRESHOLD').
    This matches the key format expected by process_params() in process_section().
    """
    if not isinstance(mapping, RuamelCommentedMap):
        return
    for key in mapping:
        full_key = f"{prefix}.{key}" if prefix else str(key)
        ca_item = mapping.ca.items.get(key)
        comment_text = _extract_comment_text(ca_item)
        if comment_text:
            result[full_key] = comment_text
        # Recurse into nested mappings
        sub = mapping[key]
        if isinstance(sub, RuamelCommentedMap):
            _collect_comments(sub, full_key, result)


def parse_config_with_comments(config_path: str) -> Tuple[Dict, Dict[str, str]]:
    """Parse config file and extract comments for descriptions.

    Uses ruamel.yaml to preserve comments natively (avoids fragile regex line scanning).
    ruamel.yaml attaches CommentToken objects directly to mapping nodes, so comment
    extraction is a simple recursive traversal — no look-ahead/look-behind needed.

    Returns:
        (config, comments) where:
        - config: plain Python dict (via yaml.safe_load for pure types)
        - comments: dict mapping 'Section.KEY' → comment string
    """
    # Load with ruamel.yaml to get comment-annotated mapping
    ryaml = RuamelYAML()
    ryaml.preserve_quotes = True
    with open(config_path, 'r', encoding='utf-8') as f:
        ruamel_data = ryaml.load(f)

    # Also load with PyYAML for plain Python types (avoids ruamel scalar subclasses)
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)

    # Collect comments recursively from the ruamel-annotated tree
    comments: Dict[str, str] = {}
    _collect_comments(ruamel_data, '', comments)

    return config, comments


def generate_parameter_schema(key: str, value: Any, description: str = '',
                               full_path: str = '') -> Dict:
    """Generate schema entry for a parameter.

    Args:
        key: Parameter name (e.g., 'FRAME_ROTATION_DEG')
        value: Default value from config
        description: Extracted description from comments
        full_path: Full dotted path (e.g., 'VideoSource.FRAME_ROTATION_DEG') for override lookup
    """
    param_type, constraints = infer_type(value)

    # Strip comment artifacts from description (e.g., trailing "# === Section ===" blocks)
    if description:
        description = re.split(r'\n\s*#', description)[0].strip()

    # Enum choices are meaningful for selectors, not continuous numeric controls.
    # Restrict prose inference so phrases such as "fixed-wing or VTOL" cannot
    # turn a float's unit/description into an invalid option list.
    if param_type in {'string', 'integer'}:
        options, cleaned_description = extract_options(description)
    else:
        options, cleaned_description = None, description

    lookup_key = full_path or key
    reload_tier = get_reload_tier(lookup_key)

    schema = {
        'type': param_type,
        'default': value,
        'description': cleaned_description or f'{key} parameter',
        'reload_tier': reload_tier,
        'reboot_required': reload_tier == 'system_restart',
    }

    # Add constraints
    schema.update(constraints)

    # Add options if found (for dropdown display)
    if options:
        schema['options'] = options
        # For integer options, derive min/max from option values
        if param_type == 'integer' and all(
            isinstance(o.get('value'), (int, str)) and str(o['value']).isdigit()
            for o in options
        ):
            int_vals = [int(o['value']) for o in options]
            schema['min'] = min(int_vals)
            schema['max'] = max(int_vals)

    # Extract unit from description
    unit = extract_unit(cleaned_description) if param_type in {'integer', 'float'} else None
    if unit:
        schema['unit'] = unit

    # Extract [N..M] recommended range from description (soft advisory, not a hard limit)
    # e.g., "JPEG quality [50..95]" → recommended_min=50, recommended_max=95
    range_match = re.search(r'\[(\d+\.?\d*)\s*\.{2,3}\s*(\d+\.?\d*)\]', description)
    if range_match:
        schema['recommended_min'] = float(range_match.group(1))
        schema['recommended_max'] = float(range_match.group(2))

    # Apply recommended ranges from RECOMMENDED_RANGES dict (overrides [N..M] if present)
    if lookup_key in RECOMMENDED_RANGES:
        schema.update(RECOMMENDED_RANGES[lookup_key])

    # Apply manual overrides (highest priority — overwrites auto-generated values)
    if lookup_key in SCHEMA_OVERRIDES:
        schema.update(SCHEMA_OVERRIDES[lookup_key])

    return schema


def process_section(section_name: str, section_data: Any, comments: Dict[str, str]) -> Dict:
    """Process a config section into schema format."""
    if not isinstance(section_data, dict):
        # Simple value at section level
        return generate_parameter_schema(section_name, section_data, comments.get(section_name, ''))

    # Get section metadata
    section_meta = SECTION_CATEGORIES.get(section_name, {
        'category': 'other',
        'display_name': section_name.replace('_', ' ').title(),
        'icon': 'settings'
    })

    section_schema = {
        'display_name': section_meta['display_name'],
        'category': section_meta['category'],
        'icon': section_meta.get('icon', 'settings'),
        'parameters': {},
        'additional_properties': False,
    }

    def process_object(key: str, value: Dict[str, Any], full_path: str) -> Dict:
        """Build a complete closed recursive contract for one object value."""
        desc = comments.get(full_path, comments.get(key, ''))
        object_schema = generate_parameter_schema(
            key,
            value,
            desc,
            full_path=full_path,
        )
        properties = {}
        for child_key, child_value in value.items():
            if not isinstance(child_key, str) or not child_key:
                raise ValueError(
                    f'Configuration object {full_path} has a non-string key'
                )
            child_path = f'{full_path}.{child_key}'
            child_desc = comments.get(
                child_path,
                comments.get(child_key, ''),
            )
            if isinstance(child_value, dict):
                properties[child_key] = process_object(
                    child_key,
                    child_value,
                    child_path,
                )
            else:
                properties[child_key] = generate_parameter_schema(
                    child_key,
                    child_value,
                    child_desc,
                    full_path=child_path,
                )

        object_schema['properties'] = properties
        object_schema.setdefault('required', list(value))
        object_schema.setdefault('additional_properties', False)
        return object_schema

    def process_params(data: Dict, prefix: str = '') -> Dict:
        """Recursively process parameters."""
        params = {}
        for key, value in data.items():
            full_key = f"{prefix}.{key}" if prefix else key
            desc = comments.get(full_key, comments.get(key, ''))

            if isinstance(value, dict):
                params[key] = process_object(key, value, full_key)
            else:
                params[key] = generate_parameter_schema(key, value, desc,
                                                         full_path=full_key)

        return params

    section_schema['parameters'] = process_params(section_data, section_name)

    return section_schema


def load_canonical_follower_names(repo_root: Path) -> List[str]:
    """Return the exact uppercase catalog of active follower profiles."""
    follower_names = []
    for profile_name in load_canonical_follower_profiles(repo_root):
        follower_names.append(profile_name.upper())
    if len(follower_names) != len(set(follower_names)):
        raise ValueError('Canonical follower profile names collide when uppercased')
    return follower_names


def _make_sparse_override_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Remove defaults and required keys while retaining a typed closed shape."""
    sparse = copy.deepcopy(schema)

    def strip(node: Dict[str, Any]) -> None:
        node.pop('default', None)
        if node.get('type') != 'object':
            return
        node['required'] = []
        node['additional_properties'] = False
        properties = node.get('properties', {})
        if not isinstance(properties, dict):
            raise ValueError('Object schemas must expose a properties mapping')
        for property_schema in properties.values():
            if not isinstance(property_schema, dict):
                raise ValueError('Object property schemas must be mappings')
            strip(property_schema)

    strip(sparse)
    return sparse


def apply_operational_follower_override_contract(
    schema: Dict[str, Any],
    config: Dict[str, Any],
    repo_root: Path,
) -> None:
    """Generate sparse operational overrides for every active profile."""
    follower_names = load_canonical_follower_names(repo_root)
    follower_parameters = schema['sections']['Follower']['parameters']
    general_schema = follower_parameters.get('General')
    if not isinstance(general_schema, dict):
        raise ValueError('Follower.General must expose a schema object')
    general_properties = general_schema.get('properties')
    if not isinstance(general_properties, dict) or not general_properties:
        raise ValueError('Follower.General must expose recursive property schemas')

    configured_overrides = config.get('Follower', {}).get(
        'FollowerOverrides',
        {},
    )
    if not isinstance(configured_overrides, dict):
        raise ValueError('Follower.FollowerOverrides defaults must be an object')
    unknown_defaults = sorted(set(configured_overrides) - set(follower_names))
    if unknown_defaults:
        raise ValueError(
            'Follower.FollowerOverrides contains unknown follower defaults: '
            + ', '.join(unknown_defaults)
        )

    sparse_properties = {
        name: _make_sparse_override_schema(property_schema)
        for name, property_schema in general_properties.items()
    }
    follower_properties = {}
    for follower_name in follower_names:
        follower_properties[follower_name] = {
            'type': 'object',
            'default': copy.deepcopy(
                configured_overrides.get(follower_name, {})
            ),
            'description': (
                f'Sparse operational overrides for {follower_name}; omitted '
                'values inherit the complete Follower.General contract'
            ),
            'reload_tier': 'follower_restart',
            'reboot_required': False,
            'properties': copy.deepcopy(sparse_properties),
            'required': [],
            'additional_properties': False,
        }

    follower_parameters['FollowerOverrides'] = {
        'type': 'object',
        'default': copy.deepcopy(configured_overrides),
        'description': (
            'Sparse operational overrides keyed by canonical uppercase '
            'follower profile name'
        ),
        'reload_tier': 'follower_restart',
        'reboot_required': False,
        'properties': follower_properties,
        'required': [],
        'additional_properties': False,
    }


def apply_continuity_follower_override_contract(
    schema: Dict[str, Any], config: Dict[str, Any], repo_root: Path,
) -> None:
    """Keep continuity overrides sparse and keyed by the canonical catalog."""
    parameters = schema['sections']['TargetContinuity']['parameters']
    overrides = config.get('TargetContinuity', {}).get('FollowerOverrides', {})
    names = load_canonical_follower_names(repo_root)
    if not isinstance(overrides, dict) or set(overrides) - set(names):
        raise ValueError('TargetContinuity.FollowerOverrides contains invalid follower defaults')
    properties = {
        key: _make_sparse_override_schema(value)
        for key, value in parameters.items() if key not in {'FollowerOverrides', 'PhaseOverrides'}
    }
    parameters['FollowerOverrides'] = {
        'type': 'object',
        'default': copy.deepcopy(overrides),
        'description': 'Sparse continuity policy overrides; omitted fields inherit TargetContinuity',
        'reload_tier': 'follower_restart',
        'reboot_required': False,
        'properties': {
            name: {
                'type': 'object',
                'default': copy.deepcopy(overrides.get(name, {})),
                'description': f'Continuity policy for {name}',
                'properties': copy.deepcopy(properties),
                'required': [],
                'additional_properties': False,
            } for name in names
        },
        'required': [],
        'additional_properties': False,
    }
    phases = config.get('TargetContinuity', {}).get('PhaseOverrides', {})
    phase_names = ('multicopter', 'fixed_wing')
    if not isinstance(phases, dict) or set(phases) - set(phase_names):
        raise ValueError('TargetContinuity.PhaseOverrides contains invalid phase defaults')
    parameters['PhaseOverrides'] = {
        'type': 'object', 'default': copy.deepcopy(phases),
        'description': 'Observed-phase overrides applied after global and follower values; transition keeps the existing loss deadline',
        'reload_tier': 'follower_restart', 'reboot_required': False,
        'properties': {
            name: {'type': 'object', 'default': copy.deepcopy(phases.get(name, {})),
                   'description': f'Target recovery policy for observed {name}',
                   'properties': copy.deepcopy(properties), 'required': [], 'additional_properties': False}
            for name in phase_names
        },
        'required': [], 'additional_properties': False,
    }


def apply_safety_follower_override_contract(
    schema: Dict[str, Any],
    config: Dict[str, Any],
    repo_root: Path,
) -> None:
    """Generate strict sparse safety overrides from canonical follower profiles."""
    follower_names = load_canonical_follower_names(repo_root)

    safety_parameters = schema['sections']['Safety']['parameters']
    global_schema = safety_parameters['GlobalLimits']
    global_properties = global_schema.get('properties', {})
    if not isinstance(global_properties, dict) or not global_properties:
        raise ValueError('Safety.GlobalLimits must expose strict property schemas')

    configured_overrides = config.get('Safety', {}).get('FollowerOverrides', {})
    if not isinstance(configured_overrides, dict):
        raise ValueError('Safety.FollowerOverrides defaults must be an object')
    unknown_defaults = sorted(set(configured_overrides) - set(follower_names))
    if unknown_defaults:
        raise ValueError(
            'Safety.FollowerOverrides contains unknown follower defaults: '
            + ', '.join(unknown_defaults)
        )

    follower_properties = {}
    for follower_name in follower_names:
        override_properties = copy.deepcopy(global_properties)
        for property_schema in override_properties.values():
            if isinstance(property_schema, dict):
                property_schema.pop('default', None)
        override_properties['MAX_ALTITUDE'].pop('nullable', None)
        override_properties['MAX_ALTITUDE'].pop('null_label', None)
        override_properties['MAX_ALTITUDE']['description'] = (
            'Optional finite ceiling that tightens the global envelope; omission inherits'
        )
        follower_properties[follower_name] = {
            'type': 'object',
            'default': copy.deepcopy(configured_overrides.get(follower_name, {})),
            'description': (
                f'Sparse tightening safety limits for {follower_name}; omitted '
                'limits inherit the hard Safety.GlobalLimits envelope'
            ),
            'reload_tier': 'follower_restart',
            'reboot_required': False,
            'properties': override_properties,
            'required': [],
            'additional_properties': False,
        }

    safety_parameters['FollowerOverrides'] = {
        'type': 'object',
        'default': copy.deepcopy(configured_overrides),
        'description': (
            'Sparse per-follower limits that may only tighten the hard global '
            'envelope, keyed by canonical uppercase follower profile name'
        ),
        'reload_tier': 'follower_restart',
        'reboot_required': False,
        'properties': follower_properties,
        'required': [],
        'additional_properties': False,
    }


def apply_smart_tracker_overlay_contract(schema: Dict[str, Any]) -> None:
    """Constrain SmartTracker BGR colors to exactly three numeric channels."""
    parameters = schema['sections']['SmartTracker']['parameters']
    parameters['SMART_TRACKER_SHOW_FPS']['description'] = (
        'Show SmartTracker processing FPS in the video overlay'
    )
    descriptions = {
        'SMART_TRACKER_ACTIVE_COLOR': 'Three-channel BGR active target color',
        'SMART_TRACKER_PASSIVE_COLOR': (
            'Three-channel BGR unselected detection color'
        ),
    }
    for name, description in descriptions.items():
        color_schema = parameters[name]
        color_schema.update({
            'description': description,
            'item_type': 'number',
            'min_items': 3,
            'max_items': 3,
        })


def generate_schema(config_path: str, output_path: str):
    """Generate schema file from config."""
    print(f"Reading config from: {config_path}")

    config, comments = parse_config_with_comments(config_path)
    repo_root = Path(__file__).resolve().parents[1]
    try:
        generated_from = str(Path(config_path).resolve().relative_to(repo_root))
    except ValueError:
        generated_from = str(Path(config_path))

    schema = {
        'schema_version': CONFIG_SCHEMA_VERSION,
        'meta': {
            'project': 'PixEagle',
            'generated_from': generated_from,
            'generated_at': None,
            'description': 'Auto-generated schema for PixEagle configuration',
            'extension_sections': {},
        },
        'categories': CATEGORIES,
        'sections': {}
    }

    # Process each section
    for section_name, section_data in config.items():
        if section_data is None:
            continue

        print(f"  Processing section: {section_name}")
        schema['sections'][section_name] = process_section(section_name, section_data, comments)

    apply_operational_follower_override_contract(schema, config, repo_root)
    apply_continuity_follower_override_contract(schema, config, repo_root)
    apply_safety_follower_override_contract(schema, config, repo_root)
    apply_smart_tracker_overlay_contract(schema)

    # Write schema
    print(f"\nWriting schema to: {output_path}")
    with open(output_path, 'w', encoding='utf-8') as f:
        yaml.dump(schema, f, default_flow_style=False, sort_keys=False, allow_unicode=True, width=120)

    # Count stats
    total_params = 0
    for section in schema['sections'].values():
        if 'parameters' in section:
            total_params += len(section['parameters'])

    print(f"\nSchema generated successfully!")
    print(f"   Sections: {len(schema['sections'])}")
    print(f"   Parameters: {total_params}")
    print(f"   Categories: {len(CATEGORIES)}")


if __name__ == '__main__':
    import sys

    # Determine paths
    script_dir = Path(__file__).parent
    project_root = script_dir.parent

    config_path = project_root / 'configs' / 'config_default.yaml'
    output_path = project_root / 'configs' / 'config_schema.yaml'

    # Allow overriding paths via arguments
    if len(sys.argv) > 1:
        config_path = Path(sys.argv[1])
    if len(sys.argv) > 2:
        output_path = Path(sys.argv[2])

    generate_schema(str(config_path), str(output_path))
