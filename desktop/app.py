"""Sherlock Desktop App — cross-platform GUI for Windows, macOS, and Linux.

Built with CustomTkinter on top of the shared `core.sherlock_engine` module.
"""

from __future__ import annotations

import os
import sys
import threading
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import List, Optional

# Ensure repo root is importable when running directly from source.
if not getattr(sys, "frozen", False):
    ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(ROOT_DIR))

import customtkinter as ctk

from core import (
    SherlockEngine,
    SiteResult,
    export_csv,
    export_json,
    export_txt,
    load_sites,
    update_site_database,
)

APP_TITLE = "Sherlock — Username Finder"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
SUCCESS = "#22c55e"
DANGER = "#ef4444"
CARD_BG = "#1e293b"
PANEL_BG = "#0f172a"


class SherlockDesktopApp(ctk.CTk):
    """Main desktop application window."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title(APP_TITLE)
        self.geometry("960x680")
        self.minsize(780, 560)

        self.engine = SherlockEngine(max_workers=20, timeout=10.0)
        self.results: List[SiteResult] = []
        self.found_count = 0
        self.cancel_event: Optional[threading.Event] = None
        self.search_thread: Optional[threading.Thread] = None

        self._build_ui()
        self._refresh_site_count()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=20, pady=(18, 8), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Sherlock Username Finder",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        self.site_count_label = ctk.CTkLabel(
            header,
            text="Loading site database...",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        )
        self.site_count_label.grid(row=1, column=0, sticky="w", pady=(2, 0))

        self.update_db_btn = ctk.CTkButton(
            header,
            text="Update Sites DB",
            width=130,
            height=32,
            fg_color="#334155",
            hover_color="#475569",
            command=self._on_update_db,
        )
        self.update_db_btn.grid(row=0, column=1, rowspan=2, sticky="e")

        # Search Controls
        controls = ctk.CTkFrame(self, fg_color=PANEL_BG, corner_radius=12)
        controls.grid(row=1, column=0, padx=20, pady=8, sticky="ew")
        controls.grid_columnconfigure(0, weight=1)

        self.username_entry = ctk.CTkEntry(
            controls,
            placeholder_text="Enter username(s), separated by spaces or commas (e.g. octocat torvalds)",
            height=42,
            font=ctk.CTkFont(size=14),
        )
        self.username_entry.grid(row=0, column=0, padx=(14, 8), pady=14, sticky="ew")
        self.username_entry.bind("<Return>", lambda _e: self._on_start_search())

        self.search_btn = ctk.CTkButton(
            controls,
            text="Search",
            width=110,
            height=42,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._on_start_search,
        )
        self.search_btn.grid(row=0, column=1, padx=4, pady=14)

        self.stop_btn = ctk.CTkButton(
            controls,
            text="Stop",
            width=90,
            height=42,
            fg_color=DANGER,
            hover_color="#dc2626",
            state="disabled",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._on_stop_search,
        )
        self.stop_btn.grid(row=0, column=2, padx=(4, 14), pady=14)

        # Options row
        opts = ctk.CTkFrame(controls, fg_color="transparent")
        opts.grid(row=1, column=0, columnspan=3, padx=14, pady=(0, 12), sticky="ew")
        opts.grid_columnconfigure(0, weight=1)

        self.site_filter_entry = ctk.CTkEntry(
            opts,
            placeholder_text="Optional: filter sites (comma-separated, e.g. GitHub, Reddit, Twitter)",
            height=32,
            font=ctk.CTkFont(size=12),
        )
        self.site_filter_entry.grid(row=0, column=0, padx=(0, 12), sticky="ew")

        self.nsfw_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opts,
            text="Include NSFW",
            variable=self.nsfw_var,
            font=ctk.CTkFont(size=12),
            command=self._refresh_site_count,
        ).grid(row=0, column=1, padx=(0, 12))

        self.show_found_only_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            opts,
            text="Found only",
            variable=self.show_found_only_var,
            font=ctk.CTkFont(size=12),
            command=self._rerender_results,
        ).grid(row=0, column=2, padx=(0, 4))

        # Progress bar + status
        status_frame = ctk.CTkFrame(self, fg_color="transparent")
        status_frame.grid(row=2, column=0, padx=20, pady=(4, 4), sticky="ew")
        status_frame.grid_columnconfigure(0, weight=1)

        self.progress_bar = ctk.CTkProgressBar(status_frame, height=10)
        self.progress_bar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(
            status_frame,
            text="Ready. Enter a username and click Search.",
            font=ctk.CTkFont(size=12),
            text_color="#cbd5e1",
        )
        self.status_label.grid(row=1, column=0, sticky="w")

        self.found_badge = ctk.CTkLabel(
            status_frame,
            text="Found: 0",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=SUCCESS,
        )
        self.found_badge.grid(row=1, column=1, sticky="e")

        # Results list
        self.results_frame = ctk.CTkScrollableFrame(
            self,
            fg_color=PANEL_BG,
            corner_radius=12,
            label_text="Results",
        )
        self.results_frame.grid(row=3, column=0, padx=20, pady=8, sticky="nsew")
        self.results_frame.grid_columnconfigure(0, weight=1)

        # Footer / Export bar
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=4, column=0, padx=20, pady=(4, 16), sticky="ew")
        footer.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            footer,
            text="Clear",
            width=80,
            fg_color="#334155",
            hover_color="#475569",
            command=self._clear_results,
        ).grid(row=0, column=0, sticky="w")

        export_group = ctk.CTkFrame(footer, fg_color="transparent")
        export_group.grid(row=0, column=1, sticky="e")

        ctk.CTkButton(
            export_group,
            text="Export TXT",
            width=100,
            fg_color="#334155",
            hover_color="#475569",
            command=lambda: self._export("txt"),
        ).grid(row=0, column=0, padx=4)

        ctk.CTkButton(
            export_group,
            text="Export CSV",
            width=100,
            fg_color="#334155",
            hover_color="#475569",
            command=lambda: self._export("csv"),
        ).grid(row=0, column=1, padx=4)

        ctk.CTkButton(
            export_group,
            text="Export JSON",
            width=100,
            fg_color="#334155",
            hover_color="#475569",
            command=lambda: self._export("json"),
        ).grid(row=0, column=2, padx=(4, 0))

    def _refresh_site_count(self) -> None:
        try:
            sites = load_sites(include_nsfw=self.nsfw_var.get())
            self.site_count_label.configure(
                text=f"Site database ready — {len(sites)} platforms loaded"
            )
        except Exception as exc:
            self.site_count_label.configure(text=f"Error loading site database: {exc}")

    def _parse_usernames(self) -> List[str]:
        raw = self.username_entry.get().replace(",", " ")
        return [u.strip() for u in raw.split() if u.strip()]

    def _parse_site_filter(self) -> List[str]:
        raw = self.site_filter_entry.get().strip()
        if not raw:
            return []
        return [s.strip() for s in raw.split(",") if s.strip()]

    def _clear_results(self) -> None:
        self.results.clear()
        self.found_count = 0
        self.found_badge.configure(text="Found: 0")
        self.progress_bar.set(0)
        for child in self.results_frame.winfo_children():
            child.destroy()

    def _rerender_results(self) -> None:
        for child in self.results_frame.winfo_children():
            child.destroy()
        found_only = self.show_found_only_var.get()
        for res in self.results:
            if not found_only or res.found:
                self._add_result_card(res)

    def _add_result_card(self, res: SiteResult) -> None:
        row_idx = len(self.results_frame.winfo_children())
        card = ctk.CTkFrame(self.results_frame, fg_color=CARD_BG, corner_radius=8)
        card.grid(row=row_idx, column=0, padx=6, pady=4, sticky="ew")
        card.grid_columnconfigure(1, weight=1)

        badge_color = SUCCESS if res.found else "#64748b"
        badge_text = "FOUND" if res.found else (res.error or "NOT FOUND")
        ctk.CTkLabel(
            card,
            text=badge_text[:16],
            width=96,
            fg_color=badge_color,
            corner_radius=6,
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#0f172a" if res.found else "#f8fafc",
        ).grid(row=0, column=0, padx=(10, 10), pady=8, sticky="w")

        info = ctk.CTkFrame(card, fg_color="transparent")
        info.grid(row=0, column=1, pady=6, sticky="ew")
        ctk.CTkLabel(
            info,
            text=f"{res.site}  ({res.username})",
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            info,
            text=res.url,
            font=ctk.CTkFont(size=11),
            text_color="#93c5fd" if res.found else "#64748b",
            anchor="w",
        ).pack(anchor="w")

        if res.found and res.url:
            btn_frame = ctk.CTkFrame(card, fg_color="transparent")
            btn_frame.grid(row=0, column=2, padx=10, pady=8, sticky="e")

            ctk.CTkButton(
                btn_frame,
                text="Copy",
                width=60,
                height=28,
                fg_color="#334155",
                hover_color="#475569",
                command=lambda u=res.url: self._copy_url(u),
            ).pack(side="left", padx=(0, 6))

            ctk.CTkButton(
                btn_frame,
                text="Open",
                width=64,
                height=28,
                fg_color=ACCENT,
                hover_color=ACCENT_HOVER,
                command=lambda u=res.url: webbrowser.open(u),
            ).pack(side="left")

    def _copy_url(self, url: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(url)
        self.status_label.configure(text=f"Copied: {url}")

    def _on_start_search(self) -> None:
        if self.search_thread and self.search_thread.is_alive():
            return

        usernames = self._parse_usernames()
        if not usernames:
            messagebox.showwarning(APP_TITLE, "Please enter at least one username.")
            return

        self._clear_results()
        self.cancel_event = threading.Event()
        self.search_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status_label.configure(text=f"Searching for {', '.join(usernames)}...")

        site_filter = self._parse_site_filter()
        include_nsfw = self.nsfw_var.get()

        def worker() -> None:
            try:
                self.engine.search(
                    usernames=usernames,
                    include_nsfw=include_nsfw,
                    site_filter=site_filter or None,
                    on_result=lambda r: self.after(0, self._on_result, r),
                    on_progress=lambda c, t: self.after(0, self._on_progress, c, t),
                    cancel_event=self.cancel_event,
                )
            finally:
                self.after(0, self._on_search_finished)

        self.search_thread = threading.Thread(target=worker, daemon=True)
        self.search_thread.start()

    def _on_stop_search(self) -> None:
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.status_label.configure(text="Stopping search...")
            self.stop_btn.configure(state="disabled")

    def _on_result(self, res: SiteResult) -> None:
        self.results.append(res)
        if res.found:
            self.found_count += 1
            self.found_badge.configure(text=f"Found: {self.found_count}")
        if not self.show_found_only_var.get() or res.found:
            self._add_result_card(res)

    def _on_progress(self, completed: int, total: int) -> None:
        ratio = completed / total if total else 0
        self.progress_bar.set(ratio)
        self.status_label.configure(text=f"Checked {completed}/{total} sites...")

    def _on_search_finished(self) -> None:
        cancelled = self.cancel_event is not None and self.cancel_event.is_set()
        self.search_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        if cancelled:
            self.status_label.configure(
                text=f"Search stopped. Found {self.found_count} matching profiles."
            )
        else:
            self.progress_bar.set(1.0)
            self.status_label.configure(
                text=f"Done! Found {self.found_count} matching profiles."
            )

    def _on_update_db(self) -> None:
        self.update_db_btn.configure(state="disabled", text="Updating...")
        self.status_label.configure(text="Downloading latest Sherlock site database...")

        def worker() -> None:
            ok, msg, _ = update_site_database()
            self.after(0, self._on_update_db_done, ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_db_done(self, ok: bool, msg: str) -> None:
        self.update_db_btn.configure(state="normal", text="Update Sites DB")
        self.status_label.configure(text=msg)
        if ok:
            self._refresh_site_count()
            messagebox.showinfo(APP_TITLE, msg)
        else:
            messagebox.showerror(APP_TITLE, msg)

    def _export(self, fmt: str) -> None:
        if not self.results:
            messagebox.showinfo(APP_TITLE, "No results to export yet.")
            return

        ext_map = {
            "txt": ("Text files", "*.txt"),
            "csv": ("CSV files", "*.csv"),
            "json": ("JSON files", "*.json"),
        }
        label, pattern = ext_map[fmt]
        path_str = filedialog.asksaveasfilename(
            title=f"Export Results as {fmt.upper()}",
            defaultextension=f".{fmt}",
            filetypes=[(label, pattern), ("All files", "*.*")],
        )
        if not path_str:
            return

        out = Path(path_str)
        try:
            if fmt == "txt":
                export_txt(self.results, out)
            elif fmt == "csv":
                export_csv(self.results, out)
            elif fmt == "json":
                export_json(self.results, out)
            self.status_label.configure(text=f"Exported results to {out}")
            messagebox.showinfo(APP_TITLE, f"Saved results to:\n{out}")
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Failed to export file:\n{exc}")


def _run_smoke_test(report_path: Optional[str] = None) -> int:
    """Verify bundled core engine, site database, and UI initialization."""
    try:
        engine = SherlockEngine()
        sites = engine.get_sites(include_nsfw=False)
        if len(sites) < 100:
            raise RuntimeError(f"Expected >100 sites in database, got {len(sites)}")

        app = SherlockDesktopApp()
        app.withdraw()
        app.update_idletasks()
        app.destroy()

        message = f"OK: {len(sites)} sites loaded, UI initialized"
        if report_path:
            Path(report_path).write_text(message, encoding="utf-8")
        else:
            print(message)
        return 0
    except Exception as exc:
        message = f"FAIL: {type(exc).__name__}: {exc}"
        if report_path:
            Path(report_path).write_text(message, encoding="utf-8")
        else:
            print(message, file=sys.stderr)
        return 1


def main() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "--smoke-test":
        report_path = sys.argv[2] if len(sys.argv) >= 3 else None
        sys.exit(_run_smoke_test(report_path))
    app = SherlockDesktopApp()
    app.mainloop()


if __name__ == "__main__":
    main()
