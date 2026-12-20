"""Unit tests for the shared Sherlock search engine."""

from __future__ import annotations

import csv
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.sherlock_engine import (
    SherlockEngine,
    SiteResult,
    _evaluate_response,
    export_csv,
    export_json,
    export_txt,
    load_sites,
)


class TestSherlockEngine(unittest.TestCase):
    def test_load_bundled_sites(self) -> None:
        sites = load_sites(include_nsfw=False)
        self.assertGreater(len(sites), 100)
        self.assertNotIn("$schema", sites)
        for info in sites.values():
            self.assertFalse(info.get("isNSFW", False))

    def test_load_sites_with_nsfw_is_superset(self) -> None:
        sfw = load_sites(include_nsfw=False)
        all_sites = load_sites(include_nsfw=True)
        self.assertGreaterEqual(len(all_sites), len(sfw))

    def test_evaluate_status_code(self) -> None:
        resp_200 = MagicMock(status_code=200, text="ok")
        resp_404 = MagicMock(status_code=404, text="not found")
        self.assertTrue(_evaluate_response({}, ["status_code"], resp_200))
        self.assertFalse(_evaluate_response({}, ["status_code"], resp_404))
        self.assertFalse(
            _evaluate_response({"errorCode": 200}, ["status_code"], resp_200)
        )

    def test_evaluate_message(self) -> None:
        info = {"errorMsg": ["User not found", "Page missing"]}
        resp_missing = MagicMock(status_code=200, text="Sorry, User not found here.")
        resp_found = MagicMock(status_code=200, text="Welcome to profile!")
        self.assertFalse(_evaluate_response(info, ["message"], resp_missing))
        self.assertTrue(_evaluate_response(info, ["message"], resp_found))

    def test_evaluate_response_url(self) -> None:
        resp_200 = MagicMock(status_code=200, text="")
        resp_302 = MagicMock(status_code=302, text="")
        self.assertTrue(_evaluate_response({}, ["response_url"], resp_200))
        self.assertFalse(_evaluate_response({}, ["response_url"], resp_302))

    @patch("core.sherlock_engine.requests.request")
    def test_engine_search_and_filter(self, mock_req: MagicMock) -> None:
        mock_req.return_value = MagicMock(status_code=200, text="profile page")
        engine = SherlockEngine(max_workers=2, timeout=5.0)
        progress_calls = []

        results = engine.search(
            usernames=["octocat"],
            site_filter=["GitHub"],
            on_progress=lambda c, t: progress_calls.append((c, t)),
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].site, "GitHub")
        self.assertTrue(results[0].found)
        self.assertEqual(progress_calls, [(1, 1)])

    def test_cancel_event_stops_search(self) -> None:
        cancel = threading.Event()
        cancel.set()
        engine = SherlockEngine(max_workers=2, timeout=5.0)
        results = engine.search(
            usernames=["octocat"],
            site_filter=["GitHub"],
            cancel_event=cancel,
        )
        self.assertEqual(results, [])

    def test_exports(self) -> None:
        sample = [
            SiteResult(
                username="octocat",
                site="GitHub",
                url="https://github.com/octocat",
                found=True,
                status_code=200,
                response_time_ms=120,
            ),
            SiteResult(
                username="octocat",
                site="Example",
                url="https://example.com/octocat",
                found=False,
                status_code=404,
                response_time_ms=90,
            ),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            txt_path = Path(tmp) / "out.txt"
            csv_path = Path(tmp) / "out.csv"
            json_path = Path(tmp) / "out.json"

            export_txt(sample, txt_path)
            export_csv(sample, csv_path)
            export_json(sample, json_path)

            txt_content = txt_path.read_text(encoding="utf-8")
            self.assertIn("https://github.com/octocat", txt_content)
            self.assertNotIn("example.com", txt_content)

            with open(csv_path, "r", encoding="utf-8") as fh:
                rows = list(csv.reader(fh))
            self.assertEqual(len(rows), 3)

            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(len(loaded), 2)
            self.assertTrue(loaded[0]["found"])


if __name__ == "__main__":
    unittest.main()
