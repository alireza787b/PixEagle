# PixEagle Setup Profiles

Setup profiles are the supported way to turn the checked-in defaults into a
host-specific local runtime configuration. They keep beginner onboarding simple
without making remote backend exposure accidental.

## Source Of Truth

- `configs/config_default.yaml` is the checked-in runtime source of truth.
- `configs/config.yaml` is optional, gitignored, and created only for local
  overrides or an explicit setup profile.
- `dashboard/.env` is generated from `dashboard/env_default.yaml` when missing.
- `make reset-config` intentionally creates or replaces local config files after
  making backups; it is a maintenance command, not first-run setup.

Clean clones can run from `configs/config_default.yaml` without creating
`configs/config.yaml`.

## Camera-only operation

PixEagle installs normally by default. **Camera-only** is an opt-in Linux role
for video and local vision on a robot, home camera host, or MDS companion.
It works without MDS, PX4, or a Pixhawk. Install **Core** for video and local
tracking, or **Full** for compatible AI detection and SmartTracker after you
set up a trusted model. Use your existing PixEagle account and video settings.
[Full setup](../INSTALLATION.md#full-profile-ai-install-strategy) · [Model setup](../MODEL_SETUP.md)

Camera-only keeps PixEagle’s aircraft telemetry, PX4 following, physical
gimbal control and simulator controls off. The assignment persists across
config resets and service restarts.

On Linux, stop PixEagle and run this command from the installed checkout.
Then start PixEagle with your usual launcher and open its dashboard.

```bash
sudo python3 src/classes/aircraft_role.py --activate-camera-only
```

For a dry run, select a [local MP4 video source](../video/02-input-sources/video-file.md).
On the dashboard, drag a box around an object. If selection is off, choose
**Select Target** first. The screenshot shows active CSRT tracking on the MP4
with aircraft commands and telemetry off. The fixture ran only PixEagle.

![PixEagle tracks a green object in a test MP4. Aircraft commands are blocked and telemetry is disabled.](images/camera-only-tracking.png)

This step creates a random installation ID in `/etc/pixeagle/instance-id.json`
once. Keep that file on this companion and exclude it from reusable images.
Restoring standalone operation leaves the ID dormant. Re-enabling camera-only
mode on the same board reuses it. The ID grants no access.

An older camera-only installation can keep serving video without this file.
Run the same setup command during maintenance to create the ID. If an existing
record fails validation, check its contents and ownership before retrying.
Setup leaves the invalid record untouched.

### Use PixEagle as a camera on an MDS companion

When PixEagle setup detects an enrolled local MDS companion, it offers
**Enable camera-only operation alongside MDS? [y/N]**. Stop PixEagle before
choosing Yes, or use the command above. Declining defers shared-companion
activation. MDS keeps aircraft access. If you enabled camera-only before
installing MDS, restart PixEagle after local MDS enrollment to make pairing
available.

Run the MDS installer with `--resume` if it is waiting for camera-only setup.
Keep the companion grounded while both installations validate their local
services. [Companion setup screenshot](images/camera-only-sitl.png)

### Restore PixEagle standalone aircraft access later

You can keep the existing PixEagle installation. If the camera is paired with
MDS, first disconnect it in Fleet Ops while the companion is reachable. Retire
the MDS enrollment and coordinator before moving aircraft ownership to
standalone PixEagle. Keep camera-only mode while MDS owns aircraft access on
the same companion.

On the grounded standalone companion, stop the PixEagle runtime and run the
supported restore command from its checkout. It requires the local MDS
enrollment and coordinator to be absent.

```bash
sudo python3 src/classes/aircraft_role.py --restore-standalone
```

Verify the existing standalone setup before restarting PixEagle. If it needs
optional components or configuration, use the normal maintenance setup on the
installed checkout. A fresh bootstrap is unnecessary for the role change.
[Standalone installation](../INSTALLATION.md) · [Service management](../SERVICE_MANAGEMENT.md)

For a rollback to PixEagle source that predates camera-only setup, keep that
runtime stopped while the board belongs to MDS.

### Approve an MDS station

Start with [the production remote HTTPS profile](production-remote-reverse-proxy.md)
and a running camera-only installation. The MDS administrator starts **Connect**
from the equipped aircraft’s Fleet Ops details and opens the verified PixEagle
approval page.

HTTPS protects sign-in, pairing and signaling. MDS Auto preview uses direct
adaptive WebRTC over UDP when the browser can reach the negotiated camera media
path. It can switch to adaptive JPEG through the station over secure WebSocket
when direct video fails. The separate PixEagle tab runs its own video player.

Sign in to PixEagle as an administrator, then compare the aircraft and code
shown in both tabs. **Allow camera** approves that station for video access.
When the request includes MDS sign-in, approval also lets MDS users open this
dashboard as individual viewers. Sign out of the setup administrator before
trying the viewer link from that browser.
**Decline** ends the request. Close the setup tab when you finish.

![PixEagle approval for simulated aircraft H1, showing the station and comparison code](images/mds-camera-approval.png)

Each approved station has a separate read-only credential. PixEagle retains
its verifier in private installation storage alongside the browser account
store. MDS keeps the credential in its protected station store.

In MDS Overview, open the aircraft preview and select **Open PixEagle**. A
paired MDS viewer session uses the normal PixEagle dashboard. If a separate
PixEagle account is already signed in, choose **Open PixEagle** to keep using
that account or sign out before opening the MDS viewer again. If station
sign-in cannot finish, choose **Sign in to PixEagle** for the native sign-in.
Use your direct PixEagle operator or admin session for local target selection.

MDS sign-out ends the PixEagle viewer session started with that MDS login.
A disconnected viewer session expires within one minute. PixEagle sign-out
ends the viewer session on that camera.

## Source Checkout Provenance

Setup profiles configure a host; they do not establish which PixEagle source
revision is trusted. The mutable `main` one-liner is a beginner lab/development
lane. Production and Raspberry Pi acceptance use the exact-commit bootstrap in
the [Installation Guide](../INSTALLATION.md) with a reviewed 40-hex
`PIXEAGLE_COMMIT`. The bootstrap verifies a detached checkout `HEAD` before
publishing the install directory. Record that commit alongside the selected
profile and test evidence.

Rerunning `install.sh` on an existing branch checkout delegates to
`scripts/update.sh`. That update is clean-worktree and fast-forward-only, but it
is still branch-based; it is not a substitute for an exact production source
pin.

MAVSDK Server and MAVLink2REST downloads are governed separately by the
[Binary Download Policy](binary-download-policy.md). Setup profiles change local
PixEagle configuration; they do not change pinned external binary versions or
checksum policy.

When a profile asks for `LAN_HOST` or `PUBLIC_HOST`, provide the PixEagle
address or DNS name that the browser, QGC, reverse proxy, or test client will
put in the URL. These values become `Streaming.API_ALLOWED_HOSTS` request
authority entries and matching browser origins where needed. They are not GCS
client/source-IP allowlists. Restrict selected GCS devices with firewall,
VPN/overlay, or reverse-proxy source-IP rules, and keep PixEagle auth enabled
unless the explicitly named `unsafe_demo_lan_media_only` profile is being used
for media-only lab viewing.

`make init` reports setup state separately from profile state. Its final
summary distinguishes `ready`, `skipped`, `degraded`, and `manual follow-up`
items for dashboard dependencies, dashboard `.env`, and MAVSDK/MAVLink2REST
binaries; resolve non-ready items before using the related profile in a demo or
deployment.

## Native Windows Preview Boundary

The opt-in native Windows candidate is not a LAN, QGC, production, camera, or
flight setup profile. It runs only the checked-in Core local-lab contract:
Windows 11 x64, CPython 3.11/3.12, Node 24, bundled video, CSRT/KCF, and
authenticated loopback dashboard/backend access. Its setup internally applies
the loopback form of `demo_lan_browser`; Enter keeps `admin/admin`.

```cmd
set PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS=1
scripts\init.bat
scripts\run.bat
```

Optional manifest-pinned MAVSDK Server and MAVLink2REST sidecars can be
acquired during setup. The preview does not start them; acquisition proves
neither MAVLink routing nor PX4 or simulator behavior. Native HTTP JPEG,
WebSocket JPEG, and WebRTC passed the bounded native CI; clean-host operator
evidence is still required.

The LAN/public forms of `demo_lan_browser`, plus `field_qgc_video`,
`qgc_direct_media`, and `production_remote`, are outside the native preview.
AI/model management,
NCNN/dlib, custom GStreamer, services/auto-start, ARM64, camera hardware,
public exposure, PX4/SITL/X-Plane/Offboard/HIL, and field operation are also
unsupported or unvalidated. Use the
[Native Windows Preview](../WINDOWS_SETUP.md) for the complete boundary.

## Supported Automated Profiles

### `beginner_lab`

This is the profile applied by the concise same-host beginner command:

```bash
make demo
```

It combines loopback-only dashboard/API access with the included looping video,
`COMMAND_PREVIEW`, an active circuit breaker, and safety bypasses disabled. The
launcher starts the dashboard and main application without MAVSDK Server or
MAVLink2REST. Once a target is selected, **Start Follower Test** is available;
an explicitly enabled diagnostic bypass only adds a warning and never changes
the no-PX4 boundary. It is a tracker/follower calculation test, not PX4, SITL,
or vehicle-response evidence.

### `local_dev`

Use this when you want a local override that restates the safe default:

```bash
make setup-profile PROFILE=local_dev
```

It sets:

```yaml
Streaming:
  API_EXPOSURE_MODE: local_only
  HTTP_STREAM_HOST: 127.0.0.1
  API_CORS_ALLOWED_ORIGINS:
    - http://127.0.0.1:3040
    - http://localhost:3040
    - http://127.0.0.1:5077
    - http://localhost:5077
  API_ALLOWED_HOSTS: []
  API_AUTH_MODE: local_compat
  API_SYSTEM_RESTART_POLICY: local_only
  ALLOW_UNAUTHENTICATED_MEDIA_STREAMING: false

SmartTracker:
  SMART_TRACKER_MODEL_TRUST_POLICY: operator_ack_or_digest

GStreamer:
  ENABLE_GSTREAMER_STREAM: false
  GSTREAMER_HOST: 127.0.0.1
  GSTREAMER_PORT: 5600
```

### `follower_command_preview`

Use this explicit lab profile when a recorded video should exercise follower
math and produce inspectable command intents without a PX4 connection:

```bash
make setup-profile PROFILE=follower_command_preview
```

It selects the canonical looping `VIDEO_FILE` source, sets
`Follower.FOLLOWER_EXECUTION_MODE` to `COMMAND_PREVIEW`, keeps the circuit
breaker active, and preserves the
configured video-file path. It does not install a simulator, start MAVSDK, or
expose a new network service. Follow [Local Follower Test](../drone-interface/06-development/follower-command-preview.md)
for the run and evidence boundary. `COMMAND_PREVIEW` is the safe default of
the explicit beginner/lab `make demo` path. The checked-in runtime default
remains `PX4`; it requires a live source and continues to reject video-file
replay for autonomous Following.

### `field_qgc_video`

Use this when PixEagle runs on an onboard companion and QGroundControl runs on a
ground-station laptop, tablet, or phone on the vehicle network:

```bash
make qgc-video-profile GCS_HOST=192.168.10.20
```

Optional custom port:

```bash
make qgc-video-profile GCS_HOST=192.168.10.20 GSTREAMER_PORT=5600
```

This enables PixEagle GStreamer H.264/RTP/UDP output to the GCS host and keeps
the PixEagle backend loopback-only. In QGroundControl, select UDP h.264 video
and use the same port, normally `5600`.

This profile requires the maintained Linux custom-GStreamer path. It is not
supported by the native Windows Core preview.

Before relying on this profile, run:

```bash
make check-gstreamer-runtime
```

The check requires both an OpenCV build that reports `GStreamer: YES` and the
exact effective encoder/RTP/UDP plugin path. `x264enc` is always required as
the bounded software fallback; when hardware probing selects NVENC or VA-API,
`h264parse` is required too. A successful capability check does not prove
end-to-end QGC reception; confirm moving video on the target GCS.

This profile does not expose `/video_feed`, `/ws/video_feed`,
`/ws/webrtc_signaling`, or API routes to the LAN.

### `qgc_direct_media`

Use this guarded profile only with an advanced native client that implements
Bearer authentication, WebSocket Origin, and strict TLS. The focused QGC
transport proposals #14730 and #14731 do not implement those controls.

```bash
make qgc-direct-media-profile PUBLIC_HOST=pixeagle.example
```

Optional deployment-managed paths and non-default TLS port:

```bash
make qgc-direct-media-profile \
  PUBLIC_HOST=pixeagle.example \
  PUBLIC_ORIGIN=https://pixeagle.example:8443 \
  QGC_TOKEN_FILE="$HOME/.config/pixeagle/secrets/qgc-media-tokens.json" \
  QGC_HANDOFF_FILE="$HOME/.config/pixeagle/secrets/qgc-media-handoff.json"
```

The tool generates:

- an owner-only token file containing only a SHA-256 token hash, token ID,
  subject, enabled flag, and the single `media:read` scope;
- an owner-only one-time handoff file containing the plaintext bearer token,
  exact QGC HTTP/WebSocket URLs, authentication type, and Origin;
- a loopback PixEagle backend configuration for an external HTTPS/WSS reverse
  proxy.

It sets:

```yaml
Streaming:
  API_EXPOSURE_MODE: trusted_lan_legacy
  HTTP_STREAM_HOST: 127.0.0.1
  HTTP_STREAM_PORT: 5077
  API_ALLOWED_HOSTS:
    - pixeagle.example:443
  API_CORS_ALLOWED_ORIGINS:
    - https://pixeagle.example
  API_AUTH_MODE: machine_bearer
  API_BEARER_TOKEN_FILE: /absolute/path/to/qgc-media-tokens.json
  API_SECURITY_AUDIT_ENABLED: true

GStreamer:
  ENABLE_GSTREAMER_STREAM: false
```

`PUBLIC_HOST` is the TLS/proxy authority QGC will use in the URL, not the GCS
computer's client IP. To allow only a particular GCS laptop or tablet, scope
the external firewall or reverse proxy to that source address in addition to
the generated `media:read` bearer token.

Configure the reverse proxy to strip `/pixeagle-api` and forward it to
`http://127.0.0.1:5077`, including WebSocket upgrades. Configure the capable
native client from the handoff file:

- authentication: **Bearer token**;
- Origin: the exact generated HTTPS origin;
- custom CA file: required when the proxy certificate chains to a private CA.

Trust-store behavior is client-specific. Leave custom trust configuration
empty when normal system trust is sufficient, and validate private-CA behavior
with the selected client.

Delete the handoff file after securely transferring the token. Re-running the
profile refuses to overwrite either credential file unless
`ROTATE_QGC_TOKEN=1` is supplied. Rotation keeps an owner-only backup of the
hashed token record but never archives the plaintext handoff. If setup is
interrupted before it reports `Wrote configs/config.yaml`, the previous runtime
configuration remains authoritative; inspect or remove any partial
credential files, or deliberately rerun with rotation. The profile does not
install a reverse proxy, issue certificates, open firewall rules, install QGC,
or prove playback.
Authenticated QGC direct media remains future work. A target deployment still
needs TLS/proxy/firewall, credential-rotation, and receiver evidence.

PixEagle runtime revalidates generated token/user files before parsing them. On
POSIX they must remain regular, single-link, process-user-owned files with no
group/other permissions, and must not exceed 1 MiB.

### `demo_lan_browser`

This is the canonical guided browser-lab profile for both same-computer
loopback and an isolated LAN/operator-approved private overlay:

```bash
make demo-lan-browser-profile LAN_HOST=127.0.0.1
make demo-lan-browser-profile LAN_HOST=192.168.10.42
```

For the fastest beginner bench path after `make init`, use the wrapper:

```bash
make quick-browser-demo LAN_HOST=192.168.10.42
```

The one-line Linux installer offers one access choice after all setup locks are
released. It lists usable IPv4 addresses with interface and scope labels.
Pressing Enter selects the primary route and keeps `admin/admin`; entering `l`
starts the same authenticated bundled-video demo on loopback only, and entering
`c` accepts a custom address. A public address receives one plain-HTTP warning
and the HTTPS guide link.

The wrapper applies this profile, stores only the selected password hash in the
owner-only user file, starts a minimal dashboard/backend demo without MAVSDK
Server or MAVLink2REST, and prints the browser URL. In an interactive terminal
it asks for a username and password; pressing Enter keeps `admin/admin`.
Loopback binds `127.0.0.1` and never changes UFW. A network choice handles
active UFW when it can scope access to the trusted local CIDR. Use
`START_DEMO=0` to configure only and `TRUSTED_CIDR=<cidr>` when the network
scope cannot be inferred.

This network profile does not alter the selected video, tracker, follower mode,
or circuit-breaker state. To expose the included-video Follower Test on a
trusted browser device, apply `beginner_lab` first and then apply or run the
browser-demo profile. Cleanup removes the browser exposure while preserving
those separately selected non-network runtime choices.

The quick-demo user is an `admin` by default so a beginner or maintainer can
open Settings and runtime Logs immediately during the first bench check. The
account is still protected by browser-session login, the hashed credential file,
HttpOnly cookie, CSRF checks, and exact Host/Origin policy. If the first demo
account should be less privileged, run the wrapper with
`SESSION_ROLE=operator` or `SESSION_ROLE=viewer`; those roles intentionally do
not expose raw runtime logs.

The lab default is deliberately simple, not a production credential. To keep
the default without a prompt use `DEMO_CREDENTIAL_MODE=default`. To create a
one-time random password use `DEMO_CREDENTIAL_MODE=generated`; the owner-only
handoff file then contains the password. Commercial, public, or shared-network
deployments must use the production remote profile and TLS instead of this lab
default.

This profile also sets `API_SYSTEM_RESTART_POLICY: lab_admin_browser`. Its
authenticated admin may use the dashboard's pending-restart banner after a
saved system-tier setting changes. The backend still refuses restart while
following or Offboard is active, and requires a config backup plus durable
audit event. Browser sessions are process-local, so the dashboard returns to
sign-in after the replacement backend is reachable; use the same configured
account to continue. The supervised launcher and the bounded shutdown watchdog
preserve the same restart exit request, so a slow graceful shutdown cannot turn
an accepted restart into a stopped backend. Other setup profiles keep restart
authority loopback-only.

Before it changes anything, the wrapper prints the selected mode, host scope,
dashboard URL, login behavior, minimal-service scope, browser video transport
expectation, and cleanup command. Generated-password mode also identifies its
owner-only handoff path.
`DRY_RUN=1 START_DEMO=0` is a no-touch preview: it does not create credential
directories, write files, open firewall ports, or start tmux services.

After a bench demo, preview cleanup first:

```bash
DRY_RUN=1 CLOSE_FIREWALL=1 make quick-browser-demo-cleanup LAN_HOST=192.168.10.42
```

Then stop the demo, delete the generated handoff/user credential files, and
restore the local-only config profile:

```bash
CONFIRM=1 CLOSE_FIREWALL=1 make quick-browser-demo-cleanup LAN_HOST=192.168.10.42
```

Set `RESTORE_LOCAL_PROFILE=0` only when you are immediately applying another
reviewed profile such as `production_remote` or `field_qgc_video`. Otherwise,
leaving `configs/config.yaml` in the demo/browser-session profile can expose
the dashboard/backend on the next `make run`.

For a network lab, the wrapper's cleanup command includes `CLOSE_FIREWALL=1`
and the path to an owner-only firewall receipt. Loopback cleanup has no
firewall action. The setup transaction records only UFW rules
it actually creates; cleanup matches their unique ownership comments and never
deletes a pre-existing rule merely because it uses the same port. A missing
receipt changes no firewall rule, and an invalid receipt stops cleanup before
services, credentials, or config are changed. Set `CLOSE_FIREWALL=0` when the
wrapper did not manage UFW. Add `REMOVE_DEMO_BACKUPS=1` only when deleting
timestamped credential backups is intentional; backups are preserved by
default so an operator can recover from accidental cleanup.

`LAN_HOST` is the PixEagle host address or hostname that the browser will use,
not the GCS client address. The profile accepts canonical loopback for a
same-computer browser. It rejects wildcard, URL, credential-bearing, public
without explicit consent, multicast, documentation, and reserved values. IP
literals accepted by the guided quick wrapper are loopback, IPv4 RFC1918 private LAN,
shared private-overlay/CGNAT `100.64.0.0/10`, or IPv4 link-local addresses.
Hostnames must be local-scope names: single-label LAN names or names ending in
`.local`/`.lan`, not public DNS names. The lower-level profile validator can
represent IPv6 ULA and link-local literals, but the guided host discovery and
UFW scoping path is currently IPv4-only; use a local-scope hostname for an IPv6
browser lab. IPv6 zone identifiers such as `%eth0`/`%25eth0` are not accepted
because browser Host/CORS matching is ambiguous. The dashboard port `3040`
serves static assets and backend port `5077` serves browser API/media calls.

TLS is not only for domain names, but browser-trusted certificates are usually
easier with a DNS name or managed internal PKI. This profile intentionally uses
HTTP for beginner lab/private-overlay testing. That is acceptable only when the
network is isolated and operator-approved; it is not the production remote
browser profile.

The tool creates a local `configs/config.yaml` and an external hashed user file
under `configs/secrets/`. The credential store is gitignored and contains only
PBKDF2-SHA256 password hashes, not plaintext. Re-running the profile preserves
a valid existing account and password. Rotate only through an explicit
operator action:

```bash
make demo-lan-browser-profile LAN_HOST=192.168.10.42 ROTATE_DEMO_CREDENTIALS=1
```

A successful run prints `Generated browser-session user file:`. The beginner
default also prints `Beginner lab login: admin / admin`; change it before using
any non-isolated network. A generated or custom password is never written to
the hashed user store; keep handoff files and any displayed password out of
issue reports, checkpoint logs, and screenshots.

After login, select the account chip in the dashboard header to change the
current password. The default admin demo account also receives a **Users** tab;
its changes are written atomically to the same `API_SESSION_USER_FILE`, take
effect immediately, and revoke affected users' active sessions.

For break-glass recovery or stopped-runtime administration, use the offline
management CLI. It edits the same file format and creates owner-only backups by
default:

```bash
python3 scripts/setup/manage-browser-users.py --file configs/secrets/demo-browser-users.json list
python3 scripts/setup/manage-browser-users.py --file configs/secrets/demo-browser-users.json set-password --username admin --generate-password
python3 scripts/setup/manage-browser-users.py --file configs/secrets/demo-browser-users.json add --username viewer --role viewer --generate-password
python3 scripts/setup/manage-browser-users.py --file configs/secrets/demo-browser-users.json disable --username viewer
```

Restart PixEagle after offline changes when immediate enforcement matters.

For unattended beginner demos with a generated password, use an owner-only
handoff file:

```bash
make demo-lan-browser-profile LAN_HOST=192.168.10.42 \
  SETUP_PROFILE_ARGS="--credential-handoff-file $HOME/.config/pixeagle/secrets/demo-browser-handoff.json"
```

The quick wrapper creates that plaintext handoff only in
`DEMO_CREDENTIAL_MODE=generated`; prompt/default mode stores no second
plaintext credential artifact.

Temporary public-IP HTTP demos are supported only through an explicit override
for VPS/lab convenience:

```bash
ALLOW_PUBLIC_HTTP_DEMO=1 make quick-browser-demo LAN_HOST=<public-ip>
```

That path is plain HTTP and sends credentials without TLS. It exists only for a
short bench demo where the operator accepts the risk. That explicit consent
allows the default `OPEN_FIREWALL=auto` path to reconcile and verify
receipt-owned host-UFW rules. Use `OPEN_FIREWALL=0` only when those rules are
managed and verified separately. End the test with:

```bash
CONFIRM=1 CLOSE_FIREWALL=1 make quick-browser-demo-cleanup LAN_HOST=<public-ip>
```

Dashboard Auto mode attempts WebRTC first in this explicit lab profile and
falls back to WebSocket JPEG only after a bounded failure. When UFW is active,
the quick wrapper opens TCP `3040`/`5077` plus the exact Linux kernel ephemeral
UDP range used by aiortc ICE candidates. Private-address rules are scoped to the
detected or supplied trusted CIDR. Broad public rules require explicit
`ALLOW_PUBLIC_HTTP_DEMO=1` consent. The wrapper verifies requested rules before
it reports readiness. Its cleanup command passes an owner-only receipt
containing the unique comments for rules created by that run. Cleanup removes
only those owned rules; an existing rule on the same port is preserved.

A VPS provider firewall is separate from UFW and must allow the UDP range
printed by the wrapper for the duration of the lab. This deliberately broad,
temporary UDP allowance makes the beginner bench path work without TURN; it can
also expose unrelated UDP listeners in that range. Production remote browser
access must instead use the guarded TLS/reverse-proxy profile and a reviewed
ICE/TURN/firewall design. Server STUN/TURN settings do not provision TURN or
distribute browser relay secrets.

It sets:

```yaml
Streaming:
  API_EXPOSURE_MODE: trusted_lan_legacy
  HTTP_STREAM_HOST: 0.0.0.0
  HTTP_STREAM_PORT: 5077
  API_CORS_ALLOWED_ORIGINS:
    - http://127.0.0.1:3040
    - http://localhost:3040
    - http://127.0.0.1:5077
    - http://localhost:5077
    - http://192.168.10.42:3040
    - http://192.168.10.42:5077
  API_ALLOWED_HOSTS:
    - 192.168.10.42
  API_AUTH_MODE: browser_session
  API_SESSION_USER_FILE: /absolute/path/to/configs/secrets/demo-browser-users.json
  API_SESSION_COOKIE_SECURE: false
```

When `make run` sees `trusted_lan_legacy` plus `browser_session`, it binds the
static dashboard server on the LAN and passes the same exposure mode to the
dashboard process. Backend APIs, MJPEG, video WebSocket, and WebRTC signaling
still require login/session credentials, CSRF for browser mutations, exact Host,
and exact Origin checks. The browser dashboard uses port `3040` for static
assets and port `5077` for backend API/media calls, so lab firewalls must allow
both TCP ports and the printed WebRTC UDP range only from the trusted demo
device/CIDR. A private overlay/VPN such as NetBird can reduce who can reach
those ports, but it is still a transport control rather than production
approval. This profile is HTTP lab convenience, not production remote access;
enable TLS or a reviewed equivalent deployment boundary plus
deployment-managed credentials and TURN/firewall evidence before using
PixEagle on untrusted or production networks.

### `unsafe_demo_lan_media_only`

Use this only when a lab or bench test needs anonymous MJPEG/WebSocket video
from PixEagle and does not need a remote dashboard or control panel:

```bash
make unsafe-demo-lan-media-profile LAN_HOST=192.168.10.42
```

Temporary public-IP benches require an explicit override:

```bash
make unsafe-demo-lan-media-profile \
  LAN_HOST=<public-ip> \
  SETUP_PROFILE_ARGS=--allow-public-http-demo
```

This profile enables only the raw media endpoints:

- `GET /video_feed`
- `WS /ws/video_feed`

It does not make dashboard, control, config, logs, typed status/telemetry,
`/api/v1/streams/media-health`, or `/ws/webrtc_signaling` anonymous. It keeps
`API_AUTH_MODE: local_compat`, so non-loopback API callers remain unauthorized
unless a separate reviewed session or bearer-token profile is configured. For a
remote browser dashboard, use `demo_lan_browser`; for production or serious
remote native media, use `qgc_direct_media` behind HTTPS/WSS.

It sets:

```yaml
Streaming:
  API_EXPOSURE_MODE: trusted_lan_legacy
  HTTP_STREAM_HOST: 0.0.0.0
  HTTP_STREAM_PORT: 5077
  API_CORS_ALLOWED_ORIGINS:
    - http://127.0.0.1:3040
    - http://localhost:3040
    - http://127.0.0.1:5077
    - http://localhost:5077
    - http://192.168.10.42:3040
    - http://192.168.10.42:5077
  API_ALLOWED_HOSTS:
    - 192.168.10.42
  API_AUTH_MODE: local_compat
  API_BEARER_TOKEN_FILE: ""
  API_SESSION_USER_FILE: ""
  ALLOW_UNAUTHENTICATED_MEDIA_STREAMING: true
  API_SECURITY_AUDIT_ENABLED: true
```

Native clients such as QGC may omit `Origin` on `ws://.../ws/video_feed` in
this unsafe profile. Browser WebSocket requests that include an `Origin` still
must match `API_CORS_ALLOWED_ORIGINS`, and HTTP requests still must pass exact
Host/CORS/browser-origin checks. Query-string credentials remain rejected.

The anonymous exception is controlled only by
`ALLOW_UNAUTHENTICATED_MEDIA_STREAMING`. Do not try to create an anonymous
"selected GCS IP" mode with `API_ALLOWED_HOSTS`; that key is the request Host
authority check. If the bench must be limited to one laptop, add a firewall or
reverse-proxy source-IP rule for that laptop and remove the unsafe profile when
testing is complete.

This mode is intentionally loud and non-default because anyone who can reach the
URL can view the live video. Use it only on isolated lab networks, private
overlays, or short operator-approved public benches, then restore a safer
profile with `make setup-profile PROFILE=local_dev` or the normal cleanup path.

### `production_remote`

Use this when PixEagle will sit behind a separately secured HTTPS/WSS reverse
proxy or equivalent reviewed trust boundary:

```bash
install -d -m 0700 "$HOME/.config/pixeagle/secrets"
make production-remote-profile \
  PUBLIC_HOST=pixeagle.example \
  SESSION_USER_FILE="$HOME/.config/pixeagle/secrets/browser-users.json" \
  CREDENTIAL_HANDOFF_FILE="$HOME/.config/pixeagle/secrets/initial-credentials.json"
```

Optional custom public origin:

```bash
make production-remote-profile \
  PUBLIC_HOST=pixeagle.example \
  PUBLIC_ORIGIN=https://pixeagle.example:8443 \
  SESSION_USER_FILE="$HOME/.config/pixeagle/secrets/browser-users.json" \
  CREDENTIAL_HANDOFF_FILE="$HOME/.config/pixeagle/secrets/initial-credentials.json"
```

`PUBLIC_HOST` is the browser-visible TLS endpoint host, without scheme, path, or
port. If a non-standard HTTPS port is needed, put it in `PUBLIC_ORIGIN`.
`SESSION_USER_FILE` is required and must be a deployment-managed path; the
profile refuses to reuse the demo credential path. The tool generates an
external PBKDF2-SHA256 browser-session user file and sets
`API_SESSION_COOKIE_SECURE: true`. Interactive use can show the generated
password once. Non-interactive use must provide `CREDENTIAL_HANDOFF_FILE` or
explicitly acknowledge captured stdout with `SHOW_GENERATED_PASSWORD=1`.
Delete the owner-only handoff file after secure transfer.

Unless overridden with `SESSION_USERNAME`, the generated initial account is
named `pixeagle-operator` and has the `admin` role. The username is a stable
deployment default, not a reduced-privilege role label; use the account dialog
or user-management CLI to create separate operator/viewer accounts and remove
or rename deployment defaults according to local policy.

Production credential generation currently runs on the Linux deployment host
because POSIX owner-only mode is enforced; Windows ACL automation is not yet
evidence-backed. The setup utility rejects output-path collisions and applies
credential/config writes atomically with rollback if the later config commit
fails.

For ordinary administration, an authenticated admin can use the dashboard
account chip. The deployment directory containing `SESSION_USER_FILE` must be
owned by the PixEagle process user and must not be group/other writable, so the
running process can perform safe atomic account updates.

For break-glass production password reset, run the same offline user-management
CLI against the deployment-managed `SESSION_USER_FILE` and transfer any
generated password through a one-time owner-only handoff file:

```bash
python3 scripts/setup/manage-browser-users.py \
  --file "$HOME/.config/pixeagle/secrets/browser-users.json" \
  set-password --username pixeagle-operator --generate-password \
  --credential-handoff-file "$HOME/.config/pixeagle/secrets/reset-handoff.json"
```

Delete the handoff file after secure transfer and restart PixEagle so the
offline snapshot is enforced.

The profile intentionally keeps the PixEagle backend loopback-only. It prepares
PixEagle for a reverse proxy; it does not install nginx/Caddy, open firewall
ports, register services, run SITL/HIL, or prove the deployment:

```yaml
Streaming:
  API_EXPOSURE_MODE: trusted_lan_legacy
  HTTP_STREAM_HOST: 127.0.0.1
  HTTP_STREAM_PORT: 5077
  API_SYSTEM_RESTART_POLICY: local_only
  API_CORS_ALLOWED_ORIGINS:
    - https://pixeagle.example
  API_ALLOWED_HOSTS:
    - pixeagle.example:443
  API_AUTH_MODE: browser_session
  API_SESSION_USER_FILE: /home/operator/.config/pixeagle/secrets/browser-users.json
  API_SESSION_COOKIE_SECURE: true
  API_SECURITY_AUDIT_ENABLED: true

SmartTracker:
  SMART_TRACKER_MODEL_TRUST_POLICY: digest_required
```

Production model registration and dashboard upload therefore require the
publisher's expected SHA-256 in addition to explicit operator trust. See
[`docs/MODEL_SETUP.md`](../MODEL_SETUP.md).

The recommended same-origin production shape is:

- serve the dashboard under `/pixeagle`;
- proxy `/pixeagle-api` to `http://127.0.0.1:5077`;
- validate the external `Host` at the proxy and preserve the reviewed public
  hostname when forwarding; public authority ports such as `:8443` are
  accepted for exact allowed hosts while direct loopback requests remain pinned
  to backend port `5077`;
- preserve and validate `Origin`;
- keep direct backend port `5077` closed to untrusted networks;
- use HTTPS/WSS with a browser-trusted public certificate, internal PKI, or
  another reviewed trust anchor.

Follow the maintained
[production remote reverse-proxy runbook](production-remote-reverse-proxy.md)
for Linux ownership, nginx path rewriting, WebSocket upgrade handling,
firewall boundaries, the opt-in local HTTPS/browser evidence harness, target
evidence collection, and rollback.

The dashboard already supports this shape: when served under `/pixeagle`, it
routes API and media calls through `/pixeagle-api`. If an operator chooses a
different path or direct API origin, document the reverse-proxy rules and CORS
origin explicitly before handoff.

When `make run` sees this loopback backend/browser-session profile, it keeps
the static dashboard server on loopback by default. The LAN auto-bind behavior
is reserved for `demo_lan_browser`, where the backend bind is intentionally
non-loopback. To expose the production dashboard, terminate HTTPS/WSS at the
reviewed proxy or tunnel instead of relying on the raw development server.

Production readiness still requires operator review, proxy/firewall evidence,
credential handoff evidence, adversarial browser/session/media tests, and the
normal PixEagle safety evidence gates. Do not claim production remote-browser
success from the setup-profile output alone.

Do not create a no-password remote control panel. If a beginner needs remote
video quickly, use `field_qgc_video`; it is the simplest QGC path and does not
open the PixEagle backend. Use `unsafe_demo_lan_media_only` only when anonymous
raw media is explicitly acceptable for a lab/bench. Use `qgc_direct_media` only
when HTTPS/WSS and a reviewed compatible native client are available. If a
beginner needs the full browser dashboard from another device, use
`demo_lan_browser` so setup generates credentials rather than exposing
anonymous backend control.

## Tooling

List profiles:

```bash
python3 scripts/setup/apply-setup-profile.py --list-profiles
```

Preview changes:

```bash
python3 scripts/setup/apply-setup-profile.py --profile field_qgc_video --gcs-host 192.168.10.20 --dry-run
python3 scripts/setup/apply-setup-profile.py --profile follower_command_preview --dry-run
python3 scripts/setup/apply-setup-profile.py --profile qgc_direct_media --public-host pixeagle.example --dry-run
python3 scripts/setup/apply-setup-profile.py --profile demo_lan_browser --lan-host 192.168.10.42 --dry-run
python3 scripts/setup/apply-setup-profile.py --profile unsafe_demo_lan_media_only --lan-host 192.168.10.42 --dry-run
python3 scripts/setup/apply-setup-profile.py --profile production_remote --public-host pixeagle.example --session-user-file "$HOME/.config/pixeagle/secrets/browser-users.json" --credential-handoff-file "$HOME/.config/pixeagle/secrets/initial-credentials.json" --dry-run
```

Apply changes:

```bash
python3 scripts/setup/apply-setup-profile.py --profile field_qgc_video --gcs-host 192.168.10.20
python3 scripts/setup/apply-setup-profile.py --profile follower_command_preview
python3 scripts/setup/apply-setup-profile.py --profile demo_lan_browser --lan-host 192.168.10.42
python3 scripts/setup/apply-setup-profile.py --profile unsafe_demo_lan_media_only --lan-host 192.168.10.42
python3 scripts/setup/apply-setup-profile.py --profile production_remote --public-host pixeagle.example --session-user-file "$HOME/.config/pixeagle/secrets/browser-users.json" --credential-handoff-file "$HOME/.config/pixeagle/secrets/initial-credentials.json"
```

When the destination `configs/config.yaml` already exists, the tool creates a
timestamped backup before writing unless `--no-backup` is explicitly supplied.

## QGC Direct HTTP/WebSocket Media

The simplest field QGC path remains GStreamer UDP/RTP. The guarded
`qgc_direct_media` profile supports an advanced HTTP/WebSocket client with
Authorization, WebSocket Origin, strict TLS, and protected secret storage. It
requires:

- `Streaming.API_EXPOSURE_MODE: trusted_lan_legacy`;
- exact `Streaming.API_ALLOWED_HOSTS` matching the URL/proxy Host authority,
  not the GCS source IP;
- `Streaming.API_AUTH_MODE: machine_bearer` or a reviewed mixed session/bearer
  deployment;
- a bearer token with `media:read` only for future video-only QGC use;
- no query-string credentials;
- HTTPS/WSS with deployment-managed trust for production.

The profile keeps PixEagle loopback behind an external proxy and does not prove
QGC playback. QGC #14730/#14731 are unauthenticated transport proposals and
cannot use this profile; authenticated QGC integration remains a separate
future security slice.

See [Remote Media Security](../video/04-streaming/remote-media-security.md) and
[QGC HTTP/WebSocket Source Plan](../video/04-streaming/qgc-http-websocket-source-plan.md).
