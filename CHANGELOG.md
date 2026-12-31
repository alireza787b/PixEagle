# PixEagle Changelog

## Unreleased

## Version 7.8.1 (2026-12-31) - A simpler first run

- Start with one installer command for Linux (including Ubuntu on a Mac)
  or the Windows 11 Core preview. Each platform has a step-by-step guide.
- Track an object in the sample video with a new illustrated walkthrough.
  No drone, camera or AI model is required.
- Explore features through linked screenshots and watch the original PixEagle
  playlist. The documentation index separates simulation and developer guides
  from the first run.
- Retire the obsolete sync guide in favor of the maintained update instructions.

## Version 7.8.0 (2026-12-31) - Windows preview and X-Plane camera lab

- Fix Windows Python selection, quoting, account permissions and interrupted
  setup repair. Keep shell manifests readable in Windows checkouts.
- Add an experimental X-Plane Stream profile, local WSL video relay and
  read-only QGroundControl feed. Start all three telemetry helpers from one
  terminal. Label MAVLink2REST availability separately from vehicle readiness.
- Warn viewers when video frames stop arriving or become stale.
- Keep retrying after long video outages without overflowing the retry delay.
- Upgrade older gRPC runtimes during Core setup so the pinned MAVSDK client
  can import its generated Python modules.
- Install PyYAML in the PX4 SIH workflow so a clean runner can load the
  follower command schema during validation.

## Version 7.7.0 (2026-12-29) - Camera-only operation and MDS station access

- Give camera-only setups a stable installation ID shared by media and the
  authenticated integration context. Existing installations can add it by
  rerunning camera-only setup.
- Offer camera-only setup on Linux companions with MDS. Keep browser video
  available while deferring PixEagle aircraft connections and local flight services.
- Approve MDS camera access with a comparison code and support adaptive
  WebRTC preview, JPEG fallback, and an MDS Viewer sign-in. Identify the
  approved aircraft and mode in the Viewer header and hide unavailable
  recording, tracking and configuration actions.
- Show the next setup step when the shared companion needs a camera-only
  assignment before the Linux browser lab can start.
- Keep existing approval during a station transfer. A PixEagle administrator
  can remove a lost station on the original camera and approve a new one.
  Expiry of the preview credential alone leaves the approval renewable.

## Version 7.6.3 (2026-12-10) - Operator controls and guidance corrections

- Keep Start available while arm, airborne or target readiness settles; retry
  those conditions three times inside one cancelable startup task.
- Use the command owner's TTL for tracker-stall and image-age checks, retain
  observed aircraft type across delayed samples, and preserve experimental
  simulator recovery budgets instead of overriding them in code.
- Add opt-in fixed-camera roll compensation and lateral filtering for MC Chase.
- Correct MC Chase's deg/s yaw gains at both initialization and live updates,
  removing an unintended 57.3× gain from its rad/s internal controller.
- Level the rendered gimbal image when joint limits permit, retaining optical
  pointing when full stabilization is mechanically unreachable.
- Preserve MC Chase's current forward speed during target replacement.
- Remove the undeclared gimbal-vector vertical gain and capture cutoff; retain
  line-of-sight projection and the existing shared direction classifier.

## Version 7.6.2 (2026-12-09) - Follow convergence and governance consolidation

- Gimbal velocity-vector follower: add altitude-control-gated final-approach
  capture (freeze horizontal pursuit and yaw beyond `CAPTURE_DEPRESSION_DEG`)
  and `VERTICAL_GAIN` adaptive vertical closure. Fixes the vertical-mount gimbal
  "barely descends / orbits the target" behavior in both MC and FW paths.
- Following teardown: release the Stop latch whenever the teardown task
  completes so a failed/unconfirmed Hold no longer deadlocks Start, target
  re-selection, or a guarded restart. Surface `following_hold_unconfirmed` as an
  explicit recoverable reason.
- Governance: remove the inherited AI agent journal/checkpoint paper-trail into
  a single source of truth, rewrite `AGENTS.md`, and add `docs/CLEANUP.md`.

## Version 7.6.1 (2026-11-24) - Recording availability patch

- Fix the Recordings page showing `Failed to load recordings: HTTP 503` with
  zero storage when recording startup failed. Read routes now return a bounded,
  explicit unavailable reason instead of hiding it behind a generic HTTP error.
- Keep recording available when only storage monitoring fails, and surface the
  storage error in both the Recordings page and dashboard quick controls.
- Resolve relative recording output paths from the project root consistently in
  the recording and storage managers, and continue startup when crash recovery
  fails.
- Add backend and dashboard regressions for unavailable status, empty recording
  lists, mutation error details, path resolution, and disabled quick controls.

## Version 7.6.0 (2026-11-24) - Stock guidance and configuration release

- Align matched public defaults and private overlays with schema 1.11. Preserve
  supported expert policy settings; private installation files stay outside Git.
- Reuse camera Home after fresh settled tailsitter transitions, with manual,
  tracking and lifecycle priority. No saved-angle policy or mount change.
- Retain the 7.5.4 replay corrections: submitted commands, optional PX4 setpoints
  and observed motion remain separately identified, including missing data.

- Separate telemetry freshness from aircraft identity: late advancing heartbeat
  observations no longer manufacture connection changes that reject Follow
  Start. Keep stale-data, real reconnect/reboot, target and authority guards.
- Recenter the rendered gimbal's rest/Home view after fresh settled MC/FW phase
  changes, reusing canonical tailsitter geometry without changing SIP axes.
- Match explicitly sensorless Gazebo variants to PX4's no-pitot configuration
  before opening operator controls, with disarm and parameter-readback checks.
  Preserve normal sensor-equipped profiles and all unrelated arming checks.
- Share one enriched, locally pinned coastal showcase across all five Gazebo
  training profiles. Keep aircraft/camera contracts independent of world props;
  configure the spectator view through native Gazebo camera tracking only.
- Make public MC Chase startup request configurable at 0.5 m/s, with a saved
  4 m/s total/forward ceiling. Preserve missing/null legacy startup behavior,
  conservative lateral/vertical caps and explicit Config Sync adoption.
- Preserve structured Start preconditions and sanitized changed-field diagnostics
  when a staged context check refuses acquisition. Matching QGC reports a
  confirmed failure across same-backend context refreshes instead of an unknown
  outcome; no automatic flight-action retry is introduced.

- Integrate stock MAVLink flight sessions with application Start/Stop, phase-bound
  speed controls and bounded target recovery. Reuse one commander and one
  telemetry owner; ordinary MC/FW/VTOL operation needs no firmware patch or DDS.
- Fix the reproduced readiness/command-snapshot race while retaining original
  input freshness. Stop/transition/takeover cannot replay an older mode command.
- Set new-install public defaults to MC Position, altitude guidance off,
  relative altitude 5–100 m and circuit breaker on. Public session speed remains
  bounded; explicit expert permission enables the existing velocity override.
  Saved legacy configuration requires Config Sync preview/apply for adoption.
- Renew unmodified official PX4 simulation and private QGC proxy-speed labels.
  Read-only reports distinguish requested, submitted and PX4-observed motion.
- Extend the shared verified builder to stock Gazebo. Stock training no longer
  requires a native-adapter bundle; the example launcher uses that stock path.
  Earlier native experiments and their evidence remain explicitly separate.
- Discover missing telemetry-route identity through a bounded, read-only
  AUTOPILOT_VERSION request, independent of MAVSDK's link and an open GCS.
  Keep existing received-identity guards and skip discovery during following.
  Log FW sensor/proxy feedback changes once per source transition.
- Stable source release after matched package and simulation acceptance. Physical
  aircraft acceptance remains separate. Stock FW attitude/thrust projection is not
  TECS; ground-speed proxy cannot prove stall margin. Private expert profiles and
  aircraft firmware remain separate.

## Version 7.6.0-rc.3 (2026-11-16) - Unattended helper renewal

- Respect unattended setup when replacing outdated pinned helper binaries or
  moving a verified legacy helper. Downloads still publish only after checksum
  verification; failed downloads retain the previous binary.
- Keep interactive confirmation and refuse replacement on closed input.
  Add offline executable regressions for both helpers, including checksum
  failure and preservation of the installed file.
- Supersede the unpublished rc.2 handoff after its ARM64 bench update exposed
  the downloader prompt. Guidance, saved profiles and public limits are unchanged.

## Version 7.6.0-rc.2 (2026-11-16) - Runtime and dependency renewal

- Migrate to the maintained `mavsdk-grpc` client, with reviewed MAVSDK Server
  v4.2.0 and MAVLink2REST 1.1.1 pins and shared managed-setup migration.
  Existing OpenCV/GStreamer providers and saved configuration are preserved.
- Keep healthy aircraft identity through unavailable individual telemetry
  messages; missing measurements remain unavailable. Protect live log writers
  across wall-clock corrections and separate component lifetimes.
- Repair X11 software rendering in isolated desktop training containers.
  Backend and aircraft-network isolation remain unchanged.
- Renew backend, setup, Dashboard and matched private QGC software checks.
  The operator confirmed simulator interface/video and exercised MC/FW sessions;
  this is not physical camera, aircraft or unrestricted-envelope qualification.
- Public safety defaults remain unchanged. Private aircraft overlays remain
  outside the repository. Native hardware admission and the separately planned
  steep-descent envelope remain explicit qualification gates.

## Version 7.6.0-rc.1 (2026-11-15) - Training and follower consolidation candidate

- Add the repeatable Ubuntu/Gazebo training launcher, production-path camera
  projection and source-timed external-gimbal simulation, with saved observed
  PX4 evidence and explicit model/qualification limits.
- Share MC/FW/VTOL profile readiness, command ownership, session speed and Stop
  reconciliation. Transition ends following; a new Start is required afterward.
- Preserve public MC Position, VIDEO_FILE/CSRT, altitude-guidance-off and circuit
  breaker defaults. The one shared relative-altitude floor is 30 m, with the
  existing 2 m warning band. Saved installation values require explicit Config
  Sync acceptance; private owner overlays remain outside git.
- Retain current native PX4 envelope and capability gates. The experimental
  firmware remains pinned to its tested baseline; it is not a stock-PX4
  replacement or a qualified arbitrary-angle dive implementation.
- Prerelease pending renewed platform packages and hardware acceptance. Custom
  QGC stays private and unreleased. Existing simulation acceptance does not
  qualify a different aircraft, camera, link or unrestricted flight envelope.

## Version 7.5.4 (2026-11-22) - Flight replay diagnostics

- Prefer recorded submitted command fields in read-only SIH replays and label
  their provenance. Missing or stale measurements stay blank.
- Show speed request, optional PX4 velocity setpoint and observed motion
  separately. This patch changes evidence reporting only.

## Version 7.5.3 (2026-10-27) - Release identity alignment

- Align backend, Dashboard package metadata and installer version with the
  patch release. Tagged 7.5.2 source retained the 7.5.1 internal version.
- Reuse the session speed control on the Follower page with independent Stop
  access. Retain acknowledged values through temporary status failures and
  close editors when their session changes.
- No guidance, safety, configuration-default or API behavior changes.

## Version 7.5.2 (2026-10-26) - Gimbal smoke-fixture contract

- Declare the smoke fixture's explicit vertical/reverse/yaw capabilities so
  its expected vertical guidance exercises the production capability contract.
- Keep production handling of unknown provider capabilities fail-closed.

## Version 7.5.1 (2026-10-25) - Fixed-wing policy migration patch

- Treat a saved configuration that predates both typed and legacy fixed-wing
  speed-policy fields as the maintained automatic policy. Explicit legacy
  `ALLOW_GROUND_SPEED_FALLBACK: false` remains airspeed-only.
- Keep the distinct ground-speed-proxy diagnostics and fail-closed behavior,
  with regression coverage for missing-policy migration.

## Version 7.5.0 (2026-10-25) - Follower contracts and SIH evidence

- Publish the unified follower scenario contract and read-only SIH visualizer
  for all eight registered follower profiles, with explicit input, command,
  airframe, altitude, speed-source, and evidence provenance fields.
- Preserve production command fields and independent target truth in reports;
  distinguish PX4-observed pose from command intent and show observed target
  range and motion summaries in the gallery.
- Keep public altitude guidance disabled, the circuit breaker enabled, and
  fixed-wing automatic airspeed-first/ground-speed-proxy selection fail-closed.
- Correct front/side visualization axes and retain the private vertical-gimbal
  profile as an explicit experimental overlay. Its independent PX4 altitude
  response remains a qualification gate; this release does not claim that
  profile is flight-qualified.
- Retain the tested session-speed, adaptive-video, and QGC integration
  contracts from the 7.5.0 release candidates.

## Version 7.5.0-rc.2 (2026-10-22) - Session Speed Candidate

- Add capability-driven session speed override and restore for GM Velocity
  Vector, shared by Dashboard and custom native QGC without saved-setting edits.
- Keep acknowledged speed prominent, add guarded exact entry and touch-sized
  steps/restore, and correct the enlarged QGC Options layout.
- Preserve pilot/Land/RTL authority during delayed cleanup and apply the normal
  slew limiter during confirmed target recovery.
- Preserve video-file/CSRT, constant-position following, altitude safeguards and
  command-blocked factory defaults. Faster private profiles remain separate.
- Software and isolated PX4 SIH evidence passed. This is a prerelease pending
  matched Windows and hardware acceptance; it does not qualify real flight or
  enable native QGC WebRTC production advertisement.

## Version 7.5.0-rc.1 (2026-10-20) - Adaptive Video Qualification Candidate

- Preserve RTSP capture sessions and restore explicitly configured bounded target
  continuity without changing saved flight gains or installation geometry.
- Add an optional, capability-gated GStreamer native WebRTC sender, negotiated
  codec bounds, bounded frame metadata and shared payload/workload diagnostics.
  Ordinary QGC deployments retain authenticated JPEG fallback. Native WebRTC is
  not enabled for production by this candidate.
- Honor the canonical adaptive-workload switch across JPEG and the experimental
  native provider; keep WebRTC congestion control and freshness checks active.
- Retire six ineffective streaming settings through explicit Config Sync review.
  Unrelated saves preserve existing retired values until removal is approved.
- Reconcile optional GStreamer runtime dependencies through existing setup/update
  workflows while preserving source-built OpenCV and the lightweight Core path.
- Document factory 720p defaults, the private Pi baseline, field tuning, actual
  720p/1080p comparisons and a command-blocked camera-operations bench.
- Release candidate only: weak-link independent pixel integrity, browser/native
  parity, concurrent allocation, sustained power/cooling and native Windows/
  Android packaging remain open. Static Linux camera evidence is not a flight,
  native-camera image-quality parity or all-link acceptance.

## Version 7.4.1 (2026-10-09) - Video Delivery and Readable OSD

- Account for actual JPEG budget pacing alongside encoder, network and client
  feedback. Preserve useful detail before large resolution reductions and recover
  cadence within configured delivery limits.
- Scale OSD glyphs and spacing with output resolution and use accurate text
  measurements. Preserve saved profiles, tracker tuning and safety settings.
- Align backend, Dashboard and setup version metadata. Native QGC WebRTC remains
  future work; exact displayed-frame association and platform qualification are
  required before interactive compressed video is advertised.


## Version 7.3.0 (2026-10-07) - Native Integration and Camera Control

- Add authenticated native-client contracts for connection identity, video frame
  provenance, target selection, local/camera tracking, follower operations,
  canonical configuration, circuit breaker and supervised restart. The
  customized QGC application remains privately distributed for qualification.
- Add responsive leased camera gestures, shared ownership arbitration and
  camera-owned Classic/Smart selection alongside PixEagle tracking engines.
  Keep video source, manual controls, tracker engine and mounting geometry
  independent.
- Share installation geometry between gimbal followers and add bounded
  loss/retarget continuity, measurement freshness, time-based filtering,
  command slew and once-per-episode handoff behavior. Preserve ordinary
  beginner defaults and explicit existing configurations.
- Keep the default profile on bundled video, PixEagle CSRT, stationary
  yaw-only following, altitude safety and flight-command blocking. Advanced
  camera and simulated-aircraft profiles remain explicit configurations.
- Unify trusted-LAN browser access, dashboard backend discovery and managed
  restart without changing production HTTPS requirements. Document Windows
  QGC media prerequisites and the mandatory Media Feature Pack reboot.
- Correct the periodic PX4 status log to use the canonical connection snapshot
  rather than a removed connection property.
- Software, simulated response and selected operator camera/video evidence do
  not establish real-flight safety or completion of onboard ground qualification.

- Reconcile and verify Raspberry Pi's `libcamerasrc` GStreamer plugin when the
  optional OpenCV/GStreamer capability is selected, including the provider
  reuse path. CSI startup now reports whether OpenCV GStreamer or the platform
  source element is missing, and current Pi OS Lite guidance uses headless-safe
  `rpicam-*` checks.
- Prefer direct BGR for Raspberry Pi CSI with `CSI_RPI: auto`, falling back to
  explicit NV12 conversion if opening or the first valid frame fails. Each
  candidate uses the existing live-source timeout, releases failed captures,
  and reports the selected path. Existing custom templates are preserved;
  users can adopt `auto` through Settings without rebuilding OpenCV.

## Version 7.2.0 (2026-08-30) - Tracking and Command Continuity

- Reduce WebRTC answer latency on directly routed public IPv4 hosts by keeping
  browser STUN enabled while skipping redundant server-side STUN gathering.
  Private, CGNAT, and uncertain routes retain STUN; configured TURN remains
  unchanged. Add bounded browser-failure and server-peer media diagnostics
  without logging ICE addresses or credentials.
- Record a bounded command-preview stop summary with accepted, rejected, and
  failsafe counts plus the final retained schema-valid intent. The preview
  boundary continues to have no PX4/MAVSDK publisher.

- Replace follower-specific target-loss timers and command behaviors with one
  `TargetContinuitySupervisor` between nominal follower intents and the
  Offboard publisher. Unusable or identity-ambiguous evidence can no longer
  enter follower command math; the default requests an observed Hold handoff.
- Add schema-backed continuity states, typed API/dashboard diagnostics, and a
  follower-independent capability registry keyed by airframe phase and control
  type. Bounded horizontal decay and guarded restoration are available only in
  command preview; live PX4, attitude-rate, fixed-wing, and VTOL-transition
  coasting remain fail-closed and unqualified.
- Retire legacy target-loss config and follower hooks through the config
  migration registry, require `airframe_phase` in follower command schema
  `2.1.0`, and update validation injections to distinguish accepted stimuli
  from rejected command dispatch and confirmed handoff outcomes.
- Remove the obsolete MC Velocity Chase confidence and image-velocity gates.
  Prequalified tracker evidence now reaches follower math without a second,
  unit-inconsistent rejection that could immediately end command preview.
- Separate the CSRT-family short-term appearance mismatch floor from the
  stricter detector-reacquisition identity gate. Moderate scene transitions no
  longer become false CSRT losses solely because they fall below the recovery
  threshold, while clear mismatches remain rejected and every failure reports
  its shared reason and configured floor.
- Preserve shared Kalman motion state when detector recovery re-seeds a classic
  tracker, and render only the prediction committed for the current failed
  frame. Prediction and tentative recovery remain follower-ineligible until a
  fresh measured update succeeds.
- Detect defaults/schema/retirement files replaced beneath a running backend as
  one source-generation change. The config runtime API and dashboard now ask
  for a restart instead of mixing generations and reporting a misleading
  retirement-schema failure.
- Separate visual-tracker command freshness from continuity recovery. A
  rejected frame remains immediately ineligible for follower commands, while
  CSRT, KCF, SparseFlow, VitTrack, DaSiamRPN, dlib, and future `BaseTracker`
  providers can use their configured failure tolerance before the shared
  detector-recovery window starts. Transient uncertainty remains visible in
  the operator overlay and recovery stays bounded and fail-closed.
- Make shared image preprocessing opt-in for the portable CPU baseline. Cache
  reusable CLAHE state, validate the BGR frame contract, reject invalid filter
  settings clearly, and retire the global color-space conversion that could
  break trackers, OSD, or media encoders. Document the measured Pi-class
  capture/stream baseline and tuning boundary.
- Keep overloaded local-video demos near wall-clock time by dropping only
  overdue OpenCV replay frames in `REALTIME` mode. Deterministic replay and
  maximum-throughput modes continue to preserve capture order.
- Add an optional rendered-frame acknowledgement to dashboard WebSocket JPEG
  streaming, bounding each negotiated client to one in-flight frame while
  preserving compatibility with existing native/QGC clients.
- Repair schema-driven tracker icons in the compact selector and add restrained
  documentation links for classic trackers, Smart models, and follower
  profiles. The tracker reference now distinguishes relative full-pipeline
  cost and short-term identity limits.
- Add optional OpenCV `DaSiamRPN` as a heavier distractor-aware classic
  tracker. Its three MIT-licensed model files are checksum-pinned, installed by
  one default-No setup choice, reused when exact, and isolated from Core setup
  failure. The adapter shares PixEagle's validation, consensus, freshness, and
  bounded recovery lifecycle; native model confidence remains a hard gate.
- Add DaSiamRPN Settings/catalog integration, benchmark support, focused tests,
  and operator documentation. An exact unannotated 500-frame replay produced
  461 usable measurements at 81.0 ms median on the test VPS; target hardware,
  annotated accuracy, identity, camera, and field validation remain pending.

- Add `VitTrack`, an opt-in OpenCV model-backed classic tracker that combines
  native model confidence with PixEagle's shared motion, scale, appearance,
  freshness, estimator, and bounded recovery contracts. CSRT remains the
  default, ambiguous recovery remains fail-closed, and no field or identity
  guarantee is claimed without representative target-hardware evidence.
- Add a checksum-pinned OpenCV Zoo artifact registry and atomic installer.
  Guided Linux setup quietly installs or reuses the 715 KB Apache-2.0 model;
  acquisition failure degrades only VitTrack, never the Core installation.
  Advanced operators can configure an owner-controlled custom model only with
  an explicit SHA-256.
- Extend the equal-input classic-tracker benchmark, generated Settings schema,
  tracker catalog, setup summary, and operator/developer documentation for
  repeatable VitTrack comparison and tuning.

## Version 7.1.2 (2026-08-26) - Shared Classic Recovery

- Replace the fixed classic-tracker re-detection crop with one shared,
  target-size-aware local-to-global search planner for CSRT, KCF, SparseFlow,
  dlib, and future `BaseTracker` providers. Out-of-frame predictions now produce
  valid edge searches, final attempts cover the full image, detector identity
  survives automatic reinitialization, and one trusted recent appearance view
  complements the immutable operator-selected template. Spatially distinct
  lookalike candidates now require a configurable confidence lead; ambiguous
  recovery does not mutate tracker or identity state, and a tentative accepted
  box is not learned until the normal high-confidence measurement path permits
  it. Recovery remains bounded and follower-ineligible until a fresh measured
  update succeeds.

## Version 7.1.1 (2026-08-26) - Sparse Configuration Compatibility

- Allow the Sparse Flow tracker to use checked-in defaults when an older local
  configuration does not yet contain its section, while preserving any local
  overrides. This keeps tracker switching usable until the operator reviews
  and persists Config Sync additions.

## Version 7.1.0 (2026-08-26) - Sparse Flow Tracker

- Add an opt-in, target-test-ready `SparseFlow` classic tracker built from maintained
  OpenCV feature, pyramidal optical-flow, and robust-geometry primitives. Its
  proposal/commit boundary prevents rejected frames from adapting accepted
  state, and prediction-only or failed output remains follower-ineligible.
  CSRT remains the default; target-hardware and annotated aerial-video evidence
  are still required before any field or parity claim.
- Add a repeatable equal-input classic-tracker benchmark with video hashes,
  environment/config provenance, latency and availability metrics, and optional
  IoU, center-error, and false-lock annotations.
- Preflight the browser-lab runtime mode before changing credentials, config,
  or firewall rules. An interactive run now asks before stopping an owned
  managed service or restarting a manual runtime; unattended switching requires
  explicit opt-in, and the managed boot policy remains unchanged. The SSH hint
  now gives one short reconciliation reminder after a router or LAN change.
- Canonicalize private interface CIDRs before creating, recording, or verifying
  browser-lab UFW rules, preventing UFW's normal host-bit normalization from
  making PixEagle reject and roll back its own valid rules. Setup now reminds
  operators to rerun the browser-lab command if UFW is enabled later.
- Include the reviewed NCNN/pnnx tooling in the explicit Full AI setup profile
  on maintained Linux x86_64 and ARM64 hosts. Core remains the default, and
  model export remains an explicit per-model operation. Failed isolated exports
  now retain a bounded sanitized diagnostic tail in PixEagle Logs while their
  private staging workspace is still removed; preflight also rejects an
  incomplete `pnnx`-only installation before launching the worker. The NCNN
  bundle is installed from explicit direct requirements without resolving its
  `opencv-python` dependency, preserving PixEagle's sole contrib provider, and
  a failed required Python phase now rolls back before later onboarding.
- Let the one-line bootstrap offer to install missing `git` or `python3`
  prerequisites through the guided terminal, with an explicit policy for
  unattended runs.
- Show configured authenticated network dashboard URLs in the optional SSH
  login hint, falling back to active interface discovery when the profile has
  no saved host authority. Loopback access and the SSH tunnel remain visible.
- Make OpenCV/GStreamer update reuse observable: matching source providers are
  reused without compilation, mismatches name the failed version/capability,
  and a completed build is independently reverified before setup reports ready.
- Let repeated one-line setup explicitly preserve or replace the dashboard
  login and review managed-service/boot options after the update lock is
  released. Enter remains the no-change path.
- Give the one-line beginner bootstrap a compact reconciliation, runtime, and
  final URL handoff while retaining detailed output for direct `make init` and
  `make run` diagnostics.
- Rework the repository front page around the video demo, concise Linux and
  Windows quick starts, current software capabilities, safety boundaries, and
  collaboration paths. Detailed setup, recovery, service, networking, and
  deployment policy now stays in the canonical documentation instead of being
  repeated in the README.
- Reveal the inline Smart Model control when Smart activation reports the typed
  missing-model precondition. Classic remains the displayed runtime mode while
  the operator selects or adds a model. A guarded retry refreshes mode state
  first and does nothing when another client has already activated Smart.
- Restore dashboard API readability after `make reset-config`: exact configured
  browser origins now receive credentialed CORS responses in every auth mode,
  matching the dashboard's shared credential-aware client without widening
  Host, Origin, or authentication policy.
- Replace the dashboard's mtime-based build reuse with a validated
  content-addressed fingerprint over source, public assets, environment,
  dependency lock, and Node version. Incomplete or stale endpoint bundles are
  rebuilt instead of served.
- Make explicit public browser-lab consent reconcile and verify the temporary
  receipt-owned host-UFW TCP and WebRTC UDP rules before reporting readiness.
  Provider firewalls, NAT, TURN, and remote decoded-frame evidence remain
  separate boundaries.

## Version 7.0.2 (2026-07-29) - WebRTC Lab Recovery

- Keep the ICE/media deadline active when a remote track arrives before an ICE
  pair connects. The decoded-frame deadline now starts only after both a video
  track and ICE `connected`/`completed`, and the browser sends its canonical
  local SDP while retaining trickle ICE. A client that closes during answer
  generation now ends signaling cleanly without a second send on the closed
  socket.
- Make the explicit beginner browser lab's temporary UFW lifecycle WebRTC-ready:
  it opens TCP `3040`/`5077` plus the kernel UDP ephemeral range used by aiortc,
  source-scopes private-network rules, requires explicit public-lab consent, and
  records only newly created rules in an owner-only receipt. Cleanup removes
  those exact ownership-marked rules and preserves pre-existing operator rules.
- Preserve the production boundary: WebRTC signaling still uses the configured
  browser-session authorization, checked-in network defaults remain local-only,
  and production remote operation still requires reviewed TLS/WSS,
  TURN/firewall, and receiver evidence.

## Version 7.0.1 (2026-07-28) - Operator And Media Recovery

- Distinguish model-upload admission, active-store, validation, provenance, and
  filename-collision failures. The Models page now exposes the storage filename
  and offers a non-destructive suffixed name when the requested name exists.
- Replace the legacy sidebar Quit action with the typed, confirmed, audited
  PixEagle process restart action. Manual restart no longer requires a pending
  config change, while active following/Offboard and restart policy gates remain.
  A dashboard updated ahead of its backend now explains the one required
  host-side restart instead of reporting a generic unavailable runtime.
- Make routine tracker/transport video badges quieter and hide them with the OSD
  toggle without hiding target, error, recording, or fullscreen controls.
- Give WebRTC signaling, offer creation, answer generation, ICE/media
  connection, and first-frame decode separate progress deadlines, closing a
  failed transport so a slow but healthy negotiation does not prematurely fall
  back to WebSocket JPEG.

## Version 7.0.0 (2026-07-26) - Stable Local/Demo Software Baseline

- Promote the maintained v7 installation, configuration, dashboard, typed API,
  streaming, tracking, model-management, command-preview, lifecycle, and
  evidence contracts after the complete non-hardware release gates passed.
- Preserve explicit evidence boundaries: this release is not PX4, Raspberry Pi,
  camera/gimbal, SITL/HIL, field, aircraft, or regulatory qualification.
- Give Smart-mode activation a typed, actionable precondition error when the
  model inventory is empty, no available model is selected, or the selected
  model task is unsupported. A failed preflight leaves the current tracking
  and follower state unchanged.
- Generate the saved follower-profile Settings dropdown from the canonical
  follower command catalog, and allow custom enum values only where the schema
  explicitly opts in.

## Version 7.0.0-beta.32 (2026-07-25) - Optional NCNN Export Truth

- Keep NCNN/pnnx an explicit CPU/edge opt-in; CUDA uses the trusted `.pt`
  model directly and a normal upload does not create a second artifact.
- Report requested NCNN export failures without hiding a successful `.pt`
  registration, and show the export phase in the Models page.
- Require verified NCNN provenance for CPU selection and fall back to the
  trusted `.pt` model when an optional NCNN artifact is missing or unusable.
- Document the managed non-root service requirement for bounded NCNN export.

## Version 7.0.0-beta.31 (2026-07-25) - Generated API Provenance Correction

- Include the regenerated API tool-candidate provenance inventory for the
  saved tracker action contract. This corrective beta contains no runtime
  behavior change; it makes the Phase 0 generated-artifact guardrail pass for
  the beta.30 implementation.

## Version 7.0.0-beta.30 (2026-07-25) - Saved Tracker Controls And Gimbal Coherence

- Make Dashboard tracker and follower profile changes explicit **Apply & Save**
  actions. The controls persist through the canonical configuration transaction,
  take effect without a process reboot, and require only a new target after a
  tracker replacement.
- Show the tracker selector in Classic mode and the installed Smart Model
  selector in Smart mode, so operators do not choose an AI model from an
  unrelated control.
- Keep tracker-switch target handoff notices separate from failed-switch errors.
- Compose external gimbal angle and target-lock packets as one coherent snapshot
  with independently bounded freshness. Status reads no longer run another
  provider update or mutate tracker counters; diagnostic angle output remains
  visible while follower readiness stays fail-closed until both inputs are
  current.

## Version 7.0.0-beta.29 (2026-07-25) - Guided Update Recovery

- Let an interactive update stop a verified PixEagle manual or managed runtime
  after one default-yes confirmation. Unknown listeners and runtimes owned by a
  different checkout remain hard blockers, and updates do not restart the app.
- Add a compatibility handoff so the public one-line installer can stop the
  beta.28 manual browser-lab runtime before installing the new updater.
- Classify transactional dashboard settings backups as ignored operator data;
  an existing affected checkout gets one confirmation to preserve and locally
  exclude only that known generated directory before update.
- Add cancellable low-noise progress heartbeats to source fetch, dlib build,
  and OpenCV build operations.
- Suppress the misleading missing-config message during transactional settings
  reset validation while preserving backup, validation, and rollback behavior.
- Document manifest-pinned, checksum-verified MAVSDK Server and MAVLink2REST
  upgrades, and pin the Python MAVSDK client to the tested `3.15.3` release.

## Version 7.0.0-beta.28 (2026-07-25) - CI Contract Correction

- Split asynchronous dashboard test assertions so the release satisfies the
  repository's Testing Library lint contract. Runtime behavior is unchanged;
  this immutable candidate supersedes beta.27.

## Version 7.0.0-beta.27 (2026-07-25) - Verified Reuse And Prediction Clarity

- Publish the backend API before probing the configured video source, so an
  offline RTSP/USB/CSI/HTTP/UDP source leaves Settings, Logs, status, and
  reconnect controls available in an explicit degraded state.
- Serialize capture reads and source lifecycle transitions separately, allowing
  reconnect/release to retire a capture blocked in backend I/O; discard late
  frames from retired captures and keep reconnect work off the API event loop.
- Classify MAVLink2REST and MAVSDK Server as optional runtime capabilities:
  their absence degrades telemetry or PX4 transport without taking down the
  dashboard/backend control plane. Required component exits still fail the
  supervised runtime.
- Reuse an existing verified OpenCV/GStreamer source provider during guided
  setup instead of rebuilding it when the GStreamer option is selected again.
- Reuse Python/Core/AI, dlib, and dashboard dependencies only after their
  installed versions and runtime capabilities satisfy the current contracts;
  retain one advanced explicit component-rebuild override.
- Replace the ambiguous independent config/environment prompts with one
  preserve-or-reset decision. Explicit reset validates defaults, creates
  owner-only backups, updates sync provenance and audit state, and rolls every
  affected file back if the transaction fails.
- Seed Classic Kalman estimates at the selected target, use bounded monotonic
  frame time in external and KCF estimators, and keep measurement-free
  predictions visible but ineligible for follower commands.
- Preserve SmartTracker's predicted target overlay during short detector gaps
  while marking it stale and clearing the Classic measured-data override.
- Add a schema-backed, default-on follower engagement confirmation that
  operators can disable without bypassing backend authorization or safety.
- Rename the optional Classic segmentation action to **Selection Assist**,
  expose truthful runtime capability before enabling it, and document that
  SmartTracker supports `detect`/`obb` models but not `segment` models yet.

## Version 7.0.0-beta.26 (2026-07-23) - Accelerator Runtime Truth

- Replaced the generic CUDA 12 choice with a matrix-driven Linux NVIDIA
  selector using driver CUDA level and compute capability, including current
  CUDA 13 and Blackwell-compatible CUDA 12.8 profiles.
- Made setup, diagnostics, and SmartTracker execute a real CUDA kernel before
  claiming GPU readiness; incompatible wheels now fail clearly or publish the
  existing CPU fallback reason.
- Added the active SmartTracker compute device to the operational dashboard,
  corrected the Models fallback-policy field, and documented why NCNN is an
  optional CPU/edge export rather than the CUDA path.
- Kept Raspberry Pi/Linux ARM on reviewed CPU wheels, made strict GPU requests
  fail instead of silently selecting CPU, and made unknown JetPack versions
  accept only complete digest-verified operator wheel overrides.
- Made a live switch to an external tracker start its provider lifecycle before
  publishing success, restored the previous tracker if activation fails, and
  replaced inactive Gimbal null-output warning floods with structured state.
- Generated the persisted tracker-default Settings dropdown from the canonical
  tracker catalog and clarified that live Tracker-page selection does not
  rewrite the saved startup default.
- Made the launcher identify a missing MAVLink2REST binary before runtime
  publication, preserve the exact failed-run log handoff on readiness failure,
  and clarify maintained update versus post-`git pull` repair commands in
  Makefile, service, and installation help.

## Version 7.0.0-beta.25 (2026-07-23) - Visible Privilege Renewal

- Prevented browser-lab firewall inspection, cleanup, optional service-state
  checks, and OpenCV temporary-swap operations from suppressing a renewed sudo
  password prompt after a long installation.
- Added an explicit firewall progress line before any possible authentication
  and made a failed status check leave firewall rules unchanged.
- Added a regression guard that rejects hidden stderr around privileged helper
  calls in every maintained guided setup script.

## Version 7.0.0-beta.24 (2026-07-23) - Sudo Ticket Execution

- Preserved the guided terminal while running noninteractive `apt-get`
  operations instead of replacing it with `/dev/null` after authentication.
- Limited password input to the explicit `sudo` validation step. Privileged
  commands now consume that validated ticket with `sudo -n`, so they cannot
  unexpectedly prompt, hang on a pipe, or consume package-process input.
- Extended the exact `curl | bash` pseudo-terminal regression through the
  authenticated `apt-get update` boundary that failed in Ubuntu acceptance.

## Version 7.0.0-beta.23 (2026-07-23) - Guided Sudo Terminal Handoff

- Made the piped one-line installer authenticate `sudo` through the verified
  interactive terminal instead of inheriting the already-consumed installer
  pipe.
- Consolidated privileged setup execution for required packages, Full AI
  prerequisites, dlib, OpenCV/GStreamer, optional service onboarding, and
  browser-demo firewall changes.
- Kept passwords inside `sudo`: setup does not capture, log, store, or place
  them in command arguments. Root and valid cached credentials remain silent.
- Made unattended setup use only nonblocking pre-authorized sudo and fail with
  recovery guidance when administrator authentication cannot be requested.
- Added pseudo-terminal and no-terminal regression coverage. Fresh Ubuntu
  maintainer acceptance remains the publication handoff gate.

## Version 7.0.0-beta.22 (2026-07-22) - WebRTC-First Fresh-Frame Streaming

- Made dashboard Auto mode consume one authenticated typed runtime media
  contract and attempt WebRTC on local or remote HTTP/IP lab pages before a
  bounded WebSocket/HTTP fallback.
- Replaced queued JPEG decoding with a latest-only renderer, so a slow browser
  keeps one active decode and one newest pending frame instead of accumulating
  stale video latency.
- Made WebRTC, WebSocket, and MJPEG pacing monotonic and fresh-frame-aware;
  duplicate publisher frames are not emitted and WebRTC RTP timestamps remain
  strictly increasing.
- Added bounded local/remote ICE candidate queues, disconnect recovery, complete
  transport cleanup, authorized browser ICE delivery, and redacted health/log
  boundaries for TURN credentials.
- Raised the browser output ceiling default to 20 FPS with a schema/runtime
  range of 1-60, corrected adaptive JPEG quality direction, and documented that
  transport FPS cannot exceed the source or AI processing rate.
- Added lifecycle, pacing, typed API, authorization, latest-frame renderer,
  schema, API/MCP inventory, and dashboard regression coverage. Raspberry Pi,
  real-camera, QGC, restrictive-network TURN, and production acceptance remain
  separate gates.

## Version 7.0.0-beta.21 (2026-07-22) - Tracker/Follower Robustness Contract

- Kept rejected CSRT proposals private until configured validation consensus,
  rejected invalid or non-overlapping geometry, and prevented candidate
  validation from advancing estimator state or replacing confirmed output.
- Unified follower image-axis, `simple_pid`, aim-point, yaw-unit, and
  body-velocity direction contracts; reset controller history at mode and
  emergency transitions while retaining the chase profile's forward ramp.
- Made chase ramp integration monotonic and bounded by its configured update
  cadence, so a scheduler stall or clock adjustment cannot create one large
  velocity step.
- Limited gimbal chase forward-speed selection to the two implemented modes,
  `CONSTANT` and `PITCH_BASED`; removed the selectable but unimplemented
  `PROPORTIONAL_NAV` path and its obsolete research guide.
- Removed inert Particle Filter, duplicate tracker, and unimplemented follower
  settings through schema retirement, plus the phantom Particle Filter API
  catalog entry and unsupported performance/occlusion claims.
- Retained two active historical detector-edge setting names until a generic
  value-preserving config-path migration can rename customized deployments
  without silently losing operator tuning.
- Added tracker, detector, follower, controller, config-migration, catalog, and
  real-OpenCV synthetic regression evidence. Physical aerial, Raspberry Pi,
  camera/gimbal, PX4, SITL/HIL, and field acceptance remain separate gates.

## Version 7.0.0-beta.20 (2026-07-22) - Runtime Ownership Handoff

- Made standalone service installation create a validated, startable systemd
  unit without starting PixEagle or changing the existing boot policy.
- Separated current runtime control (`start`/`stop`) from boot policy
  (`enable`/`disable`), so an operator can run the managed service on demand
  while auto-start remains disabled.
- Added an explicit service-unit refresh command for source updates and kept
  SSH login hints independently configurable.
- Refused managed startup before queueing systemd when the one-line installer's
  manual browser lab is already running, with exact keep-or-switch guidance.
- Identified cross-mode listeners as PixEagle manual or managed processes
  instead of incorrectly reporting them as unrelated port owners.
- Made the bootstrap handoff state that the browser lab is already running in
  manual mode and removed the conflicting instruction to launch another copy.

## Version 7.0.0-beta.19 (2026-07-21) - PX4 Connectivity Handoff

- Defined one canonical PX4/MAVLink ingress contract: the deployment router
  fans the same vehicle stream to local MAVSDK UDP `14540` and MAVLink2REST UDP
  `14569`; HTTP `8088` remains loopback-only, while the pinned upstream MAVSDK
  gRPC listener on `50051` requires an explicit untrusted-interface firewall
  boundary.
- Made the installation boundary explicit: PixEagle starts its local consumers
  but does not guess or own the flight-controller UART, radio, Ethernet, SITL,
  or external router configuration.
- Added concise post-install PX4 routing guidance and clarified that the
  beginner dashboard default selects a real device address while the generated
  lab profile binds internally to `0.0.0.0`.
- Corrected contradictory diagrams, stale ownership wording, and duplicate
  MAVLink2REST startup instructions in active drone-interface documentation.
- Separated MavlinkAnywhere dashboard-only installation from headless router
  configuration and documented the mode-dependent PX4/QGC role of UDP `14550`.

## Version 7.0.0-beta.18 (2026-07-21) - Operator Handoff Controls

- Replaced ambiguous installer option lists with separate defaulted questions,
  added interface-aware browser address selection, and kept service controls
  distinct from boot auto-start and SSH login hints.
- Added provenance-backed optional model display names, unambiguous selected
  model controls, and the active Smart model name in compact runtime status.
- Added a small Follower Test switch beside the circuit breaker. It changes the
  existing `Follower.FOLLOWER_EXECUTION_MODE` setting and records local command
  intent without adding a second safety bypass or PX4 publisher.
- Revalidated the Topotek SIP UDP gimbal, RTSP/GStreamer input, and
  `gm_velocity_vector` contracts; replaced stale follower tuning guidance with
  the current shared config and fail-closed bring-up sequence.

## Version 7.0.0-beta.17 (2026-07-21) - Model Selection and Replay Recovery

- Made a validated Models-page selection atomically update both SmartTracker
  model variants and any explicit GPU/CPU preference, so the next Smart Mode
  activation uses the selected trusted detect/OBB artifact without an
  application reboot.
- Distinguished a configured **selected** model from a runtime-proven **active**
  model in the dashboard and return actionable activation failures.
- Made GStreamer video-file input timing mode-aware: real-time replay follows
  the media clock and drops stale frames, while deterministic and throughput
  modes preserve every frame. Capture and processing time now share one pacing
  budget.
- Replaced the verbose final bootstrap handoff with one compact network/local/
  address-override choice, accurate credential output, and an exact firewall/
  credential cleanup command. Detailed diagnostics remain under `VERBOSE=1`.

## Version 7.0.0-beta.16 (2026-07-21) - Browser-Ready Bootstrap Recovery

- Moved service onboarding and all runtime lifecycle actions outside the
  source/environment setup lock so first startup cannot race its own installer.
- Made managed start/restart asynchronous and observable with bounded readiness
  progress, interrupt guidance, exact-runtime checks, and actionable journals.
- Added a final one-line-installer browser-lab choice that detects the host,
  asks for credentials (Enter keeps `admin/admin`), handles active UFW, starts
  the bundled-video runtime, verifies dashboard HTTP, and prints the exact URL.
- Distinguished exclusive setup owners from shared runtime/read locks in
  `make setup-status`; lock files remain non-destructive coordination artifacts.
- Migrated the default MAVSDK v3 link URI from deprecated ambiguous `udp://` to
  explicit loopback `udpin://` and synchronized schema, tests, and PX4 docs.
- Kept the browser lab boundary explicit: only TCP `3040` and authenticated
  API/media `5077` are exposed; MAVSDK, MAVLink2REST, and MAVLink UDP are not.

## Version 7.0.0-beta.15 (2026-07-21) - Linux Service and Onboarding Recovery

- Fixed the systemd supervisor/launcher ownership boundary so service startup
  cannot classify its own orchestration ancestors as runtime orphans.
- Published ownership markers atomically with tmux session creation and require
  a healthy component contract before systemd readiness.
- Hardened `/proc` ownership reads against processes exiting during inspection.
- Removed the unconstrained setuptools upgrade from matrix-driven PyTorch setup
  and kept completed-environment dependency policy validation authoritative.
- Used explicit pip conflict-warning flags and validated managed OpenCV
  distribution versions in the OpenCV/Ultralytics policy check.
- Replaced the `pixeagle` directory alias with an argument-validating helper and
  made installer summaries and SSH hints show absolute manual/service commands.
- Separated service boot disable from explicit managed-unit uninstall.
- Documented local-only authentication defaults and the absence of any shared
  `admin/admin` credential.
- Pinned all maintained GitHub Actions to reviewed immutable commits, replaced
  the stale Node 20-era action tags, and added monthly Dependabot tracking for
  future action updates. The gimbal simulator CI example now follows the same
  current pinned-action and Python 3.11 contract; SITL workflow tests enforce
  the same contract.

## Version 7.0.0-beta.14 (2026-07-21) - Guided Installer Acceptance Recovery

- Fixed a Bash dynamic-scope defect in both the outer bootstrap and initializer
  that discarded explicit yes/no answers and silently applied the displayed
  default. Real pseudo-terminal tests now prove explicit Yes, explicit No,
  invalid-answer retry, Enter defaults, and existing-checkout update refusal.
- Replaced the manually padded installation-profile box with stable terminal
  rows and made every guided default explicit. Pressing Enter throughout selects
  Core plus only the current-user `pixeagle` shortcut; dlib, the long
  OpenCV/GStreamer build, service installation, and auto-start remain disabled.
  `none` is an exclusive optional-component choice.
- Guided setup now stops on terminal/SSH input loss rather than recording a
  default choice, and unattended sudo validation uses nonblocking `sudo -n`.
- Prevented OpenCV configure/build Python helpers from adding bytecode files to
  pinned source exports. Strict complete-tree post-build digest verification and
  rollback protection remain enabled, so actual source mutations still fail
  before the active OpenCV provider changes.
- Kept model acquisition outside this installer correction. Full AI installs
  dependencies but still requires explicit registration of a trusted local
  detect/OBB model; the pinned digest-verified YOLO26n lab example remains in
  the model guide. No Raspberry Pi, GStreamer target-runtime, PX4/SIH/SITL/HIL,
  QGC, production networking, field, or aircraft readiness is implied.

## Version 7.0.0-beta.13 (2026-07-20) - Profile-Driven Python Compatibility

- Replaced the global PyTorch/Python version gate with one schema-validated,
  profile-owned compatibility policy. Core, CPU, CUDA, macOS, and Jetson
  profiles now state their own Python ranges, exclusions, maintenance track,
  and evidence basis in `scripts/setup/pytorch_matrix.json`.
- Added a reusable compatibility checker for the initializer and standalone
  PyTorch installer. It validates the Python 3 language family, exact profile
  ranges, patch exclusions, and policy integrity without adding interpreter-
  specific shell branches.
- Current Linux CPU Full AI is validated on Python 3.14.4 with the reviewed
  CPU wheels (`torch 2.12.1+cpu`, `torchvision 0.27.1+cpu`). Unsupported
  accelerator profiles may fall back to the reviewed CPU profile in automatic
  mode; interactive Full setup offers Core, while unattended setup fails
  closed instead of silently changing intent.
- Repair runs reuse a valid existing PixEagle virtual environment and create
  new environments with the selected interpreter. Profiles without torchaudio
  remove stale torchaudio metadata before installation.
- Added policy, interpreter-selection, fallback, and Python 3.14 regression
  coverage plus isolated Ubuntu 26.04/Python 3.14 install evidence. This beta
  still does not claim Raspberry Pi, PX4/SIH/SITL/HIL, QGC, GStreamer target,
  production networking, field, or aircraft readiness.

## Version 7.0.0-beta.12 (2026-07-20) - Interrupted Setup Recovery

- Made fresh, repair/resume, and update/repair intent explicit in the guided
  terminal flow. Existing-checkout recovery now states exactly which operator
  data is preserved and retries invalid confirmation input; it never performs
  a hidden reset.
- Added `make repair` for current-source reconciliation without a Git update.
  The existing one-line path remains fast-forward update plus repair, while
  build/cache cleanup, config reset, and isolated clean installation retain
  separate, narrowly documented meanings.
- Replaced duplicated dashboard dependency-cache logic with one shared
  lockfile authority. A repair reuses `node_modules` only when package hashes
  match and an offline full-tree `npm ls --all` succeeds; interrupted, stale,
  missing, or invalid state falls back to strict `npm ci` with no mutable
  `npm install` fallback.
- Documented SSH/power interruption boundaries and safe rerun behavior. This
  release does not claim that host package transactions are rollback-capable,
  nor does it add a destructive full-install reset.

## Version 7.0.0-beta.11 (2026-07-20) - Interactive Bootstrap Prompt Recovery

- Fixed the documented `curl | bash` path over an interactive SSH session so
  the bootstrap makes one terminal decision and explicitly gives that terminal
  to the initializer or updater. Guided setup now waits for Core/Full and later
  choices instead of re-probing the child process and rejecting the session.
- Added a pseudo-terminal regression that feeds the bootstrap through stdin,
  selects Full at the child profile prompt, and proves that the choice reaches
  the initializer. No-terminal automation remains explicit and defaults to
  Core only through the documented bootstrap policy.
- Made profile and optional-component prompt failures visible, retry invalid
  yes/no answers, and reduced duplicate banner output while preserving concise
  step headers and animated progress for silent long-running operations.
- This prerelease repairs installer interaction only. It does not yet claim the
  maintainer's complete fresh Ubuntu rerun, Raspberry Pi, AI/model inference,
  GStreamer, PX4/SIH/SITL/HIL, QGC, production networking, field, or aircraft
  readiness.

## Version 7.0.0-beta.10 (2026-07-20) - Fresh Installer Recovery

- Fixed no-controlling-terminal detection so piped and remote bootstrap runs
  do not attempt to read an unusable `/dev/tty`; the one-line beginner path
  explicitly selects Core while direct unattended init requires a profile.
- Fixed verified nvm staging and non-terminal progress handling, then proved
  the repaired path on the official Ubuntu 26.04 image with the pinned nvm
  commit, Node.js 24 LTS, and npm 11.
- Established one Node.js contract through `.nvmrc`, setup, dashboard runtime,
  package metadata, and CI. A later Node failure no longer discards an already
  verified Python environment.
- Added a profile-aware PyTorch compatibility gate. Full AI with the checked-in
  PyTorch 2.6 matrix accepts Python 3.9-3.13 and rejects Python 3.14 before apt
  or virtual-environment mutation; Core remains independently resolved and
  validated on the host.
- Made apt execution deterministic and fail-closed, clarified Core versus Full
  product language, and consolidated explicit optional dlib, GStreamer,
  current-user shell shortcut, and standalone service choices.
- This prerelease proves installer contracts and the isolated Ubuntu 26.04
  Node recovery. It does not claim a complete fresh-host Core acceptance,
  Full AI on Python 3.14, Raspberry Pi, PX4/SIH/SITL/HIL, QGC, production TLS,
  public WebRTC, field, or aircraft validation.

## Version 7.0.0-beta.9 (2026-07-20) - Typed Retarget Evidence

- Preserved the fail-closed `target_transition` evidence returned by classic
  active target replacement through the typed tracking-start action response.
  The beta.8 runtime applied the hold correctly but its HTTP executor rebuilt
  the response without that field; the public acceptance probe caught the
  mismatch before maintainer handoff.
- Added executor-level regression coverage. Beta.9 supersedes beta.8 for
  operator testing; flight/PX4 and hardware claim boundaries are unchanged.

## Version 7.0.0-beta.8 (2026-07-20) - Safe Active Retargeting

- Added a fail-closed active-target transition: classic ROI and Smart target
  replacement invalidate the previous follower intent and activate commander
  defaults before target state changes, while keeping the Following or local
  Follower Test session active.
- Kept live PX4 tracker-implementation replacement blocked. Local
  `COMMAND_PREVIEW` may switch implementations while held at defaults and then
  requires a fresh target.
- Made the dashboard distinguish a valid all-zero command intent, hold output,
  and no accepted intent. The Follower Test/Following action label remains
  authoritative from execution mode and independent of circuit-breaker state.
- Made the explicit beginner lab profile select `mc_velocity_chase` so replay
  produces visibly changing forward/steering intents; standalone preview and
  existing deployment profiles preserve the operator-selected follower.
- Added backend, dashboard, setup-profile, and documentation regression
  coverage. This prerelease adds no PX4/SIH/SITL/HIL, vehicle-response,
  Raspberry Pi, QGC, public WebRTC, production TLS, field, or aircraft claim.

## Version 7.0.0-beta.7 (2026-07-19) - CI Portability Correction

- Fixed an undefined yaw-telemetry variable in the multicopter velocity-distance
  follower; telemetry now reports activity from the final smoothed degree-per-second
  command that is actually published in the command intent.
- Fixed Python 3.11 startup by constructing immutable authentication mapping
  defaults through dataclass factories.
- Fixed Windows staged-config ACL handling by passing the canonical path through
  an explicit environment boundary, assigning a canonical owner-only ACL, and
  verifying its owner after publication. ACL validation prefers the current
  PowerShell runtime and falls back to Windows PowerShell when needed.
- Made the Playwright browser-metadata contract hermetic so the Python-only CI job
  validates known metadata without depending on a dashboard `node_modules` tree.
- Made AI/runtime ownership, OpenCV rollback, and Offboard safety tests independent
  of repository-local virtual environments, random backup-name alphabets, and
  ignored deployment overrides, preserving clean-checkout test behavior.
- Supersedes beta.6 for tester handoff. The beginner demo behavior and safety claim
  boundary are otherwise unchanged.

## Version 7.0.0-beta.6 (2026-07-19) - Beginner Lab Follower Test

- Added `make demo` as the concise post-install beginner path. Its explicit
  `COMMAND_PREVIEW` profile uses recorded video and starts only the main app and
  dashboard; MAVSDK Server and MAVLink2REST are not started. The established
  checked-in PX4 execution default is unchanged for existing deployments.
- Renamed the operator-facing preview action to `Follower Test` while retaining
  the stable internal API action contract.
- Allowed local follower tests to run when diagnostic safety-bypass flags are
  active, with typed warnings that distinguish the local calculation bypass
  from the dangerous live safety-module failure bypass. The active circuit
  breaker remains mandatory, replay remains prohibited from autonomous
  Following, and `COMMAND_PREVIEW` has no PX4/MAVSDK publisher.
- Kept AI, dlib, GStreamer, models, QGC profiles, and service/auto-start setup as
  explicit optional capabilities rather than silent beginner-host mutations.
- Reworked the root README into a concise beginner-first project entry point
  with an explicit two-step safe demo, audience-based documentation routes,
  accurate capability language, and current repository discoverability terms.
- Kept browser exposure profiles network-only, made `beginner_lab` select the
  bundled video and Core classic tracker deterministically, and separated local
  preview readiness from live-PX4 replay rejection in the dashboard.
- This prerelease adds no PX4/SIH/SITL/HIL, vehicle-response, Raspberry Pi,
  QGC, public WebRTC, production TLS, field, or real-aircraft claim.

## Version 7.0.0-beta.5 (2026-07-18) - Follower Command Preview

- Added an explicit, default-off `COMMAND_PREVIEW` execution mode for recorded
  video. It runs the maintained tracker-to-follower calculation path and
  records bounded, schema-valid command intents locally without connecting to
  MAVSDK/PX4 or starting Offboard mode.
- Kept live autonomous Following fail closed for replay sources. Preview
  requires a fresh replay frame, usable tracker target, and active circuit
  breaker. Safety-bypass settings are disabled by default; beta6 documents the
  warning-only behavior when an operator explicitly enables one for diagnostics.
- Added a supported `follower_command_preview` setup profile, typed API claim
  boundaries, mode-specific dashboard actions/status, focused backend/frontend
  tests, and operator documentation.
- This prerelease adds no PX4/SIH/SITL/HIL, vehicle-response, Raspberry Pi,
  QGC, public WebRTC, production TLS, field, or real-aircraft claim.

## Version 7.0.0-beta.4 (2026-07-18) - Tracker Acceptance Correction

- Increased the checked-in point-click target ROI default from 5% to 8% and
  kept the dashboard fallback synchronized with the setup default.
- Replaced classic detector identity state on every manual target selection so
  retargeting cannot reuse the prior target's template or appearance baseline.
- Enforced configured, method-aware template-recovery thresholds and fail-closed
  handling for invalid/non-finite scores.
- Made exposed CSRT validation and OpenCV learning-rate settings effective,
  retired unreachable FeatureMatching/ORB/RANSAC configuration through schema
  `1.4.0`, and removed the unreachable detector prototypes.
- Added focused detector, tracker, config-migration, and dashboard regression
  coverage. This prerelease adds no Raspberry Pi, PX4/SIH/SITL/HIL, QGC,
  public WebRTC, production TLS, field, follower-response, or aircraft claim.

## Version 7.0.0-beta.3 (2026-07-17) - Pre-Ubuntu Acceptance Polish

- Increased the default point-click target region from 4% to 5% after live
  operator feedback while retaining the existing environment override.
- Added a reusable fullscreen control to Live Feed and replaced light-only
  stream-panel colors with responsive theme tokens.
- Updated browser WebRTC offer negotiation to use an explicit `recvonly` video
  transceiver. Remote public-IP ICE/TURN acceptance remains a separate gate;
  Auto continues to use WebSocket there.
- Added `make follower-contract-test` for deterministic visual/gimbal
  tracker-to-follower command-intent and stale-target checks without PX4 or
  MAVLink publication.
- Preserved replay, circuit-breaker, Offboard, authentication, and public-demo
  safety boundaries. This prerelease adds no Raspberry Pi, PX4, SIH/SITL/HIL,
  QGC, production TLS, field, follower-response, or aircraft claim.

## Version 7.0.0-beta.2 (2026-07-17) - Live Acceptance Fix

- Bounded classic-tracker confidence at the detector, smoothing, and output
  contract boundaries so floating-point cosine roundoff cannot invalidate an
  otherwise usable first tracking measurement.
- Added focused regression coverage for above-one roundoff and non-finite
  confidence values.
- Preserved the beta.1 API, configuration, dashboard, security, setup, and
  acceptance boundaries; this prerelease adds no PX4, SITL/HIL, field, QGC, or
  Raspberry Pi claim.

## Version 7.0.0-beta.1 (2026-07-17) - Modernization Acceptance Beta

This prerelease consolidates the Codex modernization work into the first
tester-facing beta. It is intentionally a major-version prerelease because the
maintained API, security, configuration, and setup contracts include breaking
changes from historical PixEagle tags.

### Highlights

- Added typed `/api/v1` state and action contracts, structured errors,
  operation identifiers, route inventory checks, and a blocked-by-default MCP
  candidate inventory.
- Added explicit API exposure profiles, browser-session and scoped bearer
  authentication, CSRF protection, durable security audit records, and
  responsive browser-user administration with host-side recovery tooling.
- Made configuration schema/default synchronization transactional and
  versioned, with explicit retirements, extension preservation, rollback, and
  coherent runtime publication.
- Hardened tracker selection, retargeting, SmartTracker click handling, target
  freshness, Offboard preflight, and PX4 command-inhibit behavior.
- Modernized the dashboard's responsive operator flows, restart visibility,
  runtime logs, streaming status, account controls, and typed API adoption.
- Added maintained setup profiles, clean-checkout handoff validation, pinned
  binary/model provenance, runtime ownership, and broad backend/dashboard CI
  coverage.

### Breaking Changes

- Retired legacy public mutation and tracker aliases after typed replacements.
- Remote access now requires an explicit exposure/authentication profile;
  checked-in defaults remain local-only.
- Registered obsolete configuration keys are removed only through the
  versioned config-sync workflow.
- The follower circuit breaker is a fail-closed PX4 command-dispatch inhibit,
  not a simulator or autonomous-following preview mode.

### Beta Boundaries

- This beta is for controlled browser/VPS and fresh-install acceptance.
- It does not claim Raspberry Pi, PX4/SIH/SITL/HIL, QGroundControl, field,
  aircraft, production TLS, or autonomous follower-response acceptance until
  those separate evidence gates pass.

## Historical Development Snapshot (2026-02-10) - Dashboard State Sync & Model Metadata UX

### 🚀 Improvements

- Hardened dashboard state synchronization for live toggles:
  - OSD toggle now continuously reconciles with backend state and refreshes on focus/visibility changes.
  - Smart mode toggle now confirms backend state after mutation instead of relying on local inversion.
  - Circuit breaker toggles now reconcile with authoritative status updates to reduce stale UI drift.
- Added active-model capability metadata for SmartTracker:
  - `GET /api/models/active-model`
  - `GET /api/models/models/{model_id}/labels` (paginated/searchable label listing)
- Extended `GET /api/models/models` response with `active_model_summary`, `active_model_source`, and schema metadata.
- Upgraded model selector UI with:
  - "Active Model Capabilities" summary chips (task, geometry, source, NCNN/custom flags, label count)
  - Click-to-open label browser dialog with search and bounded payload behavior.

### 🧪 Validation

- Added/updated unit coverage for model identifier normalization and label extraction helpers.
- Python compile checks and JS syntax checks passed on all touched files.

## Version 3.2.1 (2026-02-05) - Resilience & Version Consistency

### 🚀 Improvements

- Added degraded-mode startup: backend stays online when video source is unavailable.
- Added video resilience endpoints:
  - `GET /api/video/health`
  - `POST /api/video/reconnect`
- Prevented app shutdown on temporary or persistent frame loss.
- Added camera status and reconnect action in dashboard Settings.
- MC Velocity Chase now allows user-selected lateral guidance mode (`coordinated_turn` or `sideslip`), with fixed-camera advisory hints surfaced via schema/UI.

### 🔧 Version Consistency

- Unified API-exposed project version via central `src/classes/app_version.py`.
- FastAPI app version and frontend runtime config now use the same project version.
- Dashboard package version updated to `3.2.1`.

## Version 3.2 (2025-10-10) - Professional OSD System

### 🚀 New Features

- **Aviation-Grade OSD System** - Professional HUD layouts following DJI/ArduPilot/PX4 standards
- **TrueType Font Rendering** - High-quality PIL/Pillow text rendering (4-8x better than OpenCV)
- **Resolution-Independent Scaling** - Professional 1/20th frame height sizing formula (aviation standard)
- **Real-Time Preset Switching** - API endpoint for instant preset changes without restart
- **Three Professional Presets** - Minimal (racing), Professional (default), Full Telemetry (debug)
- **RobotoMono Font Integration** - Professional monospaced font with automatic detection

### 🔧 Improvements

- **Improved Font Discovery** - Custom fonts directory checked first with proper name normalization
- **Better Text Positioning** - 8% safe zones (aviation standard) for critical data visibility
- **Visual Hierarchy** - Critical data (altitude, battery) displayed larger with plate backgrounds
- **Smaller Attitude Indicator** - Reduced from 60% to 8% screen size for professional appearance
- **Symmetric Layout Design** - Balanced left/right data organization
- **Enhanced OSD Renderer** - Immediate reinitialization when presets change via API

### 📖 Documentation

- Removed duplicate README from fonts directory (consolidated into OSD_GUIDE.md)
- Updated main README to reference comprehensive OSD documentation
- All preset files now include aviation design principles and sizing rationale

### 🐛 Bug Fixes

- Fixed custom fonts directory not stripping `-regular` suffix from font names
- Fixed preset switching requiring app restart
- Fixed font size being too small (changed from 1/30th to 1/20th of frame height)

### 🔄 Breaking Changes

None - Fully backward compatible with PixEagle 3.1

---

## Version 3.1 (2025-10-09) - SmartTracker Enhanced

### 🚀 New Features

- **Multi-Tracker System** - Added ByteTrack, BoT-SORT, and PixEagle custom appearance-matching modes
- **Ultralytics BoT-SORT Integration** - Uses Ultralytics BoT-SORT defaults without native ReID; the former native-ReID claim was inaccurate and has been retired
- **Custom Lightweight ReID** - Offline re-identification for embedded systems and air-gapped drones
- **Configurable Feature Extraction** - HOG and histogram parameters now fully configurable
- **Performance Profiling** - Built-in profiling system for appearance model metrics
- **Explicit Capability Handling** - Runtime behavior now reflects supported tracker capabilities instead of inferring native ReID from an Ultralytics version

### 🔧 Improvements

- **Enhanced Frame Validation** - Robust error handling with minimum ROI size checks
- **Tracker-Agnostic Architecture** - TrackingStateManager works with any Ultralytics tracker
- **Better Error Messages** - Clear logging and troubleshooting information
- **Configuration Consolidation** - All tracker settings in config_default.yaml following PixEagle patterns

### 📖 Documentation

- **New: Complete SmartTracker Guide** - Comprehensive documentation for users and developers
- **Updated README** - Clear SmartTracker introduction with quick start examples
- **Performance Benchmarks** - FPS and accuracy comparisons for all tracker modes
- **Decision Guide** - Help users choose the right tracker for their scenario

### 🐛 Bug Fixes

- Fixed invalid model arguments error (only persist/verbose passed to model.track)
- Fixed attribute error in get_output() method (tracker_type vs tracker_type_str)
- Removed unused separate tracker YAML files
- Cleaned up gitignore entries

### 🔄 Breaking Changes

None - Fully backward compatible with PixEagle 3.0

---

## Version 3.0 (2025-01-XX) - Smart Tracker Introduction

- Initial SmartTracker implementation with detection model integration
- GPU/CPU support with automatic fallback
- Web dashboard revamp
- Schema-aware architecture
- Service management system

---

## Version 2.0 (2024-XX-XX)

- Classic tracker improvements (CSRT, KCF)
- MAVLink integration enhancements
- Follow mode implementations

---

## Version 1.0 (Initial Release)

- Basic tracking and following functionality
- PX4 integration
- Web dashboard
