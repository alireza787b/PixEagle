"""Protected local consent and read-only credential state for one enrolled companion."""

from __future__ import annotations

import hashlib
import hmac
import re
import threading
import time
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, UUID4, field_validator, model_validator

from classes.browser_user_store import _atomic_replace_bytes, _read_user_file_bytes


PREVIEW_PREFIX = "pixcam_"
_PREVIEW = re.compile(r"pixcam_[A-Za-z0-9_-]{43}")
_MAX_PENDING_SECONDS = 300
_MAX_PREVIEW_SECONDS = 30 * 24 * 3600
_MAX_STORAGE_BYTES = 16_384


class CameraPairingConflict(ValueError):
    """The operation no longer matches the current review."""


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CameraBinding(_Record):
    pairing_id: UUID4
    station_id: UUID4
    station_origin: str
    project_id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")
    node_uuid: UUID4
    runtime_mode: Literal["real", "sitl"]
    hw_id: int = Field(strict=True, gt=0)
    instance_id: UUID4
    camera_origin: str

    @field_validator("station_origin", "camera_origin")
    @classmethod
    def https_origin(cls, value):
        parsed = urlsplit(value)
        if (len(value) > 280 or any(ord(char) < 33 or ord(char) > 126 for char in value)
                or parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path or parsed.query or parsed.fragment
                or parsed.port == 0 or value != f"https://{parsed.netloc}" or "%" in parsed.netloc
                or "\\" in parsed.netloc):
            raise ValueError("An exact HTTPS origin is required")
        return value


class CameraApprovalReview(_Record):
    operation_id: UUID4
    binding: CameraBinding
    revision: int = Field(strict=True, gt=0)


class CameraSignInKey(_Record):
    kty: Literal["RSA"]
    kid: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,128}$")
    n: str = Field(pattern=r"^[A-Za-z0-9_-]{342,683}$")
    e: str = Field(pattern=r"^[A-Za-z0-9_-]{2,8}$")
    alg: Literal["RS256"] | None = None
    use: Literal["sig"] | None = None


class CameraSignInRegistration(_Record):
    version: Literal[1]
    client_secret: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)
    jwk: CameraSignInKey

    @field_validator("version", mode="before")
    @classmethod
    def integer_version(cls, value):
        if type(value) is not int:
            raise ValueError("An integer registration version is required")
        return value


class CameraProposal(_Record):
    operation_id: UUID4
    expected_revision: int = Field(strict=True, ge=0)
    kind: Literal["connect", "rotate"]
    binding: CameraBinding
    expires_at: int = Field(strict=True, gt=0)
    preview_expires_at: int = Field(strict=True, gt=0)
    verifier: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)
    sign_in: CameraSignInRegistration | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def approval_for_new_registration(self):
        if self.kind != "connect" and self.sign_in is not None:
            raise ValueError("A sign-in registration requires fresh local approval")
        return self


class _SignInRecord(_Record):
    operation_id: UUID4
    binding: CameraBinding
    registration: CameraSignInRegistration
    revision: int = Field(strict=True, gt=0)
    approved_at: int | None = None


class _SignInState(_Record):
    version: Literal[2] = 2
    pending: _SignInRecord | None = None
    approved: _SignInRecord | None = None


class _CameraGrant(_Record):
    proposal: CameraProposal
    approved_by: str = Field(max_length=120)
    approved_at: int


class _State(_Record):
    version: Literal[1] = 1
    revision: int = Field(default=0, strict=True, ge=0)
    pending: CameraProposal | None = None
    grant: _CameraGrant | None = None
    last_operation_id: UUID4 | None = None
    last_pairing_id: UUID4 | None = None
    last_outcome: Literal["approved", "declined", "revoked", "approval_absent"] | None = None


class CameraPairingStore:
    """Apply one revision-checked proposal at a time in the local auth directory."""

    def __init__(self, path: Path, *, clock=time.time):
        self.path = path
        self.sign_in_path = path.with_name("mds-camera-sign-in.json")
        self.clock = clock
        self.lock = threading.RLock()

    def _load(self):
        try:
            data = _read_user_file_bytes(self.path)
        except FileNotFoundError:
            return _State()
        if len(data) > _MAX_STORAGE_BYTES:
            raise ValueError("Camera approval record exceeds its limit")
        return _State.model_validate_json(data)

    def _save(self, state, **changes):
        updated = state.model_copy(update=changes)
        # Older PixEagle releases can resume the same camera pairing after rollback.
        legacy = {"pending": {"sign_in"}, "grant": {"proposal": {"sign_in"}}}
        _atomic_replace_bytes(self.path, (updated.model_dump_json(exclude=legacy) + "\n").encode())
        return updated

    def _load_sign_in(self):
        try:
            data = _read_user_file_bytes(self.sign_in_path)
            if len(data) <= _MAX_STORAGE_BYTES:
                return _SignInState.model_validate_json(data)
        except (OSError, ValueError):
            pass
        return _SignInState()

    def _save_sign_in(self, state):
        _atomic_replace_bytes(self.sign_in_path, (state.model_dump_json() + "\n").encode())

    @staticmethod
    def _current_sign_in(state, sign_in):
        if state.grant is None:
            return None
        proposal = state.grant.proposal
        approved = sign_in.approved
        if (approved is not None and approved.approved_at is not None and approved.binding == proposal.binding
                and approved.revision <= state.revision
                and approved.approved_at == state.grant.approved_at
                and (proposal.kind == "rotate" or approved.operation_id == proposal.operation_id)):
            return approved
        return None

    @staticmethod
    def _pending_sign_in(sign_in, proposal):
        pending = sign_in.pending
        if (pending is not None and pending.approved_at is None and pending.operation_id == proposal.operation_id
                and pending.binding == proposal.binding and pending.revision == proposal.expected_revision + 1):
            return pending
        return None

    def _receipt(self, state, operation_id):
        receipt = self._status(state, operation_id)
        grant = state.grant
        if (receipt["state"] == "approved" and grant is not None and grant.proposal.kind == "connect"
                and grant.proposal.operation_id == operation_id
                and self._current_sign_in(state, self._load_sign_in()) is not None):
            receipt["sign_in_approved"] = True
        return receipt

    def _status(self, state, operation_id):
        if state.last_operation_id == operation_id:
            outcome = state.last_outcome
        elif state.pending is not None and state.pending.operation_id == operation_id:
            outcome = "pending" if state.pending.expires_at > self.clock() else "expired"
        else:
            outcome = "unknown"
        return {"operation_id": str(operation_id), "state": outcome, "revision": state.revision}

    def status(self, operation_id):
        with self.lock:
            return self._receipt(self._load(), operation_id)

    def revision(self):
        with self.lock:
            return self._load().revision

    def stage(self, proposal: CameraProposal):
        with self.lock:
            state = self._load()
            now = self.clock()
            if state.last_operation_id == proposal.operation_id:
                # A terminal operation can be read back and never performed again.
                if (state.last_pairing_id != proposal.binding.pairing_id or
                        (state.last_outcome == "approved" and state.grant is not None
                         and state.grant.proposal.binding != proposal.binding)):
                    raise CameraPairingConflict("The camera proposal binding changed")
                return self._receipt(state, proposal.operation_id)
            if state.pending is not None and state.pending.operation_id == proposal.operation_id:
                staged_sign_in = self._pending_sign_in(self._load_sign_in(), state.pending) if proposal.kind == "connect" else None
                registration = staged_sign_in.registration if staged_sign_in is not None else None
                if state.pending != proposal.model_copy(update={"sign_in": None}) or registration != proposal.sign_in:
                    raise CameraPairingConflict("This camera proposal has changed")
                return self._status(state, proposal.operation_id)
            if (not now < proposal.expires_at <= now + _MAX_PENDING_SECONDS
                    or not proposal.expires_at < proposal.preview_expires_at <= now + _MAX_PREVIEW_SECONDS):
                raise CameraPairingConflict("This camera proposal is outside its validity window")
            if proposal.kind == "rotate" and state.grant is None:
                # The station can still hold its previous revision after local state loss.
                return {"operation_id": str(proposal.operation_id), "state": "approval_required",
                        "revision": state.revision}
            if (state.revision != proposal.expected_revision or
                    (state.pending is not None and state.pending.expires_at > now)):
                raise CameraPairingConflict("Review the current camera approval")
            if proposal.kind == "connect":
                if state.grant is not None:
                    # Preview expiry still allows renewal. Only explicit removal advances
                    # the revision and makes a different station eligible to connect.
                    owner = state.grant.proposal.binding
                    if (owner.instance_id != proposal.binding.instance_id
                            or owner.pairing_id == proposal.binding.pairing_id):
                        raise CameraPairingConflict("Review the current camera approval")
                    return {"operation_id": str(proposal.operation_id), "state": "station_in_use",
                            "revision": state.revision}
            elif state.grant.proposal.binding != proposal.binding:
                raise CameraPairingConflict("Reapprove this station before replacing the video credential")
            if proposal.sign_in is not None:
                current = self._current_sign_in(state, self._load_sign_in())
                pending_sign_in = _SignInRecord(operation_id=proposal.operation_id, binding=proposal.binding,
                                               registration=proposal.sign_in, revision=proposal.expected_revision + 1)
                self._save_sign_in(_SignInState(pending=pending_sign_in, approved=current))
            state = self._save(state, pending=proposal.model_copy(update={"sign_in": None}))
            return self._status(state, proposal.operation_id)

    @staticmethod
    def _approval_review(state):
        if state.grant is None:
            return None
        proposal = state.grant.proposal
        return CameraApprovalReview(operation_id=proposal.operation_id, binding=proposal.binding,
                                    revision=state.revision)

    def approval_review(self):
        with self.lock:
            return self._approval_review(self._load())

    def remove_approval(self, review: CameraApprovalReview):
        with self.lock:
            state = self._load()
            if self._approval_review(state) != review:
                raise CameraPairingConflict("The reviewed station approval changed")
            if (state.pending and state.pending.binding != review.binding
                    and state.pending.expires_at > self.clock()):
                raise CameraPairingConflict("Review the pending request first")
            return self._finish(state, review.operation_id, "revoked", grant=None,
                                pairing_id=review.binding.pairing_id)

    def pending_consent(self) -> dict | None:
        with self.lock:
            pending = self._load().pending
            if pending is None or pending.kind != "connect" or pending.expires_at <= self.clock():
                return None
            sign_in = self._pending_sign_in(self._load_sign_in(), pending)
            return {
                "operation_id": str(pending.operation_id),
                "comparison": pending.operation_id.hex[:6].upper(),
                "binding": pending.binding.model_dump(mode="json"),
                "expires_at": pending.expires_at,
                **({"sign_in": True} if sign_in is not None else {}),
            }

    def approve(self, operation_id, *, administrator: str, accept: bool, sign_in: bool | None = None):
        with self.lock:
            state = self._load()
            proposal = self._require_pending(state, operation_id, "connect")
            registration = self._pending_sign_in(self._load_sign_in(), proposal)
            if sign_in is not (True if registration is not None else None):
                raise CameraPairingConflict("Review the current camera and station sign-in permissions")
            grant = _CameraGrant(
                proposal=proposal,
                approved_by=administrator, approved_at=int(self.clock()),
            ) if accept else state.grant
            result = self._finish(state, operation_id, "approved" if accept else "declined",
                                  grant=grant, pairing_id=proposal.binding.pairing_id)
            if accept and registration is not None:
                try:
                    confirmed = registration.model_copy(update={"approved_at": grant.approved_at})
                    self._save_sign_in(_SignInState(approved=confirmed))
                except OSError:
                    pass  # The preview remains approved without a station sign-in receipt.
            return result

    def confirm_rotation(self, operation_id):
        with self.lock:
            state = self._load()
            if state.last_operation_id == operation_id:
                return self._status(state, operation_id)
            proposal = self._require_pending(state, operation_id, "rotate")
            if state.grant is None or state.grant.proposal.binding != proposal.binding:
                raise CameraPairingConflict("The station approval changed")
            grant = state.grant.model_copy(update={"proposal": proposal})
            return self._finish(state, operation_id, "approved", grant=grant, pairing_id=proposal.binding.pairing_id)

    def revoke(self, operation_id, *, binding: CameraBinding, expected_revision: int):
        with self.lock:
            state = self._load()
            if state.last_operation_id == operation_id:
                if state.last_pairing_id != binding.pairing_id or state.last_outcome not in {"revoked", "approval_absent"}:
                    raise CameraPairingConflict("The withdrawal does not match the previous operation")
                return self._status(state, operation_id)

            grant = state.grant.proposal if state.grant else None
            pending = state.pending
            for record in (grant, pending):
                if record and (record.binding.instance_id != binding.instance_id or
                               (record.binding.pairing_id == binding.pairing_id and record.binding != binding)):
                    raise CameraPairingConflict("The camera binding changed")
            if expected_revision > state.revision:
                if grant or pending:
                    raise CameraPairingConflict("The station approval changed")
                # A restored or empty store must also fence the missing revision.
                state = state.model_copy(update={"revision": expected_revision})
                return self._finish(state, operation_id, "approval_absent", grant=None, pairing_id=binding.pairing_id)

            owns_grant = grant is not None and grant.binding == binding
            owns_pending = pending is not None and pending.binding == binding
            if not grant and not pending and state.last_pairing_id == binding.pairing_id:
                return self._finish(state, operation_id, "revoked", grant=None, pairing_id=binding.pairing_id)
            if not owns_grant and not owns_pending:
                # A different grant or a newer revision prevents a delayed stage.
                # Preserve the other station's receipt, pending work and revision.
                if grant or state.revision > expected_revision:
                    return {"operation_id": str(operation_id), "state": "approval_absent",
                            "revision": state.revision}
                if pending and pending.expires_at > self.clock():
                    raise CameraPairingConflict("Another station is awaiting approval")
                return self._finish(state, operation_id, "approval_absent", grant=None, pairing_id=binding.pairing_id)
            if pending and not owns_pending and pending.expires_at > self.clock():
                raise CameraPairingConflict("Another station is awaiting approval")
            return self._finish(state, operation_id, "revoked", grant=None if owns_grant else state.grant,
                                pairing_id=binding.pairing_id)

    def _require_pending(self, state, operation_id, kind):
        proposal = state.pending
        if (proposal is None or proposal.operation_id != operation_id or proposal.kind != kind
                or proposal.expires_at <= self.clock() or proposal.expected_revision != state.revision):
            raise CameraPairingConflict("The camera proposal has expired or changed")
        return proposal

    def _finish(self, state, operation_id, outcome, *, grant, pairing_id):
        state = self._save(state, revision=state.revision + 1, pending=None, grant=grant,
                           last_operation_id=operation_id, last_outcome=outcome, last_pairing_id=pairing_id)
        if grant is None:
            try:
                self.sign_in_path.unlink(missing_ok=True)
            except OSError:
                pass  # The committed camera record already disables the registration.
        return self._status(state, operation_id)

    def authenticate(self, bearer: str, *, committed_only=False) -> CameraProposal | None:
        if not _PREVIEW.fullmatch(bearer):
            return None
        digest = hashlib.sha256(bearer.encode("ascii")).hexdigest()
        with self.lock:
            state = self._load()
            now = self.clock()
            if state.grant is None:
                return None
            current = state.grant.proposal
            if current.preview_expires_at > now and hmac.compare_digest(current.verifier, digest):
                return current
            pending = state.pending
            if (not committed_only and pending is not None and pending.kind == "rotate" and pending.expires_at > now
                    and pending.binding == current.binding and hmac.compare_digest(pending.verifier, digest)):
                return pending
            return None

    def media_proposal(self, generation: str) -> CameraProposal | None:
        with self.lock:
            grant = self._load().grant
            if grant is not None:
                proposal = grant.proposal
                if str(proposal.operation_id) == generation and proposal.preview_expires_at > self.clock():
                    return proposal
            return None

    def sign_in_approval(self):
        with self.lock:
            current = self._current_sign_in(self._load(), self._load_sign_in())
            if current is None:
                return None
            return current.binding, current.revision, current.registration
