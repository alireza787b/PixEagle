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

| Tested setup | Result |
| --- | --- |
| Windows 11, X-Plane 12.4.4, PX4-XPlane 4.5.1, Stream 0.2.0-beta.3 | ALIA and both plugins loaded. Capture stayed unready in a disconnected desktop. |
| Ubuntu 22.04 in WSL 2 NAT, OpenCV 4.11, Windows Edge | Synthetic RTSP video and disarmed PX4 SIH telemetry displayed together. |
| ALIA video, PX4 link and QGC display | Need a live walkthrough before a finished-flight screenshot or L4 acceptance. |

## Prepare once

1. **Windows** — use a graphics-capable PC that runs X-Plane 12 locally.
   Install [QGroundControl](https://qgroundcontrol.com/) and Python 3.11 or
   3.12 with the Windows launcher. Keep the desktop visible during capture.
2. **Ubuntu** — [prepare WSL 2](INSTALLATION.md#ubuntu-on-windows). You need
   a PixEagle checkout with `scripts/sitl/xplane_video.py` and the
   `xplane_stream` profile. These are absent from v7.7.0. In the reviewed
   checkout run `make init`, choose Core, then run
   `make quick-browser-demo LAN_HOST=127.0.0.1`. Sign in, verify the clip and run
   `make stop`. Use your checkout path wherever `~/PixEagle` appears.
   Camera-only mode disables telemetry.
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

This candidate uses ALIA Forward's 5 m forward, 0.7 m up and 0.90 zoom.
Body mode rotates the offset with the aircraft. The virtual viewpoint is
ahead of the nose. Field of view, cropping and obstruction need visual checks.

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

   This forwards TCP through Windows `py.exe` without exposing a LAN stream.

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
draw a box around a moving ground vehicle, watch it for a few seconds and
stop tracking. Leave Following off.

## Add passive telemetry

Use this optional step only with a reviewed PX4-XPlane launcher that lists
`--local-router` in its help. Stock 4.5.1 sends directly to QGC and can
duplicate the offboard feed. The Windows plugin can stay at 4.5.1.

Prepare the [PX4 build tools](https://docs.px4.io/main/en/dev_setup/dev_env.html)
in Ubuntu. Use `mavlink-routerd` (see
[MavlinkAnywhere](https://github.com/alireza787b/mavlink-anywhere)).
Run `make download-binaries` once in PixEagle. Check `ss -lntup` first.
Resolve any conflicting services before starting. Use one Ubuntu tab per block.

**1. Local router** — the only receiver on UDP 14550. This temporary
configuration skips system profiles. Leave the MAVSDK receiver off.

```bash
lab=$(mktemp -d)
mkdir "$lab/empty"
printf '[General]\nTcpServerPort = 0\n' > "$lab/router.conf"
mavlink-routerd -c "$lab/router.conf" -d "$lab/empty" -t 0 \
  -e 127.0.0.1:14540 -e 127.0.0.1:14569 -e 127.0.0.1:12550 127.0.0.1:14550
```

**2. Telemetry API** — local access only.

```bash
cd ~/PixEagle
./bin/mavlink2rest -c udpin:127.0.0.1:14569 -s 127.0.0.1:8088
```

**3. Ground station monitor** — one viewer, no return commands.

```bash
cd ~/PixEagle
python3 scripts/sitl/qgc_monitor.py
```

**Windows QGC** — in an isolated profile turn off UDP and serial auto-connect.
In **Application Settings → Comm Links**, add a **TCP** link to `127.0.0.1`
port `15760`. Connect only this link. Parameter requests cannot pass back.

**4. PX4** — in the reviewed [px4xplane](https://github.com/alireza787b/px4xplane)
source folder run the launcher. Allow the initial dependency setup and build.
Select a separate simulator checkout and keep saved parameters.

```bash
bash setup/setup_px4_sitl.sh --maintained --airframe xplane_alia250 --local-router --keep-params
```

Confirm the detected Windows host each session. The maintained source is
`PX4-Autopilot-Me` on `px4xplane-airframes`. When PX4 waits for the simulator,
choose **Connect to SITL** in the plugin. In the PX4 console check
`param show SYS_AUTOSTART` for `5020` and `commander status` for disarmed
state. Check estimator health and fresh attitude for the same vehicle in QGC
and PixEagle. An online MAVLink2REST service alone proves no vehicle identity.

## Next session and shutdown

Start the camera and relay, then optional telemetry, then PixEagle. Reuse
the saved URL while it still matches. After a restart check the host again.

To stop, end tracking, run `make stop` in PixEagle, disconnect QGC, enter
`shutdown` in the PX4 console and disconnect the plugin. Press Ctrl+C in
each helper tab, turn off Simulator streaming and close X-Plane. If vehicle
identity or isolation changes, end the session immediately.

| Symptom | Check |
| --- | --- |
| No simulator window | Keep the desktop connected and unlocked. Wait for the loaded flight and try the local console. |
| VLC works, dashboard blank | Check the copied path, relay port, `py.exe -3 --version` in Ubuntu and WebSocket playback. Restart PixEagle after the publisher. |
| PX4 waiting | Check mapping, Windows host and TCP 4560. Avoid exposing the plugin to untrusted networks. |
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
