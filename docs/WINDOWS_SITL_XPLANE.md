# X-Plane 12 and PX4 SITL with PixEagle

**Experimental, passive lab.** Get video working first. Keep the vehicle
disarmed, Following off and the circuit breaker on. Disconnect hardware
and radios. Use an isolated computer and network.

```text
Host     ALIA window → X-Plane Stream ── RTSP/TCP ──┐
Ubuntu   PX4 ↔ X-Plane plugin (TCP 4560)            ↓
         PX4 → router → MAVLink2REST ──────────→ PixEagle
                 └→ read-only monitor                ↓
Viewer              QGroundControl               Browser
```

![CSRT tracking an airport tug from the parked ALIA with commands blocked](assets/training/alia-fpv-tracking.png)

*Earlier parked run with Stream beta.3. Menu labels may differ.*

[First setup](#prepare-once) · [Camera](#start-the-camera) · [Telemetry](#add-passive-telemetry) · [Daily checklist](#next-session-and-shutdown)

## Versions for this lab

| Component | Use | Scope |
| --- | --- | --- |
| [PixEagle #39](https://github.com/alireza787b/PixEagle/pull/39) | Preview branch below | Windows 11 video or Ubuntu 22.04 on WSL 2 for SITL. 7.7.0 lacks these helpers. |
| X-Plane 12.4.4 | [PX4-XPlane 4.5.1](https://github.com/alireza787b/px4xplane/releases/tag/v4.5.1) plus the preset below | [Launcher #30](https://github.com/alireza787b/px4xplane/pull/30) adds local routing. |
| [Stream #6](https://github.com/alireza787b/xplane-stream/pull/6) | Matching module and capture helper | [beta.3](https://github.com/alireza787b/xplane-stream/releases/tag/v0.2.0-beta.3) lacks the inactive-desktop guard. |
| QGroundControl | [Public 5.1.5](https://github.com/mavlink/qgroundcontrol/releases/tag/v5.1.5) | Passive TCP monitor only. Earlier screenshots used PixEagle-QGroundControl Daily. |

## Choose your computer

| Where X-Plane runs | What to use |
| --- | --- |
| Windows 11 | [Ubuntu in WSL 2](INSTALLATION.md#ubuntu-on-windows) for PixEagle and PX4. Run QGroundControl (QGC) on Windows. The [native preview](#native-windows-video-only) supports video only. |
| Linux x86_64 with X11 | Run everything on one Ubuntu desktop. Skip the WSL relay and use loopback. Native Linux bootstrap was checked separately from this simulator. |
| macOS 13+ | Use the Intel or Apple Silicon Stream package. Allow Screen Recording. Check the camera in VLC. For PixEagle use a [Linux lab](INSTALLATION.md#choose-a-host-for-px4-simulation). A Mac and a Linux guest have separate loopback addresses. The combined VM route is unverified. |

Screenshots show Windows. Follow menu names if your layout differs. Only
Windows with WSL 2 was tested with the full stack. Examples assume
a new `~/PixEagle` folder. Substitute your folder, port and copied link.

## Prepare once

### PixEagle in Ubuntu

Use a normal account with Git, curl and sudo for prerequisites. Work in
your Linux home. Keep the standard aircraft role. Use the preview until
these helpers reach the [regular Linux installer](../README.md#linux).

```bash
cd ~
export PIXEAGLE_HOME="$HOME/PixEagle"
export PIXEAGLE_BRANCH=feat/windows-xplane-sitl-integration
curl -fsSL https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.sh | bash
cd "$PIXEAGLE_HOME"
git rev-parse HEAD
grep RTSP_LATEST_FRAME configs/config_default.yaml
```

Choose Core, local access and a private login. Check the commit against #39
and look for the latest-frame setting. If the demo is stopped, run
`make quick-browser-demo LAN_HOST=127.0.0.1`. Sign in at
[127.0.0.1:3040](http://127.0.0.1:3040), check the moving clip and run
`make stop`. Back up `configs/config.yaml` before switching sources.

### Plugins on the X-Plane computer

1. Close X-Plane. Move existing plugin folders and copy
   `Output/preferences/X-Plane Stream.cfg` outside the simulator for rollback.
   Extract **px4xplane** from 4.5.1 under `Resources/plugins`.
2. Download the [Stream #6 build](https://github.com/alireza787b/xplane-stream/actions/runs/52875154744)
   for your OS. Sign in to GitHub for **Artifacts**. Extract the outer download
   and the package inside. Install the entire **X-Plane Stream** folder under
   `Resources/plugins`. Keep one copy of each plugin.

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

**Camera preset** — In `Resources/plugins/px4xplane/64/config.ini` find `[Alia250]`. If **ALIA FPV** is missing, append this **once**
to its existing `cameraViews` line, including the separator.

```ini
; ALIA FPV|5.0|0.0|0.7|0.0|0.0|0.0|0.90|body
```

Body mode rotates the camera with the aircraft. This preset uses ALIA
Forward's 5 m forward, 0.7 m up and 0.90 zoom. The parked view was clear.
Lens calibration and in-flight behavior remain unverified.

## Start the camera

1. **X-Plane** — choose **New Flight**, BETA Technologies `ALIA-250.acf`
   and a parking spot (for example KPDX, gate A1). Verify the aircraft after loading.
   In **Plugins → PX4 X-Plane → Airframes** select **Alia 250** (look for the star). Under
   **Camera Views** select **ALIA FPV**. Check direction and horizon.
   Re-select after manually moving the view or reloading the aircraft.
2. **Plugins → X-Plane Stream → Open streams** — choose **Network → This
   computer only → Apply**. Select **Light**. Click **Off** on the
   **Simulator** row. Wait for **Streaming** and use **Link → Copy** on the
   **This computer** row. Close the panel so it stays out of the picture.
   [Open the copied link in VLC](https://github.com/alireza787b/xplane-stream/blob/main/docs/quick-start.md).
   Confirm a view change appears there before continuing.

<details>
<summary>Find the airframe and forward camera</summary>

![The star beside Alia 250 in the Airframes menu](assets/training/airframe.png)
![Camera Views with the fourth body preset selected](assets/training/camera.png)

</details>

<details>
<summary>Publish a local stream and copy its link</summary>

![Network, Light quality and the Simulator switch](assets/training/publish.png)
![This computer row and Copy button](assets/training/link.png)

</details>

**WSL NAT only** — install Python 3.11 or 3.12 with the launcher on Windows.
In a new Ubuntu tab check `py.exe -3 --version`. Match the port to your
link. Leave it open. Skip this if Windows loopback already works from
Ubuntu, as it can with mirrored networking.

```bash
cd ~/PixEagle
python3 scripts/sitl/xplane_video.py --port 8554
```

Start the Windows publisher **before** the WSL relay. Otherwise WSL
can reserve 8554 on Windows. The relay uses `py.exe` and needs no LAN stream.

<details>
<summary>Show the parked ALIA view before PX4 connects</summary>

![Forward camera view with the horizon, simulated tug and waiting message marked](assets/training/alia-forward-view.png)

The scenery depends on your parking spot. Compare the same landmark in
X-Plane and in the dashboard.

</details>

## Connect PixEagle

**Ubuntu** — with PixEagle stopped, enter the copied link once or whenever
it changes. Example link `rtsp://127.0.0.1:8554/display-1`.

```bash
cd ~/PixEagle
read -r -p 'Paste the local RTSP link and press Enter > ' url
.venv/bin/python scripts/setup/apply-setup-profile.py --profile xplane_stream --rtsp-url "$url"
```

The profile keeps only the newest decoded frame. After upgrading an
older lab, apply it again once to enable `RTSP_LATEST_FRAME`. Keep the
config backup. If the profile rejects the lab, review the local
login setup before continuing. For PX4, prepare the [telemetry tabs](#add-passive-telemetry)
before starting. The flags below skip both built-in bridges.

```bash
cd ~/PixEagle
export OPENCV_FFMPEG_CAPTURE_OPTIONS='rtsp_transport;tcp'
bash scripts/run.sh --no-attach -m -k
make status
```

On a busy computer the first build can time out. Check `make status` and
the logs. After stopping, retry with `export PIXEAGLE_DASHBOARD_READY_RETRIES=420`
in the same tab before starting again.

**Browser** — open [the dashboard](http://127.0.0.1:3040) and sign in.
The profile defaults to **WebSocket**. The selector can still say **Auto**.
Look for **Video: WebSocket** on the picture. If the picture stays blank,
select **WebSocket** under **Protocol**. Switch camera views, return to **ALIA FPV** and
confirm the dashboard follows both changes. With CSRT selected,
draw a box around a ground vehicle. Look for **Tracking active**, then
stop tracking. Leave Following off.

## Add passive telemetry

First verify video, then stop PixEagle. Keep the publisher and relay open.

**Once in Ubuntu** — prepare the [PX4 build tools](https://docs.px4.io/main/en/dev_setup/dev_env.html).
In the stopped checkout run `cd ~/PixEagle && make download-binaries`. Keep
the PX4-XPlane plugin on the simulator host. Its stock 4.5.1 launcher
lacks `--local-router`. For the [preview launcher](https://github.com/alireza787b/px4xplane/pull/30),
use a new folder in Ubuntu.

```bash
cd ~
git clone --branch feat/local-router-sitl --single-branch https://github.com/alireza787b/px4xplane.git px4xplane-review
cd ~/px4xplane-review
git rev-parse HEAD
bash setup/setup_px4_sitl.sh --help | grep -- --local-router
```

Check that the last command prints the option. Run the shell script here
with its adjacent `setup/launch_sitl.py`. Skip older global shortcuts. Run `command -v mavlink-routerd`.
If it prints a path you can use the installed router. Leave other routes
stopped. If you have no router, the steps below build a local copy.

<details>
<summary>Build mavlink-routerd without installing a background service</summary>

Use a new folder. The build needs Git, a C++ compiler, Meson, Ninja
and pkg-config. On Ubuntu, install any missing tools first.

```bash
sudo apt update
sudo apt install git build-essential meson ninja-build pkg-config
cd ~
git clone https://github.com/mavlink-router/mavlink-router.git pixeagle-lab-router
cd ~/pixeagle-lab-router
git checkout --detach 5e38c7a32391a1ba75cde05c61825257ad617411
git submodule update --init --recursive
meson setup build . -Dsystemdsystemunitdir="$PWD/unused"
meson compile -C build
```

In **Ubuntu tab 1**, run these two commands before each session.
The change to PATH lasts until you close that terminal.

```bash
export PATH="$HOME/pixeagle-lab-router/build/src:$PATH"
command -v mavlink-routerd
```

Look for the executable under `pixeagle-lab-router/build/src`.
This lab uses a temporary configuration and needs no system service.

</details>

**Ubuntu tab 1** — start the local router, telemetry API and read-only viewer
together. Wait for `Local route listening`. Use `--check` instead for a
prerequisite check that starts nothing.

```bash
cd ~/PixEagle
bash scripts/sitl/xplane_telemetry.sh --simulation-only
```

The router alone receives UDP 14550. It feeds MAVLink2REST on 14569
(local HTTP 8088) and the monitor on 12550. Keep the MAVSDK receiver on
14540 off. REST accepts commands locally, so use only a trusted, isolated host.

**Ubuntu tab 2** — use a new lab folder on the first run. The launcher
normally remembers a PX4 checkout and can update it on the next launch.
This command keeps a separate launcher home, build and parameter store.
Use a fresh tab. Keep user-installed Python packages visible to the
isolated launcher. Allow time for the first build. Skip the optional global
shortcut. Use the same lab folder on subsequent runs.

```bash
cd ~/px4xplane-review
lab="$HOME/pixeagle-alia-lab"
mkdir -p "$lab/home" "$lab/state"
export PYTHONUSERBASE="$(python3 -m site --user-base)"
export PATH="$PYTHONUSERBASE/bin:$PATH"
env -u PX4XPLANE_PX4_PATH -u PX4XPLANE_CHECKOUT_NAME \
  HOME="$lab/home" XDG_STATE_HOME="$lab/state" \
  bash setup/setup_px4_sitl.sh --maintained --airframe xplane_alia250 \
  --local-router --keep-params "$lab"
```

If CMake stalls on Windows paths in WSL, retry in this tab with
`export PATH="$PYTHONUSERBASE/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"`
before the `env` command.

Look for the lab's `PX4-Autopilot` folder, ID `5020` and local router
target `127.0.0.1:14550`. Record the printed PX4 revision. To reuse that
checkout without syncing it, add `--no-sync` before `--keep-params` on
later runs.

In WSL, confirm the detected Windows host each session. Compare with `ip route show default` on WSL NAT. On one Linux host use loopback. The maintained source is
`PX4-Autopilot-Me` on `px4xplane-airframes`. When PX4 waits for the simulator,
choose **Connect to SITL** in the plugin. In the PX4 console check
`param show SYS_AUTOSTART` for `5020` and `commander status` for disarmed
state. In `ekf2 status` check that attitude and position are valid.

<details>
<summary>Check the PX4 console before opening QGC</summary>

![Airframe 5020 and disarmed state in the simulator console](assets/training/check.png)

</details>

### QGroundControl on the simulator host

1. Disconnect devices. Use a separate OS account or close QGC and back up
   its settings first. On Windows 5.1.5, keep a private copy of
   `%APPDATA%\QGroundControl\QGroundControl.ini` if it exists.
2. Open **Q menu → Settings → Comm Links**. Disconnect other links.
   Turn off all **AutoConnect** switches, including UDP. Keep NMEA disabled.
3. Choose **Add**. Name the link **ALIA monitor**. Choose **TCP**,
   **Server Address** `127.0.0.1` and **Port** `15760` (replace `5760`).
   Leave automatic connection off. Save, then connect only this link.

<details>
<summary>Show the switches and TCP fields in QGC 5.1.5</summary>

![All AutoConnect switches off and a single connected monitor](assets/training/qgc-links.jpg)
![Manual TCP link with loopback address and port 15760](assets/training/qgc-tcp.jpg)

</details>

The monitor discards return traffic. **Not Ready**, incomplete parameter
sync and mission or geofence transfer errors are expected. Leave the link
one-way. Check **Q menu → Analyze → MAVLink Inspector** for one system
with advancing **HEARTBEAT** and **ATTITUDE** counts. Stop if the vehicle
is unexpected or armed.

[Start PixEagle](#connect-pixeagle) with the saved URL. Check that both
viewers agree on the simulated position and mode. An online MAVLink2REST
service alone does not establish a fresh vehicle connection.

## Next session and shutdown

1. Check the parked aircraft, ALIA FPV, Light and the local link.
2. Start the relay if needed, then telemetry, PX4 and the QGC monitor.
3. Start PixEagle. Recheck host, mode, position and a visible camera change.
   Keep the saved link only while it matches.

To stop, end tracking, run `make stop` in PixEagle, disconnect QGC, enter
`shutdown` in the PX4 console and disconnect the plugin. Press Ctrl+C in
each helper tab, turn off Simulator streaming and close X-Plane. If vehicle
identity or isolation changes, end the session immediately.

| Symptom | Check |
| --- | --- |
| Video falls behind | Keep **Light** and **WebSocket**. Stop PixEagle, reapply the current profile, restart and switch camera views twice. Check again after 15 minutes. |
| Video stalled or no video frames | Stop tracking. The player can retain an old picture. Restart the publisher on the same link. Wait for the warning to clear and confirm a camera change. A source that keeps sending identical images can evade this check. |
| Picture freezes over Remote Desktop | Stop tracking. Keep the same Windows session unlocked and visible. Restart **Simulator** streaming. Even a connected session can be locked. Verify a camera change before continuing. |
| VLC works, dashboard blank | Check the copied path, relay port, `py.exe -3 --version` in Ubuntu and WebSocket playback. Restart PixEagle after the publisher. |
| Port 8554 busy | Stop the WSL relay, start Simulator on Windows, then restart the relay. |
| PX4 waiting | Confirm Connect to SITL, the simulator host and TCP 4560. Allow time for retries. One WSL run took 30 seconds. |
| No telemetry | Check one router on 14550, API on 8088, monitor on 15760 and the QGC TCP link. |

In the stopped Ubuntu checkout use `make repair` for dependencies or
`make update` for a clean branch. Record the old commit and privately back up
`configs` and `dashboard/.env` first. For rollback,
restore the saved config to `configs/config.yaml`. With X-Plane closed,
remove only the two lab plugins and restore their backups and preferences.
Close QGC and restore its settings backup, or remove the temporary link
and restore the automatic links you used before the lab. Keep aircraft files and PX4 parameters intact.

## Native Windows video only

Use the [Windows preview](WINDOWS_SETUP.md). Stop both labs, back up
`configs\config.yaml`, then start the camera. Open PowerShell.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
cd "$HOME\PixEagle Lab"
$url = Read-Host "Paste the local RTSP link"
.\.venv\Scripts\python.exe scripts\setup\apply-setup-profile.py --profile xplane_stream --rtsp-url "$url"
```

After success use `.\scripts\run.bat`. Only `127.0.0.1` playback is accepted.
Verify a view change in the browser. End tracking, then use `.\scripts\stop.bat`.
Restore the saved config while stopped to return to the clip.

<details>
<summary>Example of CSRT tracking a synthetic RTSP test pattern on Windows</summary>

![PixEagle with active CSRT, Following off and commands blocked](assets/training/native-rtsp-tracking.png)

</details>

**Evidence limit.** PXE-0020 remains open. This manual lab uses a temporary
router. [Formal validation](drone-interface/04-infrastructure/sitl-setup.md)
requires MavlinkAnywhere route evidence on 9070, reviewed safety gates,
typed actions, operator abort, versions, logs, traces and a scenario manifest.
