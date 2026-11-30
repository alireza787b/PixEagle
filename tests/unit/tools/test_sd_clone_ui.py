"""Check action placement in a compact native window."""

from threading import Event
import time
from types import SimpleNamespace

import pytest


def test_write_actions_stay_visible_with_wrapped_feedback(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from tools.sd_clone import app, imaging

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Desktop display unavailable: {exc}")

    errors = []
    root.report_callback_exception = lambda _kind, error, _trace: errors.append(error)
    root.overrideredirect(True)
    monkeypatch.setattr(app, "HISTORY", tmp_path / "history.json")
    source = tmp_path / "image.img"
    source.write_bytes(b"x" * 8192)
    spare = SimpleNamespace(title="Spare SD card", identity=(0, 1), read_only=False, size=4096)
    reported = Event()

    class Disks:
        def cards(self):
            return [spare]

        def image_size_hint(self, path):
            return path.stat().st_size

        def eject(self, card):
            assert card is spare
            reported.set()

    def wait_until(predicate):
        deadline = time.monotonic() + 5
        while not predicate():
            root.update()
            assert time.monotonic() < deadline, window.status.get()
            time.sleep(0.01)

    try:
        window = app.CloneApp(root, Disks())
        assert window.fit_smaller.get() and window.use_xz.get()
        root.geometry("560x380+10000+10000")
        window.tabs.select(window.write_page)
        window.write_input.set(str(source))
        wait_until(lambda: not window.image_size_pending and window.fit_button.winfo_ismapped())
        window._feedback("Your reader stopped responding. Try another USB port and write the image again. "
                         "The image will be checked before the write starts.", "Error")
        root.update()
        assert window.write_button.winfo_rooty() + window.write_button.winfo_height() < window.status_label.winfo_rooty()
        assert window.fit_button.winfo_rooty() + window.fit_button.winfo_height() < window.status_label.winfo_rooty()

        window.fit_button.invoke()
        assert window.tabs.select() == str(window.compress_page)
        window.use_xz.set(False)
        assert window.compress_output.get().endswith("-shrunk.img")
        window.fit_smaller.set(False)
        assert window.compress_button.instate(["disabled"])

        window.tabs.select(window.write_page)
        window.operating_card = spare
        window._complete("verified", source, imaging.ImageInfo(4096, ""))
        root.update()
        assert window.eject_button.winfo_ismapped()
        assert window.eject_button.winfo_rooty() + window.eject_button.winfo_height() < window.status_label.winfo_rooty()
        assert str(window.status_label.cget("style")) == "Success.TLabel"
        window.eject_button.invoke()
        wait_until(lambda: reported.is_set() and not window.busy)
        assert window.status.get() == "Safe to remove the card."
        assert not window.eject_button.winfo_ismapped()
        assert not errors
    finally:
        root.destroy()
