# Windows X-Plane 12 and PX4 SITL with PixEagle

**Experimental, passive lab.** Get video working first. Keep the vehicle
disarmed, Following off and the circuit breaker on. Disconnect hardware
and radios. Use an isolated computer and network.

```text
Windows  ALIA window → X-Plane Stream ── RTSP/TCP ──┐
Ubuntu   PX4 ↔ X-Plane plugin (TCP 4560)            ↓
         PX4 → router → MAVLink2REST ──────────→ PixEagle
                 └→ read-only monitor                ↓
Windows             QGroundControl               Browser
```

![CSRT tracking an airport tug from the parked ALIA with commands blocked](assets/training/alia-fpv-tracking.png)

*Windows 11 with X-Plane 12.4.4, PX4-XPlane 4.5.1 and Stream 0.2.0-beta.3.
Ubuntu 22.04 on WSL 2 NAT ran PixEagle and PX4. Edge displayed the live
scene and VTOL telemetry. QGroundControl displayed Hold and the same airport.
This was a parked test. The status label has since changed.*

## Prepare once

1. **Windows** — use a graphics-capable PC that runs X-Plane 12 locally.
   Install [QGroundControl](https://qgroundcontrol.com/) and Python 3.11 or
   3.12 with the Windows launcher. Keep the desktop visible during capture.
2. **Ubuntu** — [prepare WSL 2](INSTALLATION.md#ubuntu-on-windows).
   Follow the [Linux first run](../README.md#linux) using a checkout with
   `scripts/sitl/xplane_video.py`. Version 7.7.0 lacks these helpers.
   For an existing source checkout use `make init`, choose Core and run
   `make quick-browser-demo LAN_HOST=127.0.0.1`. Verify the clip and run
   `make stop`. Keep the standard aircraft role for telemetry.
3. **Windows** — close X-Plane. Back up the plugin folders and Stream
   preferences outside the simulator. Extract the complete Windows
   [px4xplane](https://github.com/alireza787b/px4xplane/releases/tag/v4.5.1)
   and [X-Plane Stream](https://github.com/alireza787b/xplane-stream/releases/tag/v0.2.0-beta.3)
   folders under `Resources/plugins`. Keep one copy of each there.
4. In `px4xplane/64/config.ini` find `[Alia250]`. Append this text **once**
   to its existing `cameraViews` line, including the separator.

   ```ini
   ; ALIA FPV|5.0|0.0|0.7|0.0|0.0|0.0|0.90|body
   ```

Body mode rotates the camera with the aircraft. This preset uses ALIA
Forward's 5 m forward, 0.7 m up and 0.90 zoom. The parked view was clear.
Lens calibration and in-flight behavior remain unverified.

## Start the camera

1. **X-Plane** — start a parked flight with BETA Technologies `ALIA-250.acf`.
   In **Plugins → PX4 X-Plane → Airframes** select **Alia250**. Under
   **Camera Views** select **ALIA FPV**. Check direction and horizon.
   Re-select after manually moving the view or reloading the aircraft.
2. **Plugins → X-Plane Stream → Open streams** — choose **Network → This
   computer only**, select **Light** and turn **Simulator** on. Use **Link →
   Copy** on the **This computer** row. Check that VLC's **Open Network Stream**
   shows the same moving window. If it fails, stop here.
3. **Ubuntu, WSL NAT** — run this in another tab. Match the port to your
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

Keep the config backup. If the profile rejects the lab, review the local
login setup before continuing. For PX4, prepare the [telemetry tabs](#add-passive-telemetry)
before starting. The flags below skip both built-in bridges.

```bash
cd ~/PixEagle
export OPENCV_FFMPEG_CAPTURE_OPTIONS='rtsp_transport;tcp'
bash scripts/run.sh --no-attach -m -k
make status
```

**Browser** — open [the dashboard](http://127.0.0.1:3040), sign in and
choose **WebSocket**. Verify the scene matches X-Plane. With CSRT selected,
draw a box around a ground vehicle. Look for **Tracking active**, then
stop tracking. Leave Following off.

## Add passive telemetry

First verify video, then stop PixEagle. Keep the publisher and relay open.

**Once in Ubuntu**, prepare the [PX4 build tools](https://docs.px4.io/main/en/dev_setup/dev_env.html),
install `mavlink-routerd` (see [MavlinkAnywhere](https://github.com/alireza787b/mavlink-anywhere))
and run `make download-binaries` in PixEagle. Use the
[local-router launcher](https://github.com/alireza787b/px4xplane/pull/30)
in Ubuntu. The stock 4.5.1 launcher lacks `--local-router`. Keep the Windows plugin.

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

**Ubuntu tab 2** — from the reviewed px4xplane source folder, allow initial
setup and build. Use a separate PX4 checkout and keep saved parameters.

```bash
bash setup/setup_px4_sitl.sh --maintained --airframe xplane_alia250 --local-router --keep-params
```

Confirm the detected Windows host each session. The maintained source is
`PX4-Autopilot-Me` on `px4xplane-airframes`. When PX4 waits for the simulator,
choose **Connect to SITL** in the plugin. In the PX4 console check
`param show SYS_AUTOSTART` for `5020` and `commander status` for disarmed
state. In `ekf2 status` check that attitude and position are valid.

**Windows QGC** — use a separate profile with UDP and serial auto-connect
off. In **Application Settings → Comm Links**, create one **TCP** link to
`127.0.0.1` port `15760`. Connect only this link. The monitor drops return
traffic. QGC may report **Vehicle Sync** or **Not Ready** because it cannot
request parameters.

[Start PixEagle](#connect-pixeagle) with the saved URL. Check that both
viewers agree on the simulated position and mode. An online MAVLink2REST
service alone does not establish a fresh vehicle connection.

## Next session and shutdown

Start the camera and relay, then optional telemetry, then PixEagle. Reuse
the saved URL while it still matches. After a restart check the host again.

To stop, end tracking, run `make stop` in PixEagle, disconnect QGC, enter
`shutdown` in the PX4 console and disconnect the plugin. Press Ctrl+C in
each helper tab, turn off Simulator streaming and close X-Plane. If vehicle
identity or isolation changes, end the session immediately.

| Symptom | Check |
| --- | --- |
| Video stops after Remote Desktop disconnects | Reconnect to the same desktop, restore X-Plane and turn **Simulator** back on. Check the URL. PixEagle retries automatically. |
| VLC works, dashboard blank | Check the copied path, relay port, `py.exe -3 --version` in Ubuntu and WebSocket playback. Restart PixEagle after the publisher. |
| Port 8554 busy | Stop the WSL relay, start Simulator on Windows, then restart the relay. |
| PX4 waiting | Confirm Connect to SITL, the Windows host and TCP 4560. Allow time for retries. One WSL run took 30 seconds. |
| No telemetry | Check one router on 14550, API on 8088, monitor on 15760 and the QGC TCP link. |

[Repair or update PixEagle](../README.md#linux) while stopped. For rollback,
restore the saved config to `configs/config.yaml`. With X-Plane closed,
remove only the two lab plugins and restore their backups and preferences.
Remove the temporary QGC link. Keep aircraft files and PX4 parameters intact.

## Native Windows video only

Use the [Windows preview](WINDOWS_SETUP.md) instead of WSL for this test.
Stop PixEagle, start the camera and run in PowerShell at the checkout root.

```powershell
$url = Read-Host "Paste the local RTSP link"
.\.venv\Scripts\python.exe scripts\setup\apply-setup-profile.py --profile xplane_stream --rtsp-url "$url"
```

After success use `.\scripts\run.bat`. Only `127.0.0.1` playback is accepted.

<details>
<summary>Example of CSRT tracking a synthetic RTSP test pattern on Windows</summary>

![PixEagle with active CSRT, Following off and commands blocked](assets/training/native-rtsp-tracking.png)

</details>

**Evidence limit.** PXE-0020 remains open. This manual lab uses a temporary
router. [Formal validation](drone-interface/04-infrastructure/sitl-setup.md)
requires MavlinkAnywhere route evidence on 9070, reviewed safety gates,
typed actions, operator abort, versions, logs, traces and a scenario manifest.
