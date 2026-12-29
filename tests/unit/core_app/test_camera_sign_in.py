"""Station viewer sign-in with real JOSE validation and PixEagle session routes."""

import base64
import hashlib
import json
import secrets
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from classes.api_v1_camera_sign_in import _COOKIE
from classes.mds_camera_pairing import CameraPairingConflict, CameraProposal, CameraSignInRegistration
from tests.unit.core_app.test_mds_camera_pairing import pairing  # noqa: F401
from tests.unit.streaming.test_camera_preview_jpeg import CAMERA, ready_camera  # noqa: F401


START = "/api/v1/integration/sign-in"
CALLBACK = START + "/callback"
FINISH = START + "/finish"
AUTH = "/api/v1/auth/session"


def _registration(**changes):
    return {"version": 1, "client_secret": secrets.token_urlsafe(32), "jwk": {
        "kty": "RSA", "kid": "test-key", "n": "a" * 342, "e": "AQAB", "alg": "RS256", "use": "sig",
    }, **changes}


def test_sign_in_sidecar_keeps_w04_camera_store_compatible(pairing):
    store, _, binding, propose = pairing
    original, old_token = propose()
    registered = CameraProposal.model_validate({**original.model_dump(), "sign_in": _registration()})
    before_fields = set(original.model_dump()) - {"sign_in"}
    store.stage(registered)
    assert store.stage(registered)["state"] == "pending"
    assert store.pending_consent()["sign_in"] is True
    assert set(json.loads(store.path.read_text())["pending"]) == before_fields
    assert not store.sign_in_approval()
    with pytest.raises(CameraPairingConflict):
        store.stage(original)
    for omission in (None, False):
        with pytest.raises(CameraPairingConflict):
            store.approve(registered.operation_id, administrator="admin", accept=True, sign_in=omission)
    store.approve(registered.operation_id, administrator="admin", accept=True, sign_in=True)
    assert store.sign_in_approval() == (binding, 1, registered.sign_in)
    assert store.status(registered.operation_id)["sign_in_approved"] is True
    assert store.stage(registered)["sign_in_approved"] is True
    assert store.authenticate(old_token) == original
    rotation, new_token = propose(kind="rotate", revision=1)
    with pytest.raises(ValueError):
        CameraProposal.model_validate({**rotation.model_dump(), "sign_in": _registration()})
    store.stage(rotation)
    store.confirm_rotation(rotation.operation_id)
    data = json.loads(store.path.read_text())
    assert set(data) == {"version", "revision", "pending", "grant", "last_operation_id", "last_pairing_id", "last_outcome"}
    assert set(data["grant"]) == {"proposal", "approved_by", "approved_at"}
    assert set(data["grant"]["proposal"]) == before_fields
    assert registered.sign_in.client_secret not in store.path.read_text()
    assert store.sign_in_approval() == (binding, 1, registered.sign_in)
    assert "sign_in_approved" not in store.status(rotation.operation_id)
    assert not store.authenticate(old_token) and store.authenticate(new_token)
    store.revoke(uuid4(), binding=binding, expected_revision=2)
    assert not store.sign_in_approval() and not store.sign_in_path.exists()


def test_rejected_registration_may_not_persist_private_key_parameters():
    registration = _registration()
    registration["jwk"]["d"] = "private value"
    with pytest.raises(ValueError):
        CameraSignInRegistration.model_validate(registration)


def test_legacy_preview_approval_does_not_authorize_station_sign_in(pairing):
    store, _, _, propose = pairing
    original, token = propose()
    registered = CameraProposal.model_validate({**original.model_dump(), "sign_in": _registration()})
    store.stage(registered)
    # This is the W04 consent write, which never records camera sign-in approval.
    legacy = json.loads(store.path.read_text())
    legacy.update(revision=1, last_outcome="approved", last_operation_id=str(original.operation_id),
                  last_pairing_id=str(original.binding.pairing_id),
                  grant={"proposal": legacy["pending"], "approved_by": "admin", "approved_at": int(store.clock())})
    legacy["pending"] = None
    store.path.write_text(json.dumps(legacy))
    assert store.authenticate(token) is not None
    assert store.sign_in_approval() is None
    assert "sign_in_approved" not in store.status(original.operation_id)


def test_pre_confirmation_sidecar_version_cannot_authorize_station(pairing):
    store, _, _, propose = pairing
    original, token = propose()
    registered = CameraProposal.model_validate({**original.model_dump(), "sign_in": _registration()})
    store.stage(registered)
    store.approve(registered.operation_id, administrator="admin", accept=True, sign_in=True)
    previous_format = json.loads(store.sign_in_path.read_text())
    previous_format["version"] = 1
    store.sign_in_path.write_text(json.dumps(previous_format))
    assert store.authenticate(token) is not None
    assert store.sign_in_approval() is None
    assert "sign_in_approved" not in store.status(original.operation_id)


@pytest.fixture
def station_camera(ready_camera):
    pytest.importorskip("authlib")
    pytest.importorskip("joserfc")
    from joserfc import jwt
    from joserfc.jwk import RSAKey
    from classes.camera_sign_in import CameraSignIn

    owner, initial, _, store, _, propose = ready_camera
    store.revoke(uuid4(), binding=initial.binding, expected_revision=1)
    binding = initial.binding.model_copy(update={"pairing_id": uuid4()})
    proposal, _ = propose(revision=2, binding=binding)
    key = RSAKey.generate_key(2048, parameters={"kid": "test-key", "alg": "RS256", "use": "sig"})
    registration = CameraSignInRegistration.model_validate(_registration(jwk=key.as_dict(private=False)))
    proposal = CameraProposal.model_validate({**proposal.model_dump(), "sign_in": registration.model_dump()})
    store.stage(proposal)
    store.approve(proposal.operation_id, administrator="test-admin", accept=True, sign_in=True)
    service = owner.camera_sign_in = CameraSignIn.from_runtime(owner.api_auth_runtime.camera_preview, owner.api_auth_runtime)
    assert service is not None
    app = owner.app
    app.head(START)(owner.camera_sign_in_capability)
    app.get(START)(owner.begin_camera_sign_in)
    app.post(CALLBACK)(owner.camera_sign_in_callback)
    app.get(FINISH)(owner.finish_camera_sign_in)
    app.post("/api/v1/auth/logout")(owner.logout_auth_session)
    response_mode = {"invalid": None, "nonce": None, "subject": str(uuid4()), "sid": uuid4().hex, "challenge": None}
    authorized = {}
    calls = []

    def station(request):
        assert str(request.url).startswith(binding.station_origin + "/api/v1/fleet/camera/sign-in/")
        basic = request.headers["Authorization"].split(" ", 1)
        assert basic[0] == "Basic" and base64.b64decode(basic[1]).decode() == f"{binding.pairing_id}:{registration.client_secret}"
        data = parse_qs(request.content.decode())
        endpoint = request.url.path.rsplit("/", 1)[-1]
        calls.append(endpoint)
        if endpoint == "token":
            assert data["grant_type"] == ["authorization_code"]
            assert data["code"] == ["C" * 48]
            assert data["redirect_uri"] == [CAMERA + "/pixeagle-api" + CALLBACK]
            digest = hashlib.sha256(data["code_verifier"][0].encode()).digest()
            assert base64.urlsafe_b64encode(digest).decode().rstrip("=") == response_mode["challenge"]
            token = secrets.token_urlsafe(32)
            now = int(time.time())
            identity = {"iss": binding.station_origin, "aud": str(binding.pairing_id), "sub": response_mode["subject"],
                        "sid": response_mode["sid"], "pairing_revision": 3, "exp": now + 90}
            claims = {**identity, "role": "viewer", "iat": now, "nonce": response_mode["nonce"]}
            if response_mode["invalid"]:
                claims[response_mode["invalid"]] = "different"
            signed = jwt.encode({"alg": "RS256", "kid": key.kid}, claims, key)
            authorized[token] = identity
            return httpx.Response(200, json={"token_type": "Bearer", "id_token": signed, "access_token": token})
        token = data["token"][0]
        if endpoint == "revoke":
            authorized.pop(token, None)
            return httpx.Response(200)
        identity = authorized.get(token)
        return httpx.Response(200, json={"active": bool(identity), **(identity or {})})

    service._client = httpx.AsyncClient(transport=httpx.MockTransport(station))
    return owner, binding, store, response_mode, authorized, calls


def _start(http, binding, response_mode):
    response = http.get(START, follow_redirects=False)
    assert response.status_code == 303
    location = urlsplit(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}" == binding.station_origin
    assert location.path.endswith("/authorize")
    query = parse_qs(location.query)
    assert query["client_id"] == [str(binding.pairing_id)]
    assert query["redirect_uri"] == [CAMERA + "/pixeagle-api" + CALLBACK]
    assert query["response_type"] == ["code"] and query["response_mode"] == ["form_post"]
    assert query["scope"] == ["openid"] and query["code_challenge_method"] == ["S256"]
    assert "SameSite=none" in response.headers["set-cookie"] and "Secure" in response.headers["set-cookie"]
    response_mode.update(nonce=query["nonce"][0], challenge=query["code_challenge"][0])
    return query["state"][0]


def _callback(http, binding, state):
    response = http.post(CALLBACK, data={"code": "C" * 48, "state": state}, headers={"Origin": binding.station_origin})
    assert response.status_code == 200 and "/pixeagle-api" + FINISH in response.text
    assert "SameSite=lax" in response.headers["set-cookie"]
    assert "C" * 48 not in response.text and state not in response.text


def test_sign_in_viewer_preserves_sessions_and_revokes_at_sign_out(station_camera):
    owner, binding, _, response_mode, authorized, calls = station_camera
    with TestClient(owner.app, base_url=CAMERA) as http:
        discovery = http.head(START)
        assert discovery.status_code == 204 and discovery.headers["X-PixEagle-Sign-In"] == "1"
        _callback(http, binding, _start(http, binding, response_mode))
        assert not http.get(AUTH).json()["authenticated"]
        finish = http.get(FINISH, follow_redirects=False)
        assert finish.status_code == 303 and finish.headers["location"] == "/pixeagle/"
        data = http.get(AUTH).json()
        assert data["authenticated"] and data["delegated"] and data["principal"]["role"] == "viewer"
        assert data["camera_label"] == f"H{binding.hw_id} · {binding.runtime_mode.upper()}"
        cookie = http.cookies[owner.api_auth_runtime.session_cookie_name]
        _callback(http, binding, _start(http, binding, response_mode))
        assert http.get(FINISH, follow_redirects=False).status_code == 303
        assert http.cookies[owner.api_auth_runtime.session_cookie_name] == cookie
        assert len(authorized) == 1
        response = http.post("/api/v1/auth/logout",
                             headers={"Origin": CAMERA, data["csrf_header_name"]: data["csrf_token"]})
        assert response.status_code == 200
        assert not http.get(AUTH).json()["authenticated"] and not authorized
        assert calls == ["token", "introspect", "token", "introspect", "revoke", "revoke"]


def test_station_cannot_overwrite_existing_native_account(station_camera):
    owner, binding, _, response_mode, authorized, _ = station_camera
    admin = owner.api_auth_runtime.session_store.create_session(username="fixture-admin", role="admin", ttl_seconds=60)
    with TestClient(owner.app, base_url=CAMERA) as http:
        http.cookies.set(owner.api_auth_runtime.session_cookie_name, admin.session_id)
        _callback(http, binding, _start(http, binding, response_mode))
        finish = http.get(FINISH, follow_redirects=False)
        assert finish.status_code == 409 and "already signed in" in finish.text
        assert "href='/pixeagle/'>Open PixEagle</a>" in finish.text
        assert "keep using the current account" in finish.text
        native = http.get(AUTH).json()
        assert native.get("camera_label") is None
        assert native["principal"]["role"] == "admin" and native["delegated"] is False
        assert http.cookies[owner.api_auth_runtime.session_cookie_name] == admin.session_id
        assert not authorized


@pytest.mark.parametrize("invalid", ["nonce", "sid", "role", "aud", "pairing_revision"])
def test_invalid_station_identity_and_callback_replay_are_refused(station_camera, invalid):
    owner, binding, _, response_mode, authorized, calls = station_camera
    response_mode["invalid"] = invalid
    with TestClient(owner.app, base_url=CAMERA) as http:
        state = _start(http, binding, response_mode)
        cookie = http.cookies[_COOKIE]
        form = {"code": "C" * 48, "state": state}
        assert http.post(CALLBACK, data=form, headers={"Origin": "https://unrelated.test"}).status_code == 403
        refused = http.post(CALLBACK, data=form, headers={"Origin": binding.station_origin})
        assert refused.status_code == 400 and "href='/pixeagle/'>Sign in to PixEagle</a>" in refused.text
        http.cookies.set(_COOKIE, cookie)
        assert http.post(CALLBACK, data=form, headers={"Origin": binding.station_origin}).status_code == 400
        assert calls == ["token", "revoke"] and not authorized
        assert not http.get(AUTH).json()["authenticated"]


def test_pix_approval_loss_invalidates_the_viewer_immediately(station_camera):
    owner, binding, store, response_mode, _, _ = station_camera
    with TestClient(owner.app, base_url=CAMERA) as http:
        _callback(http, binding, _start(http, binding, response_mode))
        assert http.get(FINISH, follow_redirects=False).status_code == 303
        assert http.get(AUTH).json()["authenticated"]
        store.revoke(uuid4(), binding=binding, expected_revision=3)
        assert not http.get(AUTH).json()["authenticated"]


PAIRING = "/api/v1/camera-pairing"


def _mount_pairing(owner):
    from classes.mds_camera_integration import CameraConsentDecision, CameraConsentStatus

    owner.app.get(PAIRING, response_model=CameraConsentStatus)(owner.get_camera_pairing)
    owner.app.post(PAIRING, response_model=CameraConsentDecision)(owner.decide_camera_pairing)


def _native_client(http, owner, role):
    runtime = owner.api_auth_runtime
    session = runtime.session_store.create_session(username="fixture-" + role, role=role, ttl_seconds=60)
    http.cookies.set(runtime.session_cookie_name, session.session_id)
    data = http.get(AUTH).json()
    return {"Origin": CAMERA, data["csrf_header_name"]: data["csrf_token"]}


def test_local_removal_requires_admin_and_preserves_native_access(station_camera):
    owner, binding, store, response_mode, _, _ = station_camera
    _mount_pairing(owner)
    with TestClient(owner.app, base_url=CAMERA) as http:
        _callback(http, binding, _start(http, binding, response_mode))
        assert http.get(FINISH, follow_redirects=False).status_code == 303
        runtime = owner.api_auth_runtime
        viewer = http.cookies[runtime.session_cookie_name]
        auth = http.get(AUTH).json()
        assert auth["delegated"]
        viewer_headers = {"Origin": CAMERA, auth["csrf_header_name"]: auth["csrf_token"]}
        assert http.get(PAIRING).status_code == 403
        http.cookies.clear()
        _native_client(http, owner, "operator")
        assert http.get(PAIRING).status_code == 403
        http.cookies.clear()
        admin = _native_client(http, owner, "admin")
        admin_cookie = http.cookies[runtime.session_cookie_name]
        response = http.get(PAIRING)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        approval = response.json()["approved"]
        assert set(approval) == {"binding", "revision", "operation_id"}
        assert approval["binding"] == binding.model_dump(mode="json")
        payload = {"remove": approval}
        assert http.post(PAIRING, json=payload, headers={"Origin": CAMERA}).status_code == 403
        assert http.post(PAIRING, json=payload, headers={**admin, "Origin": "https://other.test"}).status_code == 403
        assert http.post(PAIRING, json={**payload, "accept": True}, headers=admin).status_code == 422
        http.cookies.clear()
        http.cookies.set(runtime.session_cookie_name, viewer)
        assert http.post(PAIRING, json=payload, headers=viewer_headers).status_code == 403
        http.cookies.clear()
        operator = _native_client(http, owner, "operator")
        assert http.post(PAIRING, json=payload, headers=operator).status_code == 403
        http.cookies.clear()
        http.cookies.set(runtime.session_cookie_name, admin_cookie)
        result = http.post(PAIRING, json=payload, headers=admin)
        assert result.json() == {"state": "revoked", "revision": 4, "operation_id": approval["operation_id"]}
        assert http.get(PAIRING).json() == {"pending": None, "approved": None}
        assert http.post(PAIRING, json=payload, headers=admin).status_code == 409
        assert http.get(AUTH).json()["principal"]["role"] == "admin"
        assert store.sign_in_approval() is None
        http.cookies.clear()
        http.cookies.set(runtime.session_cookie_name, viewer)
        assert not http.get(AUTH).json()["authenticated"]


def test_removal_bound_to_original_camera_after_node_reenrollment(ready_camera, monkeypatch):
    from classes import mds_camera_integration

    owner, _, token, store, _, _ = ready_camera
    _mount_pairing(owner)
    with TestClient(owner.app, base_url=CAMERA) as http:
        headers = _native_client(http, owner, "admin")
        approval = http.get(PAIRING).json()["approved"]
        monkeypatch.setattr(mds_camera_integration, "_mds_installation", lambda: {
            "node_uuid": str(uuid4()), "hw_id": 1, "runtime_mode": "sitl",
        })
        assert owner.api_auth_runtime.camera_preview.authenticate(token, "camera.test") is None
        with monkeypatch.context() as changed:
            new_id = str(uuid4())
            changed.setattr(mds_camera_integration, "camera_instance_id", lambda: new_id)
            changed.setattr(mds_camera_integration, "INSTANCE_ID", new_id)
            assert http.get(PAIRING).status_code == 503
            assert http.post(PAIRING, json={"remove": approval}, headers=headers).status_code == 409
            assert store.authenticate(token) is not None
        assert http.get(PAIRING).json()["approved"] == approval
        assert http.post(PAIRING, json={"remove": approval}, headers=headers).status_code == 200
        assert store.authenticate(token) is None


def test_existing_browser_approval_request_still_works(ready_camera):
    owner, initial, _, store, _, propose = ready_camera
    store.revoke(uuid4(), binding=initial.binding, expected_revision=1)
    proposal, token = propose(revision=2)
    store.stage(proposal)
    _mount_pairing(owner)
    with TestClient(owner.app, base_url=CAMERA) as http:
        headers = _native_client(http, owner, "admin")
        status = http.get(PAIRING).json()
        assert status["approved"] is None
        payload = {"operation_id": status["pending"]["operation_id"], "accept": True}
        response = http.post(PAIRING, json=payload, headers=headers)
        assert response.json() == {"operation_id": str(proposal.operation_id), "state": "approved", "revision": 3}
        assert store.authenticate(token) == proposal
