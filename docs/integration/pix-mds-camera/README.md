# PixEagle and MDS camera integration

PixEagle can run as a camera and local-vision service on a robot or smart-home host without MDS, PX4, or a Pixhawk. The camera-only role is opt-in. The normal PixEagle installation remains unchanged.

![PixEagle local tracking on a test MP4](00-standalone-tracking.png)

## What the walkthrough shows

- A Core PixEagle host plays an MP4 and tracks a selected object with the local CSRT tracker.
- Full PixEagle can add AI detection and SmartTracker after a compatible model is configured.
- An MDS administrator can pair an enrolled camera host from Fleet Ops.
- MDS Overview prefers direct adaptive WebRTC. The same player can use adaptive JPEG through the station when direct UDP is unavailable.
- **Open PixEagle** opens the paired dashboard. The MDS Viewer can watch the feed. A direct PixEagle operator can select targets and configured models. Managing the model catalog requires a PixEagle administrator.
- Reconnect renews access. Disconnect removes the station access.

![PixEagle approval for the MDS station](03-approve.png)

![MDS Overview with the paired PixEagle feed](06-webrtc.png)

![PixEagle opened as MDS Viewer](07-mds-viewer.png)

Direct MDS WebRTC uses PixEagle’s optional GStreamer sender and a reachable UDP path. The native PixEagle tab chooses its protocol independently. [Streaming requirements](../../video/04-streaming/webrtc-native-qualification.md)

## Try the same flow

1. Follow [Linux camera-only setup](../../setup/setup-profiles.md#camera-only-operation). Use the bundled video or set `VIDEO_SOURCE_TYPE: VIDEO_FILE`, `VIDEO_FILE_PATH` to the absolute path of the demo MP4 and `VIDEO_FILE_EOF_POLICY: LOOP`.
2. Open the PixEagle dashboard as an operator or administrator. Choose **Select Target** if needed, then drag a box around the object.
3. To add MDS, follow [companion setup](../../setup/setup-profiles.md#use-pixeagle-as-a-camera-on-an-mds-companion) for the enrolled Linux host, HTTPS and both managed services.
4. As an MDS administrator, select the aircraft in **Fleet Ops** and choose **Camera → Connect → Open PixEagle**.
5. Sign in as a PixEagle administrator. Compare the aircraft, station and code in both tabs. Choose **Allow camera**, return to MDS and wait for **Connected**.
6. Sign out of the PixEagle administrator session to try the MDS Viewer workflow. In **Overview**, select the camera icon for a read-only preview. Choose **Open PixEagle** to open the dashboard in another tab.
7. In **Fleet Ops**, use **Reconnect** to recover access. If a new code appears, repeat the approval. Use **Remove access → Disconnect** to stop sharing.

For standalone aircraft access later, use [the role restore procedure](../../setup/setup-profiles.md#restore-pixeagle-standalone-aircraft-access-later) on the installed checkout.

The [silent GIF walkthrough](walkthrough.gif) and [synthetic MP4 source](h1.mp4) are included for a local demo. The artifacts were recorded on a software-only fixture. Physical camera, ARM64 board, and tablet acceptance remain separate checks.
