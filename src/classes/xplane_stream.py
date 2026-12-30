"""Input contract for the optional X-Plane Stream lab profile."""

from ipaddress import IPv4Address, IPv4Network
import re


def valid_playback_url(url: object, *, loopback_only: bool) -> bool:
    """Accept the plugin's literal IPv4 RTSP links, never userinfo or options."""
    if not isinstance(url, str):
        return False
    match = re.fullmatch(r"rtsp://([0-9.]+):([1-9][0-9]{0,4})/[A-Za-z0-9_-]{1,64}", url)
    if not match or int(match[2]) > 65535:
        return False
    try:
        host = IPv4Address(match[1])
    except ValueError:
        return False
    if str(host) != match[1]:
        return False
    if match[1] == "127.0.0.1":
        return True
    return not loopback_only and any(
        host in IPv4Network(network)
        for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    )


def check_local_lab(config: dict) -> None:
    """Reject field configurations. Never rewrite their endpoints to pass setup."""
    required = {
        "Streaming": {
            "API_AUTH_MODE": "browser_session",
            "API_EXPOSURE_MODE": "local_only",
            "HTTP_STREAM_HOST": "127.0.0.1",
            "ENABLE_STREAMING": True,
            "ALLOW_UNAUTHENTICATED_MEDIA_STREAMING": False,
        },
        "GStreamer": {"ENABLE_GSTREAMER_STREAM": False},
        "GimbalTracker": {"ENABLED": False, "CONTROL_ENABLED": False},
        "PX4": {
            "EXTERNAL_MAVSDK_SERVER": True,
            "MAVSDK_SERVER_ADDRESS": "127.0.0.1",
            "SYSTEM_ADDRESS": "udpin://127.0.0.1:14540",
        },
        "MAVLink": {"MAVLINK_HOST": "127.0.0.1"},
    }
    for section, fields in required.items():
        values = config.get(section)
        for key, expected in fields.items():
            value = values.get(key) if isinstance(values, dict) else None
            matches = value is expected if isinstance(expected, bool) else value == expected
            if not matches:
                raise ValueError(f"Check {section}.{key} in a separate authenticated local browser lab.")
    user_file = config["Streaming"].get("API_SESSION_USER_FILE")
    if not isinstance(user_file, str) or not user_file.strip():
        raise ValueError("Set up the authenticated local browser lab before selecting X-Plane Stream.")
