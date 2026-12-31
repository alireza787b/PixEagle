# PixEagle Documentation

## Start here

1. Install PixEagle on [Linux](LINUX_SETUP.md), [Mac with Ubuntu](LINUX_SETUP.md#on-a-mac) or [Windows 11](WINDOWS_SETUP.md).
2. [Track your first object in the sample video](FIRST_TRACK.md).

[Windows setup help](WINDOWS_MAINTENANCE.md) · [Main README](../README.md) · [Changelog](../CHANGELOG.md)

## Simulation

- **X-Plane 12** · [Send the ALIA camera to PixEagle with X-Plane Stream](WINDOWS_SITL_XPLANE.md), then [add PX4 telemetry with PX4-XPlane and QGroundControl](XPLANE_PX4.md). [Versions and troubleshooting](XPLANE_REFERENCE.md)
- **Gazebo** · [Run the Ubuntu training session](followers/05-development/ubuntu-training-platform.md) or [connect the simulated camera](video/02-input-sources/gazebo-camera.md).

[Software-in-the-loop (SITL) validation](drone-interface/04-infrastructure/sitl-setup.md)

### QGroundControl preview

**Coming soon** · Select a target in the video directly inside QGroundControl.
This [development preview](assets/training/pixeagle-qgc-gazebo-sitl.png) uses a custom build in Gazebo.
The [public QGroundControl lab](XPLANE_PX4.md#qgroundcontrol-on-the-simulator-host) supports monitoring only.
[Release status](PROJECT-USE-AND-RELEASE.md#customized-qgroundcontrol-integration)

## Reference by topic

[Video and cameras](video/README.md) · [Simulation](#simulation) · [PX4 interface](drone-interface/README.md) · [Trackers](#tracker-system) · [Followers](#follower-system) · [Developer documentation](#developer-documentation)

## Setup and deployment

| Guide | Description |
|-------|-------------|
| [Installation Guide](INSTALLATION.md) | Advanced Linux options, [updates and repairs](INSTALLATION.md#running-pixeagle) |
| [Local Follower Test](drone-interface/06-development/follower-command-preview.md) | Included-video tracker/follower test with no PX4/MAVSDK publication |
| [Detection Model Catalog](MODEL_CATALOG.md) | Supported baselines and reviewed aerial, maritime, aircraft, and small-object candidates |
| [Model Setup](MODEL_SETUP.md) | Trusted local detect/OBB model setup and readiness proof |
| [AI Accelerator Support](AI_ACCELERATOR_SUPPORT.md) | CUDA, Jetson, Raspberry Pi/ARM, and CPU/NCNN selection and verification |
| [Dashboard software updates](setup/dashboard-updates.md) | Check for stable releases, preserve settings, and recover a previous installation |
| [Setup Profiles](setup/setup-profiles.md) | Local dev, QGC field video, lab browser, and guarded production reverse-proxy profiles |
| [PixEagle and MDS camera integration](integration/pix-mds-camera/README.md) | Opt-in camera-only operation, local tracking, MDS pairing, adaptive WebRTC, and MP4 walkthrough |
| [Production Remote Runbook](setup/production-remote-reverse-proxy.md) | Linux credentials, nginx/TLS boundary, firewall, evidence, and rollback |
| [Binary Download Policy](setup/binary-download-policy.md) | Pinned MAVSDK/MAVLink2REST assets, SHA-256 verification, overrides, and provenance |
| [Raspberry Pi SD-card backup](setup/sd-card-backup.md) | Verified private image, PiShrink compression, cloning, read-back checks and the standalone cross-platform cloner app |
| [Configuration Guide](CONFIGURATION.md) | All configuration options |
| [Config Sync](CONFIG_SYNC.md) | Versioned defaults reconciliation, exact retirements, preview/apply, and rollback |
| [Service Management](SERVICE_MANAGEMENT.md) | systemd + tmux production operations |
| [Troubleshooting](TROUBLESHOOTING.md) | Common issues and solutions |
| [Known Issues / TODO](KNOWN_ISSUES.md) | Verified open issues being tracked |

---

## Feature Guides

| Guide | Description |
|-------|-------------|
| [OSD Guide](OSD_GUIDE.md) | Aviation-grade OSD with presets and API control |
| [OpenCV GStreamer](OPENCV_GSTREAMER.md) | Building OpenCV with GStreamer support |
| [QGC Network JPEG Receiver Test](video/04-streaming/qgc-windows-receiver-test.md) | Receiver bench, Windows client media prerequisites and evidence boundaries |
| [Gimbal Simulator](gimbal_simulator.md) | Testing gimbal functionality |
| [Companion Runtime Contract](architecture/companion-runtime-contract.md) | Sidecar ownership, auth, profile, secret, version, and evidence boundaries |
| [API Exposure Boundary](apis/api-exposure-boundary.md) | Backend bind, CORS, route exposure, and production remote evidence boundary |
| [API Security Policy](apis/api-security-policy.md) | Default-deny route classification, scopes, CSRF, audit treatment, and enforcement roadmap |

---

## Tracker System

Comprehensive documentation for the object tracking system.

| Guide | Description |
|-------|-------------|
| [Tracker Overview](trackers/README.md) | Complete tracker system guide |
| [Architecture](trackers/01-architecture/README.md) | BaseTracker, factory, TrackerOutput |
| [Tracker Reference](trackers/02-reference/README.md) | CSRT, KCF, Sparse Flow, VitTrack, DaSiamRPN, dlib, Gimbal, SmartTracker |
| [AI Concepts](trackers/03-ai-concepts/README.md) | YOLO, ByteTrack, motion prediction |
| [Configuration](trackers/04-configuration/README.md) | Schema, parameters, tuning |
| [Development Guide](trackers/05-development/README.md) | Creating custom trackers |
| [Integration](trackers/06-integration/README.md) | Follower and external system integration |

---

## Follower System

Comprehensive documentation for the autonomous following system.

| Guide | Description |
|-------|-------------|
| [Follower Overview](followers/README.md) | Complete follower system guide |
| [Architecture](followers/01-architecture/README.md) | System design and components |
| [Follower Reference](followers/02-reference/README.md) | Active follower implementations |
| [GNC Concepts](followers/03-gnc-concepts/README.md) | PN, L1, TECS, PID algorithms |
| [Configuration](followers/04-configuration/README.md) | Parameters, schema, tuning |
| [Requested session speed](followers/04-configuration/session-speed.md) | Temporary 3D speed adjustment in Dashboard and QGC for compatible followers |
| [Development Guide](followers/05-development/README.md) | Creating new followers |
| [Safety System](followers/06-safety/README.md) | Safety limits and target continuity |
| [Integration](followers/07-integration/README.md) | Tracker and MAVLink integration |

---

## Developer Documentation

Internal development guides and technical references.

| Guide | Description |
|-------|-------------|
| [Schema Development Guide](developers/SCHEMA_DRIVEN_DEVELOPMENT_GUIDE.md) | Schema-driven development patterns |
| [Gimbal Vector Reference](followers/02-reference/gm-velocity-vector.md) | Current `gm_velocity_vector` follower |
| [Gimbal Chase Forward Speed](followers/03-gnc-concepts/gimbal-forward-speed.md) | Implemented modes and validation boundary |
| [3D Validation Report](developers/position_3d_validation_test_report.md) | Position 3D validation testing |

---

## Configuration Reference

Key configuration files:

- `configs/config_default.yaml` - Checked-in runtime default configuration
- `configs/config.yaml` - Optional local override configuration created only when needed
- `configs/config_schema.yaml` - Configuration schema definitions
- `dashboard/.env` - Dashboard environment variables

---

## Need Help?

- **Issues**: [GitHub Issues](https://github.com/alireza787b/PixEagle/issues)
- **Discussions**: [GitHub Discussions](https://github.com/alireza787b/PixEagle/discussions)
- [PixEagle on YouTube](../README.md#pixeagle-on-youtube) · Watch from day one or browse the full playlist.
