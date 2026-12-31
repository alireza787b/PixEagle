# Known Issues and TODO

This file tracks verified, user-facing issues that are not fully solved yet.

## Open Items

### Windows browser playback and simulator capture

If Auto stays blank after login, select WebSocket. A headless Edge test
showed no video in Auto during a short check. WebSocket displayed frames.
[Simulator capture](WINDOWS_SITL_XPLANE.md) stopped when Remote Desktop
disconnected. Reconnect and turn **Simulator** back on in X-Plane Stream.
PixEagle recovered without a restart once the same local link was live.

### QGroundControl monitor timing

In one [parked ALIA session](XPLANE_PX4.md#qgroundcontrol-on-the-simulator-host),
QGroundControl 5.1.5 logged a 10.959-second gap between attitude messages
during a Settings interaction, followed by a burst. The corresponding
PX4 boot timestamps were 29 ms apart. A second gap lasted 1.978 seconds.
The cause is unresolved. A separate 67-second run with Settings closed
had a maximum attitude gap of 198 ms. Longer tests with independent
receive timestamps are still needed to check continuous updates.

### 1) OSD still too heavy on Jetson Nano in some real-time cases
- **Status**: Open
- **Observed**: Video becomes noticeably choppy when OSD is enabled, while OSD off is smooth.
- **Scope**: Jetson Nano / low-power ARM, especially with `professional` preset and active telemetry overlays.
- **Current Mitigation**:
  - Use `OSD_PERFORMANCE_MODE: fast` when smoothness is priority.
  - Reduce `OSD_DYNAMIC_FPS` (for example `4-6`).
  - Keep `OSD_TARGET_LAYER_RESOLUTION: stream`.
- **TODO (next iteration)**:
  - Add per-element OSD cost profiling (which element costs how much).
  - Split high-cost dynamic OSD elements into lower-frequency buckets.
  - Add optional lightweight preset for production low-power deployments.

### 2) Media route health is process-local, not end-to-end proof
- **Status**: Open follow-up after PXE-0068
- **Observed**: `GET /api/v1/streams/media-health` now reports process-local
  MJPEG, backend media WebSocket, WebRTC signaling, GStreamer, frame-publisher,
  and quality-engine state. It does not prove that a remote browser, QGC, GCS,
  or WebRTC peer received usable video.
- **Scope**: Service/operator UX and remote validation evidence.
- **TODO (next iteration)**:
  - Add authenticated remote client handshake/evidence tests when QGC/browser
    remote media support is promoted.
  - Keep telemetry socket and backend media WebSocket labels separate in status
    output, docs, and troubleshooting.
  - Keep dashboard/service media-health consumers process-local in wording until
    remote receipt evidence exists.

### 3) Higher detection model load can trigger board instability on constrained setups
- **Status**: Open (environment + workload risk)
- **Observed**: Under heavier models (for example `yolo26s`) some runs may trigger abrupt reboot/reset on constrained power/thermal setups.
- **Scope**: Jetson deployment stability under peak load.
- **Current Mitigation**:
  - Start with `yolo26n`, then scale up.
  - Verify stable PSU and cooling before higher model profiles.
- **TODO (next iteration)**:
  - Add stress-test script that checks thermal/power headroom before enabling heavier models by default.
  - Add clearer runtime warning in UI when moving to heavier model families.
