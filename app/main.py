import os
import sys
import threading
import queue
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from backup_core import (
    BackupProfile,
    load_profiles,
    save_profiles,
    find_seven_zip,
    normalize_sources,
    run_backup,
)


APP_TITLE = "FastBackup"
APP_SUBTITLE = "Simple, fast backups for Windows"
DEFAULT_PROFILE_NAME = "My Backup"


def resource_path(*parts: str) -> Path:
    """Resolve resource paths for both source runs and PyInstaller builds."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base).joinpath(*parts)
    return Path(__file__).resolve().parent.joinpath(*parts)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1040x760")
        self.minsize(920, 680)
        self.configure(bg="#F3F6FB")

        self.profiles = load_profiles()
        self.current_profile_name = tk.StringVar(value=DEFAULT_PROFILE_NAME)
        self.archive_format = tk.StringVar(value="7z")
        self.compression_level = tk.StringVar(value="fast")
        self.use_seven_zip = tk.BooleanVar(value=True)
        self.destination_dir = tk.StringVar(value=str(Path.home() / "Backups"))
        self.status_text = tk.StringVar(value="Ready to back up your files.")
        self.progress_value = tk.IntVar(value=0)
        self.progress_max = tk.IntVar(value=100)
        self.sources_count_var = tk.StringVar(value="0 items selected")

        self._log_queue = queue.Queue()
        self._progress_queue = queue.Queue()
        self._worker = None
        self._cancel_requested = False
        self._busy = False

        self._set_window_icon()
        self._setup_style()
        self._build_ui()
        self._load_profile_into_ui(DEFAULT_PROFILE_NAME)
        self._refresh_profile_list()
        self._poll_queues()
        self._update_7z_status()

    def _set_window_icon(self):
        # Best-effort icon setup (works in source and packaged app)
        try:
            ico = resource_path("assets", "fastbackup.ico")
            png = resource_path("assets", "icon_256.png")
            if ico.exists():
                self.iconbitmap(default=str(ico))
            if png.exists():
                self._icon_img = tk.PhotoImage(file=str(png))
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _setup_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        self.colors = {
            "bg": "#F3F6FB",
            "card": "#FFFFFF",
            "card_alt": "#F8FAFC",
            "text": "#1F2937",
            "muted": "#64748B",
            "accent": "#2563EB",
            "accent_dark": "#1D4ED8",
            "border": "#D9E2F2",
            "success": "#166534",
        }

        style.configure(".", font=("Segoe UI", 10))
        style.configure("App.TFrame", background=self.colors["bg"])
        style.configure("Card.TFrame", background=self.colors["card"])
        style.configure("CardAlt.TFrame", background=self.colors["card_alt"])
        style.configure("TLabel", background=self.colors["card"], foreground=self.colors["text"])
        style.configure("App.TLabel", background=self.colors["bg"], foreground=self.colors["text"])
        style.configure("Muted.TLabel", background=self.colors["card"], foreground=self.colors["muted"])
        style.configure("Title.TLabel", background=self.colors["bg"], foreground=self.colors["text"], font=("Segoe UI Semibold", 20))
        style.configure("Subtitle.TLabel", background=self.colors["bg"], foreground=self.colors["muted"], font=("Segoe UI", 10))
        style.configure("Section.TLabelframe", background=self.colors["card"], bordercolor=self.colors["border"], relief="solid", borderwidth=1)
        style.configure("Section.TLabelframe.Label", background=self.colors["card"], foreground=self.colors["text"], font=("Segoe UI Semibold", 10))
        style.configure("TButton", padding=(10, 6))
        style.configure("Accent.TButton", padding=(14, 8), font=("Segoe UI Semibold", 10))
        style.map("Accent.TButton",
                  background=[("!disabled", self.colors["accent"]), ("active", self.colors["accent_dark"]), ("disabled", "#93B4F8")],
                  foreground=[("!disabled", "white"), ("disabled", "white")])
        style.configure("TCheckbutton", background=self.colors["card"])
        style.configure("TRadiobutton", background=self.colors["card"])
        style.configure("Horizontal.TProgressbar", troughcolor="#E5EDF8", background=self.colors["accent"])

    def _build_ui(self):
        root = ttk.Frame(self, padding=16, style="App.TFrame")
        root.pack(fill="both", expand=True)

        # Header
        header = ttk.Frame(root, style="App.TFrame")
        header.pack(fill="x", pady=(0, 12))

        title_row = ttk.Frame(header, style="App.TFrame")
        title_row.pack(fill="x")
        ttk.Label(title_row, text=APP_TITLE, style="Title.TLabel").pack(side="left")
        self.header_badge = ttk.Label(title_row, text="Ready", style="Subtitle.TLabel")
        self.header_badge.pack(side="right", pady=(10, 0))
        ttk.Label(header, text=APP_SUBTITLE, style="Subtitle.TLabel").pack(anchor="w", pady=(2, 0))

        # Profile row card
        profile_card = ttk.LabelFrame(root, text="Backup profile", padding=12, style="Section.TLabelframe")
        profile_card.pack(fill="x", pady=(0, 12))
        profile_row = ttk.Frame(profile_card, style="Card.TFrame")
        profile_row.pack(fill="x")
        ttk.Label(profile_row, text="Profile").pack(side="left")
        self.profile_combo = ttk.Combobox(profile_row, textvariable=self.current_profile_name, width=34)
        self.profile_combo.pack(side="left", padx=(8, 8))
        self.profile_combo.bind("<<ComboboxSelected>>", lambda e: self._load_profile_into_ui(self.current_profile_name.get()))
        ttk.Button(profile_row, text="Load", command=lambda: self._load_profile_into_ui(self.current_profile_name.get())).pack(side="left", padx=2)
        ttk.Button(profile_row, text="Save", command=self._save_current_profile).pack(side="left", padx=2)
        ttk.Button(profile_row, text="New", command=self._new_profile).pack(side="left", padx=2)
        ttk.Button(profile_row, text="Delete", command=self._delete_profile).pack(side="left", padx=2)

        # Main panes
        paned = ttk.Panedwindow(root, orient="vertical")
        paned.pack(fill="both", expand=True)

        top = ttk.Frame(paned, style="App.TFrame")
        bottom = ttk.Frame(paned, style="App.TFrame")
        paned.add(top, weight=3)
        paned.add(bottom, weight=2)

        # Sources
        src_frame = ttk.LabelFrame(top, text="What to back up", padding=12, style="Section.TLabelframe")
        src_frame.pack(fill="both", expand=True)

        src_header = ttk.Frame(src_frame, style="Card.TFrame")
        src_header.pack(fill="x", pady=(0, 8))
        ttk.Label(src_header, text="Choose folders and files to include in this backup.", style="Muted.TLabel").pack(side="left")
        ttk.Label(src_header, textvariable=self.sources_count_var, style="Muted.TLabel").pack(side="right")

        src_actions = ttk.Frame(src_frame, style="Card.TFrame")
        src_actions.pack(fill="x", pady=(0, 8))
        ttk.Button(src_actions, text="Add Folder", command=self.add_folder).pack(side="left", padx=2)
        ttk.Button(src_actions, text="Add Files", command=self.add_files).pack(side="left", padx=2)
        ttk.Button(src_actions, text="Desktop", command=self.add_desktop).pack(side="left", padx=2)
        ttk.Button(src_actions, text="Documents", command=self.add_documents).pack(side="left", padx=2)
        ttk.Button(src_actions, text="Pictures", command=self.add_pictures).pack(side="left", padx=2)
        ttk.Button(src_actions, text="Remove Selected", command=self.remove_selected_sources).pack(side="left", padx=(12, 2))
        ttk.Button(src_actions, text="Clear", command=self.clear_sources).pack(side="left", padx=2)

        list_frame = ttk.Frame(src_frame, style="Card.TFrame")
        list_frame.pack(fill="both", expand=True)
        self.sources_list = tk.Listbox(
            list_frame,
            selectmode=tk.EXTENDED,
            height=10,
            activestyle="none",
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.colors["border"],
            highlightcolor=self.colors["accent"],
            bd=0,
            font=("Segoe UI", 10),
            selectbackground="#DBEAFE",
            selectforeground="#1E3A8A",
        )
        self.sources_list.pack(side="left", fill="both", expand=True)
        src_scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.sources_list.yview)
        src_scroll.pack(side="right", fill="y")
        self.sources_list.config(yscrollcommand=src_scroll.set)

        # Options
        options = ttk.LabelFrame(top, text="Backup options", padding=12, style="Section.TLabelframe")
        options.pack(fill="x", pady=(12, 0))

        # Destination
        dest_row = ttk.Frame(options, style="Card.TFrame")
        dest_row.pack(fill="x", pady=4)
        ttk.Label(dest_row, text="Save to").pack(side="left")
        ttk.Entry(dest_row, textvariable=self.destination_dir).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(dest_row, text="Browse", command=self.browse_destination).pack(side="left", padx=2)
        ttk.Button(dest_row, text="Open Folder", command=self.open_destination).pack(side="left", padx=2)

        # Format / compression
        fmt_row = ttk.Frame(options, style="Card.TFrame")
        fmt_row.pack(fill="x", pady=6)
        ttk.Label(fmt_row, text="Format").pack(side="left")
        ttk.Radiobutton(fmt_row, text="7z (recommended)", variable=self.archive_format, value="7z", command=self._update_7z_status).pack(side="left", padx=(10, 6))
        ttk.Radiobutton(fmt_row, text="ZIP (more compatible)", variable=self.archive_format, value="zip", command=self._update_7z_status).pack(side="left", padx=6)

        ttk.Label(fmt_row, text="Speed").pack(side="left", padx=(20, 6))
        self.level_combo = ttk.Combobox(fmt_row, textvariable=self.compression_level, width=10, state="readonly",
                                        values=["store", "fast", "normal", "ultra"])
        self.level_combo.pack(side="left")

        self.seven_zip_check = ttk.Checkbutton(fmt_row, text="Use 7-Zip when available (faster)", variable=self.use_seven_zip)
        self.seven_zip_check.pack(side="left", padx=(20, 0))

        self.seven_zip_status = ttk.Label(options, text="", style="Muted.TLabel")
        self.seven_zip_status.pack(fill="x", pady=(2, 0))

        hint = ttk.Label(options, text="Tip: Use 'fast' for everyday backups. Use 'store' for maximum speed (larger file).", style="Muted.TLabel")
        hint.pack(fill="x", pady=(4, 0))

        # Excludes
        ex_frame = ttk.LabelFrame(top, text="Exclude patterns (optional)", padding=12, style="Section.TLabelframe")
        ex_frame.pack(fill="both", expand=False, pady=(12, 0))
        ttk.Label(ex_frame, text="One pattern per line. Matching files/folders will be skipped.", style="Muted.TLabel").pack(anchor="w", pady=(0, 6))
        self.excludes_text = tk.Text(ex_frame, height=4, wrap="none", relief="flat", highlightthickness=1,
                                     highlightbackground=self.colors["border"], highlightcolor=self.colors["accent"],
                                     font=("Consolas", 9), bd=0)
        self.excludes_text.pack(fill="both", expand=True)
        self.excludes_text.insert("1.0", "\n".join(self._default_excludes()))

        # Bottom: actions + progress + log
        action_card = ttk.LabelFrame(bottom, text="Run backup", padding=12, style="Section.TLabelframe")
        action_card.pack(fill="x", pady=(0, 10))

        action_row = ttk.Frame(action_card, style="Card.TFrame")
        action_row.pack(fill="x", pady=(0, 8))
        self.start_btn = ttk.Button(action_row, text="Start Backup", command=self.start_backup, style="Accent.TButton")
        self.start_btn.pack(side="left", padx=(0, 6))
        self.cancel_btn = ttk.Button(action_row, text="Cancel", command=self.cancel_backup, state="disabled")
        self.cancel_btn.pack(side="left", padx=2)
        ttk.Button(action_row, text="Save Profile", command=self._save_current_profile).pack(side="left", padx=(12, 2))

        prog_frame = ttk.Frame(action_card, style="Card.TFrame")
        prog_frame.pack(fill="x", pady=(0, 2))
        ttk.Label(prog_frame, textvariable=self.status_text).pack(anchor="w")
        self.progress = ttk.Progressbar(prog_frame, variable=self.progress_value, maximum=100, style="Horizontal.TProgressbar")
        self.progress.pack(fill="x", pady=(6, 0))

        log_frame = ttk.LabelFrame(bottom, text="Activity log", padding=10, style="Section.TLabelframe")
        log_frame.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_frame, wrap="word", height=12, relief="flat", highlightthickness=1,
                                highlightbackground=self.colors["border"], highlightcolor=self.colors["accent"],
                                font=("Consolas", 9), bd=0)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        log_scroll.pack(side="right", fill="y")
        self.log_text.config(yscrollcommand=log_scroll.set)

        self._refresh_sources_count()

    def _default_excludes(self):
        return [
            "*/AppData/Local/Temp/*",
            "*/Cache/*",
            "*/.cache/*",
            "*/node_modules/*",
            "*/__pycache__/*",
            "*/.git/*",
        ]

    def _update_7z_status(self):
        seven = find_seven_zip()
        fmt = self.archive_format.get()
        if seven:
            msg = f"7-Zip detected: {seven}"
            if fmt == "7z":
                msg += " (will be used for .7z backups)"
        else:
            if fmt == "7z":
                msg = "7-Zip not found. Install 7-Zip for .7z backups, or choose ZIP format."
            else:
                msg = "7-Zip not found. ZIP backups will use Windows/Python built-in ZIP (works, but may be slower)."
        self.seven_zip_status.config(text=msg)

    def _refresh_profile_list(self):
        names = sorted(self.profiles.keys())
        if DEFAULT_PROFILE_NAME not in names:
            names.insert(0, DEFAULT_PROFILE_NAME)
        self.profile_combo["values"] = names

    def _collect_profile(self) -> BackupProfile:
        excludes = [line.strip() for line in self.excludes_text.get("1.0", "end").splitlines() if line.strip()]
        sources = [self.sources_list.get(i) for i in range(self.sources_list.size())]
        return BackupProfile(
            name=self.current_profile_name.get().strip() or DEFAULT_PROFILE_NAME,
            sources=sources,
            destination_dir=self.destination_dir.get().strip(),
            archive_format=self.archive_format.get(),
            compression_level=self.compression_level.get(),
            excludes=excludes,
            use_seven_zip=self.use_seven_zip.get(),
            seven_zip_path=find_seven_zip(),
        )

    def _load_profile_into_ui(self, name: str):
        name = (name or DEFAULT_PROFILE_NAME).strip() or DEFAULT_PROFILE_NAME
        profile = self.profiles.get(name)
        if not profile:
            # defaults
            self.current_profile_name.set(name)
            self.sources_list.delete(0, "end")
            # Pre-fill Desktop as a helpful default for first run
            desktop = str(Path.home() / "Desktop")
            if Path(desktop).exists():
                self.sources_list.insert("end", desktop)
            self.destination_dir.set(str(Path.home() / "Backups"))
            self.archive_format.set("7z")
            self.compression_level.set("fast")
            self.use_seven_zip.set(True)
            self.excludes_text.delete("1.0", "end")
            self.excludes_text.insert("1.0", "\n".join(self._default_excludes()))
            self._refresh_sources_count()
            self._update_7z_status()
            return

        self.current_profile_name.set(profile.name)
        self.sources_list.delete(0, "end")
        for s in profile.sources:
            self.sources_list.insert("end", s)
        self.destination_dir.set(profile.destination_dir or str(Path.home() / "Backups"))
        self.archive_format.set(profile.archive_format or "7z")
        self.compression_level.set(profile.compression_level or "fast")
        self.use_seven_zip.set(bool(profile.use_seven_zip))
        self.excludes_text.delete("1.0", "end")
        self.excludes_text.insert("1.0", "\n".join(profile.excludes or self._default_excludes()))
        self._refresh_sources_count()
        self._update_7z_status()

    def _save_current_profile(self):
        profile = self._collect_profile()
        name = profile.name
        self.profiles[name] = profile
        save_profiles(self.profiles)
        self._refresh_profile_list()
        self.current_profile_name.set(name)
        self.status_text.set(f"Profile saved: {name}")
        self._append_log(f"[profile] Saved profile '{name}'")

    def _delete_profile(self):
        name = self.current_profile_name.get().strip()
        if not name or name not in self.profiles:
            messagebox.showinfo("Delete profile", "Select a saved profile to delete.")
            return
        if not messagebox.askyesno("Delete profile", f"Delete profile '{name}'?"):
            return
        del self.profiles[name]
        save_profiles(self.profiles)
        self._refresh_profile_list()
        self.current_profile_name.set(DEFAULT_PROFILE_NAME)
        self._load_profile_into_ui(DEFAULT_PROFILE_NAME)
        self._append_log(f"[profile] Deleted profile '{name}'")

    def _new_profile(self):
        self.current_profile_name.set("New Profile")
        self.sources_list.delete(0, "end")
        self._append_log("[profile] New profile (not saved yet)")

    def add_folder(self):
        folder = filedialog.askdirectory(title="Select folder to back up")
        if folder:
            self._add_source(folder)

    def add_files(self):
        files = filedialog.askopenfilenames(title="Select files to back up")
        for f in files:
            self._add_source(f)

    def add_desktop(self):
        self._add_source(str(Path.home() / "Desktop"))

    def add_documents(self):
        self._add_source(str(Path.home() / "Documents"))

    def add_pictures(self):
        self._add_source(str(Path.home() / "Pictures"))

    def _refresh_sources_count(self):
        n = self.sources_list.size() if hasattr(self, "sources_list") else 0
        self.sources_count_var.set(f"{n} item{'s' if n != 1 else ''} selected")

    def _set_busy(self, busy: bool, status: str = ""):
        self._busy = busy
        self.start_btn.config(state="disabled" if busy else "normal")
        self.cancel_btn.config(state="normal" if busy else "disabled")
        if status:
            self.status_text.set(status)
        if hasattr(self, "header_badge"):
            self.header_badge.config(text="Working..." if busy else "Ready")

    def _add_source(self, path: str):
        path = str(Path(path))
        if not Path(path).exists():
            messagebox.showwarning("Missing path", f"Path does not exist:\n{path}")
            return
        existing = set(self.sources_list.get(0, "end"))
        if path in existing:
            return
        self.sources_list.insert("end", path)
        self._refresh_sources_count()

    def remove_selected_sources(self):
        sel = list(self.sources_list.curselection())
        for i in reversed(sel):
            self.sources_list.delete(i)
        self._refresh_sources_count()

    def clear_sources(self):
        self.sources_list.delete(0, "end")
        self._refresh_sources_count()

    def browse_destination(self):
        folder = filedialog.askdirectory(title="Select destination folder for backups")
        if folder:
            self.destination_dir.set(folder)

    def open_destination(self):
        dest = self.destination_dir.get().strip()
        if not dest:
            return
        p = Path(dest)
        p.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(p))  # Windows
        except Exception as e:
            messagebox.showerror("Open folder", str(e))

    def start_backup(self):
        if self._busy:
            return
        profile = self._collect_profile()
        profile.sources = normalize_sources(profile.sources)
        if not profile.sources:
            messagebox.showwarning("No items selected", "Add at least one file or folder to back up.")
            return
        if not profile.destination_dir:
            messagebox.showwarning("No destination", "Choose a folder where the backup file will be saved.")
            return

        # Friendly warning for 7z mode without 7zip
        if profile.archive_format == "7z" and not find_seven_zip():
            res = messagebox.askyesnocancel(
                "7-Zip not found",
                "7-Zip was not found, but 7z format is selected.\n\n"
                "Yes = switch to ZIP and continue now\n"
                "No = cancel (install 7-Zip for best speed/size)\n"
                "Cancel = do nothing"
            )
            if res is None:
                return
            if res is True:
                profile.archive_format = "zip"
                self.archive_format.set("zip")
                self._update_7z_status()
            else:
                return

        self._cancel_requested = False
        self._set_busy(True, "Starting backup...")
        self.progress_value.set(0)
        self.progress_max.set(100)
        self._append_log("=" * 60)
        self._append_log(f"Backup started: {profile.name}")
        self._append_log(f"Format: {profile.archive_format} | Compression: {profile.compression_level}")
        self._append_log(f"Destination: {profile.destination_dir}")

        def worker():
            try:
                result = run_backup(
                    profile,
                    log=lambda m: self._log_queue.put(m),
                    progress=lambda c, t, m: self._progress_queue.put((c, t, m)),
                    cancel_flag=lambda: self._cancel_requested,
                )
                self._progress_queue.put((100, 100, "Backup complete."))
                self._log_queue.put(("__SUCCESS__", str(result)))
            except Exception as e:
                self._log_queue.put(f"[error] {e}")
                self._log_queue.put(traceback.format_exc())
                self._log_queue.put(("__ERROR__", str(e)))

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def cancel_backup(self):
        if not self._busy:
            return
        self._cancel_requested = True
        self.status_text.set("Cancelling...")
        self._append_log("[info] Cancel requested...")

    def _append_log(self, msg: str):
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")

    def _poll_queues(self):
        try:
            while True:
                item = self._log_queue.get_nowait()

                # Structured status messages
                if isinstance(item, tuple) and len(item) == 2:
                    kind, payload = item
                    if kind == "__SUCCESS__":
                        self._set_busy(False, "Backup complete.")
                        self.progress.configure(maximum=100)
                        self.progress_value.set(100)
                        self._append_log(f"[done] Backup saved to: {payload}")
                        if messagebox.askyesno("Backup complete", f"Backup finished successfully.\n\n{payload}\n\nOpen the backup folder now?"):
                            try:
                                os.startfile(str(Path(payload).parent))
                            except Exception:
                                pass
                        continue
                    if kind == "__ERROR__":
                        was_cancelled = self._cancel_requested or "cancelled" in str(payload).lower()
                        if was_cancelled:
                            self._set_busy(False, "Backup cancelled.")
                            self._append_log("[info] Backup cancelled.")
                        else:
                            self._set_busy(False, "Backup failed. See the log for details.")
                            messagebox.showerror("Backup failed", "The backup could not be completed.\n\nCheck the Activity log for details.")
                        continue

                # Backward-compatible string markers
                if item == "__SUCCESS__":
                    self._set_busy(False, "Backup complete.")
                    messagebox.showinfo("Backup complete", "Backup finished successfully.")
                    continue
                if item == "__ERROR__":
                    if self._cancel_requested:
                        self._set_busy(False, "Backup cancelled.")
                    else:
                        self._set_busy(False, "Backup failed. See log.")
                        messagebox.showerror("Backup failed", "Backup failed. Check the log for details.")
                    continue

                self._append_log(str(item))
        except queue.Empty:
            pass

        try:
            while True:
                current, total, msg = self._progress_queue.get_nowait()
                total = max(1, int(total))
                current = max(0, min(int(current), total))
                self.progress.configure(maximum=total)
                self.progress_value.set(current)
                if msg:
                    self.status_text.set(msg)
        except queue.Empty:
            pass

        self.after(100, self._poll_queues)


if __name__ == "__main__":
    app = App()
    app.mainloop()
