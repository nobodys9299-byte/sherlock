"""Shared, dependency-light username lookup engine compatible with Sherlock's data.json.

Uses only the Python standard library and `requests`, so it runs identically on:
  - Windows, macOS, and Linux desktop apps (PyInstaller)
  - Android mobile app (Kivy / Buildozer)
"""

from __future__ import annotations

import concurrent.futures
import csv
import json
import os
import re
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote

import requests

DEFAULT_DATA_URL = (
    "https://raw.githubusercontent.com/sherlock-project/sherlock/master/"
    "sherlock_project/resources/data.json"
)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)


@dataclass
class SiteResult:
    """Result for a single username check against one platform."""

    username: str
    site: str
    url: str
    found: bool
    status_code: Optional[int] = None
    response_time_ms: int = 0
    error: Optional[str] = None
    is_nsfw: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _get_bundled_data_path() -> Path:
    """Return path to the bundled data.json (works in source and PyInstaller)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "core" / "data.json"
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parent / "data.json"


def _get_cache_data_path(cache_dir: Optional[Path] = None) -> Path:
    """Return writable path for cached/updated data.json."""
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir / "data.json"

    home = Path(os.path.expanduser("~"))
    base = home / ".sherlock_app"
    try:
        base.mkdir(parents=True, exist_ok=True)
        return base / "data.json"
    except OSError:
        return _get_bundled_data_path()


def load_sites(
    cache_dir: Optional[Path] = None,
    include_nsfw: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Load site definitions from cached or bundled data.json."""
    cache_path = _get_cache_data_path(cache_dir)
    bundled_path = _get_bundled_data_path()

    data_path = cache_path if cache_path.exists() else bundled_path
    with open(data_path, "r", encoding="utf-8") as fh:
        raw: Dict[str, Any] = json.load(fh)

    sites: Dict[str, Dict[str, Any]] = {}
    for name, info in raw.items():
        if name.startswith("$") or not isinstance(info, dict):
            continue
        if not include_nsfw and info.get("isNSFW", False):
            continue
        sites[name] = info
    return sites


def update_site_database(
    url: str = DEFAULT_DATA_URL,
    cache_dir: Optional[Path] = None,
    timeout: int = 15,
) -> Tuple[bool, str, int]:
    """Download the latest Sherlock data.json to local cache.

    Returns (success, message, site_count).
    """
    try:
        resp = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": DEFAULT_USER_AGENT},
        )
        resp.raise_for_status()
        parsed = resp.json()
        if not isinstance(parsed, dict) or len(parsed) < 10:
            return False, "Downloaded site database appears invalid.", 0

        cache_path = _get_cache_data_path(cache_dir)
        with open(cache_path, "w", encoding="utf-8") as fh:
            json.dump(parsed, fh)

        count = sum(
            1 for k, v in parsed.items() if not k.startswith("$") and isinstance(v, dict)
        )
        return True, f"Updated database with {count} sites.", count
    except Exception as exc:
        return False, f"Update failed: {exc}", 0


def _format_url(template: str, username: str) -> str:
    safe_user = quote(username, safe="-_.~")
    return template.replace("{}", safe_user)


def _check_single_site(
    site_name: str,
    site_info: Dict[str, Any],
    username: str,
    timeout: float,
    cancel_event: Optional[threading.Event] = None,
) -> SiteResult:
    """Check whether `username` exists on a single site."""
    url_template = site_info.get("url", "")
    profile_url = _format_url(url_template, username)
    is_nsfw = bool(site_info.get("isNSFW", False))

    if cancel_event is not None and cancel_event.is_set():
        return SiteResult(
            username=username,
            site=site_name,
            url=profile_url,
            found=False,
            error="Cancelled",
            is_nsfw=is_nsfw,
        )

    # Validate username regex if the site specifies one.
    regex_check = site_info.get("regexCheck")
    if regex_check:
        try:
            if re.search(regex_check, username) is None:
                return SiteResult(
                    username=username,
                    site=site_name,
                    url=profile_url,
                    found=False,
                    error="Invalid username format for site",
                    is_nsfw=is_nsfw,
                )
        except re.error:
            pass

    probe_template = site_info.get("urlProbe") or url_template
    probe_url = _format_url(probe_template, username)

    headers: Dict[str, str] = {"User-Agent": DEFAULT_USER_AGENT}
    custom_headers = site_info.get("headers")
    if isinstance(custom_headers, dict):
        for k, v in custom_headers.items():
            headers[str(k)] = str(v)

    error_type = site_info.get("errorType", "status_code")
    if isinstance(error_type, str):
        error_types = [error_type]
    else:
        error_types = list(error_type)

    request_method = str(site_info.get("request_method", "GET")).upper()
    allow_redirects = "response_url" not in error_types
    payload = site_info.get("request_payload")

    start = time.monotonic()
    try:
        req_kwargs: Dict[str, Any] = {
            "headers": headers,
            "timeout": timeout,
            "allow_redirects": allow_redirects,
        }
        if payload is not None:
            payload_str = json.dumps(payload).replace("{}", username)
            req_kwargs["json"] = json.loads(payload_str)

        resp = requests.request(request_method, probe_url, **req_kwargs)
        elapsed_ms = int((time.monotonic() - start) * 1000)
        found = _evaluate_response(site_info, error_types, resp)

        return SiteResult(
            username=username,
            site=site_name,
            url=profile_url,
            found=found,
            status_code=resp.status_code,
            response_time_ms=elapsed_ms,
            is_nsfw=is_nsfw,
        )
    except requests.exceptions.Timeout:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return SiteResult(
            username=username,
            site=site_name,
            url=profile_url,
            found=False,
            response_time_ms=elapsed_ms,
            error="Timeout",
            is_nsfw=is_nsfw,
        )
    except requests.exceptions.RequestException as exc:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return SiteResult(
            username=username,
            site=site_name,
            url=profile_url,
            found=False,
            response_time_ms=elapsed_ms,
            error=type(exc).__name__,
            is_nsfw=is_nsfw,
        )


def _evaluate_response(
    site_info: Dict[str, Any],
    error_types: List[str],
    resp: requests.Response,
) -> bool:
    """Apply Sherlock's errorType rules to decide if an account exists."""
    if "status_code" in error_types:
        error_code = site_info.get("errorCode")
        if error_code is not None:
            codes = error_code if isinstance(error_code, list) else [error_code]
            if resp.status_code in codes:
                return False
            return 200 <= resp.status_code < 300
        if resp.status_code >= 300 or resp.status_code < 200:
            return False

    if "message" in error_types:
        error_msg = site_info.get("errorMsg")
        if error_msg is not None:
            msgs = error_msg if isinstance(error_msg, list) else [error_msg]
            text = resp.text or ""
            for msg in msgs:
                if msg in text:
                    return False

    if "response_url" in error_types:
        if not (200 <= resp.status_code < 300):
            return False

    return True


class SherlockEngine:
    """High-level concurrent username scanner with callbacks and cancellation."""

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        max_workers: int = 20,
        timeout: float = 10.0,
    ) -> None:
        self.cache_dir = cache_dir
        self.max_workers = max(1, min(max_workers, 50))
        self.timeout = max(2.0, float(timeout))

    def get_sites(
        self,
        include_nsfw: bool = False,
        site_filter: Optional[Iterable[str]] = None,
    ) -> Dict[str, Dict[str, Any]]:
        sites = load_sites(cache_dir=self.cache_dir, include_nsfw=include_nsfw)
        if site_filter:
            allowed = {s.strip().lower() for s in site_filter if s.strip()}
            if allowed:
                sites = {
                    name: info
                    for name, info in sites.items()
                    if name.lower() in allowed
                }
        return sites

    def search(
        self,
        usernames: Iterable[str],
        include_nsfw: bool = False,
        site_filter: Optional[Iterable[str]] = None,
        on_result: Optional[Callable[[SiteResult], None]] = None,
        on_progress: Optional[Callable[[int, int], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> List[SiteResult]:
        clean_usernames = [u.strip() for u in usernames if u and u.strip()]
        if not clean_usernames:
            return []

        sites = self.get_sites(include_nsfw=include_nsfw, site_filter=site_filter)
        tasks = [
            (username, site_name, site_info)
            for username in clean_usernames
            for site_name, site_info in sites.items()
        ]
        total = len(tasks)
        completed = 0
        results: List[SiteResult] = []

        if total == 0:
            return results

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.max_workers
        ) as executor:
            future_map = {
                executor.submit(
                    _check_single_site,
                    site_name,
                    site_info,
                    username,
                    self.timeout,
                    cancel_event,
                ): (username, site_name)
                for username, site_name, site_info in tasks
            }

            for future in concurrent.futures.as_completed(future_map):
                if cancel_event is not None and cancel_event.is_set():
                    for pending in future_map:
                        pending.cancel()
                    break

                try:
                    result = future.result()
                except Exception as exc:
                    username, site_name = future_map[future]
                    result = SiteResult(
                        username=username,
                        site=site_name,
                        url="",
                        found=False,
                        error=str(exc),
                    )

                results.append(result)
                completed += 1
                if on_result is not None:
                    on_result(result)
                if on_progress is not None:
                    on_progress(completed, total)

        return results


def export_txt(results: Iterable[SiteResult], output_path: Path) -> None:
    """Save found profile URLs to a plain text file."""
    found = [r for r in results if r.found]
    with open(output_path, "w", encoding="utf-8") as fh:
        for r in found:
            fh.write(f"[{r.username}] {r.site}: {r.url}\n")
        fh.write(f"\nTotal found: {len(found)}\n")


def export_csv(results: Iterable[SiteResult], output_path: Path) -> None:
    """Save results to a CSV file."""
    with open(output_path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["username", "site", "found", "url", "status_code", "response_time_ms", "error"]
        )
        for r in results:
            writer.writerow(
                [
                    r.username,
                    r.site,
                    r.found,
                    r.url,
                    r.status_code if r.status_code is not None else "",
                    r.response_time_ms,
                    r.error or "",
                ]
            )


def export_json(results: Iterable[SiteResult], output_path: Path) -> None:
    """Save results to a JSON file."""
    payload = [r.to_dict() for r in results]
    with open(output_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
