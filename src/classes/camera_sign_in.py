"""One trusted station may issue viewer sessions after camera consent."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import hmac
import json
import os
import re
import secrets
import ssl
import time
from uuid import UUID


STATION_PATH = "/api/v1/fleet/camera/sign-in"
FLOW_SECONDS = 120
_LEASE_SECONDS = 30
_POLL_SECONDS = 10
_MAX_VIEWERS = 32
_MAX_RESPONSE_BYTES = 8192
OPAQUE = re.compile(r"[A-Za-z0-9_-]{43}")
_SID = re.compile(r"[0-9a-f]{32}")

try:
    import httpx
    from authlib.integrations.httpx_client import AsyncOAuth2Client
    from authlib.oidc.core import CodeIDToken
    from joserfc import jwt
    from joserfc.errors import JoseError
    from joserfc.jwk import RSAKey
except ImportError:
    _AVAILABLE = False
else:
    _AVAILABLE = True


class CameraSignInError(ValueError):
    """The signed-in station could not establish a trusted viewer session."""


class CameraSignInConflict(CameraSignInError):
    """This browser has a different active PixEagle session."""


@dataclass(frozen=True)
class _Attempt:
    approval: tuple = field(repr=False)
    verifier: str = field(repr=False)
    state: str = field(repr=False)
    nonce: str = field(repr=False)
    deadline: float


@dataclass
class CameraViewerLease:
    service: CameraSignIn = field(repr=False)
    approval: tuple = field(repr=False)
    subject: str
    station_sid: str = field(repr=False)
    access_token: str = field(repr=False)
    station_expires_at: int
    deadline: float

    @property
    def camera_label(self) -> str:
        binding = self.approval[0]
        return f"H{binding.hw_id} · {binding.runtime_mode.upper()}"

    def is_active(self) -> bool:
        return (time.monotonic() < self.deadline and time.time() < self.station_expires_at
                and self.approval == self.service.camera.sign_in_approval())

    def matches(self, other: CameraViewerLease) -> bool:
        return (self.approval, self.subject, self.station_sid) == (other.approval, other.subject, other.station_sid)


class CameraSignIn:
    def __init__(self, camera, runtime):
        self.camera = camera
        self.runtime = runtime
        self._attempts: dict[str, _Attempt] = {}
        self._finishes: dict[str, tuple[float, CameraViewerLease]] = {}
        self._client = None
        self._connections = asyncio.Semaphore(8)
        bundle = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
        self._tls = ssl.create_default_context(cafile=bundle)

    @classmethod
    def from_runtime(cls, camera, runtime):
        if camera is None or not _AVAILABLE:
            return None
        try:
            return cls(camera, runtime)
        except (OSError, ValueError):
            return None

    def eligible(self) -> bool:
        try:
            self.camera._installed()
            return True
        except (OSError, ValueError):
            return False

    @asynccontextmanager
    async def serve(self):
        async with httpx.AsyncClient(verify=self._tls, trust_env=False, follow_redirects=False,
                                     timeout=3.0, limits=httpx.Limits(max_connections=8)) as client:
            self._client = client
            worker = asyncio.create_task(self._monitor())
            try:
                yield
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
                self._client = None

    async def start(self, callback_path):
        approval = self.camera.sign_in_approval()
        if approval is None:
            raise CameraSignInError("Station approval is required")
        now = time.monotonic()
        self._attempts = {key: value for key, value in self._attempts.items() if value.deadline > now}
        if len(self._attempts) >= _MAX_VIEWERS:
            raise CameraSignInError("Sign-in is busy")
        handle, verifier, state, nonce = (secrets.token_urlsafe(32) for _ in range(4))
        attempt = _Attempt(approval, verifier, state, nonce, now + FLOW_SECONDS)
        binding = approval[0]
        async with AsyncOAuth2Client(str(binding.pairing_id), scope="openid", redirect_uri=binding.camera_origin + callback_path,
                                     code_challenge_method="S256", trust_env=False, verify=self._tls) as client:
            location, _ = client.create_authorization_url(binding.station_origin + STATION_PATH + "/authorize",
                state=state, nonce=nonce, code_verifier=verifier, response_mode="form_post")
        self._attempts[handle] = attempt
        return handle, location

    def take_attempt(self, handle, state, origin):
        attempt = self._attempts.get(handle)
        if (attempt is None or attempt.deadline <= time.monotonic()
                or not hmac.compare_digest(attempt.state, state) or origin != attempt.approval[0].station_origin
                or attempt.approval != self.camera.sign_in_approval()):
            raise CameraSignInError("Sign-in review changed")
        return self._attempts.pop(handle)

    async def exchange(self, attempt, code, callback_path):
        binding, revision, registration = attempt.approval
        response = await self._post(attempt.approval, "token", {
            "grant_type": "authorization_code", "code": code, "code_verifier": attempt.verifier,
            "redirect_uri": binding.camera_origin + callback_path,
        })
        token = response.get("access_token")
        encoded = response.get("id_token")
        token_type = response.get("token_type")
        if (not isinstance(token, str) or not OPAQUE.fullmatch(token)
                or not isinstance(encoded, str) or len(encoded) > 4096 or not encoded.isascii()
                or not isinstance(token_type, str) or token_type.lower() != "bearer"):
            raise CameraSignInError("Invalid station session result")
        try:
            key = RSAKey.import_key(registration.jwk.model_dump(exclude_none=True))
            signed = jwt.decode(encoded, key, algorithms=["RS256"])
            if signed.header.get("kid") != registration.jwk.kid:
                raise ValueError("Wrong signing key")
            claims = CodeIDToken(signed.claims, signed.header,
                options={"iss": {"essential": True, "value": binding.station_origin}},
                params={"client_id": str(binding.pairing_id), "nonce": attempt.nonce, "access_token": token})
            claims.validate()
            subject, sid = claims.get("sub"), claims.get("sid")
            if (not isinstance(subject, str) or str(UUID(subject, version=4)) != subject
                    or not isinstance(sid, str) or not _SID.fullmatch(sid)
                    or claims.get("role") != "viewer" or claims.get("aud") != str(binding.pairing_id)
                    or type(claims.get("pairing_revision")) is not int or claims["pairing_revision"] != revision
                    or type(claims.get("iat")) is not int or type(claims.get("exp")) is not int):
                raise ValueError("Wrong station session")
        except (JoseError, ValueError, TypeError, KeyError):
            await self._revoke(attempt.approval, token)
            raise CameraSignInError("The station did not verify this viewer") from None

        lease = CameraViewerLease(self, attempt.approval, subject, sid, token, 0, 0.0)
        try:
            if not await self._refresh(lease) or not lease.is_active():
                raise CameraSignInError("Station authorization ended")
        except CameraSignInError:
            await self._revoke(lease.approval, lease.access_token)
            raise
        now = time.monotonic()
        self._finishes = {key: value for key, value in self._finishes.items() if value[0] > now}
        if len(self._finishes) >= _MAX_VIEWERS:
            await self._revoke(lease.approval, lease.access_token)
            raise CameraSignInError("Sign-in is busy")
        finish = secrets.token_urlsafe(32)
        self._finishes[finish] = (min(attempt.deadline, now + 30), lease)
        return finish

    async def finish(self, handle, cookie_header):
        pending = self._finishes.pop(handle, None)
        if pending is None:
            raise CameraSignInError("Start again from MDS")
        expires, lease = pending
        if expires <= time.monotonic() or not lease.is_active():
            await self._revoke(lease.approval, lease.access_token)
            raise CameraSignInError("Station authorization ended")
        _, _, current = self.runtime.principal_from_session_cookie(cookie_header)
        if current is not None:
            await self._revoke(lease.approval, lease.access_token)
            if current.delegation is None or not current.delegation.matches(lease):
                raise CameraSignInConflict("A different PixEagle account is already signed in")
            if not current.is_active():
                raise CameraSignInError("Start again from MDS")
            return current, False
        if len(self.runtime.session_store.delegated_sessions()) >= _MAX_VIEWERS:
            await self._revoke(lease.approval, lease.access_token)
            raise CameraSignInError("Sign-in is busy")
        session = self.runtime.session_store.create_session(username=f"mds:{lease.subject}", role="viewer",
            ttl_seconds=min(self.runtime.session_ttl_seconds, lease.station_expires_at - int(time.time())),
            delegation=lease)
        return session, True

    async def _post(self, approval, endpoint, data):
        binding, _, registration = approval
        if self._client is None:
            raise CameraSignInError("Station connection is unavailable")
        try:
            async with asyncio.timeout(4), self._connections, self._client.stream(
                "POST", binding.station_origin + STATION_PATH + "/" + endpoint, data=data,
                auth=httpx.BasicAuth(str(binding.pairing_id), registration.client_secret),
                headers={"Accept": "application/json", "Accept-Encoding": "identity"},
            ) as response:
                if endpoint == "revoke" and response.status_code in {200, 204}:
                    return {}
                if (response.status_code != 200
                        or response.headers.get("content-encoding", "identity").lower() != "identity"
                        or response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json"):
                    raise CameraSignInError("Station request was refused")
                body = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    body.extend(chunk)
                    if len(body) > _MAX_RESPONSE_BYTES:
                        raise CameraSignInError("Station response exceeds its limit")
                parsed = json.loads(body)
                if type(parsed) is not dict:
                    raise CameraSignInError("Invalid station response")
                return parsed
        except (httpx.HTTPError, TimeoutError, ValueError, RecursionError):
            raise CameraSignInError("Station authorization is unavailable") from None

    async def _refresh(self, lease):
        status = await self._post(lease.approval, "introspect", {"token": lease.access_token})
        binding, revision, _ = lease.approval
        if (status.get("active") is not True or status.get("sub") != lease.subject
                or status.get("sid") != lease.station_sid or status.get("aud") != str(binding.pairing_id)
                or status.get("iss") != binding.station_origin or type(status.get("exp")) is not int
                or type(status.get("pairing_revision")) is not int or status["pairing_revision"] != revision
                or status["exp"] <= time.time() or lease.approval != self.camera.sign_in_approval()):
            return False
        lease.station_expires_at = status["exp"]
        lease.deadline = time.monotonic() + _LEASE_SECONDS
        return True

    async def _revoke(self, approval, token):
        try:
            await self._post(approval, "revoke", {"token": token})
        except CameraSignInError:
            pass

    async def sign_out(self, lease):
        await self._revoke(lease.approval, lease.access_token)

    async def _monitor(self):
        async def refresh(session):
            lease = session.delegation
            try:
                if session.is_active() and await self._refresh(lease) and session.is_active():
                    return
            except CameraSignInError:
                if session.is_active():
                    return
            self.runtime.revoke_session_id(session.session_id)

        while True:
            await asyncio.sleep(_POLL_SECONDS)
            await asyncio.gather(*(refresh(session) for session in self.runtime.session_store.delegated_sessions()))
