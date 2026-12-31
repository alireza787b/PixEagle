# PixEagle: Computer Vision Tracking for PX4 Drones

**Open-source visual tracking, AI object detection, and target-following
software for PX4 drones and UAV companion computers.**

[![Tests](https://github.com/alireza787b/PixEagle/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/alireza787b/PixEagle/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/alireza787b/PixEagle?sort=semver)](https://github.com/alireza787b/PixEagle/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Linux](https://img.shields.io/badge/Linux-x86__64%20%7C%20ARM64-3DA639.svg)](docs/INSTALLATION.md)
[![Windows](https://img.shields.io/badge/Windows%2011-Core%20preview-6B7280.svg)](docs/WINDOWS_SETUP.md)

PixEagle connects camera input to target state, follower command intent,
operator telemetry, and guarded PX4 integration. Its modular Python and React
stack combines OpenCV, YOLO, MAVSDK, MAVLink, FastAPI, and browser video
streaming for education, research, companion-computer prototyping, and custom
UAV vision projects.

**[Watch](#watch-pixeagle)** | **[Quick start](#quick-start)** |
**[Explore capabilities](#what-pixeagle-provides)** |
**[Read the docs](docs/README.md)** | **[Collaborate](#collaborate)**

## Watch PixEagle

[![PixEagle computer vision drone tracking demo](https://img.youtube.com/vi/vJn27WEXQJw/maxresdefault.jpg)](https://www.youtube.com/watch?v=vJn27WEXQJw)

[Watch the PixEagle playlist](https://www.youtube.com/playlist?list=PLVZvZdBQdm_4oain9--ClKioiZrq64-Ky)
or see the
[PX4 and MAVLink routing tutorial](https://www.youtube.com/watch?v=_QEWpoy6HSo).
A new PixEagle v7 walkthrough is planned; the repository documentation remains
the source of truth for current setup and safety behavior.

## Coming Soon: Native GCS Support

Select targets from live video, control following, and adjust session speed
inside QGroundControl. Native GCS compatibility is in development; the preview
below shows the custom interface during a **Gazebo SITL** tailsitter flight.

![PixEagle GCS development preview during a Gazebo SITL tailsitter flight](docs/assets/training/pixeagle-qgc-gazebo-sitl.png)

Explore the [simulator workflow](docs/followers/05-development/ubuntu-training-platform.md)
and [gimbal-vector guidance](docs/followers/02-reference/gm-velocity-vector.md).
The preview shows simulated flight, not a released hardware integration.

## Quick Start

| I want to… | Start here |
| --- | --- |
| Try tracking on Linux or prepare for PX4 simulation | [Linux or Ubuntu on Windows](#linux) |
| Try video tracking in Windows PowerShell | [Windows 11 Core preview](docs/WINDOWS_SETUP.md) |
| Run a simulator | [PX4 software-in-the-loop (SITL)](docs/drone-interface/04-infrastructure/sitl-setup.md) or [X-Plane 12 and ALIA lab](docs/WINDOWS_SITL_XPLANE.md) |

### Linux

Use a Debian-family Linux terminal (x86_64 or ARM64). On Windows, open
[Ubuntu in WSL 2](docs/INSTALLATION.md#ubuntu-on-windows) and run the same steps there.

1. **Install once.** This downloads the current `main` branch for a local lab.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.sh | bash
   ```

2. Choose **Core**. Allow required packages. Skip optional builds, services and
   startup extras. Accept the browser demo, type `l` (lowercase L) for this
   computer only and choose a private login.
3. Open the printed address, usually [127.0.0.1:3040](http://127.0.0.1:3040).
   Sign in and draw a box around a moving object. The first run uses a looping
   video with flight commands blocked. No aircraft is needed.

<details>
<summary>Show the installer choices for Core and local access</summary>

![Ubuntu setup excerpts with Core and lowercase L for local access highlighted](docs/assets/training/bootstrap.png)

</details>

<details>
<summary>Show the first dashboard and where to select WebSocket and CSRT</summary>

![Bundled clip with arrows to Protocol, Following off, Command blocked and the CSRT tracker](docs/assets/training/first-dashboard.png)

The clip already contains a tracking box. Check **Tracking** above the player
to see whether your own selection is active.

</details>

**Next time**, open a terminal and run `cd ~/PixEagle`. Pick one action.

| Action | Command |
| --- | --- |
| Start the local lab | `make quick-browser-demo LAN_HOST=127.0.0.1` |
| Check or stop it | `make status` or `make stop` |
| Repair the current version | `make repair` |
| Update a clean branch and repair dependencies | `make update` |

Stop before maintenance. Start again afterward. Updates preserve your account
and configured video source. See the [Installation Guide](docs/INSTALLATION.md)
for services, Raspberry Pi, Full AI and production guidance.

### Windows 11

Use the [Experimental Core local preview](docs/WINDOWS_SETUP.md#install-the-preview) for video.
For the [parked ALIA lab](docs/WINDOWS_SITL_XPLANE.md), start with the listed preview versions.
Linux is the maintained deployment platform. For PX4 use Ubuntu in WSL 2.
Run only one PixEagle dashboard at a time.

For a standalone camera or MDS companion, see [camera-only setup](docs/setup/setup-profiles.md#camera-only-operation).

## What PixEagle Provides

| Area | Current software surface |
|------|--------------------------|
| **Video input** | Files, USB/CSI cameras, RTSP, HTTP, UDP, and custom GStreamer pipelines |
| **Tracking** | OpenCV CSRT/KCF/VitTrack/DaSiamRPN, SparseFlow, optional dlib, AI-assisted SmartTracker, and external gimbal tracking |
| **AI detection** | Registered local YOLO detect/OBB models with runtime and accelerator checks |
| **Guidance** | Multicopter, fixed-wing, and gimbal follower profiles that produce typed command intents |
| **PX4 integration** | Telemetry and guarded Offboard publication paths through MAVSDK, MAVLink, and MAVLink2REST |
| **Operator console** | Live video, OSD, tracking/following state, settings, users, models, diagnostics, and logs |
| **Streaming** | Browser HTTP JPEG, WebSocket JPEG, and WebRTC, plus optional H.264/RTP/UDP GStreamer output |
| **Engineering** | Schema-driven configuration, typed REST APIs, component factories, and automated contract tests |

Hardware, network, model, and flight behavior still require validation on the
exact target system. A listed integration surface is not a claim that every
device or operating condition has been qualified.

## Advanced integration: MDS camera companion

PixEagle also works as an opt-in camera and local-vision service alongside MDS. A robot or smart-home host can use camera-only mode without PX4 or a Pixhawk. Core keeps video and local tracking available. Full adds AI detection after model setup. When MDS is installed on the same companion, Fleet Ops pairs the camera and Overview prefers adaptive WebRTC with secure JPEG fallback.

![PixEagle and MDS camera integration walkthrough](docs/integration/pix-mds-camera/walkthrough.gif)

[Open the step-by-step guide](docs/integration/pix-mds-camera/README.md) · [Download the MP4 demo source](docs/integration/pix-mds-camera/h1.mp4)

## How It Works

```text
camera or stream
  -> frame preprocessing
  -> detector / tracker
  -> normalized target state
  -> follower command intent
  -> readiness and safety gates
  -> local command preview OR reviewed PX4 / gimbal publisher
```

Only the configured live path can reach a control publisher. Recorded-video
replay and the beginner lab remain separate command-preview workflows.

## Documentation

| Goal | Start here |
|------|------------|
| Install, update, or troubleshoot | [Installation](docs/INSTALLATION.md), [Dashboard updates](docs/setup/dashboard-updates.md), [Setup Profiles](docs/setup/setup-profiles.md), [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Configure cameras, streaming, and AI | [Video System](docs/video/README.md), [Tracker System](docs/trackers/README.md), [Model Catalog](docs/MODEL_CATALOG.md), [AI Accelerators](docs/AI_ACCELERATOR_SUPPORT.md) |
| Connect PX4 or develop followers | [Drone Interface](docs/drone-interface/README.md), [Follower System](docs/followers/README.md), [Safety](docs/followers/06-safety/README.md), [Command Preview](docs/drone-interface/06-development/follower-command-preview.md) |
| Deploy or secure a system | [Service Management](docs/SERVICE_MANAGEMENT.md), [Production Remote Runbook](docs/setup/production-remote-reverse-proxy.md), [Binary Download Policy](docs/setup/binary-download-policy.md), [Pi SD backup and desktop cloner](docs/setup/sd-card-backup.md) |
| Extend PixEagle | [Full Documentation](docs/README.md), [Core App and API](docs/core-app/README.md), [Configuration](docs/CONFIGURATION.md), [Architecture](docs/architecture/pixeagle-modernization-blueprint.md), [Agent Guide](AGENTS.md) |

The standalone Raspberry Pi SD cloner has its own Linux, macOS and Windows
builds. CI builds review artifacts. The `sd-cloner-v*` tag workflow publishes
standalone release assets with checksums. [Pi SD backup guide](docs/setup/sd-card-backup.md#standalone-desktop-cloner)

See [Known Issues](docs/KNOWN_ISSUES.md) and the
[Changelog](CHANGELOG.md) before a new integration or deployment.

## Project Status And Safety

The release badge and [release notes](https://github.com/alireza787b/PixEagle/releases)
show the current local/demo software release. CI validates backend, dashboard,
schema, setup, and selected media contracts. These checks do not prove tracker
quality on a new camera, Raspberry Pi or Jetson performance, PX4 vehicle
response, SITL/HIL behavior, field safety, or regulatory compliance.

Reproducible tests, Raspberry Pi acceptance, and production handoffs should use
a reviewed exact commit as described in
[Exact-Commit Installation](docs/INSTALLATION.md#productionraspberry-pi-exact-commit-bootstrap).

PixEagle is not certified avionics. Real-vehicle use requires qualified
operators, independent safety review, verified failsafes and abort paths,
controlled test progression, and compliance with local law. Use is at your own
risk under the warranty and liability terms in the
[Apache License 2.0](LICENSE).

Reports from real cameras, Raspberry Pi or Jetson systems, PX4/Pixhawk,
simulation, and controlled hardware tests are valuable when they include exact
versions, configuration, commands, and sanitized logs.

## Collaborate

PixEagle welcomes focused engineering contributions and collaboration in
computer vision, aerial object detection, tracking, embedded acceleration,
PX4/MAVLink integration, operator interfaces, and reproducible validation.

- **Bug reports and feature proposals:**
  [GitHub Issues](https://github.com/alireza787b/PixEagle/issues)
- **Questions and technical discussion:**
  [GitHub Discussions](https://github.com/alireza787b/PixEagle/discussions)
- **Research, commercial integration, and custom development:**
  [p30planets@gmail.com](mailto:p30planets@gmail.com)
- **Maintainer:** [Alireza on LinkedIn](https://www.linkedin.com/in/alireza787b/)

PixEagle source code is available under the [Apache License 2.0](LICENSE).
Models, datasets, downloaded binaries, and other third-party artifacts may have
separate license terms.

See [Project use and release boundaries](docs/PROJECT-USE-AND-RELEASE.md) for
the public-project safety notice and the separate status of the unreleased
customized QGroundControl integration.
