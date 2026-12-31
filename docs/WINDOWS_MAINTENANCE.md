# Windows setup help

[First install and sample video](WINDOWS_SETUP.md) · [X-Plane camera](WINDOWS_SITL_XPLANE.md)

## Check the tools

If a command is missing, install the [required tools](WINDOWS_SETUP.md#install-the-preview), reopen PowerShell and run these checks.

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

Look for Python 3.11 or 3.12 x64, Node 24 and npm 10 or 11.
Release 7.7.0 can miss Python 3.11 or fail the permission check. Use the installer on `main` for the preview.

## Manage an existing installation

Use the folder you chose during setup. In each new PowerShell window run the following first.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
cd "$HOME\PixEagle Lab"
```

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
2. **Update** the preview by repeating the [install block](WINDOWS_SETUP.md#install-the-preview) with the **same**
   folder and branch. Accept the fast-forward. Run `git rev-parse HEAD` and `.\.venv\Scripts\python.exe -m pip check`, sign in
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

## Go back to the sample

The camera command saves a timestamped backup of an existing configuration.
While PixEagle is stopped, keep a copy of the current file and restore the
pre-camera backup as `configs\config.yaml`. Start PixEagle again.

## Scope of the preview

Windows 11 tests covered a fresh GitHub clone with cached dependencies,
an upgrade that preserved settings, login, bundled video and
[loopback RTSP](WINDOWS_SITL_XPLANE.md) with CSRT.
Native video decoding reached about 30 fps on the live ALIA feed.
The combined video and PX4 session ran in Ubuntu.

Leave LAN access, hardware cameras, Full AI, services, MDS and vehicle connections
to qualified setups. [Optional binaries](setup/binary-download-policy.md) are
download-only here. The installer verifies SHA-256 and never tries fallback release tags.
