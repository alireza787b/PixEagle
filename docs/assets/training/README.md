# Training images

These are unmodified retained captures, not generated operator screenshots.

| Image | Source | Scope |
| --- | --- | --- |
| `gazebo-coast.png` | `reports/sitl/follower-consolidation-20261111/training-attached-gimbal-operator-r2/acceptance-review/gazebo.png` | Actual Gazebo window; static populated scene |
| `qgc-gimbal-limitations.png` | Same run, `acceptance-review/qgc.png` | Actual QGC after Stop; visibly imperfect simulated image roll is intentionally retained |
| `gimbal-guidance-proof.png` | `training-attached-gimbal-integration-r6/review/summary.png` in that report root | Plot of PX4-observed position plus separate Gazebo geometry metrics; no command-integrated aircraft path |

The full private report directory retains exact revisions, native wire,
tracker/publication traces and original pose observations. Images alone do not
qualify a camera, airframe or release.

## Windows and Ubuntu walkthrough

- `windows-ubuntu-terminals.png` shows example commands and versions from the two test shells.
- `first-dashboard.png` shows the native Windows bundled clip before selection.
- `bootstrap.png` renders excerpts from the Ubuntu installer prompts.
- `airframe.png` and `camera.png` show the Windows PX4 X-Plane menus.
- `publish.png` and `link.png` show the Windows X-Plane Stream panel.
- `check.png` shows the PX4 console checks in Ubuntu on WSL 2.
- `alia-forward-view.png` shows the Windows RTSP image before PX4 connected.
- `alia-fpv-tracking.png` shows Edge with the WSL dashboard tracking a tug in the parked simulation.
- `native-rtsp-tracking.png` uses a generated test pattern.

Numbered arrows are guide annotations. The dashboard captures predate
the MAVLink2REST label change. Flight commands stayed blocked.
