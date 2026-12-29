"""Process identity shared by observation contracts and published media."""

import hashlib
import os
from pathlib import Path
import uuid

from classes.aircraft_role import camera_instance_id, camera_only

RUNTIME_ID = str(uuid.uuid4())
_configured_instance = camera_instance_id() if camera_only() else os.environ.get("PIXEAGLE_INSTANCE_ID", "").strip()
INSTANCE_ID = _configured_instance or hashlib.sha256(
    str(Path(__file__).resolve().parents[2]).encode("utf-8")
).hexdigest()
INSTANCE_ID_SOURCE = "configured" if _configured_instance else "local_path"
