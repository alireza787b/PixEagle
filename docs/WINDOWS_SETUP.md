# Windows 11 Core preview

Try classic tracking on this computer. The preview keeps the dashboard and API
on loopback and starts no aircraft services. Stop other MAVLink connections
first. The app can still poll an existing local telemetry service.
For PX4, use [Ubuntu in WSL 2](INSTALLATION.md#ubuntu-on-windows).

## Prerequisites

Use Windows 11 x64 with PowerShell 5.1 or newer. Install [Git for Windows](https://gitforwindows.org/),
[Python](https://www.python.org/downloads/windows/) 3.11 or 3.12 x64 with the Python
launcher, and [Node.js](https://nodejs.org/) 24.x with npm 10 or 11.
Reopen PowerShell and check the versions.

```powershell
git --version
py -0p
node --version
npm.cmd --version
```

<details>
<summary>Compare Windows PowerShell with Ubuntu</summary>

![Version checks in PowerShell and Ubuntu with example output](assets/training/windows-ubuntu-terminals.png)

`py -0p` lists installed interpreters. The example checks Python 3.11 directly.

</details>

## Set up

**New install from main.** Run in PowerShell. Pick a private username and
password when asked. Skip optional sidecar downloads.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
irm https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.ps1 | iex
```

**Already have the source?** From that checkout, set the same opt-in and run
`.\scripts\init.bat` instead. Use this path to test the fixes in a review branch.
The v7.7.0 installer can miss Python 3.11 or fail on paths with spaces and
standard-account permissions.

Setup creates `.venv`, installs locked dashboard packages, builds the site and
protects the login with a Windows account permission check. Wait for setup to
finish before starting. Keep `dashboard\package-lock.json`.

## Run and manage

In each new **PowerShell** window, enable the preview and open the install folder.
Replace the folder below if you chose a different location.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
cd "$HOME\PixEagle"
.\scripts\run.bat
```

Sign in at [127.0.0.1:3040](http://127.0.0.1:3040). Expect a looping video.
Choose **WebSocket** if Auto stays blank. Drag a box around a moving object
and stop tracking when done.

![Windows dashboard with arrows to the video protocol, blocked commands and CSRT](assets/training/first-dashboard.png)

| Action | PowerShell command |
| --- | --- |
| Check dashboard and backend | `.\scripts\status.bat` |
| Restart | `.\scripts\restart.bat` |
| Stop | `.\scripts\stop.bat` |
| Repair after stopping | `.\scripts\init.bat` |
| Locate logs | `.\.venv\Scripts\python.exe scripts\windows\runtime.py logs` |

In **Command Prompt**, use `set PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS=1`
in place of the PowerShell assignment. The batch commands work in either shell.

## Update or recover

- **Update main** by stopping, checking `git status --short` is empty and repeating
  the new install command with the same destination. It fast-forwards and
  reconciles dependencies. Start again with `.\scripts\run.bat`.
- **Repair** keeps a valid login. For an interrupted build add `--force-python`
  or `--force-dashboard` to `init.bat`. If the Python executable itself is missing,
  rename the incomplete `.venv` first.
- **Port busy** means another app may own 3040 or 5077. Check for a running
  WSL lab. Stop it from its own checkout. Never clear a port by killing an unknown process.

## Preview limits

Windows 11 tests covered a fresh GitHub clone with cached dependencies,
an upgrade that preserved settings, login, bundled video and
[loopback RTSP](WINDOWS_SITL_XPLANE.md#native-windows-video-only) with CSRT.
Native video decoding reached about 30 fps on the live ALIA feed.
The combined video and PX4 session ran in Ubuntu.

Leave LAN access, hardware cameras, Full AI, services, MDS and vehicle connections
to qualified setups. [Optional binaries](setup/binary-download-policy.md) are
download-only here. The installer verifies SHA-256 and never tries fallback release tags.
