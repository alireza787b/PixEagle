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

1. Configure PixEagle with `VIDEO_SOURCE_TYPE: VIDEO_FILE`, set `VIDEO_FILE_PATH` to an absolute path, and use `VIDEO_FILE_EOF_POLICY: LOOP`.
2. Stop PixEagle and run `sudo python3 src/classes/aircraft_role.py --activate-camera-only`.
3. Restart PixEagle and open its dashboard. Drag a box around the object. If selection is off, choose **Select Target** first.
4. To add MDS on the same companion, follow [companion setup](../../setup/setup-profiles.md#use-pixeagle-as-a-camera-on-an-mds-companion). If PixEagle is already camera-only, restart it after enrolling the companion. In MDS, use **Fleet Ops → Camera → Connect**.
5. Compare the code in MDS and PixEagle, then choose **Allow camera**. Sign out of the PixEagle administrator session after approval to try the MDS Viewer workflow.
6. In Overview, choose the camera icon. Use **Open PixEagle** for the paired dashboard tab.
7. In Fleet Ops, use **Reconnect** to recover access or **Remove access → Disconnect** to turn off sharing with the station.

For standalone aircraft access later, use [the role restore procedure](../../setup/setup-profiles.md#restore-pixeagle-standalone-aircraft-access-later) on the installed checkout.

The [silent GIF walkthrough](walkthrough.gif) and [synthetic MP4 source](h1.mp4) are included for a local demo. The artifacts were recorded on a software-only fixture. Physical camera, ARM64 board, and tablet acceptance remain separate checks.
