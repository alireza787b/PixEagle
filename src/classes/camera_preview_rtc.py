"""Bound the receive-only camera preview signaling before it reaches GStreamer."""

import ipaddress
import json
import re

from classes.streaming_presentation_feedback import VideoPresentationFeedback


_DIRECTIONS = {"a=recvonly", "a=sendonly", "a=sendrecv", "a=inactive"}
_TRANSPORT = "UDP/TLS/RTP/SAVPF"
_MAX_OFFER_BYTES = 16_384
_CHALLENGE = re.compile(r"[0-9a-f]{32}")
_BASELINE_PROFILE = re.compile(r"42[4567cdef][0-9a-f][0-9a-f]{2}", re.I)


def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate signaling member")
    return result


def _reject_constant(_):
    raise ValueError("Non-finite signaling value")


async def receive_preview_signaling(websocket, *, offer):
    message = await websocket.receive()
    if message["type"] == "websocket.disconnect":
        return None
    raw = message.get("text")
    if not isinstance(raw, str) or not raw.isascii() or len(raw) > (_MAX_OFFER_BYTES + 2_048 if offer else 1_024):
        raise ValueError("Invalid camera signaling message")
    data = json.loads(raw, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)
    expected_type = "offer" if offer else "frame-challenge"
    if (type(data) is not dict or set(data) != {"type", "provider", "payload"}
            or data["type"] != expected_type or data["provider"] != "gstreamer" or type(data["payload"]) is not dict):
        raise ValueError("Invalid camera signaling message")
    payload = data["payload"]
    if offer:
        if set(payload) != {"type", "sdp"} or payload["type"] != "offer":
            raise ValueError("Invalid camera offer")
        return payload["sdp"], preview_sdp_codec(payload["sdp"], offer=True)
    if (set(payload) - {"token", "presentation"} or not isinstance(payload.get("token"), str)
            or not _CHALLENGE.fullmatch(payload["token"])):
        raise ValueError("Invalid frame challenge")
    if "presentation" in payload:
        VideoPresentationFeedback.model_validate(payload["presentation"])
    return payload


def _sdp_lines(sdp):
    if not isinstance(sdp, str) or not sdp.isascii() or len(sdp) > _MAX_OFFER_BYTES:
        raise ValueError("Invalid camera SDP")
    normalized = sdp.replace("\r\n", "\n")
    if any(ord(char) < 32 and char != "\n" or ord(char) > 126 for char in normalized):
        raise ValueError("Invalid camera SDP")
    return normalized.rstrip("\n").split("\n")


def preview_sdp_codec(sdp, *, offer):
    """Require one candidate-free video track with one qualified encoding."""
    lines = _sdp_lines(sdp)
    media = [line.split() for line in lines if line.startswith("m=")]
    direction = "a=recvonly" if offer else "a=sendonly"
    if (lines[0] != "v=0" or "a=rtcp-mux" not in lines or len(media) != 1
            or len(media[0]) != 4 or media[0][:3] != ["m=video", "9", _TRANSPORT]
            or [line for line in lines if line in _DIRECTIONS] != [direction]
            or lines.index(direction) < next(index for index, line in enumerate(lines) if line.startswith("m="))):
        raise ValueError("Invalid camera media section")
    if any(line.lower().startswith(("a=candidate:", "a=end-of-candidates", "a=remote-candidates:",
                            "a=ice-lite", "a=crypto:", "a=key-mgmt:", "k=")) for line in lines):
        raise ValueError("Unexpected camera transport address or settings")
    if any(line.lower().startswith("c=") and line not in {"c=IN IP4 0.0.0.0", "c=IN IP6 ::"} for line in lines):
        raise ValueError("Unexpected camera transport address")
    if any(line.lower().startswith("a=rtcp:") and line not in {
        "a=rtcp:9 IN IP4 0.0.0.0", "a=rtcp:9 IN IP6 ::",
    } for line in lines):
        raise ValueError("Unexpected camera RTCP address")
    payload = media[0][3]
    if not payload.isdecimal() or not 96 <= int(payload) <= 127 or str(int(payload)) != payload:
        raise ValueError("Invalid video payload type")
    codec_lines = [line for line in lines if line.startswith("a=rtpmap:")]
    if len(codec_lines) != 1:
        raise ValueError("Multiple video payload types")
    format_lines = [line for line in lines if line.startswith("a=fmtp:")]
    if codec_lines[0] == f"a=rtpmap:{payload} VP8/90000" and not format_lines:
        return "vp8"
    if codec_lines[0] != f"a=rtpmap:{payload} H264/90000" or len(format_lines) != 1:
        raise ValueError("Invalid video encoding")
    prefix = f"a=fmtp:{payload} "
    parameters = format_lines[0].removeprefix(prefix).split(";")
    if not format_lines[0].startswith(prefix) or any(parameter.count("=") != 1 for parameter in parameters):
        raise ValueError("Invalid H.264 format")
    fields = _unique_pairs([parameter.split("=") for parameter in parameters])
    if (fields.get("packetization-mode") != "1" or not _BASELINE_PROFILE.fullmatch(fields.get("profile-level-id", ""))
            or fields.get("level-asymmetry-allowed", "0") not in {"0", "1"}
            or set(fields) - {"packetization-mode", "profile-level-id", "level-asymmetry-allowed"}):
        raise ValueError("Invalid H.264 format")
    return "h264"


def preview_host_candidate(payload):
    """Candidates go toward the station only; it checks the enrolled address."""
    candidate = payload.get("candidate")
    if (not isinstance(candidate, str) or len(candidate) > 512 or not candidate.isascii()
            or any(ord(char) < 32 for char in candidate) or type(payload.get("sdpMLineIndex")) is not int
            or payload["sdpMLineIndex"] != 0):
        return False
    fields = candidate.split()
    if (len(fields) < 8 or not re.fullmatch(r"candidate:[0-9a-zA-Z+/]{1,32}", fields[0])
            or fields[1] != "1" or fields[2].upper() != "UDP" or fields[6:8] != ["typ", "host"]
            or not fields[3].isdecimal() or not 0 < int(fields[3]) < 2**32
            or not fields[5].isdecimal() or not 0 < int(fields[5]) <= 65_535):
        return False
    try:
        address = ipaddress.ip_address(fields[4])
    except ValueError:
        return False
    return not (address.is_unspecified or address.is_multicast or "%" in fields[4])
