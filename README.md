# PixEagle · Computer vision and object tracking for PX4 drones

Draw a box around a moving object and track it in your browser. Use a video file, a USB camera or an RTSP stream.

## Quick start

Try the included video first. No drone or camera needed.

**Core** tracks with OpenCV. **Full AI** adds object detection with a [YOLO model you supply](docs/MODEL_SETUP.md).

### Linux or macOS with Ubuntu

Open Terminal on Ubuntu or Debian. On a Mac, use an [Ubuntu virtual machine](docs/LINUX_SETUP.md#on-a-mac).

```bash
curl -fsSL https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.sh | bash
```

Choose **Core**, then type `l` for **Local only**. [Linux and Mac walkthrough →](docs/LINUX_SETUP.md)

### Windows 11 · Core preview

[Install Git, Python and Node.js](docs/WINDOWS_SETUP.md#install-the-preview). Open **Windows PowerShell**.

```powershell
$env:PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS="1"; $env:PIXEAGLE_HOME="$HOME\PixEagle Lab"; irm https://raw.githubusercontent.com/alireza787b/PixEagle/main/install.ps1 | iex
```

Wait for **Core Setup Complete**. [Windows walkthrough and startup →](docs/WINDOWS_SETUP.md#start-pixeagle)

## Explore PixEagle

<table>
  <tr>
    <td align="center" valign="top" width="33%">
      <a href="docs/FIRST_TRACK.md"><img src="docs/integration/pix-mds-camera/00-standalone-tracking.png" width="220" alt="PixEagle dashboard with a tracked object in the video"><br><strong>Web dashboard</strong></a>
      <br>Draw a box to start tracking.
    </td>
    <td align="center" valign="top" width="33%">
      <a href="docs/trackers/README.md#available-trackers"><img src="docs/assets/training/first-dashboard.png" width="220" alt="OpenCV CSRT tracker selected in the PixEagle dashboard"><br><strong>Classic vs. AI</strong></a>
      <br>Track one object or detect many.
    </td>
    <td align="center" valign="top" width="33%">
      <a href="docs/integration/pix-mds-camera/README.md"><img src="docs/integration/pix-mds-camera/07-mds-viewer.png" width="220" alt="A paired PixEagle camera in the MDS viewer"><br><strong>MDS integration</strong></a>
      <br>Share a live camera feed.
    </td>
  </tr>
  <tr>
    <td align="center" valign="top" width="33%">
      <a href="docs/README.md#simulation"><img src="docs/assets/training/alia-fpv-tracking.png" width="220" alt="PixEagle tracking a parked vehicle in the ALIA 250 camera feed from X-Plane 12"><br><strong>X-Plane 12</strong></a>
      <br>Stream the ALIA FPV view.
    </td>
    <td align="center" valign="top" width="33%">
      <a href="docs/followers/05-development/ubuntu-training-platform.md"><img src="docs/assets/training/gazebo-coast.png" width="220" alt="Coastal training scene in Gazebo for PX4 software-in-the-loop simulation"><br><strong>Gazebo</strong></a>
      <br>Test PX4 in simulation.
    </td>
    <td align="center" valign="top" width="33%">
      <a href="docs/README.md#qgroundcontrol-preview" title="Native QGroundControl integration"><img src="docs/assets/training/pixeagle-qgc-gazebo-sitl.png" width="220" alt="Preview of the custom PixEagle panel in QGroundControl"><br><strong>QGC controls</strong></a>
      <br><strong>Coming soon</strong>
    </td>
  </tr>
</table>

**Extend PixEagle** with your own [trackers](docs/trackers/05-development/creating-trackers.md), [detection models](docs/MODEL_SETUP.md#register-an-existing-model) and [followers](docs/followers/05-development/creating-followers.md).

## PixEagle on YouTube

<a href="https://www.youtube.com/watch?v=nMThQLC7nBg&amp;list=PLVZvZdBQdm_4oain9--ClKioiZrq64-Ky"><img align="left" width="150" src="https://img.youtube.com/vi/nMThQLC7nBg/mqdefault.jpg" alt="Play the first PixEagle demo and continue through the YouTube playlist"></a>

[**Watch from day one**](https://www.youtube.com/watch?v=nMThQLC7nBg&list=PLVZvZdBQdm_4oain9--ClKioiZrq64-Ky) · [Full PixEagle playlist](https://www.youtube.com/playlist?list=PLVZvZdBQdm_4oain9--ClKioiZrq64-Ky) · [PixEagle 2.0 demo](https://www.youtube.com/watch?v=vJn27WEXQJw&list=PLVZvZdBQdm_4oain9--ClKioiZrq64-Ky)

**Coming soon** · PixEagle 7 tutorials on setup, object tracking and X-Plane with PX4.

<br clear="left">

[All guides](docs/README.md) · [Live video sources](docs/video/README.md#supported-video-sources) · [Releases](https://github.com/alireza787b/PixEagle/releases) · [Issues](https://github.com/alireza787b/PixEagle/issues) · [Discussions](https://github.com/alireza787b/PixEagle/discussions)

<details>
<summary>Deployment and developer resources</summary>

Linux is the maintained deployment platform. Windows offers an
[Experimental Core local preview](docs/WINDOWS_SETUP.md) for video.

On a drone, PixEagle runs on a [companion computer](docs/drone-interface/04-infrastructure/companion-computer.md).
It communicates with a flight controller such as a Pixhawk running PX4.
Explore [MAVLink telemetry and MAVSDK](docs/drone-interface/README.md), [target following](docs/followers/README.md) and [GStreamer video](docs/video/03-gstreamer/README.md).

[Installation Guide](docs/INSTALLATION.md) · [Setup profiles](docs/setup/setup-profiles.md) · [Remote access](docs/setup/production-remote-reverse-proxy.md) · [Binary Download Policy](docs/setup/binary-download-policy.md) · [Developer guides](docs/README.md#developer-documentation)

</details>

PixEagle is open source under [Apache 2.0](LICENSE). It is not certified avionics.
[Safety and project use](docs/PROJECT-USE-AND-RELEASE.md) · [Contact Alireza](mailto:p30planets@gmail.com)
