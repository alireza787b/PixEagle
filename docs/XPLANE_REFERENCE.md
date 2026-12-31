# X-Plane troubleshooting and developer notes

[Documentation index](README.md) · [Windows camera guide](WINDOWS_SITL_XPLANE.md) · [PX4 simulator lab](XPLANE_PX4.md)

## Fix a picture

[Check the link in VLC](https://github.com/alireza787b/xplane-stream/blob/v0.2.0-beta.4/docs/quick-start.md#play-the-link-in-vlc).
Switch between Down and ALIA FPV while tracking is off. If VLC does not follow,
fix the simulator stream first.

| Symptom | Check |
| --- | --- |
| Video falls behind | Keep **Light** and **WebSocket**. Stop PixEagle, reapply the current profile, restart and switch camera views twice. Check again after 15 minutes. |
| Video stalled or no video frames | Stop tracking. The player can retain an old picture. Restart the publisher on the same link. Wait for the warning to clear and confirm a camera change. A source that keeps sending identical images can evade this check. |
| Picture freezes over Remote Desktop | Stop tracking. Follow [Remote Desktop recovery](https://github.com/alireza787b/xplane-stream/blob/v0.2.0-beta.4/docs/troubleshooting.md#remote-desktop-disconnected). |
| VLC works, dashboard blank | Choose WebSocket, check the copied link and restart PixEagle after the publisher. In Ubuntu also check the relay port and `py.exe -3 --version`. |
| Port 8554 busy | Stop the WSL relay, start Simulator on Windows, then restart the relay. |
| PX4 waiting | Confirm Connect to SITL, the simulator host and TCP 4560. Allow time for retries. One WSL run took 30 seconds. |
| No telemetry | Check one router on 14550, API on 8088, monitor on 15760 and the QGC TCP link. |

## Plugin downloads

Close X-Plane. Move the old `px4xplane` and `X-Plane Stream` folders out of
`Resources/plugins` to a private backup folder outside X-Plane. Save a copy of
`Output/preferences/X-Plane Stream.cfg` if present. Leave other plugins alone.
Use the [Windows downloads](WINDOWS_SITL_XPLANE.md#prepare-once) and copy each complete folder.

<details>
<summary>Verify the ZIP files in PowerShell</summary>

Open PowerShell in the folder containing the two downloads.

```powershell
Get-FileHash .\px4xplane-windows-v4.6.0.zip
Get-FileHash .\xplane-stream-v0.2.0-beta.4-windows-x64.zip
```

Compare each SHA-256 with the digest beside that ZIP under **Assets** on the
release pages below. Stream also provides `SHA256SUMS`. Stop if a hash differs.

</details>

## Verified versions and other platforms

| Release | Role in this lab |
| --- | --- |
| [PixEagle 7.8.0](https://github.com/alireza787b/PixEagle/releases/tag/v7.8.0) | Native Windows video preview or Ubuntu on WSL 2 for PX4. |
| [PX4-XPlane 4.6.0](https://github.com/alireza787b/px4xplane/releases/tag/v4.6.0) | Includes ALIA FPV. The matching source tag provides the optional local router launcher. |
| [X-Plane Stream 0.2.0 beta 4](https://github.com/alireza787b/xplane-stream/releases/tag/v0.2.0-beta.4) | Local RTSP video with the Windows inactive-desktop check. |
| [QGroundControl 5.1.5](https://github.com/mavlink/qgroundcontrol/releases/tag/v5.1.5) | Passive TCP monitor only. Earlier screenshots used PixEagle-QGroundControl Daily. |

The parked test used X-Plane 12.4.4 on Windows 11 with Ubuntu 22.04 on WSL 2.
It used pre-release PixEagle and Stream builds, the new launcher and PX4-XPlane
4.5.1 with the same ALIA FPV preset. The packaged releases still need a live repeat.

| Where X-Plane runs | What to use |
| --- | --- |
| Windows 11 | [Ubuntu in WSL 2](INSTALLATION.md#ubuntu-on-windows) for PixEagle and PX4. Run QGroundControl (QGC) on Windows. The [native preview](WINDOWS_SITL_XPLANE.md) supports video only. |
| Linux x86_64 with X11 | Run everything on one Ubuntu desktop. Skip the WSL relay and use loopback. Native Linux bootstrap was checked separately from this simulator. |
| macOS 13+ | Use the Intel or Apple Silicon Stream package. Allow Screen Recording. Check the camera in VLC. For PixEagle use a [Linux lab](INSTALLATION.md#choose-a-host-for-px4-simulation). A Mac and a Linux guest have separate loopback addresses. The combined VM route is unverified. |

On native Ubuntu, use the [Ubuntu commands](XPLANE_PX4.md#install-the-telemetry-tools)
and skip the WSL relay. Verify X11 capture before adding telemetry. For macOS, validate
the camera first. No cross-host command or video route is assumed here.

## How the parts connect

```text
Host     ALIA window → X-Plane Stream ── RTSP/TCP ──┐
Ubuntu   PX4 ↔ X-Plane plugin (TCP 4560)            ↓
         PX4 → router → MAVLink2REST ──────────→ PixEagle
                 └→ read-only monitor                ↓
Viewer              QGroundControl               Browser
```

The router alone receives UDP 14550. It feeds MAVLink2REST on 14569
(local HTTP 8088) and the monitor on 12550. Only the monitor discards return traffic.
Keep the MAVSDK receiver on 14540 off. REST accepts commands locally.
See [QGC timing limits](KNOWN_ISSUES.md#qgroundcontrol-monitor-timing).

The lab uses `PX4-Autopilot-Me` on `px4xplane-airframes`, airframe 5020.
The launcher preserves the parameter store in the separate lab folder.
Record the revision it prints. To reuse an existing build without syncing,
add `--no-sync` before `--keep-params`. If Windows paths stall CMake, retry with
`export PATH="$PYTHONUSERBASE/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"`
in the PX4 tab before the `env` command.

The camera profile keeps the latest decoded frame. Reapply it after upgrading old
installs to enable `RTSP_LATEST_FRAME`. If the dashboard times out during a busy build,
check `make status` and the logs, stop PixEagle and set
`export PIXEAGLE_DASHBOARD_READY_RETRIES=420` in the same tab before retrying.

## Restore the previous setup

In the stopped Ubuntu checkout use `make repair` for dependencies or
`make update` for a clean branch. Record the old commit and privately back up
`configs` and `dashboard/.env` first. For rollback,
restore the saved config to `configs/config.yaml`. With X-Plane closed,
remove only the two lab plugins and restore their backups and preferences.
Close QGC and restore its settings backup, or remove the temporary link
and restore the automatic links you used before the lab. Keep aircraft files and PX4 parameters intact.

For native Windows, see [restore the sample](WINDOWS_MAINTENANCE.md#go-back-to-the-sample).

<details>
<summary>Example of CSRT tracking a synthetic RTSP test pattern on Windows</summary>

![PixEagle with active CSRT, Following off and commands blocked](assets/training/native-rtsp-tracking.png)

</details>

**Evidence limit.** PXE-0020 remains open. This manual lab uses a temporary
router. [Formal validation](drone-interface/04-infrastructure/sitl-setup.md)
requires MavlinkAnywhere route evidence on 9070, reviewed safety gates,
typed actions, operator abort, versions, logs, traces and a scenario manifest.
