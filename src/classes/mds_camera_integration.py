"""Use the verified camera installation and existing browser profile for pairing."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, UUID4

from classes.aircraft_role import _mds_installation, camera_instance_id, mds_installed
from classes.api_exposure_policy import is_loopback_host
from classes.mds_camera_pairing import CameraApprovalReview, CameraBinding, CameraPairingStore, CameraProposal, _Record
from classes.runtime_identity import INSTANCE_ID, RUNTIME_ID


PREVIEW_CAPABILITY = "camera.preview.v1"


class CameraApprovalRequest(_Record):
    operation_id: UUID4
    accept: bool = Field(strict=True)
    sign_in: bool | None = Field(default=None, strict=True)


class CameraRemovalRequest(_Record):
    remove: CameraApprovalReview


CameraConsentRequest = CameraApprovalRequest | CameraRemovalRequest


class CameraConsentPreview(_Record):
    operation_id: UUID4
    comparison: str
    binding: CameraBinding
    expires_at: int
    sign_in: Literal[True] | None = None


class CameraConsentStatus(_Record):
    pending: CameraConsentPreview | None
    approved: CameraApprovalReview | None = None


class CameraConsentDecision(_Record):
    operation_id: UUID4
    state: Literal["approved", "declined", "revoked"]
    revision: int


class CameraPreviewContext(_Record):
    instance_id: UUID4
    runtime_id: UUID4
    capability: Literal["camera.preview.v1"] = PREVIEW_CAPABILITY


class CameraJpegVideo(_Record):
    stream_id: str = Field(strict=True, min_length=1, max_length=128)
    stream_epoch: str = Field(strict=True, min_length=1, max_length=128)
    source_epoch: str = Field(strict=True, min_length=1, max_length=128)


class CameraJpegClientConfig(_Record):
    capability: Literal["camera.jpeg.v1"] = "camera.jpeg.v1"
    instance_id: UUID4
    runtime_id: UUID4
    video: CameraJpegVideo
    rtc_codecs: list[Literal["vp8", "h264"]] | None = Field(default=None, min_length=1, max_length=2)
    source_kind: Literal["recording"] | None = None


def jpeg_video_identity(publisher, *, prefer_osd):
    """Project the source identity from the same atomic publisher snapshot."""
    snapshot = publisher.video_context(prefer_osd=prefer_osd)
    return CameraJpegVideo(**{field: snapshot.get(field) for field in CameraJpegVideo.model_fields})


def jpeg_client_config(publisher, *, prefer_osd, rtc_codecs=None, source_kind=None):
    return CameraJpegClientConfig(instance_id=INSTANCE_ID, runtime_id=RUNTIME_ID,
                                  video=jpeg_video_identity(publisher, prefer_osd=prefer_osd), rtc_codecs=rtc_codecs,
                                  source_kind=source_kind)


class CameraIntegration:
    def __init__(self, origin: str, store: CameraPairingStore):
        self.origin = origin
        self.authority = urlsplit(origin).netloc
        self.store = store

    @classmethod
    def from_runtime(cls, controller, exposure, auth):
        if (getattr(controller, "camera_only", False) is not True or not auth.browser_sessions_enabled
                or not auth.session_cookie_secure or auth.allow_unauthenticated_media_streaming
                or auth.user_store is None or not is_loopback_host(exposure.bind_host)
                or len(exposure.cors_allowed_origins) != 1):
            return None
        if camera_instance_id() != INSTANCE_ID or not mds_installed():
            return None
        origin = exposure.cors_allowed_origins[0]
        authority = urlsplit(origin).netloc
        if not origin.startswith("https://") or exposure.allowed_hosts != (authority,):
            return None
        return cls(origin, CameraPairingStore(Path(auth.user_store.path).with_name("mds-camera-pairing.json")))

    def _installed(self):
        instance = camera_instance_id()
        if instance is None or instance != INSTANCE_ID:
            raise ValueError("Camera-only installation identity is unavailable")
        installed = _mds_installation()
        if installed is None:
            raise ValueError("Local MDS enrollment is unavailable")
        return instance, installed

    def _require_binding(self, binding):
        instance, installed = self._installed()
        if (
            str(binding.instance_id), str(binding.node_uuid), binding.hw_id, binding.runtime_mode, binding.camera_origin
        ) != (instance, installed["node_uuid"], installed["hw_id"], installed["runtime_mode"], self.origin):
            raise ValueError("The camera proposal belongs to another installation")

    def require_local_approval(self, review: CameraApprovalReview):
        # A re-enrolled node may have a different UUID. Only the original
        # camera installation can remove its saved grant through local review.
        if camera_instance_id() != INSTANCE_ID or str(review.binding.instance_id) != INSTANCE_ID:
            raise ValueError("This approval belongs to a different camera installation")

    def require_current_consent(self, pending):
        self._require_binding(CameraBinding.model_validate(pending["binding"]))

    def local_request(self, request: Mapping) -> dict:
        """Only the verified companion transport supplies these operation records."""
        if type(request.get("version")) is not int or request["version"] != 1:
            raise ValueError("Unsupported camera pairing protocol")
        operation = request.get("operation")
        if operation == "describe" and set(request) == {"version", "operation"}:
            instance, _ = self._installed()
            return {"instance_id": instance, "camera_origin": self.origin, "revision": self.store.revision()}
        if operation == "stage" and set(request) == {"version", "operation", "proposal"}:
            proposal = CameraProposal.model_validate(request["proposal"])
            self._require_binding(proposal.binding)
            return self.store.stage(proposal)
        if operation in {"receipt", "confirm"} and set(request) == {"version", "operation", "operation_id"}:
            self._installed()
            operation_id = UUID(request["operation_id"])
            if operation == "receipt":
                return self.store.status(operation_id)
            return self.store.confirm_rotation(operation_id)
        if operation == "revoke" and set(request) == {
            "version", "operation", "operation_id", "binding", "expected_revision",
        }:
            binding = CameraBinding.model_validate(request["binding"])
            self._require_binding(binding)
            if type(request["expected_revision"]) is not int or request["expected_revision"] < 0:
                raise ValueError("Invalid camera approval revision")
            return self.store.revoke(UUID(request["operation_id"]), binding=binding,
                                     expected_revision=request["expected_revision"])
        raise ValueError("Unsupported camera pairing operation")

    def authenticate(self, bearer: str, host: str | None, *, committed_only=False) -> CameraProposal | None:
        if host != self.authority:
            return None
        try:
            proposal = self.store.authenticate(bearer, committed_only=committed_only)
            if proposal is not None:
                self._require_binding(proposal.binding)
            return proposal
        except (OSError, ValueError):
            return None

    def media_generation_is_active(self, generation: str, station: str) -> bool:
        try:
            proposal = self.store.media_proposal(generation)
            if proposal is None or str(proposal.binding.station_id) != station:
                return False
            self._require_binding(proposal.binding)
            return True
        except (OSError, ValueError):
            return False

    def sign_in_approval(self):
        try:
            approval = self.store.sign_in_approval()
            if approval is not None:
                self._require_binding(approval[0])
            return approval
        except (OSError, ValueError):
            return None
