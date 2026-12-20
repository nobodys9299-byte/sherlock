"""Sherlock Mobile App — Android GUI built with Kivy.

Uses the shared `core.sherlock_engine` module so searches run directly on the
phone with no server or PC required.
"""

from __future__ import annotations

import os
import sys
import threading
import webbrowser
from pathlib import Path
from typing import List, Optional

# Ensure SSL certificates resolve properly inside Android APKs.
try:
    import certifi

    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
except ImportError:
    pass

# Make `core` importable both from repo root and packaged APK.
HERE = Path(__file__).resolve().parent
for candidate in (HERE, HERE.parent):
    if (candidate / "core").exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.label import Label
from kivy.uix.progressbar import ProgressBar
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from core import (
    SherlockEngine,
    SiteResult,
    export_txt,
    load_sites,
    update_site_database,
)

Window.clearcolor = (0.059, 0.090, 0.165, 1)  # #0f172a

ACCENT = (0.231, 0.510, 0.965, 1)       # #3b82f6
DANGER = (0.937, 0.267, 0.267, 1)       # #ef4444
SLATE = (0.200, 0.255, 0.333, 1)        # #334155
CARD_BG = (0.118, 0.161, 0.231, 1)      # #1e293b
SUCCESS_HEX = "#22c55e"


class ResultCard(BoxLayout):
    """Touch-friendly card displaying a single site result."""

    def __init__(self, result: SiteResult, on_copy, **kwargs) -> None:
        super().__init__(
            orientation="vertical",
            size_hint_y=None,
            height=dp(92),
            padding=(dp(12), dp(8)),
            spacing=dp(4),
            **kwargs,
        )
        from kivy.graphics import Color, RoundedRectangle

        with self.canvas.before:
            Color(*CARD_BG)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(8)])
        self.bind(pos=self._update_rect, size=self._update_rect)

        top = BoxLayout(size_hint_y=None, height=dp(26), spacing=dp(8))
        status_text = (
            f"[b][color={SUCCESS_HEX}]FOUND[/color][/b]"
            if result.found
            else f"[color=#94a3b8]{(result.error or 'NOT FOUND')[:14]}[/color]"
        )
        top.add_widget(
            Label(
                text=f"[b]{result.site}[/b] ({result.username})",
                markup=True,
                halign="left",
                valign="middle",
                text_size=(dp(220), None),
                font_size=dp(15),
                shorten=True,
            )
        )
        top.add_widget(
            Label(
                text=status_text,
                markup=True,
                size_hint_x=None,
                width=dp(90),
                halign="right",
                valign="middle",
                font_size=dp(12),
            )
        )
        self.add_widget(top)

        url_label = Label(
            text=result.url,
            color=(0.576, 0.773, 0.992, 1) if result.found else (0.392, 0.455, 0.545, 1),
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(20),
            font_size=dp(12),
            shorten=True,
            shorten_from="right",
        )
        url_label.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
        self.add_widget(url_label)

        if result.found and result.url:
            actions = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(8))
            copy_btn = Button(
                text="Copy URL",
                background_normal="",
                background_color=SLATE,
                font_size=dp(12),
            )
            copy_btn.bind(on_release=lambda _b: on_copy(result.url))
            open_btn = Button(
                text="Open Profile",
                background_normal="",
                background_color=ACCENT,
                font_size=dp(12),
            )
            open_btn.bind(on_release=lambda _b: webbrowser.open(result.url))
            actions.add_widget(copy_btn)
            actions.add_widget(open_btn)
            self.add_widget(actions)

    def _update_rect(self, *_args) -> None:
        self._rect.pos = self.pos
        self._rect.size = self.size


class SherlockMobileApp(App):
    """Main Kivy application."""

    title = "Sherlock"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.engine: Optional[SherlockEngine] = None
        self.results: List[SiteResult] = []
        self.found_count = 0
        self.cancel_event: Optional[threading.Event] = None
        self.search_thread: Optional[threading.Thread] = None

    def build(self) -> BoxLayout:
        self.cache_dir = Path(self.user_data_dir)
        self.engine = SherlockEngine(
            cache_dir=self.cache_dir,
            max_workers=12,
            timeout=10.0,
        )

        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))

        # Title row
        header = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        header.add_widget(
            Label(
                text="[b]Sherlock[/b] Username Finder",
                markup=True,
                font_size=dp(20),
                halign="left",
                valign="middle",
            )
        )
        self.update_btn = Button(
            text="Update DB",
            size_hint_x=None,
            width=dp(96),
            background_normal="",
            background_color=SLATE,
            font_size=dp(12),
        )
        self.update_btn.bind(on_release=lambda _b: self._on_update_db())
        header.add_widget(self.update_btn)
        root.add_widget(header)

        # Username input + Search/Stop
        search_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))
        self.username_input = TextInput(
            hint_text="Enter username(s), e.g. octocat",
            multiline=False,
            font_size=dp(15),
            padding=(dp(10), dp(12)),
            background_color=(0.118, 0.161, 0.231, 1),
            foreground_color=(1, 1, 1, 1),
            hint_text_color=(0.58, 0.64, 0.72, 1),
        )
        self.username_input.bind(on_text_validate=lambda _t: self._on_start_search())
        search_row.add_widget(self.username_input)

        self.search_btn = Button(
            text="Search",
            size_hint_x=None,
            width=dp(82),
            background_normal="",
            background_color=ACCENT,
            bold=True,
            font_size=dp(14),
        )
        self.search_btn.bind(on_release=lambda _b: self._on_start_search())
        search_row.add_widget(self.search_btn)

        self.stop_btn = Button(
            text="Stop",
            size_hint_x=None,
            width=dp(62),
            background_normal="",
            background_color=DANGER,
            disabled=True,
            bold=True,
            font_size=dp(14),
        )
        self.stop_btn.bind(on_release=lambda _b: self._on_stop_search())
        search_row.add_widget(self.stop_btn)
        root.add_widget(search_row)

        # Optional site filter + NSFW toggle
        filter_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(6))
        self.filter_input = TextInput(
            hint_text="Optional filter: GitHub, Reddit",
            multiline=False,
            font_size=dp(13),
            padding=(dp(8), dp(9)),
            background_color=(0.118, 0.161, 0.231, 1),
            foreground_color=(1, 1, 1, 1),
            hint_text_color=(0.58, 0.64, 0.72, 1),
        )
        filter_row.add_widget(self.filter_input)

        self.nsfw_checkbox = CheckBox(active=False, size_hint_x=None, width=dp(32))
        filter_row.add_widget(self.nsfw_checkbox)
        filter_row.add_widget(
            Label(text="NSFW", size_hint_x=None, width=dp(44), font_size=dp(12))
        )
        root.add_widget(filter_row)

        # Progress & status
        self.progress_bar = ProgressBar(max=1.0, value=0, size_hint_y=None, height=dp(12))
        root.add_widget(self.progress_bar)

        status_row = BoxLayout(size_hint_y=None, height=dp(24))
        self.status_label = Label(
            text="Ready.",
            font_size=dp(12),
            color=(0.796, 0.835, 0.882, 1),
            halign="left",
            valign="middle",
        )
        self.status_label.bind(
            size=lambda inst, val: setattr(inst, "text_size", (val[0], None))
        )
        status_row.add_widget(self.status_label)

        self.found_label = Label(
            text="Found: 0",
            size_hint_x=None,
            width=dp(88),
            font_size=dp(12),
            bold=True,
            color=(0.133, 0.773, 0.369, 1),
            halign="right",
        )
        status_row.add_widget(self.found_label)
        root.add_widget(status_row)

        # Scrollable results
        scroll = ScrollView()
        self.results_list = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            spacing=dp(8),
            padding=(0, dp(4)),
        )
        self.results_list.bind(minimum_height=self.results_list.setter("height"))
        scroll.add_widget(self.results_list)
        root.add_widget(scroll)

        # Bottom actions
        footer = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        clear_btn = Button(
            text="Clear",
            background_normal="",
            background_color=SLATE,
            font_size=dp(13),
        )
        clear_btn.bind(on_release=lambda _b: self._clear_results())
        footer.add_widget(clear_btn)

        save_btn = Button(
            text="Save TXT",
            background_normal="",
            background_color=SLATE,
            font_size=dp(13),
        )
        save_btn.bind(on_release=lambda _b: self._save_txt())
        footer.add_widget(save_btn)
        root.add_widget(footer)

        self._refresh_site_count()
        return root

    def _refresh_site_count(self) -> None:
        try:
            sites = load_sites(
                cache_dir=self.cache_dir,
                include_nsfw=self.nsfw_checkbox.active,
            )
            self.status_label.text = f"Ready — {len(sites)} sites loaded."
        except Exception as exc:
            self.status_label.text = f"DB error: {exc}"

    def _clear_results(self) -> None:
        self.results.clear()
        self.found_count = 0
        self.found_label.text = "Found: 0"
        self.progress_bar.value = 0
        self.results_list.clear_widgets()

    def _copy_url(self, url: str) -> None:
        Clipboard.copy(url)
        self.status_label.text = "URL copied to clipboard."

    def _on_start_search(self) -> None:
        if self.search_thread and self.search_thread.is_alive():
            return

        raw_users = self.username_input.text.replace(",", " ")
        usernames = [u.strip() for u in raw_users.split() if u.strip()]
        if not usernames:
            self.status_label.text = "Please enter a username first."
            return

        raw_filter = self.filter_input.text.strip()
        site_filter = [s.strip() for s in raw_filter.split(",") if s.strip()] if raw_filter else None
        include_nsfw = self.nsfw_checkbox.active

        self._clear_results()
        self.cancel_event = threading.Event()
        self.search_btn.disabled = True
        self.stop_btn.disabled = False
        self.status_label.text = f"Searching {', '.join(usernames)}..."

        assert self.engine is not None

        def worker() -> None:
            try:
                self.engine.search(
                    usernames=usernames,
                    include_nsfw=include_nsfw,
                    site_filter=site_filter,
                    on_result=lambda r: Clock.schedule_once(lambda _dt: self._on_result(r)),
                    on_progress=lambda c, t: Clock.schedule_once(
                        lambda _dt: self._on_progress(c, t)
                    ),
                    cancel_event=self.cancel_event,
                )
            finally:
                Clock.schedule_once(lambda _dt: self._on_search_finished())

        self.search_thread = threading.Thread(target=worker, daemon=True)
        self.search_thread.start()

    def _on_stop_search(self) -> None:
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.status_label.text = "Stopping..."
            self.stop_btn.disabled = True

    def _on_result(self, res: SiteResult) -> None:
        self.results.append(res)
        if res.found:
            self.found_count += 1
            self.found_label.text = f"Found: {self.found_count}"
            self.results_list.add_widget(ResultCard(res, on_copy=self._copy_url))

    def _on_progress(self, completed: int, total: int) -> None:
        self.progress_bar.value = completed / total if total else 0
        self.status_label.text = f"Checked {completed}/{total} sites..."

    def _on_search_finished(self) -> None:
        cancelled = self.cancel_event is not None and self.cancel_event.is_set()
        self.search_btn.disabled = False
        self.stop_btn.disabled = True
        if cancelled:
            self.status_label.text = f"Stopped. Found {self.found_count} profiles."
        else:
            self.progress_bar.value = 1.0
            self.status_label.text = f"Done! Found {self.found_count} profiles."

    def _on_update_db(self) -> None:
        self.update_btn.disabled = True
        self.status_label.text = "Updating site database..."

        def worker() -> None:
            ok, msg, _ = update_site_database(cache_dir=self.cache_dir)
            Clock.schedule_once(lambda _dt: self._on_update_db_done(ok, msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_db_done(self, ok: bool, msg: str) -> None:
        self.update_btn.disabled = False
        self.status_label.text = msg
        if ok:
            self._refresh_site_count()

    def _save_txt(self) -> None:
        if not self.results:
            self.status_label.text = "No results to save yet."
            return
        out = self.cache_dir / "sherlock_results.txt"
        try:
            export_txt(self.results, out)
            self.status_label.text = f"Saved to {out}"
        except OSError as exc:
            self.status_label.text = f"Save failed: {exc}"


if __name__ == "__main__":
    SherlockMobileApp().run()
