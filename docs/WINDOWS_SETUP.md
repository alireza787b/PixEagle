# Windows 11 Core preview

Try classic tracking on this computer. The preview keeps the dashboard and API
on loopback and starts no aircraft services. Stop other MAVLink connections
first. The app can still poll an existing local telemetry service.
For PX4, use the [WSL 2 simulator lab](WINDOWS_SITL_XPLANE.md).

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

## Install the preview

Use a normal account in PowerShell. Choose an **unused** folder under your
own profile. [PR #39](https://github.com/alireza787b/PixEagle/pull/39)
contains fixes still under review. The 7.7.0 installer can miss Python
3.11 and fail the permissions check. Keep any working installation separate.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
$env:PIXEAGLE_HOME = "$HOME\PixEagle Lab"
$env:PIXEAGLE_BRANCH = "feat/windows-xplane-sitl-integration"
$source = "https://raw.githubusercontent.com/alireza787b/PixEagle/$env:PIXEAGLE_BRANCH"
irm "$source/install.ps1" | iex
cd $env:PIXEAGLE_HOME
git rev-parse HEAD
.\.venv\Scripts\python.exe -m pip check
```

Choose a private login. Skip optional binaries. Setup runs `scripts\init.bat`,
creates `.venv`, checks account permissions and builds the dashboard.
Expect `No broken requirements found`. Compare the commit with the PR.
If you already cloned that branch, run `.\scripts\init.bat` from its root
with the same opt-in. Keep `dashboard\package-lock.json`.

<details>
<summary>Inspect the published 7.7.0 source separately</summary>

```powershell
cd $HOME
git clone --branch v7.7.0 --depth 1 https://github.com/alireza787b/PixEagle.git "PixEagle 7.7.0"
git -C "PixEagle 7.7.0" rev-parse HEAD
```

This is the older baseline. Use the preview above for the X-Plane steps.

</details>

## Run and manage

In each new **PowerShell** window, enable the preview and open the install folder.
Replace the folder below if you chose a different location.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
cd "$HOME\PixEagle Lab"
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

1. In the install folder run `.\scripts\stop.bat`. Check `git status --short`
   is empty. Record `git rev-parse HEAD`. Back up the stopped folder, including
   hidden files, in private storage. Protect `configs\secrets`, `configs\config.yaml`
   and `dashboard\.env`. Never post them.
2. **Update** the preview by repeating the install block with the **same**
   folder and branch. Accept the fast-forward. Check the commit, sign in
   and verify motion again. If the branch has changed or your work differs,
   use a separate folder.
3. **Repair** while stopped with `.\scripts\init.bat`. For an interrupted build
   add `--force-python` or `--force-dashboard`. If Python itself is missing from
   `.venv`, rename that incomplete folder first.
4. **Roll back** by stopping the preview and reopening your previous install.
   For an in-place update, move the failed folder aside, restore the backup to
   the original path with its account permissions, then check login and video.

**Port busy?** Check for another lab on 3040 or 5077, including WSL. Stop it
from its own folder. Leave unknown processes alone.

## Preview limits

Windows 11 tests covered a fresh GitHub clone with cached dependencies,
an upgrade that preserved settings, login, bundled video and
[loopback RTSP](WINDOWS_SITL_XPLANE.md#native-windows-video-only) with CSRT.
Native video decoding reached about 30 fps on the live ALIA feed.
The combined video and PX4 session ran in Ubuntu.

Leave LAN access, hardware cameras, Full AI, services, MDS and vehicle connections
to qualified setups. [Optional binaries](setup/binary-download-policy.md) are
download-only here. The installer verifies SHA-256 and never tries fallback release tags.
