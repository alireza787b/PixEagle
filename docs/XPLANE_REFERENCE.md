# X-Plane troubleshooting and developer notes

[Documentation index](README.md) · [Windows camera guide](WINDOWS_SITL_XPLANE.md) · [PX4 simulator lab](XPLANE_PX4.md)

## Fix a picture

[Check the link in VLC](https://github.com/alireza787b/xplane-stream/blob/main/docs/quick-start.md#play-the-link-in-vlc).
Switch between Down and ALIA FPV while tracking is off. If VLC does not follow,
fix the simulator stream first.

| Symptom | Check |
| --- | --- |
| Video falls behind | Keep **Light** and **WebSocket**. Stop PixEagle, reapply the current profile, restart and switch camera views twice. Check again after 15 minutes. |
| Video stalled or no video frames | Stop tracking. The player can retain an old picture. Restart the publisher on the same link. Wait for the warning to clear and confirm a camera change. A source that keeps sending identical images can evade this check. |
| Picture freezes over Remote Desktop | Stop tracking. Follow [Remote Desktop recovery](https://github.com/alireza787b/xplane-stream/blob/main/docs/troubleshooting.md#remote-desktop-disconnected). |
| VLC works, dashboard blank | Choose WebSocket, check the copied link and restart PixEagle after the publisher. In Ubuntu also check the relay port and `py.exe -3 --version`. |
| Port 8554 busy | Stop the WSL relay, start Simulator on Windows, then restart the relay. |
| PX4 waiting | Confirm Connect to SITL, the simulator host and TCP 4560. Allow time for retries. One WSL run took 30 seconds. |
| No telemetry | Check one router on 14550, API on 8088, monitor on 15760 and the QGC TCP link. |

## Plugin downloads

Use the [Windows download table](WINDOWS_SITL_XPLANE.md#prepare-once).
If the Stream download opens a sign-in page, sign in to GitHub and open
[the tested build](https://github.com/alireza787b/xplane-stream/actions/runs/52875154744).
Under **Artifacts** choose `xplane-stream-windows_amd64.zip`. It contains a second ZIP.
If the download has expired, look for a [newer Windows release](https://github.com/alireza787b/xplane-stream/releases)
that includes the inactive-desktop fix. Developers can build the exact version below.

**No GitHub account?** For a local camera preview, [download beta.3 for Windows](https://github.com/alireza787b/xplane-stream/releases/download/v0.2.0-beta.3/xplane-stream-v0.2.0-beta.3-windows-x64.zip) and extract it once.
This older build can lag or repeat an old frame. Keep the desktop unlocked.
Use the tested build above for the full lab and Remote Desktop recovery.

Before changing plugins, close X-Plane and save copies of the old
`Resources/plugins/px4xplane` and `Resources/plugins/X-Plane Stream` folders
and `Output/preferences/X-Plane Stream.cfg` if present. Store them outside X-Plane.

<details>
<summary>Get and verify the Windows build from PowerShell</summary>

Use [GitHub CLI](https://cli.github.com/) with `gh auth login`. In a new
folder, download the build for commit `b6a4c9a`. Stop on any hash mismatch.

```powershell
cd $HOME
gh run download 52875154744 -R alireza787b/xplane-stream -n xplane-stream-windows_amd64.zip -D StreamReview
cd StreamReview
$zip = "xplane-stream-v0.2.0-dev-windows-x64.zip"
if ((Get-FileHash $zip).Hash -ne "A849BE756E98BBD73E7D939DAAEF2E9C89F26812592D3AEA97C691F9346E5720") { throw "Check the download" }
Expand-Archive $zip -DestinationPath .
$xp = Read-Host "X-Plane 12 folder"
$plugins = Join-Path $xp "Resources\plugins"
$target = Join-Path $plugins "X-Plane Stream"
if (!(Test-Path $plugins) -or (Test-Path $target)) { throw "Check the folder and move the old plugin first" }
Copy-Item "X-Plane Stream" $plugins -Recurse
foreach ($file in "win_x64\X-Plane Stream.xpl","bin\xplane-stream-capture.exe") {
    if ((Get-FileHash "X-Plane Stream\$file").Hash -ne (Get-FileHash "$target\$file").Hash) { throw "Check $file" }
    Write-Output "Verified $file"
}
```

Expect two **Verified** lines. After starting X-Plane, check `Log.txt`
for the loaded module. With Simulator streaming, check the running helper
with `Get-Process xplane-stream-capture | Select-Object Path`.

If the artifact expires, [build from source](https://github.com/alireza787b/xplane-stream/blob/b6a4c9a/docs/build.md)
at the exact commit below. Use the complete package instructions for your
platform. A local build has different hashes.

```bash
git clone https://github.com/alireza787b/xplane-stream.git StreamSource
cd StreamSource
git checkout --detach b6a4c9ac2d6958af1f246a2247d0357654bb6b27
```

</details>

## Verified versions and other platforms

| Component | Use | Scope |
| --- | --- | --- |
| [PixEagle #39](https://github.com/alireza787b/PixEagle/pull/39) | Experimental support on `main` | Windows 11 video or Ubuntu 22.04 on WSL 2 for SITL. 7.7.0 lacks these helpers. |
| X-Plane 12.4.4 | [PX4-XPlane 4.5.1](https://github.com/alireza787b/px4xplane/releases/tag/v4.5.1) plus the [camera preset](https://github.com/alireza787b/px4xplane/blob/master/docs/ALIA_XPLANE12_TEST.md#forward-camera) | [Launcher #30](https://github.com/alireza787b/px4xplane/pull/30) adds local routing. |
| [Stream #6](https://github.com/alireza787b/xplane-stream/pull/6) | Matching module and capture helper | [beta.3](https://github.com/alireza787b/xplane-stream/releases/tag/v0.2.0-beta.3) lacks the inactive-desktop guard. |
| QGroundControl | [Public 5.1.5](https://github.com/mavlink/qgroundcontrol/releases/tag/v5.1.5) | Passive TCP monitor only. Earlier screenshots used PixEagle-QGroundControl Daily. |

| Where X-Plane runs | What to use |
| --- | --- |
| Windows 11 | [Ubuntu in WSL 2](INSTALLATION.md#ubuntu-on-windows) for PixEagle and PX4. Run QGroundControl (QGC) on Windows. The [native preview](WINDOWS_SITL_XPLANE.md) supports video only. |
| Linux x86_64 with X11 | Run everything on one Ubuntu desktop. Skip the WSL relay and use loopback. Native Linux bootstrap was checked separately from this simulator. |
| macOS 13+ | Use the Intel or Apple Silicon Stream package. Allow Screen Recording. Check the camera in VLC. For PixEagle use a [Linux lab](INSTALLATION.md#choose-a-host-for-px4-simulation). A Mac and a Linux guest have separate loopback addresses. The combined VM route is unverified. |

The full run used Windows with WSL 2. On native Ubuntu, use the [Ubuntu commands](XPLANE_PX4.md#install-the-telemetry-tools)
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
