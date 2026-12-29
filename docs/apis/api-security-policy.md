# PixEagle API Security Policy

PixEagle has a declarative, default-deny route security contract in
`src/classes/api_security_policy.py`. The reusable principal, role, scope, and
authorization types live in `src/classes/api_security_types.py`.

The route policy is now consumed by `src/classes/api_auth_runtime.py` and the
FastAPI/WebSocket entry points. The checked-in runtime mode is
`API_AUTH_MODE=local_compat`, which allows same-host loopback socket clients
without credentials and requires other clients to use scoped machine bearer
tokens. `API_AUTH_MODE=browser_session` adds external hashed users, HttpOnly
session cookies, session-bound CSRF for browser mutations, and typed
`/api/v1/auth/...` routes. The dashboard now uses one credential-aware client
for API calls, login/logout/session state, CSRF injection, cookie-session media,
and authenticated downloads/playback.

## Policy Rules

- Every declared HTTP or WebSocket route must match exactly one policy rule.
- FastAPI's implicit OpenAPI and interactive-documentation routes are included.
- A missing or ambiguous route classification resolves to `deny`.
- Browser sessions use role-derived scopes and require session-bound CSRF for
  mutations.
- Machine bearer tokens retain their exact assigned scopes; scopes are not
  expanded into an operator or admin role.
- The temporary `local_compat` principal is valid only for same-host loopback
  socket clients with no proxy-forwarded client identity headers.
- Local-only routes require both loopback transport and the declared scope.
- HTTP `Host` is never accepted as proof of local transport.
- `Streaming.API_ALLOWED_HOSTS` and browser CORS origins are exposure controls,
  not source-IP authorization and not an auth bypass.
- HTTP enforcement is ordered as Host/Origin validation, CORS, then
  authorization. Untrusted authorities are rejected before CORS, while an
  explicitly allowed dashboard Origin can read a fail-closed authorization
  response and start its reauthentication flow.
- Authorization decisions never accept credentials from request-body metadata.
- Native installed-model reads require a real session/bearer with `models:read`;
  model choice additionally requires `models:select`, `status:read`, and
  `telemetry:read`, session CSRF, explicit confirmation, actor-scoped idempotence
  and shared state guards. See [native model operations](native-model-operations.md).

## Access Modes

| Mode | Meaning |
| --- | --- |
| `public` | Explicit bootstrap routes such as auth session status and login. |
| `authenticated` | A valid session or machine principal with every required scope may access the route. |
| `local_only` | The authenticated principal must also connect through a verified loopback client boundary. |
| `deny` | Unclassified, ambiguous, or intentionally blocked routes fail closed. |

## Runtime Auth Modes

Runtime auth is configured under `Streaming`:

```yaml
Streaming:
  API_AUTH_MODE: local_compat
  ALLOW_UNAUTHENTICATED_MEDIA_STREAMING: false
  API_BEARER_TOKEN_FILE: ""
  API_SESSION_USER_FILE: ""
```

| Auth mode | Current behavior |
| --- | --- |
| `local_compat` | Default. Same-host loopback socket clients without credentials receive the fixed local compatibility principal. Non-loopback clients and proxy-forwarded clients must present a valid scoped bearer token. |
| `machine_bearer` | Requires a valid scoped bearer token for every request, including loopback. This mode is for machine/API clients. Native browser media transports cannot attach bearer headers, so browser dashboard operation should use `browser_session`. |
| `browser_session` | Requires an external hashed user file. Login creates a process-local HttpOnly cookie session, returns a session-bound CSRF token, and authorizes HTTP, MJPEG, video WebSocket, and WebRTC-signaling routes through the same policy engine. A backend process restart invalidates active sessions; the dashboard returns to sign-in after the replacement process is reachable. |

Exact configured dashboard origins receive credentialed CORS responses in all
three modes because the shared dashboard client sends credentials while it
discovers the active mode. Wildcard origins remain prohibited. CORS does not
grant a principal: `local_compat`, bearer, and browser-session authorization
continue to be evaluated independently.

`ALLOW_UNAUTHENTICATED_MEDIA_STREAMING` is not a runtime auth mode. It is a
separate unsafe lab-only exception that allows anonymous reads only for
`GET /video_feed` and `WS /ws/video_feed` after exposure checks pass. It does
not apply to `/ws/webrtc_signaling`, `/api/v1/streams/media-health`, dashboard,
control, config, logs, status/telemetry, action, model, recording, or safety
routes.

`API_BEARER_TOKEN_FILE` points to an external JSON file. The file contains
hashed, named, revocable token records:

```json
{
  "tokens": [
    {
      "token_id": "ci-readonly",
      "subject": "ci-agent",
      "token_sha256": "<sha256-of-high-entropy-token>",
      "scopes": ["status:read", "telemetry:read"],
      "enabled": true
    }
  ]
}
```

Plaintext bearer tokens are never stored in checked-in YAML. Tokens are not
accepted in query strings for HTTP, MJPEG, WebSocket, or WebRTC-signaling
routes.

`API_SESSION_USER_FILE` points to an external JSON file. The file contains
hashed browser/operator user records:

```json
{
  "users": [
    {
      "username": "operator",
      "role": "operator",
      "password_pbkdf2_sha256": "pbkdf2_sha256$310000$<base64-salt>$<base64-digest>",
      "enabled": true
    }
  ]
}
```

Use the maintained CLI below to create records. Do not put plaintext passwords
in checked-in YAML or JSON. The backend rejects user records that contain
`password` or `plaintext_password` fields.

The maintained offline management tool is:

```bash
python3 scripts/setup/manage-browser-users.py --file <API_SESSION_USER_FILE> list
python3 scripts/setup/manage-browser-users.py --file <API_SESSION_USER_FILE> add --create --username admin --role admin --generate-password
python3 scripts/setup/manage-browser-users.py --file <API_SESSION_USER_FILE> set-password --username admin --generate-password
python3 scripts/setup/manage-browser-users.py --file <API_SESSION_USER_FILE> set-role --username operator --role admin
python3 scripts/setup/manage-browser-users.py --file <API_SESSION_USER_FILE> disable --username old-user
```

It writes owner-only JSON, creates owner-only backups by default, never stores
plaintext in the runtime user file, and can write a one-time handoff JSON with
`--credential-handoff-file`. The user file and its parent directory must be
owned by the PixEagle process user; the file must be inaccessible to
group/other users, and the directory must not be group/other writable. Restart
PixEagle after an offline edit when immediate enforcement matters because the
running auth runtime publishes its file snapshot at startup.

In `browser_session` mode, every signed-in user can select the dashboard account
chip and change their own password after current-password verification. Admins
also receive a responsive **Users** tab backed by typed `/api/v1/auth/users`
routes. UI mutations use the same external file store, owner-only atomic replace
and backup path, CSRF policy, and durable security-audit boundary. Role,
enablement, password-reset, and delete changes revoke all active sessions for
the target user. Self-demotion, self-disable, self-reset through the admin route,
self-delete, and removal of the last enabled admin are rejected. A successful
self-password change revokes old sessions and returns one replacement session.
Password verification and hash creation share bounded process-local capacity,
and persisted user-file mutations run outside the async API event loop. Failed
current-password checks use the same client/account throttle boundary as login;
capacity or throttle rejection returns `429` with `Retry-After` and does not
start a mutation.

Browser-session settings:

| Setting | Purpose |
| --- | --- |
| `API_SESSION_USER_FILE` | External JSON user file for `browser_session`. |
| `API_SESSION_TTL_SECONDS` | In-memory session lifetime. |
| `API_SESSION_COOKIE_NAME` | HttpOnly session cookie name. |
| `API_SESSION_COOKIE_SECURE` | Set `true` when PixEagle is served over HTTPS. |
| `API_CSRF_HEADER_NAME` | Header carrying the session-bound CSRF token for browser mutations. |

The public login route and current-password verification have a process-local
failed-attempt throttle. This is not a substitute for deployment-level audit,
alerting, lockout policy, or TLS.

### Station sign-in on an approved camera

When a camera-only installation supports station sign-in, its pairing dialog
shows that approving the station also lets signed-in MDS users open PixEagle
as Viewers. PixEagle stores this approval in `mds-camera-sign-in.json` beside
the protected camera pairing file. The approval stays bound to the station,
camera and local enrollment across preview credential renewal. Standard
camera pairing remains available on earlier builds.

The existing administrator-only `/api/v1/camera-pairing` page API can
also remove an approval. The browser submits the reviewed binding, operation
and revision together. PixEagle verifies the original installation and
rejects stale reviews. Removal clears the grant and pending renewal together.
The local administrator can do this after node re-enrollment on that camera.

On the authenticated local exchange, a fresh Connect blocked by another
approval returns `station_in_use` with its operation ID and expected revision.
A bound withdrawal may receive `approval_absent` for that pairing only.
A different installation, an unknown operation status or a transport timeout
cannot confirm withdrawal. Expiring a preview credential leaves the approval
renewable until explicit removal.

The fleet dashboard opens the approved camera over HTTPS. The camera starts
an OpenID Connect authorization-code flow with PKCE and receives the code
through a form POST from the approved MDS origin. A short-lived Secure,
HttpOnly cookie correlates that response. PixEagle then checks its existing
session on a same-origin page. A different signed-in account is preserved and
the page offers a link to the ordinary PixEagle dashboard. The dashboard
issues a regular PixEagle Viewer cookie for a successful delegation.

The camera checks the station session every ten seconds and can cache a
successful check for up to thirty seconds. Locally revoked or replaced camera
approval ends the delegated session immediately. PixEagle sign-out ends the
camera session and asks MDS to revoke that delegated token. The station login
and other browser sessions remain available. The integration uses the same
LAN or VPN HTTPS trust required by pairing and the optional sign-in libraries
on supported Python runtimes.

## Roles And Scopes

Session roles are convenience bundles. Machine credentials use exact scopes.

| Role | Intended authority |
| --- | --- |
| `viewer` | Read operational status, telemetry, media, model inventory, recordings, control state, safety state, actions, and system state. Full configuration is excluded. |
| `operator` | Viewer authority plus configuration reads, media operations, model selection, recording/control mutations, and typed-action execution. It cannot install/delete models, write config or safety state, administer the system, or inject SITL faults. |
| `admin` | All declared scopes. Local-only and CSRF restrictions still apply. |

Declared scope families are status, telemetry, media, config, models,
recordings, control, safety, actions, system, SITL injection, and debug.
Changing the role bundles or adding a scope requires policy tests and docs in
the same slice.

## Route Treatment

| Route family | Access treatment |
| --- | --- |
| `/api/v1/auth/session` and `/api/v1/auth/login` | Public bootstrap routes. Login is security-critical and rate-limited; it does not require CSRF because no session exists yet. |
| `/api/v1/auth/logout` | Authenticated browser session plus session CSRF. |
| `/api/v1/auth/password` | Current browser session plus CSRF and current-password verification; old sessions are revoked and one replacement session is issued. |
| `GET /api/v1/auth/users` | Admin-only credential-free user inventory (`system:admin`). |
| `POST /api/v1/auth/users`, `PATCH/DELETE /api/v1/auth/users/{username}` | Admin-only CSRF-protected account mutations with atomic persistence, durable authorization audit, last-admin/self-mutation guards, explicit delete confirmation, and target-session revocation. |
| Status, telemetry, media, config, models, recordings, control, safety, typed actions, and system reads | Authenticated with the matching read scope. |
| Native integration context/discovery | Explicit session/bearer credentials plus both `status:read` and `telemetry:read`; `local_compat` is insufficient. POST discovery additionally requires session CSRF and durable mutation audit; it only establishes observational MAVSDK ownership. See [native integration](native-integration-context.md). |
| Native target state/actions | State requires explicit session/bearer plus `status:read` and `telemetry:read`. Native actions additionally require `actions:execute` and `media:read`, current context, confirmation, actor-scoped idempotence and audit; browser CSRF remains mandatory. Cancel requires no fresh frame. See [native target operations](native-target-operations.md). |
| Native following read and actions | The following resource requires explicit session/bearer plus `status:read` and `telemetry:read`. Start and follower choice also require `media:read`; Stop requires `actions:execute` and captured session or pending-attempt identity but no fresh frame. All mutations require CSRF for browser sessions, confirmation, actor-scoped idempotence and audit. See [native following](native-following-operations.md). |
| Runtime log reads | Authenticated with `debug:read`; logs may expose stack traces, paths, and operational details, so viewer/operator roles do not receive this scope. |
| Runtime mutations | Authenticated with the matching write/execute scope, mutation audit, and session CSRF. |
| MJPEG, video WebSocket, WebRTC signaling, and `/api/v1/streams/media-health` | Authenticated `media:read`; authentication must complete before streaming, WebSocket acceptance, or media-health disclosure. |
| Tracking/control mutations | Typed `/api/v1/actions/*` routes with confirmation/idempotency/action-resource semantics. Retired `/commands/start_offboard_mode`, `/commands/stop_offboard_mode`, `/commands/cancel_activities`, `/commands/start_tracking`, `/commands/stop_tracking`, `/commands/redetect`, `/commands/toggle_segmentation`, `/commands/toggle_smart_mode`, and `/commands/smart_click` are not registered HTTP routes. |
| Deprecated `/api/yolo/*` aliases | Local-only until canonical model-route migration and retirement. |
| Process restart, safety bypass, docs/OpenAPI, debug data, and SITL injectors | Local-only with elevated scopes; SITL injectors also retain their independent runtime enablement gate. |
| Unknown or multiply classified route | Denied. |

Optional external-camera controls use `GET /api/v1/gimbal/control` with
`control:read` and `POST /api/v1/actions/gimbal-control` with `actions:execute`.
The mutation retains browser CSRF, durable authorization audit, confirmation,
process-local idempotency replay, and action records. Dry-runs check camera
availability and following state without sending commands. While following,
only movement/zoom stop is allowed; changing or canceling the tracked target
requires stopping following first. Stop and cancel remain attemptable with
stale camera telemetry; their execution still reports transport or confirmation
failures. The response records a command-path result,
not proof that the camera acquired the target or moved successfully. These
routes remain non-callable MCP candidates.

All auth/account routes remain generated as non-callable, blocked MCP candidate
inventory. Account administration is a human/API security boundary, not an
agent tool surface.

POST config validation, diff, and defaults-sync planning are classified as
read/preview operations. They do not receive mutation authority merely because
they use POST.

## Enforcement Status

Implemented:

- route policy enforcement before HTTP route execution;
- MJPEG authorization before the streaming response is returned;
- video WebSocket and WebRTC-signaling authorization before `accept()`;
- active MJPEG, video WebSocket, and WebRTC sessions terminate after their
  browser session is revoked or expires;
- default-deny handling for unclassified paths;
- loopback-only local compatibility;
- refusal to infer local compatibility from `Host` or proxy-forwarding
  metadata;
- hashed machine bearer token loading from an external JSON file;
- exact bearer scopes and no query-string token transport;
- external hashed browser user loading;
- typed `/api/v1/auth/session`, `/api/v1/auth/login`, and
  `/api/v1/auth/logout` routes;
- HttpOnly browser sessions with session-bound CSRF;
- process-local login failure throttling;
- credentialed CORS responses for exact configured dashboard origins in every
  auth mode, without changing the route authorization decision;
- CORS-readable authorization denials for allowed dashboard Origins, while
  hostile Host/Origin requests remain outside the CORS boundary;
- durable sanitized JSONL security audit events for auth decisions,
  login/logout outcomes, denied requests, sensitive reads, mutations, and
  security-critical routes;
- fail-closed handling when an allowed mutation or security-critical request
  cannot be durably audited;
- dashboard `apiClient` boundary for credentialed `fetch`, axios CSRF
  injection, auth-failure refresh, media WebSocket construction, MJPEG image
  credentials, and blob-backed protected downloads/playback;
- dashboard login gate and session status/logout controls;
- frontend guard tests that reject raw production `fetch`, direct axios package
  imports, direct `new WebSocket`, and protected endpoint `href` bypasses.

Audit availability is an explicit policy distinction: allowed mutations and
security-critical requests fail closed when the audit sink is unavailable,
while authenticated sensitive reads remain availability-preserving after
authorization. Production remote handoff therefore requires evidence that the
audit path is writable and monitored; disabling or losing audit storage is not
an approved deployment state even though an already-authorized sensitive read
is not converted into a control-path outage.

Still required under PXE-0064:

1. Deployment evidence for the guarded credential rotation and TLS/reverse-
   proxy runbook, including service-user ownership and secure handoff.
2. Target-host adversarial evidence using the deployed trusted certificate,
   proxy, firewall, service account, and audit path. The checked-in local
   self-signed browser harness does not replace this.
3. Further scale/UX validation for multi-process sessions, large protected
   media playback, and role-denied operator workflows.
4. Production remote-profile hardening evidence tying credentials, TLS, Host,
   CORS, media, and operator roles into a repeatable deployment workflow.

Use same-host loopback local access, SSH tunnels, scoped machine bearer tokens,
or explicit `browser_session` test deployments only. Remote native media
clients such as a future authenticated QGroundControl HTTP/WebSocket build need
`media:read` bearer credentials and the exposure profile described in
[Remote Media Security](../video/04-streaming/remote-media-security.md). Do not
place `local_compat` behind an externally reachable reverse proxy. Remote
browser operation is not production-approved until TLS/operator credential
hardening, adversarial auth/media tests, and evidence gates are complete.

## Verification

`tests/test_api_security_policy.py` proves exact coverage of all declared
PixEagle routes plus FastAPI's implicit docs routes. `tests/unit/core_app/
test_api_auth_runtime.py` covers token-file loading, exact scopes, local-compat
behavior, browser-session user loading, CSRF, login throttling, query-token
rejection, and default-deny transport decisions.
`tests/unit/core_app/test_api_exposure_policy.py` covers the FastAPI and
WebSocket integration path. `tests/test_test_hygiene.py` covers the dashboard
auth-client source guard. Dashboard Jest tests cover the shared client,
login gate, and scoped action-button behavior. The Python tests are part of
`make phase0-check`.

Native configuration reads require `config:read`; `config-apply` requires both
`config:read` and `config:write`. The bounded `osd-set` requires `config:read` plus
`control:write`, preserving the dashboard toggle permission for operators without
general config write access. Browser mutations enforce CSRF.
These routes require actual session/bearer credentials even on loopback. Apply
also checks process/config generations, idempotency, durable audit and runtime
control activity. No native service restart authority is advertised without a
verified supervisor contract. See [Native configuration](native-configuration.md).
