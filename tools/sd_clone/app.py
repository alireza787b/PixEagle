"""PixEagle SD Clone desktop interface."""

from __future__ import annotations

import json
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from . import imaging

DEFAULT_FOLDER = Path.home() / "Pi-images"
HISTORY = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "pixeagle-sd-clone" / "recent.json"
FORMATS = [("SD card images", ("*.img", "*.img.xz")), ("All files", "*")]


def default_image(folder: Path) -> Path:
    return folder / f"pixeagle-{datetime.now():%Y%m%d-%H%M%S}.img"


def read_history() -> dict[str, str]:
    try:
        saved = json.loads(HISTORY.read_text(encoding="utf-8"))
        return {key: value for key, value in saved.items() if isinstance(value, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def available_path(value: str) -> str:
    return value if value and Path(value).is_file() else ""


def pretty_size(value: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{value:.0f} {unit}"
        value /= 1024
    raise AssertionError("unreachable")


def elapsed_text(seconds: float) -> str:
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


class CloneApp:
    def __init__(self, root: tk.Tk, disks):
        self.root = root
        self.disks = disks
        self.history = read_history()
        raw = available_path(self.history.get("raw", ""))
        packed = available_path(self.history.get("packed", ""))
        latest = available_path(self.history.get("last_image", ""))
        self.default_directory = Path(self.history.get("directory") or DEFAULT_FOLDER)
        if not self.default_directory.is_dir():
            self.default_directory = DEFAULT_FOLDER
        self.capture_path = tk.StringVar(value=str(default_image(self.default_directory)))
        self.compress_input = tk.StringVar(value=raw)
        self.compress_output = tk.StringVar()
        self.supports_shrink = getattr(disks, "supports_shrink", True)
        self.fit_smaller = tk.BooleanVar(value=self.supports_shrink)
        self.use_xz = tk.BooleanVar(value=True)
        self.write_input = tk.StringVar(value=latest or packed or raw)
        self.verify = tk.BooleanVar(value=True)
        self.capacity_text = tk.StringVar()
        self.image_size_hint = None
        self.image_size_error = ""
        self.image_size_pending = False
        self.preview_timer = None
        self.preview_generation = 0
        self.source_var = tk.StringVar()
        self.spare_var = tk.StringVar()
        self.status = tk.StringVar(value="Ready.")
        self.amount = tk.StringVar()
        self.metrics = tk.StringVar()
        self.events: queue.SimpleQueue = queue.SimpleQueue()
        self.cancel = threading.Event()
        self.source_history: set[tuple[int, int]] = set()
        self.cards = {}
        self.spares = {}
        self.busy = False
        self.scan_busy = False
        self.closing = False
        self.started_at = 0.0
        self.phase_started = 0.0
        self.sample_time = 0.0
        self.sample_done = 0
        self.last_byte_time = 0.0
        self.rate = 0.0
        self.phase = ""
        self.current_progress = (0, 0)
        self.operating_card = None
        self.verified_card = None
        self.ready_prepare = False
        self.ready_write = False
        self.forms = {}
        self.inputs = []
        self._layout()
        self._suggest_output()
        self._schedule_image_preview()
        self._refresh()
        self.root.after(125, self._poll)
        self.root.after(2500, self._scan_timer)

    def _layout(self):
        root = self.root
        root.title("PixEagle SD Clone")
        root.minsize(560, 380)
        root.geometry("730x510")
        root.protocol("WM_DELETE_WINDOW", self._close)
        icon = Path(__file__).with_name("logo192.png")
        if not icon.exists():
            icon = Path(__file__).resolve().parents[2] / "dashboard" / "public" / icon.name
        if icon.exists():
            root.iconphoto(True, tk.PhotoImage(file=icon).subsample(6))
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        background = "#f5f7fa"
        border = "#d6dde6"
        family = font.nametofont("TkDefaultFont").actual("family")
        style.configure(".", background=background, foreground="#20374d", bordercolor=border)
        style.configure("Title.TLabel", font=(family, 21, "bold"), foreground="#163450")
        style.configure("Subtitle.TLabel", foreground="#3d566c")
        style.configure("Success.TLabel", foreground="#176b49")
        style.configure("Error.TLabel", foreground="#a62c29")
        style.configure("Action.TButton", padding=(16, 8), background="#1f5a84", foreground="white")
        style.map("Action.TButton",
                  background=[("disabled", "#e3e8ef"), ("active", "#184868")],
                  foreground=[("disabled", "#647486")])
        style.configure("Next.TButton", padding=(12, 8), background="#def2e7", foreground="#176b49")
        style.map("Next.TButton", background=[("active", "#cceadb")])
        style.configure("TNotebook.Tab", padding=(16, 8), background="#e7edf4")
        style.map("TNotebook.Tab", background=[("selected", background)])
        style.configure("Horizontal.TProgressbar", background="#387caf", troughcolor="#e3e8ef")
        style.configure("Success.Horizontal.TProgressbar", background="#21896d")
        style.configure("Error.Horizontal.TProgressbar", background="#a62c29")
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)
        ttk.Label(frame, text="PixEagle SD Clone", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(frame, text="Back up a Raspberry Pi card and restore it to a spare.",
                  style="Subtitle.TLabel").grid(row=1, column=0, sticky="w", pady=(3, 12))
        self.tabs = ttk.Notebook(frame)
        self.tabs.grid(row=2, column=0, sticky="nsew")
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind(event, self._scroll_current_form, add=True)
        root.bind("<FocusIn>", self._reveal_focused_field, add=True)

        _, page, actions = self._page("Create Image", "Read the whole SD card into a bootable disk image.")
        self.source_box = self._card_field(page, 1, "Source card", self.source_var)
        self._file_field(page, 2, "Save image as", self.capture_path, save=True, suffix=".img")
        self.create_button = self._action(actions, "Create image", self._create)
        self.next_prepare = ttk.Button(actions, text="Continue to Prepare", style="Next.TButton",
                                       command=lambda: self.tabs.select(self.compress_page))

        self.compress_page, page, actions = self._page("Prepare Image", "Prepare a smaller copy of your backup.")
        self._file_field(page, 1, "Raw image", self.compress_input)
        self._file_field(page, 2, "Save copy as", self.compress_output, save=True,
                         suffix=lambda: ".img.xz" if self.use_xz.get() else ".img")
        if self.supports_shrink:
            fit = ttk.Checkbutton(page, text="Fit smaller cards with PiShrink (Raspberry Pi images)",
                                  variable=self.fit_smaller)
            fit.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
            self.inputs.append(fit)
        xz = ttk.Checkbutton(page, text="Compress as XZ", variable=self.use_xz)
        xz.grid(row=6, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.inputs.append(xz)
        self.compress_button = self._action(actions, "Prepare image", self._compress)
        self.next_write = ttk.Button(actions, text="Continue to Write", style="Next.TButton",
                                     command=lambda: self.tabs.select(self.write_page))

        self.write_page, page, actions = self._page("Write Image", "Restore your backup to a spare SD card.")
        self._file_field(page, 1, "Image to write", self.write_input)
        self.spare_box = self._card_field(page, 2, "Spare card", self.spare_var)
        self.capacity_label = ttk.Label(page, textvariable=self.capacity_text, wraplength=565,
                                       style="Subtitle.TLabel")
        self.capacity_label.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        toggle = ttk.Checkbutton(page, text="Verify after writing (recommended)", variable=self.verify)
        toggle.grid(row=6, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.inputs.append(toggle)
        self.write_button = self._action(actions, "Write to spare", self._write)
        self.fit_button = (
            ttk.Button(actions, text="Prepare smaller copy", command=self._prepare_smaller_copy)
            if self.supports_shrink else None
        )
        self.eject_button = ttk.Button(actions, text="Eject card", style="Next.TButton", command=self._eject)

        footer = ttk.Frame(frame, padding=(0, 12, 0, 0))
        footer.grid(row=3, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        self.status_label = ttk.Label(footer, textvariable=self.status, wraplength=500)
        self.status_label.grid(row=0, column=0, sticky="ew")
        self.stop = ttk.Button(footer, text="Cancel", command=self._cancel, state="disabled")
        self.stop.grid(row=0, column=1, sticky="e", padx=(8, 0))
        self.bar = ttk.Progressbar(footer, maximum=100)
        self.bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 8))
        metrics = ttk.Frame(footer)
        metrics.grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Label(metrics, textvariable=self.metrics, style="Subtitle.TLabel").pack(side="left")
        ttk.Label(metrics, textvariable=self.amount, style="Subtitle.TLabel").pack(side="right")
        footer.bind("<Configure>", lambda event: self.status_label.configure(
            wraplength=max(240, event.width - self.stop.winfo_reqwidth() - 12)))
        for var in (self.source_var, self.capture_path, self.compress_input, self.compress_output):
            var.trace_add("write", lambda *_: self._update_buttons())
        for var in (self.compress_input, self.fit_smaller, self.use_xz):
            var.trace_add("write", lambda *_: self._suggest_output())
        self.spare_var.trace_add("write", lambda *_: self._update_buttons())
        self.write_input.trace_add("write", lambda *_: self._schedule_image_preview())
        self._update_buttons()

    def _page(self, title, text):
        tab = ttk.Frame(self.tabs)
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        self.tabs.add(tab, text=title)
        viewport = tk.Canvas(tab, highlightthickness=0, borderwidth=0, background="#f5f7fa")
        viewport.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(tab, orient="vertical", command=viewport.yview)
        viewport.configure(yscrollcommand=scroll.set)
        page = ttk.Frame(viewport, padding=(16, 12))
        page.columnconfigure(0, weight=1)
        form_window = viewport.create_window(0, 0, anchor="nw", window=page)

        def sync_layout(_):
            width = max(1, viewport.winfo_width())
            viewport.itemconfigure(form_window, width=width)
            for label in page.winfo_children():
                if isinstance(label, ttk.Label) and label.cget("wraplength"):
                    label.configure(wraplength=max(220, width - 34))
            if page.winfo_reqheight() > viewport.winfo_height():
                scroll.grid(row=0, column=1, sticky="ns")
            else:
                scroll.grid_remove()
                viewport.yview_moveto(0)
            viewport.configure(scrollregion=viewport.bbox(form_window))

        viewport.bind("<Configure>", sync_layout)
        page.bind("<Configure>", sync_layout)
        self.forms[str(tab)] = (viewport, page)
        ttk.Label(page, text=text, wraplength=560).grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 9))
        actions = ttk.Frame(tab, padding=(16, 8, 16, 12))
        actions.grid(row=1, column=0, columnspan=2, sticky="ew")
        return tab, page, actions

    def _scroll_current_form(self, event):
        current = self.forms.get(self.tabs.select())
        if not current:
            return
        viewport, form = current
        if not str(event.widget).startswith(str(form)) or isinstance(event.widget, ttk.Combobox):
            return
        if form.winfo_reqheight() > viewport.winfo_height():
            amount = -1 if event.num == 4 or (event.num != 5 and event.delta > 0) else 1
            viewport.yview_scroll(amount, "units")
            return "break"

    def _reveal_focused_field(self, event):
        current = self.forms.get(self.tabs.select())
        if not current:
            return
        viewport, form = current
        if not str(event.widget).startswith(str(form)):
            return
        top = event.widget.winfo_rooty() - form.winfo_rooty()
        bottom = top + event.widget.winfo_height()
        visible_top = viewport.canvasy(0)
        if top < visible_top:
            viewport.yview_moveto(top / form.winfo_height())
        elif bottom > visible_top + viewport.winfo_height():
            viewport.yview_moveto((bottom - viewport.winfo_height()) / form.winfo_height())

    def _card_field(self, page, row, text, value):
        ttk.Label(page, text=text).grid(row=row * 2 - 1, column=0, sticky="w", pady=(4, 2))
        combo = ttk.Combobox(page, textvariable=value, state="readonly")
        combo.grid(row=row * 2, column=0, sticky="ew")
        refresh = ttk.Button(page, text="Refresh", command=self._refresh)
        refresh.grid(row=row * 2, column=1, padx=(8, 0))
        self.inputs.append(refresh)
        return combo

    def _file_field(self, page, row, label, var, *, save=False, suffix=".img"):
        ttk.Label(page, text=label).grid(row=row * 2 - 1, column=0, sticky="w", pady=(4, 2))
        field = ttk.Entry(page, textvariable=var)
        field.grid(row=row * 2, column=0, sticky="ew")

        def browse():
            current = Path(var.get() or self.default_directory)
            directory = current if current.is_dir() else current.parent
            if not directory.is_dir():
                directory = Path.home()
            params = dict(parent=self.root, initialdir=directory, filetypes=FORMATS)
            if save:
                choice = filedialog.asksaveasfilename(
                    **params, initialfile=current.name if var.get() else "",
                    defaultextension=suffix() if callable(suffix) else suffix,
                )
            else:
                choice = filedialog.askopenfilename(**params)
            if choice:
                var.set(choice)

        button = ttk.Button(page, text="Browse", command=browse)
        button.grid(row=row * 2, column=1, padx=(8, 0))
        self.inputs.extend((field, button))

    def _action(self, actions, text, command):
        button = ttk.Button(actions, text=text, command=command, style="Action.TButton")
        button.pack(side="left")
        return button

    def _update_buttons(self):
        spare = self.spares.get(self.spare_var.get())
        image = self.image_size_hint
        shortfall = max(0, image - spare.size) if image is not None and spare is not None else 0
        error = self.image_size_error
        if shortfall:
            error = (f"Spare is {pretty_size(shortfall)} too small. "
                     f"Use a card with at least {image:,} bytes or a resized image.")
        if error:
            note = error
        elif self.image_size_pending:
            note = "Checking image size..."
        elif image is not None:
            note = f"Image needs {image / 1024**3:.3f} GiB"
            if spare is not None:
                note += f"  |  Spare has {spare.size / 1024**3:.3f} GiB"
        else:
            note = "The image size is checked before writing."
        self.capacity_text.set(note)
        self.capacity_label.configure(style="Error.TLabel" if error else "Subtitle.TLabel")
        can_eject = spare is not None and spare.identity == self.verified_card
        for button, visible in (
            (self.next_prepare, self.ready_prepare),
            (self.next_write, self.ready_write),
            (self.eject_button, can_eject),
            (self.fit_button, shortfall and not can_eject),
        ):
            if button is None:
                continue
            if visible and not self.busy:
                if not button.winfo_manager():
                    button.pack(side="right", padx=(8, 0))
            else:
                button.pack_forget()
        for button, ready in (
            (self.create_button, self.source_var.get() in self.cards and self.capture_path.get().strip()),
            (self.compress_button, self.compress_input.get().strip() and self.compress_output.get().strip()
             and ((self.supports_shrink and self.fit_smaller.get()) or self.use_xz.get())),
            (self.write_button, spare is not None and self.write_input.get().strip()
             and not self.image_size_pending and not error),
        ):
            button.configure(state="normal" if ready and not self.busy else "disabled")

    def _schedule_image_preview(self):
        if self.preview_timer is not None:
            self.root.after_cancel(self.preview_timer)
            self.preview_timer = None
        self.preview_generation += 1
        self.image_size_hint = None
        self.image_size_error = ""
        self.image_size_pending = bool(self.write_input.get().strip())
        if self.image_size_pending:
            self.preview_timer = self.root.after(200, self._start_image_preview)
        self._update_buttons()

    def _start_image_preview(self):
        self.preview_timer = None
        path = self._path(self.write_input)
        generation = self.preview_generation
        threading.Thread(target=self._inspect_image, args=(generation, path), daemon=True).start()

    def _inspect_image(self, generation, path):
        try:
            info = self.disks.image_size_hint(path)
            self.events.put(("image_preview", (generation, info, "")))
        except (OSError, ValueError, imaging.ImageError) as exc:
            self.events.put(("image_preview", (generation, None, str(exc))))

    def _refresh(self):
        if not self.busy and not self.scan_busy:
            self.scan_busy = True
            threading.Thread(target=self._discover, daemon=True).start()

    def _discover(self):
        try:
            self.events.put(("cards", self.disks.cards()))
        except Exception as exc:
            self.events.put(("scan_error", str(exc)))

    def _scan_timer(self):
        self._refresh()
        self.root.after(2500, self._scan_timer)

    def _set_cards(self, cards, *, error=False):
        old_source = self.cards.get(self.source_var.get())
        old_spare = self.spares.get(self.spare_var.get())
        self.cards = {card.title: card for card in cards}
        self.spares = {card.title: card for card in cards if not card.read_only and card.identity not in self.source_history}
        for box, choices, var, previous, placeholder in (
            (self.source_box, self.cards, self.source_var, old_source, "Insert the original SD card"),
            (self.spare_box, self.spares, self.spare_var, old_spare, "Remove the original and insert a spare"),
        ):
            box.configure(values=list(choices))
            if previous is not None and choices.get(previous.title) == previous:
                var.set(previous.title)
            elif len(choices) == 1:
                var.set(next(iter(choices)))
            else:
                var.set("Select a card" if choices else ("Card scan unavailable" if error else placeholder))
        self._update_buttons()

    @staticmethod
    def _path(value: tk.StringVar) -> Path:
        return Path(value.get().strip()).expanduser().absolute()

    def _suggest_output(self):
        raw = self.compress_input.get().strip()
        fit = self.supports_shrink and self.fit_smaller.get()
        if raw and (fit or self.use_xz.get()):
            path = Path(raw)
            name = f"{path.stem}-shrunk.img" if fit else path.name
            if self.use_xz.get():
                name += ".xz"
            self.compress_output.set(str(path.with_name(name)))
        else:
            self.compress_output.set("")

    def _prepare_smaller_copy(self):
        if self.write_input.get().lower().endswith(".img"):
            self.compress_input.set(self.write_input.get())
        self.fit_smaller.set(True)
        self.tabs.select(self.compress_page)

    def _create(self):
        card = self.cards.get(self.source_var.get())
        if card is None:
            return
        path = self._path(self.capture_path)
        self._start("create", path, lambda progress, cancel: self._capture(card, path, progress, cancel), card)

    def _capture(self, card, path, progress, cancel):
        if path.parent == DEFAULT_FOLDER:
            DEFAULT_FOLDER.mkdir(parents=True, exist_ok=True, mode=0o700)
        return imaging.create(self.disks, card, path, progress, cancel)

    def _compress(self):
        src, out = self._path(self.compress_input), self._path(self.compress_output)
        fit_smaller = self.supports_shrink and self.fit_smaller.get()
        use_xz = self.use_xz.get()

        def operation(progress, cancel):
            if fit_smaller:
                return imaging.shrink(self.disks, src, out, progress, cancel, use_xz=use_xz)
            return imaging.compress(src, out, progress, cancel)

        self._start("prepare", out, operation)

    def _write(self):
        card = self.spares.get(self.spare_var.get())
        if card is None:
            return
        path, verify = self._path(self.write_input), self.verify.get()
        if not messagebox.askyesno(
            "Erase this spare card?", f"{card.title}\n\nWrite {path.name} to this card?\n"
            "All existing contents on this card will be erased.", parent=self.root, default="no", icon="warning",
        ):
            return
        self.verified_card = None
        fn = lambda progress, cancel: imaging.restore(self.disks, card, path, verify, progress, cancel)
        self._start("verified" if verify else "written", path, fn, card)

    def _eject(self):
        card = self.spares.get(self.spare_var.get())
        if card is None or card.identity != self.verified_card:
            return

        def operation(progress, cancel):
            imaging.check_cancel(cancel)
            progress("Ejecting card", 0, 0)
            self.disks.eject(card)

        self._start("eject", None, operation, card)

    def _feedback(self, message, tone=""):
        self.status.set(message)
        prefix = f"{tone}." if tone else ""
        self.status_label.configure(style=prefix + "TLabel")
        self.bar.configure(style=prefix + "Horizontal.TProgressbar")

    def _start(self, kind, path, operation, card=None):
        if self.busy:
            return
        self.busy = True
        self.operating_card = card
        self.cancel.clear()
        self.started_at = time.monotonic()
        self.phase = ""
        self.amount.set("")
        self.metrics.set("")
        self.sample_time = self.started_at
        self.sample_done = 0
        self.rate = 0.0
        self.current_progress = (0, 0)
        self._feedback("Preparing...")
        self.bar.configure(value=0, mode="indeterminate")
        self.bar.start(14)
        self._lock_inputs()
        threading.Thread(target=self._run, args=(kind, path, operation), daemon=True).start()

    def _run(self, kind, path, operation):
        last_event = 0.0
        last_phase = ""

        def report(phase, done, total):
            nonlocal last_event, last_phase
            now = time.monotonic()
            if phase != last_phase or done == total or now - last_event >= 0.25:
                self.events.put(("progress", (phase, done, total)))
                last_event, last_phase = now, phase

        try:
            info = operation(report, self.cancel)
            self.events.put(("complete", (kind, path, info)))
        except Exception as exc:
            if isinstance(exc, EOFError):
                exc = imaging.ImageError("The compressed archive ends early.")
            self.events.put(("failure", (kind, str(exc) or type(exc).__name__)))

    def _lock_inputs(self):
        for widget in self.inputs:
            widget.configure(state="disabled" if self.busy else "normal")
        for combo in (self.source_box, self.spare_box):
            combo.configure(state="disabled" if self.busy else "readonly")
        self.stop.configure(state="normal" if self.busy else "disabled")
        self._update_buttons()

    def _unlock(self):
        self.bar.stop()
        self.busy = False
        self._lock_inputs()
        self._refresh()

    def _complete(self, kind, path, info):
        self.bar.configure(mode="determinate", value=100)
        self.amount.set(pretty_size(info.size) if info else "")
        self.metrics.set(f"{elapsed_text(time.monotonic() - self.started_at)} elapsed" if info else "")
        if kind == "create":
            card = self.operating_card
            self.source_history.add(card.identity)
            self._set_cards(list(self.cards.values()))
            self.compress_input.set(str(path))
            self.write_input.set(str(path))
            self.capture_path.set(str(default_image(path.parent)))
            self._remember("raw", path)
            self.ready_prepare = True
            self._feedback("Image saved and checked.", "Success")
        elif kind == "prepare":
            self.write_input.set(str(path))
            self._remember("packed", path)
            self.ready_write = True
            self._feedback("Prepared copy verified.", "Success")
        elif kind == "verified":
            self._remember("written", path)
            self.verified_card = self.operating_card.identity
            self._feedback("Write verified. The spare is ready to eject.", "Success")
        elif kind == "eject":
            self.verified_card = None
            self._feedback("Safe to remove the card.", "Success")
        else:
            self._remember("written", path)
            self._feedback("Write complete. Readback verification was skipped.")
        self._unlock()

    def _remember(self, key, path):
        self.history[key] = str(path)
        self.history["last_image"] = str(path)
        if key in {"raw", "packed"}:
            self.history["directory"] = str(path.parent)
        try:
            HISTORY.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            pending = HISTORY.with_suffix(".tmp")
            with pending.open("w", encoding="utf-8") as file:
                json.dump(self.history, file, indent=2)
            pending.replace(HISTORY)
        except OSError:
            pass  # Image success is independent of preferences.

    def _show_progress(self, phase, done, total):
        now = time.monotonic()
        if phase != self.phase:
            self.phase, self.phase_started = phase, now
            self.sample_time = self.last_byte_time = now
            self.sample_done = 0
            self.rate = 0.0
            self.bar.stop()
            self.bar.configure(mode="determinate" if total else "indeterminate", value=0)
            if not total:
                self.bar.start(14)
        if done > self.current_progress[0] or done == 0:
            self.last_byte_time = now
        self.current_progress = (done, total)
        if total:
            self.bar.configure(value=min(100, 100 * done / total))
        if not self.cancel.is_set():
            self.status.set(phase + "...")

    def _show_time(self):
        now = time.monotonic()
        done, total = self.current_progress
        interval = now - self.sample_time
        if interval < 1:
            return
        instant_rate = max(0, done - self.sample_done) / interval
        self.rate = (
            self.rate + (instant_rate - self.rate) * (1 - math.exp(-interval / 5))
            if self.rate else instant_rate
        )
        self.sample_time, self.sample_done = now, done
        fields = [f"{elapsed_text(now - self.started_at)} elapsed"]
        self.amount.set(f"{pretty_size(done)} / {pretty_size(total)}" if total else "")
        if (total and 0 < done < total and self.rate > 0
                and now - self.phase_started >= 3 and now - self.last_byte_time < 5):
            seconds = (total - done) / self.rate
            unit = (
                f"{max(1, round(seconds / 60))} min" if seconds >= 60
                else f"{max(5, round(seconds / 5) * 5)} sec"
            )
            fields.extend((f"{pretty_size(self.rate)}/s", f"About {unit} left in step"))
        self.metrics.set("  |  ".join(fields))

    def _poll(self):
        while not self.events.empty():
            event, value = self.events.get_nowait()
            if event in {"cards", "scan_error"}:
                self.scan_busy = False
                if not self.busy:
                    self._set_cards(value if event == "cards" else [], error=event == "scan_error")
                    if event == "scan_error":
                        self._feedback(f"Could not scan cards. {value}", "Error")
            elif event == "progress":
                self._show_progress(*value)
            elif event == "complete":
                self._complete(*value)
            elif event == "image_preview":
                generation, size, error = value
                if generation == self.preview_generation:
                    self.image_size_hint = size
                    self.image_size_error = error
                    self.image_size_pending = False
                    self._update_buttons()
            else:
                kind, detail = value
                self._unlock()
                self.bar.configure(mode="determinate", value=0)
                self.amount.set("")
                self.metrics.set("")
                retry_needed = kind in {"verified", "written", "eject"}
                self._feedback(detail, "Error" if retry_needed or not self.cancel.is_set() else "")
        if self.busy:
            self._show_time()
        elif self.closing:
            self.root.destroy()
            return
        self.root.after(125, self._poll)

    def _cancel(self):
        self.cancel.set()
        self.status.set("Canceling at the next safe point...")
        self.stop.configure(state="disabled")

    def _close(self):
        if not self.busy:
            self.root.destroy()
        elif messagebox.askyesno("Cancel and close?", "Wait for the operation to stop before removing the card.",
                                 parent=self.root, default="no"):
            self.closing = True
            self._cancel()


def main():
    if sys.platform == "win32":
        from .backend_disks import WindowsDisks
        disks = WindowsDisks()
    elif sys.platform == "darwin":
        from .backend_disks import MacOSDisks
        disks = MacOSDisks()
    else:
        from .linux_disks import LinuxDisks
        disks = LinuxDisks()

    root = tk.Tk()
    CloneApp(root, disks)
    root.mainloop()
