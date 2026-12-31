# See your X-Plane camera in PixEagle

Use one Windows 11 PC and a parked ALIA 250 in X-Plane 12. Keep aircraft and radios disconnected.
Start here for video only. [Already set up?](#next-session-and-shutdown)

## Prepare once

1. [Install PixEagle and try the sample video](WINDOWS_SETUP.md). Stop PixEagle and come back here. Skip this step if you are following the Ubuntu lab.
2. Close X-Plane. Open your **X-Plane 12 → Resources → plugins** folder.
3. Install these two folders. If replacing a plugin, [back it up](XPLANE_REFERENCE.md#plugin-downloads) first. Leave other plugins alone.

| Windows download | What to put in **plugins** |
| --- | --- |
| [PX4-XPlane 4.5.1](https://github.com/alireza787b/px4xplane/releases/download/v4.5.1/px4xplane-windows-v4.5.1.zip) | Extract the ZIP. Copy the whole **px4xplane** folder. |
| [X-Plane Stream for Windows](https://github.com/alireza787b/xplane-stream/actions/runs/52875154744/artifacts/18293961206) | Sign in to GitHub. Extract the ZIP, then the ZIP inside it. Copy the whole **X-Plane Stream** folder. |

[Download unavailable?](XPLANE_REFERENCE.md#plugin-downloads)

### Check the ALIA FPV preset

1. With X-Plane closed, back up `px4xplane\64\config.ini` outside the plugin folder.
2. Open the original in Notepad. Find `[Alia250]` and then `cameraViews`.
3. If **ALIA FPV** is missing, paste this at the **end of the same line**, including the semicolon. Save the file.

```ini
; ALIA FPV|5.0|0.0|0.7|0.0|0.0|0.0|0.90|body
```

## Start the camera

1. In X-Plane choose **New Flight → ALIA 250** and a parking spot, such as **KPDX, gate A1**. Stay parked.
2. Open **Plugins → PX4 X-Plane → Airframes → Alia 250**. Look for the star. In the same plugin choose **Camera Views → ALIA FPV**.
3. Open **Plugins → X-Plane Stream → Open streams**. Set **Network → This computer only → Apply**. Choose **Light**.
4. Click **Off** beside **Simulator** to turn it on. Wait for **Streaming**. Keep the simulator visible. If [MediaMTX asks for network access](https://github.com/alireza787b/xplane-stream/blob/main/docs/troubleshooting.md#first-time-permissions), leave public access off.

<details>
<summary>Show the camera and stream buttons</summary>

![Alia 250 selected](assets/training/airframe.png)
![ALIA FPV camera](assets/training/camera.png)
![Local network setting, Light and Simulator switch](assets/training/publish.png)
![Copy the This computer link](assets/training/link.png)

</details>

## Connect PixEagle

Using Ubuntu for PX4? [Continue in Ubuntu](XPLANE_PX4.md#start-the-lab).

With PixEagle stopped, paste this block into **Windows PowerShell**. Wait for the prompt.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
cd "$HOME\PixEagle Lab"
$url = Read-Host "Paste the camera link"
```

Now click **Link → This computer → Copy** in X-Plane Stream. Paste the link into PowerShell and press Enter.
It should start with `rtsp://127.0.0.1:`. Close the stream panel. Run this command to save the camera.

```powershell
.\.venv\Scripts\python.exe scripts\setup\apply-setup-profile.py --profile xplane_stream --rtsp-url "$url"
```

If that succeeds, run `.\scripts\run.bat`. Open [PixEagle](http://127.0.0.1:3040) and sign in.

## Check the picture

1. Choose **Down**, then **ALIA FPV** in **Camera Views**. Check that the dashboard changes both times. [Blank or frozen?](XPLANE_REFERENCE.md#fix-a-picture)
2. Check **Following: OFF** and **Command: Blocked**. In **Classic** mode choose **CSRT**. Click **Select Target** if shown, then drag a box around a parked vehicle.
3. Look for **Tracking: Active**. Click **Abort All** to stop. **Cancel Select** only cancels drawing a box.

![A parked tug selected in PixEagle](assets/training/alia-fpv-tracking.png)

## Next session and shutdown

**Stop** · End tracking. Run `.\scripts\stop.bat` in the same window. Reopen **Open streams** and click **On** beside **Simulator**.

**Next time** · [Start the camera](#start-the-camera), then [start PixEagle](WINDOWS_SETUP.md#start-pixeagle). Repeat [Connect PixEagle](#connect-pixeagle) only if the link changes.

**Optional** · [Add PX4 and QGroundControl in Ubuntu](XPLANE_PX4.md) · [Downloads, troubleshooting and other platforms](XPLANE_REFERENCE.md)
