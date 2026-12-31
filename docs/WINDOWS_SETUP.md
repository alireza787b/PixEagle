# Try PixEagle on Windows 11

This preview runs on a 64-bit Windows 11 PC. Use the included video and leave aircraft and radios disconnected.

[Already installed? Start here](#start-pixeagle) · [Using Linux or a Mac?](LINUX_SETUP.md)

## Install the preview

1. Install these three tools. Keep the default options.

   | Download | Choose |
   | --- | --- |
   | [Git for Windows](https://gitforwindows.org/) | 64-bit |
   | [Python 3.12](https://www.python.org/downloads/release/python-31210/#files) | Windows installer (64-bit). Keep the Python launcher enabled. Python 3.11 also works. |
   | [Node.js 24](https://nodejs.org/dist/latest-v24.x/) | The file ending in `-x64.msi` |

2. Open **Start → Windows PowerShell** as a normal user.
3. Paste this line and press Enter. Skip it if you already ran it from the README. It creates **PixEagle Lab** in your user folder.
   If that folder already exists, [check your installation](WINDOWS_MAINTENANCE.md) first.

   ```powershell
   $env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS="1"; $env:PIXEAGLE_HOME="$HOME\PixEagle Lab"; irm https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.ps1 | iex
   ```

4. Choose a dashboard username and password. Press Enter to skip optional downloads.
5. Wait for **Core Setup Complete**. The first install can take several minutes.

## Start PixEagle

Run this block in Windows PowerShell each time you want to start PixEagle.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS = "1"
cd "$HOME\PixEagle Lab"
.\scripts\run.bat
```

## Track an object

Open [the dashboard](http://127.0.0.1:3040) and sign in. You should see the sample video.
[Follow the illustrated tracking steps →](FIRST_TRACK.md)

## Stop PixEagle

In the same PowerShell window run `.\scripts\stop.bat`.

[Windows setup help](WINDOWS_MAINTENANCE.md) · [Documentation index](README.md)

<details>
<summary>Optional downloads</summary>

Setup [verifies downloads](setup/binary-download-policy.md) with SHA-256 and never uses fallback release tags.

</details>
