"""Versioned PiShrink source shared by the terminal tool and desktop app."""

import hashlib
import os
from pathlib import Path
import tempfile
import urllib.request

PISHRINK_COMMIT = "5f358d03eed4b7334657ee93867826a2b42f112a"
PISHRINK_SHA256 = "71026f0c02ac099e588a3eb8f70760c1b680aa8ea3acde61a0141fbaeb68c777"
PISHRINK_URL = f"https://raw.githubusercontent.com/Drewsif/PiShrink/{PISHRINK_COMMIT}/pishrink.sh"


def verified_script(content: bytes) -> bytes:
    if hashlib.sha256(content).hexdigest() != PISHRINK_SHA256:
        raise ValueError("PiShrink checksum mismatch. Nothing was executed.")
    return content


def pishrink_tool() -> Path:
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "pixeagle" / "sd-tools"
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    tool = cache / f"pishrink-{PISHRINK_COMMIT}.sh"
    if tool.exists():
        try:
            verified_script(tool.read_bytes())
        except ValueError as exc:
            raise ValueError(f"Cached PiShrink checksum differs. Inspect {tool}.") from exc
    else:
        with urllib.request.urlopen(PISHRINK_URL, timeout=30) as response:
            content = verified_script(response.read(256 * 1024))
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as pending:
            path = Path(pending.name)
            try:
                pending.write(content)
                pending.close()
                path.replace(tool)
            finally:
                path.unlink(missing_ok=True)
    return tool
