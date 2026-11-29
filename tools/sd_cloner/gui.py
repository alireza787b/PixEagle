from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from tools.sd_cloner import backends, core


class ClonerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.backend = backends.get_backend()
        self.devices: list[core.Device] = []
        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.plans: dict[str, core.Plan] = {}
        self.buttons: list[ttk.Button] = []
        self.running = False

        self.verify_image = tk.StringVar()
        self.backup_output = tk.StringVar(value=str(Path.home() / "Pi-images"))
        self.backup_device = tk.StringVar()
        self.backup_confirm = tk.StringVar()
        self.restore_image = tk.StringVar()
        self.restore_device = tk.StringVar()
        self.restore_confirm = tk.StringVar()

        self._build()
        self.refresh_devices()
        self.refresh_audit()
        self.root.after(120, self._poll_messages)

    def _button(self, parent: tk.Widget, text: str, command, column: int = 0, row: int = 0) -> ttk.Button:
        button = ttk.Button(parent, text=text, command=command)
        button.grid(column=column, row=row, sticky="w", padx=6, pady=4)
        self.buttons.append(button)
        return button

    def _entry_row(
        self,
        parent: tk.Widget,
        label: str,
        variable: tk.StringVar,
        row: int,
        browse,
    ) -> None:
        ttk.Label(parent, text=label).grid(column=0, row=row, sticky="w", padx=8, pady=4)
        ttk.Entry(parent, textvariable=variable, width=76).grid(
            column=1, row=row, sticky="ew", padx=8, pady=4
        )
        ttk.Button(parent, text="Browse", command=browse).grid(column=2, row=row, sticky="w", pady=4)

    def _log_panel(self, parent: tk.Widget) -> tk.Text:
        frame = ttk.Frame(parent)
        text = tk.Text(frame, height=12, wrap="word")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        return text

    def _build(self) -> None:
        ttk.Label(
            self.root,
            text=(
                "Auxiliary Raspberry Pi SD cloner — separate from PixEagle core. "
                "Destructive disk tool: refuse system/internal disks and type the exact confirmation."
            ),
            foreground="#8a1f1f",
            wraplength=960,
            justify="left",
        ).pack(fill="x", padx=10, pady=8)

        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        inventory = ttk.Frame(notebook)
        notebook.add(inventory, text="Cards")
        controls = ttk.Frame(inventory)
        controls.pack(fill="x", padx=8, pady=6)
        self._button(controls, "Refresh cards", self.refresh_devices)
        self.device_tree = ttk.Treeview(
            inventory,
            columns=("id", "name", "size", "status"),
            show="headings",
            height=10,
        )
        for column, heading, width in (
            ("id", "Device", 180),
            ("name", "Model", 300),
            ("size", "Size", 100),
            ("status", "Status", 420),
        ):
            self.device_tree.heading(column, text=heading)
            self.device_tree.column(column, width=width, anchor="w")
        self.device_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        self.log_cards = self._log_panel(inventory)

        verify = ttk.Frame(notebook)
        notebook.add(verify, text="Verify")
        verify_controls = ttk.Frame(verify)
        verify_controls.pack(fill="x", padx=8, pady=6)
        self._entry_row(
            verify_controls,
            "Image with .sha256 sidecar",
            self.verify_image,
            0,
            lambda: self._browse_file(self.verify_image),
        )
        self._button(verify_controls, "Verify image", self.verify_clicked, column=1, row=1)
        self.log_verify = self._log_panel(verify)

        backup = ttk.Frame(notebook)
        notebook.add(backup, text="Back up card")
        backup_controls = ttk.Frame(backup)
        backup_controls.pack(fill="x", padx=8, pady=6)
        ttk.Label(backup_controls, text="Source card").grid(column=0, row=0, sticky="w", padx=8, pady=4)
        ttk.Combobox(backup_controls, textvariable=self.backup_device, state="readonly", width=70).grid(
            column=1, row=0, sticky="ew", padx=8, pady=4
        )
        self._entry_row(
            backup_controls,
            "Output folder",
            self.backup_output,
            1,
            lambda: self._browse_folder(self.backup_output),
        )
        ttk.Label(backup_controls, text="Type confirmation").grid(column=0, row=2, sticky="w", padx=8, pady=4)
        ttk.Entry(backup_controls, textvariable=self.backup_confirm, width=76).grid(
            column=1, row=2, sticky="ew", padx=8, pady=4
        )
        self._button(backup_controls, "Plan backup", self.plan_backup_clicked, column=1, row=3)
        self._button(backup_controls, "Run backup", self.run_backup_clicked, column=2, row=3)
        self.log_backup = self._log_panel(backup)

        restore = ttk.Frame(notebook)
        notebook.add(restore, text="Restore card")
        restore_controls = ttk.Frame(restore)
        restore_controls.pack(fill="x", padx=8, pady=6)
        self._entry_row(
            restore_controls,
            "Verified image",
            self.restore_image,
            0,
            lambda: self._browse_file(self.restore_image),
        )
        ttk.Label(restore_controls, text="Destination card").grid(column=0, row=1, sticky="w", padx=8, pady=4)
        ttk.Combobox(restore_controls, textvariable=self.restore_device, state="readonly", width=70).grid(
            column=1, row=1, sticky="ew", padx=8, pady=4
        )
        ttk.Label(restore_controls, text="Type confirmation").grid(column=0, row=2, sticky="w", padx=8, pady=4)
        ttk.Entry(restore_controls, textvariable=self.restore_confirm, width=76).grid(
            column=1, row=2, sticky="ew", padx=8, pady=4
        )
        self._button(restore_controls, "Plan restore", self.plan_restore_clicked, column=1, row=3)
        self._button(restore_controls, "Run restore", self.run_restore_clicked, column=2, row=3)
        self.log_restore = self._log_panel(restore)

        audit = ttk.Frame(notebook)
        notebook.add(audit, text="Audit")
        audit_controls = ttk.Frame(audit)
        audit_controls.pack(fill="x", padx=8, pady=6)
        self._button(audit_controls, "Refresh audit log", self.refresh_audit)
        self.audit_text = tk.Text(audit, height=20, wrap="none")
        self.audit_text.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        ttk.Label(
            self.root,
            text=f"Backend: {self.backend.name} | Audit: {core.AUDIT_PATH}",
            foreground="#4b5563",
        ).pack(fill="x", padx=10, pady=6)

    def _set_busy(self, busy: bool) -> None:
        state = tk.DISABLED if busy else tk.NORMAL
        for button in self.buttons:
            button.configure(state=state)

    def _write(self, target: str, message: object) -> None:
        widgets = {
            "cards": self.log_cards,
            "verify": self.log_verify,
            "backup": self.log_backup,
            "restore": self.log_restore,
        }
        widget = widgets.get(target)
        if widget is not None:
            widget.insert("end", f"{message}\n")
            widget.see("end")

    def _poll_messages(self) -> None:
        while True:
            try:
                target, message = self.messages.get_nowait()
            except queue.Empty:
                break
            if target == "done":
                self.running = False
                self._set_busy(False)
            elif target == "devices":
                devices = list(message)
                self.devices = devices
                labels = [f"{device.id} — {device.name}" for device in devices]
                self.device_tree.delete(*self.device_tree.get_children())
                for device in devices:
                    self.device_tree.insert(
                        "",
                        "end",
                        values=(device.id, device.name, device.display_size, core.device_status(device)),
                    )
                for combo in (self.backup_device, self.restore_device):
                    combo["values"] = labels
                    if labels:
                        combo.current(0)
            else:
                self._write(target, message)
        self.root.after(120, self._poll_messages)

    def _start(self, key: str, function, *args) -> None:
        if self.running:
            return
        self.running = True
        self._set_busy(True)

        def worker() -> None:
            try:
                function(*args)
            except Exception as exc:
                self.messages.put((key, f"Stopped: {exc}"))
                core.audit(key, None, None, "error", str(exc))
            finally:
                self.messages.put(("done", ""))

        threading.Thread(target=worker, daemon=True).start()

    def _progress(self, key: str):
        def report(message: str, done: int, total: int) -> None:
            self.messages.put(
                (key, f"{message}: {core.format_size(done)} / {core.format_size(total)}")
            )

        return report

    @staticmethod
    def _device_line(device: core.Device, writing: bool = False) -> str:
        return (
            f"{device.id}  {device.name}  {device.display_size}  "
            f"{device.details}  {core.device_status(device, writing=writing)}"
        )

    def _selected_device(self, selection: tk.StringVar, writing: bool = False) -> core.Device:
        value = selection.get()
        if not value:
            raise ValueError("Select a card from the refreshed inventory.")
        identifier = value.split(" — ", 1)[0]
        device = next((item for item in self.devices if item.id == identifier), None)
        if device is None:
            raise ValueError("Card selection changed. Refresh the inventory.")
        core.safe_device(device, writing=writing)
        return device

    @staticmethod
    def _browse_file(variable: tk.StringVar) -> None:
        selected = filedialog.askopenfilename(
            title="Select Raspberry Pi image",
            filetypes=(
                ("Raspberry Pi images", "*.img *.img.xz *.img.gz"),
                ("All files", "*.*"),
            ),
        )
        if selected:
            variable.set(selected)

    @staticmethod
    def _browse_folder(variable: tk.StringVar) -> None:
        selected = filedialog.askdirectory(title="Select output folder")
        if selected:
            variable.set(selected)

    def refresh_devices(self) -> None:
        self._start("cards", self._refresh_devices_task)

    def _refresh_devices_task(self) -> None:
        missing = backends.check_tool_dependencies()
        if missing:
            raise ValueError("Missing host tools: " + ", ".join(missing))
        devices = self.backend.list_devices()
        self.messages.put(("devices", devices))
        self.messages.put(("cards", f"Backend {self.backend.name}: {len(devices)} whole disk(s) found"))
        for device in devices:
            self.messages.put(("cards", self._device_line(device)))
        self.messages.put(("cards", "Read-only inventory complete; no card was changed."))

    def verify_clicked(self) -> None:
        image = self.verify_image.get().strip()
        if not image:
            messagebox.showerror("Missing image", "Select a .img, .img.xz or .img.gz file with its sidecar.")
            return
        self._start("verify", self._verify_task, image)

    def _verify_task(self, image: str) -> None:
        report = core.image_report(image)
        self.messages.put(("verify", f"File SHA-256: {report['file_sha256']}"))
        self.messages.put(("verify", f"Restored size: {core.format_size(int(report['restored_size']))}"))
        self.messages.put(("verify", f"Restored SHA-256: {report['restored_sha256']}"))
        self.messages.put(("verify", "Checksum and decompression integrity passed; no card was written."))
        core.audit("verify", None, image, "ok")

    def plan_backup_clicked(self) -> None:
        try:
            device = self._selected_device(self.backup_device)
        except ValueError as exc:
            messagebox.showerror("Invalid source", str(exc))
            return
        output = self.backup_output.get().strip()
        if not output:
            messagebox.showerror("Missing output", "Select an existing output folder.")
            return
        self._start("backup", self._plan_backup_task, device, output)

    def _plan_backup_task(self, device: core.Device, output: str) -> None:
        plan = core.plan_backup(device, output)
        self.plans["backup"] = plan
        self.messages.put(("backup", f"Plan: private backup of {device.id} to {plan.destination}"))
        for step in plan.steps:
            self.messages.put(("backup", f"  - {step}"))
        self.messages.put(("backup", f"Type {plan.confirmation} to allow the operation."))

    def run_backup_clicked(self) -> None:
        plan = self.plans.get("backup")
        if plan is None:
            messagebox.showerror("No plan", "Create and review a backup plan first.")
            return
        typed = self.backup_confirm.get()
        try:
            core.require_confirmation(plan.confirmation, typed)
        except ValueError as exc:
            messagebox.showerror("Confirmation required", str(exc))
            return
        self._start("backup", self._backup_task, plan, typed)

    def _backup_task(self, plan: core.Plan, typed: str) -> None:
        core.require_confirmation(plan.confirmation, typed)
        assert plan.destination is not None
        current = self.backend.recheck(plan.device)
        target = self.backend.backup(current, plan.destination, self._progress("backup"))
        core.audit("backup", current, None, "verified", str(target))
        self.messages.put(("backup", f"Backup complete: {target}"))
        self.messages.put(("backup", "The source card was not modified."))

    def plan_restore_clicked(self) -> None:
        image = self.restore_image.get().strip()
        if not image:
            messagebox.showerror("Missing image", "Select a verified image first.")
            return
        try:
            device = self._selected_device(self.restore_device, writing=True)
        except ValueError as exc:
            messagebox.showerror("Invalid destination", str(exc))
            return
        self._start("restore", self._plan_restore_task, image, device)

    def _plan_restore_task(self, image: str, device: core.Device) -> None:
        plan = core.plan_restore(image, device)
        self.plans["restore"] = plan
        self.messages.put(("restore", f"Plan: restore {plan.image} to {device.id}"))
        self.messages.put(("restore", f"Verified restored size: {core.format_size(int(plan.expected_size or 0))}"))
        for step in plan.steps:
            self.messages.put(("restore", f"  - {step}"))
        self.messages.put(("restore", f"Type {plan.confirmation} to erase and write the card."))

    def run_restore_clicked(self) -> None:
        plan = self.plans.get("restore")
        if plan is None:
            messagebox.showerror("No plan", "Create and review a restore plan first.")
            return
        typed = self.restore_confirm.get()
        try:
            core.require_confirmation(plan.confirmation, typed)
        except ValueError as exc:
            messagebox.showerror("Confirmation required", str(exc))
            return
        self._start("restore", self._restore_task, plan, typed)

    def _restore_task(self, plan: core.Plan, typed: str) -> None:
        core.require_confirmation(plan.confirmation, typed)
        assert plan.image is not None
        core.recheck_image(plan.image, plan.expected_size, plan.expected_hash)
        current = self.backend.recheck(plan.device, writing=True)
        self.backend.restore(current, plan.image, {
            "expected_size": plan.expected_size,
            "expected_hash": plan.expected_hash,
        }, self._progress("restore"))
        core.audit("restore", current, plan.image, "verified")
        self.messages.put(("restore", "Restore and read-back verification passed."))
        self.messages.put(("restore", "Eject the reader before booting the cloned card."))

    def refresh_audit(self) -> None:
        lines = core.read_audit(120)
        self.audit_text.delete("1.0", "end")
        self.audit_text.insert("1.0", "\n".join(lines) if lines else "No audit entries yet.")


def main() -> int:
    try:
        root = tk.Tk()
        root.title("PixEagle SD Cloner (auxiliary tool)")
        root.geometry("1040x780")
        ClonerApp(root)
        root.mainloop()
    except tk.TclError as exc:
        print(f"Cannot start the graphical cloner: {exc}", file=sys.stderr)
        return 1
    return 0
