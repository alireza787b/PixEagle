# Try PixEagle on Windows 11

Track an object in a sample video. You only need this PC. Leave aircraft and radios disconnected.

[Already installed? Start here](#start-pixeagle) · [Use an X-Plane camera](WINDOWS_SITL_XPLANE.md)

## Install the preview

Use Windows 11 x64. Install these once, keeping the default options.

| Download | Choose |
| --- | --- |
| [Git for Windows](https://gitforwindows.org/) | 64-bit |
| [Python 3.12](https://www.python.org/downloads/release/python-31210/#files) | Windows installer (64-bit). Keep the Python launcher enabled. Python 3.11 also works. |
| [Node.js 24](https://nodejs.org/dist/latest-v24.x/) | The file ending in `-x64.msi` |

Open **Start → Windows PowerShell** as a normal user. Paste this block and press Enter.
It installs PixEagle into a new **PixEagle Lab** folder under your user name.
If that folder already exists, [check your installation first](WINDOWS_MAINTENANCE.md).

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
$env:PIXEAGLE_HOME = "$HOME\PixEagle Lab"
irm https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.ps1 | iex
```

Choose a dashboard username and a private password. Press Enter to skip optional downloads.
Wait for **Core Setup Complete**. The first install can take several minutes.

## Start PixEagle

Run this in PowerShell each time you want to start PixEagle.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
cd "$HOME\PixEagle Lab"
.\scripts\run.bat
```

## Track an object

1. Open [the dashboard](http://127.0.0.1:3040) and sign in. If the video is blank, choose **Protocol → WebSocket**.
2. Check **Following: OFF** and **Command: Blocked**. Choose **Classic** and the **CSRT** tracker.
3. Click **Select Target** if shown. Drag a box around a moving object. Look for **Tracking: Active** above the video. The sample clip already has a box in it.
4. Click **Abort All** to stop tracking.

<details>
<summary>Show the dashboard buttons</summary>

![Dashboard with video protocol, blocked commands and CSRT marked](assets/training/first-dashboard.png)

</details>

## Stop PixEagle

In the same PowerShell window run `.\scripts\stop.bat`.

[Documentation index](README.md) · [Try your X-Plane camera](WINDOWS_SITL_XPLANE.md) · [Fix a setup problem](WINDOWS_MAINTENANCE.md)

<details>
<summary>Preview limits</summary>

Use this preview for local video only. [Optional binaries](setup/binary-download-policy.md)
are download-only. Setup checks SHA-256 and never uses fallback release tags.
For PX4 simulation use the [Ubuntu lab](XPLANE_PX4.md).

</details>
