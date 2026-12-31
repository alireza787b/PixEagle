# Try PixEagle on Linux or a Mac with Ubuntu

You’ll track a moving object in the included video. Leave aircraft and radios disconnected.

[Already installed? Start again](#start-again) · [Using Windows?](WINDOWS_SETUP.md)

## On a Mac

Run PixEagle in an Ubuntu virtual machine. If you need one, follow the [UTM guide](https://docs.getutm.app/guides/ubuntu/) through **Installing Ubuntu Desktop**. Use both Terminal and the browser inside Ubuntu.

## Install once

1. Open **Terminal** on 64-bit Ubuntu or Debian. On Ubuntu, press **Ctrl + Alt + T**.
2. Paste this line and press Enter. Skip it if you already ran it from the README.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.sh | bash
   ```

3. Allow required packages. Press Enter for **Core**. Skip optional downloads, services and automatic startup.
4. At **Dashboard access**, type `l` (lowercase L) for **Local only** and press Enter.
5. Choose a username and a private password. Wait for the dashboard address to appear.

<details>
<summary>Show the installer choices</summary>

![Core and Local only highlighted in the Ubuntu installer](assets/training/bootstrap.png)

</details>

## Track an object

Open [the dashboard](http://127.0.0.1:3040) and sign in. You should see the sample video.
[Follow the illustrated tracking steps →](FIRST_TRACK.md)

## Stop PixEagle

```bash
cd ~/PixEagle && make stop
```

## Start again

```bash
cd ~/PixEagle && make quick-browser-demo LAN_HOST=127.0.0.1
```

[Open the dashboard](http://127.0.0.1:3040) and sign in with the same account.

[Setup help](INSTALLATION.md#quick-installation) · [Documentation index](README.md)
