"""Native CustomTkinter launcher; the simulator itself stays in the browser."""
from __future__ import annotations

import argparse
import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import cast

import customtkinter as ctk  # type: ignore[reportMissingImports]
import launcher as core

BG = "#14171A"
PANEL = "#1D2227"
LINE = "#343B42"
INK = "#F2F5F7"
MUTED = "#A7B1BA"
ACCENT = "#B6E64B"
COLORS = {"PASS": ACCENT, "MISSING": "#FBBF24", "BLOCKED": "#F87171",
          "WARN": "#FBBF24", "INFO": MUTED}
LABELS = {"windows": "Operating system", "uv": "Package manager", "python": "Python and dependencies",
          "llvm": "Scientific engine / LLVM", "frontend": "Production interface", "node": "Node.js",
          "pnpm": "Frontend package manager", "build tools": "Build tools",
          "basemap": "Offline basemap", "gpu": "GPU acceleration"}


class Launcher(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Baghdad Network Simulator")
        self.geometry("870x760")
        self.minsize(720, 620)
        self.configure(fg_color=BG)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        self.events = queue.Queue()
        self.checks = []
        self.busy = False
        self.owned = None
        self.running = False
        self.server_port = None
        self.logs_path = None
        self.log_handle = None
        self.status = ctk.StringVar(value="Preparing environment check")
        self.port = ctk.StringVar(value=os.environ.get("BNS_STUDIO_PORT", "8600"))
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.poll)
        self.after(150, self.recheck)

    def _build(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=28, pady=(24, 10), sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(header, text="BNS  /  ATLAS", font=("Segoe UI", 13, "bold"),
                     text_color=ACCENT).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(header, text="Local launcher", text_color=MUTED,
                     font=("Segoe UI", 12)).grid(row=0, column=1, sticky="e")
        ctk.CTkLabel(header, text="Ready to simulate.", text_color=INK,
                     font=("Segoe UI", 33, "bold")).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ctk.CTkLabel(header, text="Check your system, prepare missing requirements, and open the web studio.",
                     text_color=MUTED, font=("Segoe UI", 14), anchor="w",
                     wraplength=650, justify="left").grid(row=2, column=0, columnspan=2, sticky="ew")
        settings = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=12)
        settings.grid(row=1, column=0, padx=28, pady=8, sticky="ew")
        settings.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(settings, text="Project", text_color=MUTED).grid(row=0, column=0, padx=14, pady=12)
        ctk.CTkLabel(settings, text=str(core.ROOT), text_color=INK, anchor="w",
                     wraplength=440, justify="left").grid(row=0, column=1, sticky="ew", padx=8)
        ctk.CTkLabel(settings, text="Port", text_color=MUTED).grid(row=0, column=2, padx=(10, 5))
        self.port_entry = ctk.CTkEntry(settings, textvariable=self.port, width=80)
        self.port_entry.grid(row=0, column=3, padx=(0, 14))
        statusbar = ctk.CTkFrame(self, fg_color="transparent")
        statusbar.grid(row=2, column=0, padx=30, pady=(6, 3), sticky="ew")
        statusbar.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(statusbar, textvariable=self.status, text_color=INK,
                     font=("Segoe UI", 15, "bold"), anchor="w").grid(row=0, column=0, sticky="ew")
        self.progress = ctk.CTkProgressBar(statusbar, mode="indeterminate", progress_color=ACCENT, height=5)
        self.progress.grid(row=1, column=0, sticky="ew", pady=7)
        self.progress.set(0)
        self.progress.grid_remove()
        self.tabs = ctk.CTkTabview(self, fg_color=PANEL, segmented_button_selected_color="#414A33",
                                  segmented_button_selected_hover_color="#4D583B", corner_radius=12)
        self.tabs.grid(row=3, column=0, padx=28, pady=4, sticky="nsew")
        self.tabs.add("System requirements")
        self.tabs.add("Activity log")
        system = self.tabs.tab("System requirements")
        system.grid_columnconfigure(0, weight=1)
        system.grid_rowconfigure(0, weight=1)
        self.rows = ctk.CTkScrollableFrame(system, fg_color="transparent")
        self.rows.grid(row=0, column=0, sticky="nsew")
        self.rows.grid_columnconfigure(0, weight=1)
        activity = self.tabs.tab("Activity log")
        activity.grid_columnconfigure(0, weight=1)
        activity.grid_rowconfigure(0, weight=1)
        self.log = ctk.CTkTextbox(activity, fg_color="#171B1F", text_color=INK,
                                  font=("Consolas", 12), wrap="word", state="disabled")
        self.log.grid(row=0, column=0, sticky="nsew")
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=4, column=0, padx=28, pady=(14, 22), sticky="ew")
        actions.grid_columnconfigure(0, weight=1)
        self.primary = ctk.CTkButton(actions, text="Checking...", command=self.primary_action,
                                     fg_color=ACCENT, hover_color="#9ACB36", text_color=BG,
                                     font=("Segoe UI", 15, "bold"), height=43, state="disabled")
        self.primary.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        self.refresh = ctk.CTkButton(actions, text="Recheck", command=self.recheck, fg_color=PANEL,
                                     hover_color=LINE, height=36)
        self.refresh.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.diagnostics = ctk.CTkButton(actions, text="Diagnostics", command=self.diagnose,
                                         fg_color=PANEL, hover_color=LINE, height=36)
        self.diagnostics.grid(row=1, column=1, sticky="ew", padx=4)
        self.stop_button = ctk.CTkButton(actions, text="Stop server", command=self.stop_server,
                                         fg_color=PANEL, hover_color=LINE, height=36, state="disabled")
        self.stop_button.grid(row=1, column=2, sticky="ew", padx=(8, 0))

    def append_log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def draw_checks(self):
        for child in self.rows.winfo_children():
            child.destroy()
        for i, check in enumerate(self.checks):
            row = ctk.CTkFrame(self.rows, fg_color="#23292E", corner_radius=8)
            row.grid(row=i, column=0, padx=3, pady=3, sticky="ew")
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(row, text=LABELS.get(check.key, check.key), text_color=INK,
                         font=("Segoe UI", 13, "bold"), anchor="w").grid(row=0, column=0, padx=12, pady=(7, 0),
                                                                         sticky="ew")
            ctk.CTkLabel(row, text=check.status, text_color=COLORS.get(check.status, MUTED),
                         font=("Segoe UI", 12, "bold")).grid(row=0, column=1, padx=12, pady=(7, 0))
            ctk.CTkLabel(row, text=check.detail, text_color=MUTED, font=("Segoe UI", 12),
                         justify="left", wraplength=500, anchor="w").grid(
                             row=1, column=0, columnspan=2, padx=12, pady=(0, 7), sticky="ew")

    def update_buttons(self):
        pending = core.pending(self.checks)
        blocked = any(check.status == "BLOCKED" for check in pending)
        if self.busy:
            label, enabled = "Working...", False
        elif self.running:
            label, enabled = "Open web studio", True
        elif not self.checks or blocked:
            label, enabled = "Recheck required", False
        elif pending:
            label, enabled = "Install missing requirements", True
        else:
            label, enabled = "Start application", True
        self.primary.configure(text=label, state="normal" if enabled else "disabled")
        self.refresh.configure(state="disabled" if self.busy else "normal")
        self.diagnostics.configure(state="normal" if not self.busy and core.PYTHON.is_file() else "disabled")
        self.port_entry.configure(state="disabled" if self.busy or self.running else "normal")
        self.stop_button.configure(state="normal" if not self.busy and self.owned is not None
                                   and self.owned.poll() is None and self.running else "disabled")

    def start_work(self, label, task, *, show_log=False):
        if self.busy:
            return
        self.busy = True
        self.status.set(label)
        self.progress.grid()
        self.progress.start()
        self.update_buttons()
        if show_log:
            self.tabs.set("Activity log")

        def work():
            output = cast(ContextVar[Callable[[str], None]], core.OUTPUT)
            token = output.set(lambda line: self.events.put(("log", line)))
            try:
                task()
            except Exception as exc:
                self.events.put(("error", str(exc)))
            finally:
                output.reset(token)
                self.events.put(("done", None))

        threading.Thread(target=work, daemon=True).start()

    def selected_port(self):
        port = int(self.port.get())
        if not 1024 <= port <= 65535:
            raise ValueError("Choose a port from 1024 to 65535.")
        return port

    def inspect(self, port):
        checks = core.inspect_environment()
        state = core.port_state(port)
        self.events.put(("checked", (checks, state == 10, port)))
        return checks, state

    def recheck(self):
        try:
            port = self.selected_port()
        except ValueError as exc:
            messagebox.showerror("Invalid port", str(exc), parent=self)
            return
        self.start_work("Checking system requirements...", lambda: self.inspect(port))

    def primary_action(self):
        if self.busy:
            return
        if self.running:
            webbrowser.open(f"http://127.0.0.1:{self.server_port}/")
            return
        try:
            port = self.selected_port()
        except ValueError as exc:
            messagebox.showerror("Invalid port", str(exc), parent=self)
            return
        missing = core.pending(self.checks)
        if any(check.status == "BLOCKED" for check in missing):
            return
        if missing:
            plan = "\n".join(f"• {LABELS.get(c.key, c.key)}: {c.detail}" for c in missing)
            if not messagebox.askyesno("Install missing requirements",
                                       plan + "\n\nInstallation may download software and require administrator "
                                       "approval. "
                                       "Stop other Studio instances and workers first. Continue?", parent=self):
                self.status.set("Installation declined — nothing installed")
                return
        approved = {c.key for c in missing}

        def task():
            # Recheck before applying anything. A changed plan requires new consent.
            checks, state = self.inspect(port)
            needs = core.pending(checks)
            if state == 10:
                if needs:
                    raise core.LaunchError("Studio is running; stop it before repairs.")
                self.events.put(("open", port))
                return
            if state == 2:
                raise core.LaunchError(f"Port {port} is occupied. Choose another port.")
            if any(c.status == "BLOCKED" or c.key not in approved for c in needs):
                raise core.LaunchError("Requirements changed. Review the new list before continuing.")
            if needs:
                self.events.put(("status", "Installing approved requirements..."))
                core.repair(checks)
                self.events.put(("status", "Rechecking after installation..."))
                checks, state = self.inspect(port)
                if core.pending(checks):
                    raise core.LaunchError("Requirements remain incomplete. Application not started.")
            self.events.put(("status", "Starting local server..."))
            self.start_server(port)

        self.start_work("Verifying readiness...", task, show_log=bool(missing))

    def start_server(self, port):
        state = core.port_state(port)
        if state == 10:
            self.events.put(("open", port))
            return
        if state != 0:
            raise core.LaunchError("Cannot verify that the selected port is free.")
        log_dir = core.ROOT / "outputs" / "launcher"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / f"server-{datetime.now():%Y%m%d-%H%M%S-%f}.log"
        with log_path.open("w", encoding="utf-8") as handle:
            process = subprocess.Popen([str(core.PYTHON), "scripts/launcher_server.py",
                                        "--port", str(port), "--no-browser"],
                                       cwd=core.ROOT, env=core.env(), stdin=subprocess.PIPE,
                                       stdout=handle, stderr=subprocess.STDOUT, text=True,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.events.put(("owned", (process, log_path, port)))
        self.events.put(("log", f"Server log: {log_path}"))
        for _ in range(120):
            if process.poll() is not None:
                raise core.LaunchError(f"Server exited with code {process.returncode}. See {log_path}")
            if core.port_state(port) == 10:
                self.events.put(("open", port))
                return
            time.sleep(0.5)
        raise core.LaunchError(f"Server readiness not confirmed. Check its log: {log_path}")

    def diagnose(self):
        if not core.PYTHON.is_file():
            return
        def task():
            code = core.python_command("scripts/doctor.py", "--save", "--quick")
            self.events.put(("status", "Diagnostics completed" if code == 0 else "Diagnostics reported failures"))
        self.start_work("Running diagnostics...", task, show_log=True)

    def stop_server(self):
        process = self.owned
        if not process or process.poll() is not None or not self.running:
            return
        if not messagebox.askyesno("Stop server", "Request graceful shutdown? Existing simulation workers retain "
                                   "their normal recovery behavior.", parent=self):
            return

        def task():
            if process.stdin is None:
                raise core.LaunchError("No control channel is available.")
            process.stdin.write("STOP\n")
            process.stdin.flush()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired as exc:
                raise core.LaunchError("The server has not stopped. No force termination was performed.") from exc
            self.events.put(("stopped", None))

        self.start_work("Stopping local server...", task)

    def poll(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.append_log(value)
            elif kind == "status":
                self.status.set(value)
            elif kind == "checked":
                self.checks, self.running, port = value
                self.server_port = port if self.running else None
                self.draw_checks()
                missing = core.pending(self.checks)
                self.status.set("Studio already running" if self.running else
                                f"{len(missing)} requirements need attention" if missing else "System ready")
            elif kind == "owned":
                self.owned, self.logs_path, self.server_port = value
            elif kind == "open":
                self.running, self.server_port = True, value
                self.status.set(f"Studio running · 127.0.0.1:{value}")
                webbrowser.open(f"http://127.0.0.1:{value}/")
            elif kind == "stopped":
                self.running, self.owned, self.server_port = False, None, None
                self.status.set("Server stopped")
            elif kind == "error":
                self.append_log("ERROR: " + value)
                self.status.set("Action failed — see activity log")
                messagebox.showerror("Launcher", value, parent=self)
            elif kind == "done":
                self.busy = False
                self.progress.configure(mode="indeterminate")
                self.progress.set(0)
                self.progress.stop()
                self.progress.grid_remove()
            self.update_buttons()
        if self.owned is not None and self.owned.poll() is not None and not self.busy:
            self.running, self.owned, self.server_port = False, None, None
            self.status.set("Server process ended")
            self.update_buttons()
        self.after(100, self.poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("Operation in progress", "Finish the current operation before closing.", parent=self)
            return
        if self.running and not messagebox.askyesno("Close launcher", "Leave the local server running and close "
                                                     "this launcher? Use Stop server first if you want to stop it.",
                                                     parent=self):
            return
        self.destroy()


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--project", type=Path, help="project root for source/bundle testing")
    values = args.parse_args()
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("green")
    if getattr(sys, "frozen", False) and os.name == "nt":
        # PyInstaller alters the Windows DLL lookup path. External uv/Node/Python
        # must load their own libraries, not the GUI bundle's DLLs.
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        root = core.project_root(values.project or core.ROOT)
    except ValueError:
        picker = ctk.CTk()
        picker.withdraw()
        chosen = filedialog.askdirectory(title="Select the extracted simulator project", parent=picker)
        if not chosen:
            picker.destroy()
            return 1
        try:
            root = core.project_root(Path(chosen))
        except ValueError as exc:
            messagebox.showerror("Project not found", str(exc), parent=picker)
            picker.destroy()
            return 1
        picker.destroy()
    core.configure_root(root)
    app = Launcher()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
