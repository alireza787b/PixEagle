# Windows setup help

[Documentation index](README.md) · [First install and sample video](WINDOWS_SETUP.md) · [X-Plane camera](WINDOWS_SITL_XPLANE.md)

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
If 7.7.0 misses Python 3.11 or fails the permission check, use the [updated installer](WINDOWS_SETUP.md#install-the-preview) with 7.8.0 or later.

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

## Fix a startup problem

Use [the PowerShell window above](#manage-an-existing-installation) for these checks.

| Message or symptom | What to do |
| --- | --- |
| Preview opt-in missing | Run the two commands under **Manage an existing installation** in this window. |
| Python or Node missing | [Check the tools](#check-the-tools). After installing, reopen PowerShell and run the repair command. |
| Port busy | Check for a second dashboard in Windows or Ubuntu. Stop it from its own folder. Leave unknown processes alone. |
| Incomplete `.venv` or failed dashboard build | Follow [Update or recover](#update-or-recover). Keep `dashboard\package-lock.json` intact. |
| Startup times out | Check status and logs in the table above. Fix the reported problem before restarting. |
| Another device cannot sign in | The preview only accepts connections from this computer. |
| Simulator picture blank or frozen | [Check the camera link](XPLANE_REFERENCE.md#fix-a-picture). |

<details>
<summary>Identify the program using a port</summary>

```powershell
Get-NetTCPConnection -State Listen |
  Where-Object LocalPort -In 3040,5077,8088,50051 |
  Select-Object LocalAddress,LocalPort,OwningProcess
```

</details>

<details>
<summary>Optional binary download failed</summary>

With PixEagle stopped, run `.\scripts\init.bat --with-sidecars`.
This verifies downloads only. See the [binary policy](setup/binary-download-policy.md).
The Windows preview does not start these services.

</details>

## Go back to the sample

The camera command saves a timestamped backup of an existing configuration.
While PixEagle is stopped, keep a copy of the current file and restore the
pre-camera backup as `configs\config.yaml`. Start PixEagle again.

## Scope of the preview

[Windows video](WINDOWS_SETUP.md) runs locally. The [full simulator lab](XPLANE_PX4.md) runs PixEagle in Ubuntu.
