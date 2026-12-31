# PixEagle · Visual tracking for PX4

Draw a box around a moving object and watch PixEagle track it in your browser.
Use a video file, a live camera or a simulator.

## Quick start

Try the sample video first. You only need your computer.

### Linux or macOS with Ubuntu

Open Terminal on Ubuntu or Debian. On a Mac, use an [Ubuntu virtual machine](docs/LINUX_SETUP.md#on-a-mac).

```bash
curl -fsSL https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.sh | bash
```

Choose **Core**, then type `l` for **Local only**. [Linux and Mac walkthrough →](docs/LINUX_SETUP.md)

### Windows 11 preview

[Install Git, Python and Node.js](docs/WINDOWS_SETUP.md#install-the-preview). Open **Windows PowerShell**.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS="1"; $env:PIXEAGLE_HOME="$HOME\PixEagle Lab"; irm https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.ps1 | iex
```

Wait for **Core Setup Complete**. [Windows walkthrough and startup →](docs/WINDOWS_SETUP.md#start-pixeagle)

## Watch PixEagle

<a href="https://www.youtube.com/watch?v=vJn27WEXQJw"><img src="https://img.youtube.com/vi/vJn27WEXQJw/mqdefault.jpg" alt="Watch the PixEagle tracking demo" width="270"></a>
<a href="https://www.youtube.com/watch?v=_QEWpoy6HSo"><img src="https://img.youtube.com/vi/_QEWpoy6HSo/mqdefault.jpg" alt="Watch the PX4 and MAVLink tutorial" width="270"></a>

[Tracking demo](https://www.youtube.com/watch?v=vJn27WEXQJw) · [PX4 and MAVLink](https://www.youtube.com/watch?v=_QEWpoy6HSo) · [Full playlist](https://www.youtube.com/playlist?list=PLVZvZdBQdm_4oain9--ClKioiZrq64-Ky)

The videos show earlier versions. Follow the [quick start](#quick-start) for setup.

## Explore PixEagle

- [Live video](docs/video/README.md) · Switch from the sample to a camera or network stream.
- [Tracking](docs/trackers/README.md) · Compare trackers or add [AI object detection](docs/MODEL_SETUP.md).
- [Camera sharing](docs/integration/pix-mds-camera/README.md) · Watch a PixEagle camera in MDS.
- [PX4 simulation](docs/README.md#simulation) · See an X-Plane camera and simulated aircraft data together.
- [Target following](docs/followers/README.md) · Explore how tracking guides a multicopter, fixed-wing aircraft or gimbal.

[All guides](docs/README.md) · [Releases](https://github.com/alireza787b/PixEagle/releases) · [Issues](https://github.com/alireza787b/PixEagle/issues) · [Discussions](https://github.com/alireza787b/PixEagle/discussions)

<details>
<summary>Deployment and developer resources</summary>

Linux is the maintained deployment platform. Windows offers an
[Experimental Core local preview](docs/WINDOWS_SETUP.md) for video.

[Installation Guide](docs/INSTALLATION.md) · [Setup profiles](docs/setup/setup-profiles.md) · [Remote access](docs/setup/production-remote-reverse-proxy.md) · [Binary Download Policy](docs/setup/binary-download-policy.md) · [Developer guides](docs/README.md#developer-documentation)

</details>

PixEagle is open source under [Apache 2.0](LICENSE). It is not certified avionics.
[Safety and project use](docs/PROJECT-USE-AND-RELEASE.md) · [Contact Alireza](mailto:p30planets@gmail.com)
