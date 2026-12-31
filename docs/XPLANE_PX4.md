# Add PX4 and QGroundControl to the ALIA camera

This optional lab adds simulated aircraft data to PixEagle. It uses Windows 11 for X-Plane, QGroundControl (QGC) and your browser.
Ubuntu in Windows runs PX4 and a separate copy of PixEagle. [Returning? Start the lab](#start-the-lab).

**Parked simulation only.** Disconnect hardware and radios. Use an isolated computer and network.
Keep the aircraft disarmed, Following off and commands blocked. The QGC monitor is one-way. The local telemetry service can accept commands.

## Prepare once

1. [Install the two plugins and check the ALIA camera](WINDOWS_SITL_XPLANE.md#prepare-once). Stop at **Connect PixEagle**.
   Stop the Windows PixEagle app if it is running. Leave it stopped for this lab.
2. Install [QGroundControl 5.1.5 for Windows x64](https://github.com/mavlink/qgroundcontrol/releases/tag/v5.1.5)
   using `QGroundControl-installer-AMD64.exe`. Leave QGC closed. If needed, install [Windows Python 3.12](https://www.python.org/downloads/release/python-31210/#files) with its launcher for the camera relay.
3. In **Windows PowerShell** run `wsl -l -v`. If Ubuntu is listed with version **2**, open it from Start.
   For a new [WSL installation](https://learn.microsoft.com/windows/wsl/install), run
   `wsl --install -d Ubuntu-22.04` in administrator PowerShell. Restart if prompted and create your Ubuntu login.
4. In **Ubuntu**, follow the [PX4 Windows setup guide](https://docs.px4.io/main/en/dev_setup/dev_env_windows_wsl)
   through running `ubuntu.sh` and restarting WSL. Skip the editor, simulator and flight examples. If you already build PX4 here, skip this step.
5. [Install PixEagle in Ubuntu](../README.md#linux). Try the sample clip, then run `cd ~/PixEagle && make stop`. Keep this Ubuntu login for the lab.

### Install the telemetry tools

Use a **new Ubuntu terminal**. Use these folder names for the remaining steps.

```bash
cd ~/PixEagle
make download-binaries
cd ~
git clone --branch master --single-branch https://github.com/alireza787b/px4xplane.git px4xplane-review
cd ~/px4xplane-review
bash setup/setup_px4_sitl.sh --help | grep -- --local-router
command -v mavlink-routerd
```

If `--local-router` is missing, stop here. Check that the clone succeeded and that you are in `~/px4xplane-review`.
The older launcher bundled with plugin 4.5.1 lacks that option. If `command -v mavlink-routerd` printed no path, build the router below.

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

</details>

## Start the lab

[Start the ALIA stream on Windows](WINDOWS_SITL_XPLANE.md#start-the-camera) first.
Use **Link → This computer** to check the address. These steps assume port `8554`. Use the number shown in your link if it differs.
Open four Ubuntu tabs in the same distribution. Keep each tab open.

### Tab 1 · Camera

Check whether Ubuntu can already reach the camera port.

```bash
timeout 3 bash -c 'true >/dev/tcp/127.0.0.1/8554' 2>/dev/null && echo Connected || echo "Start relay"
```

**Connected** means you can go to tab 2. If you see **Start relay**, run the following and wait for **Keep open**.

```bash
cd ~/PixEagle
py.exe -3 --version
python3 scripts/sitl/xplane_video.py --port 8554
```

### Tab 2 · Telemetry

```bash
cd ~/PixEagle
export PATH="$HOME/pixeagle-lab-router/build/src:$PATH"
bash scripts/sitl/xplane_telemetry.sh --simulation-only
```

Wait for **Local route listening**. If it stops, [check the ports and prerequisites](XPLANE_REFERENCE.md#fix-a-picture).

### Tab 3 · PX4

Allow time for the first build. Skip the optional global shortcut.
Use a new `pixeagle-alia-lab` folder on the first run. Reuse it next time to keep your parameters.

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

Check the detected Windows host. In a default WSL network, compare it with `ip route show default` in tab 4.
When PX4 waits for X-Plane, select **Plugins → PX4 X-Plane → Connect to SITL** in X-Plane.

At the **PX4 prompt** check `param show SYS_AUTOSTART` for **5020**, `commander status` for **disarmed**
and `ekf2 status` for valid attitude and position. Stop if these checks fail.

<details>
<summary>Check the PX4 console before opening QGC</summary>

![Airframe 5020 and disarmed state in the simulator console](assets/training/check.png)

</details>

### QGroundControl on the simulator host

**Returning?** Check that AutoConnect remains off and connect only the saved **ALIA monitor** link. Skip adding a second link.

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

Finish configuring the link before observing it. If the counts stall,
stop tracking and wait for both counts to advance again. Confirm the
mode and position in both viewers before resuming. In one parked test,
[QGC recorded a gap of about 11 seconds](KNOWN_ISSUES.md#qgroundcontrol-monitor-timing)
while Settings was open. A connected link alone cannot confirm fresh data.

### Tab 4 · PixEagle

Already saved the same camera address in Ubuntu? [Start PixEagle](#start-pixeagle). Otherwise save the link now.
With PixEagle stopped, enter the following in Ubuntu.

```bash
cd ~/PixEagle
read -r -p 'Paste the camera link > ' url
```

Now click **Link → This computer → Copy** in X-Plane Stream. Paste the address into Ubuntu, press Enter, then run this command.

```bash
.venv/bin/python scripts/setup/apply-setup-profile.py --profile xplane_stream --rtsp-url "$url"
```

#### Start PixEagle

Use this tab each session.

```bash
cd ~/PixEagle
export OPENCV_FFMPEG_CAPTURE_OPTIONS='rtsp_transport;tcp'
bash scripts/run.sh --no-attach -m -k
make status
```

Open [PixEagle](http://127.0.0.1:3040) in Windows. Sign in with the account you set up in Ubuntu.
Check that QGC and PixEagle agree on mode and position. **Online** alone is insufficient.
[Check the picture and try tracking](WINDOWS_SITL_XPLANE.md#check-the-picture). If blank, select **Protocol → WebSocket**.

## Shutdown

1. Click **Abort All** to end tracking. In tab 4 run `make stop`.
2. Disconnect the QGC link. At the PX4 prompt in tab 3 enter `shutdown`. Disconnect the X-Plane plugin.
3. Press **Ctrl+C** in tab 2 and in tab 1 if running a relay. Turn **Simulator** off and close X-Plane.
4. [Restore prior settings](XPLANE_REFERENCE.md#restore-the-previous-setup) if needed.

[Next session](#start-the-lab) · [Troubleshooting and developer notes](XPLANE_REFERENCE.md)
