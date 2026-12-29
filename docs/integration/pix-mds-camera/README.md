# PixEagle and MDS camera integration

PixEagle can run as a camera and local-vision service on a robot or smart-home host without MDS, PX4, or a Pixhawk. The camera-only role is opt-in. The normal PixEagle installation remains unchanged.

![PixEagle local tracking on a test MP4](00-standalone-tracking.png)

## What the walkthrough shows

- A Core PixEagle host plays an MP4 and tracks a selected object with the local CSRT tracker.
- Full PixEagle can add AI detection and SmartTracker after a compatible model is configured.
- An MDS administrator can pair an enrolled camera host from Fleet Ops.
- MDS Overview prefers direct adaptive WebRTC. The same player can use adaptive JPEG through the station when direct UDP is unavailable.
- **PixEagle** opens the paired dashboard. The MDS Viewer can watch the feed and download available recordings and model files. A direct PixEagle operator can select targets and configured models. Managing the model catalog requires a PixEagle administrator.
- Reconnect renews access. Disconnect removes the station access.

![MDS shows the aircraft and code before approval](02-compare.png)

![PixEagle approval for the MDS station](03-approve.png)

![MDS Overview with the paired PixEagle feed](06-webrtc.png)

![PixEagle opened as MDS Viewer](07-mds-viewer.png)

Direct MDS WebRTC uses PixEagle’s optional GStreamer sender and a reachable UDP path. The native PixEagle tab chooses its protocol independently. [Streaming requirements](../../video/04-streaming/webrtc-native-qualification.md)

## Try the same flow

1. Follow [Linux camera-only setup](../../setup/setup-profiles.md#camera-only-operation). Use the bundled video or set `VIDEO_SOURCE_TYPE: VIDEO_FILE`, `VIDEO_FILE_PATH` to the absolute path of the demo MP4 and `VIDEO_FILE_EOF_POLICY: LOOP`.
2. Open the PixEagle dashboard as an operator or administrator. Choose **Select Target** if needed, then drag a box around the object.
3. To add MDS, follow [companion setup](../../setup/setup-profiles.md#use-pixeagle-as-a-camera-on-an-mds-companion) for the enrolled Linux host, HTTPS and both managed services.
4. As an MDS administrator, choose **Set up** on H1 in **Overview**, or use **Fleet Ops → ⋯ → Camera**. Leave the port on **Auto**, then select **Connect → Open PixEagle**.
5. Sign in as a PixEagle administrator. Compare the aircraft, station and code in both tabs. Choose **Allow camera**, return to MDS and wait for **Camera connected**.
6. Sign out of the PixEagle administrator session to try the MDS Viewer workflow. In **Overview**, select the camera icon for a read-only preview. Choose **PixEagle** to open the dashboard in another tab. Check the aircraft ID, mode and **MDS Viewer · Read-only** label. If the preview pauses while you’re away, select **Retry** when you return.
7. In **Fleet Ops**, use **Reconnect** to recover access. If a new code appears, repeat the approval. Choose **Disconnect** and confirm to stop sharing. When **Camera off** appears, the station has lost access. You can still use local tracking in PixEagle.

**Moving to another station?** Disconnect on the original station while the
camera is reachable. If that station is lost, a native PixEagle administrator
can [remove its approval on the original camera](../../setup/setup-profiles.md#move-camera-access-or-recover-a-lost-station).
A replacement installation always needs fresh approval.

For standalone aircraft access later, use [the role restore procedure](../../setup/setup-profiles.md#restore-pixeagle-standalone-aircraft-access-later) on the installed checkout.

The [silent GIF walkthrough](walkthrough.gif) and [synthetic MP4 source](h1.mp4) are included for a local demo. The artifacts were recorded on a software-only fixture. Physical camera, ARM64 board, and tablet acceptance remain separate checks.
