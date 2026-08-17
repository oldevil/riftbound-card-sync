from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

from riftbound_sync.http import _sleep_before_retry
from riftbound_sync.images import _detect_extension, _safe_component
from riftbound_sync.serializer import write_json_bundle


class HttpRetryTests(unittest.TestCase):
    @patch("riftbound_sync.http.time.sleep")
    def test_honors_full_retry_after_value(self, sleep_mock) -> None:
        _sleep_before_retry(0, "120")
        sleep_mock.assert_called_once_with(120.0)


class ImageHelpersTests(unittest.TestCase):
    def test_detects_extension_from_content_type_and_signature(self) -> None:
        self.assertEqual(
            _detect_extension("https://example.test/card", "image/webp", b"data"),
            ".webp",
        )
        self.assertEqual(
            _detect_extension("https://example.test/card", "", b"\x89PNG\r\n\x1a\n"),
            ".png",
        )

    def test_sanitizes_file_components(self) -> None:
        self.assertEqual(_safe_component("UNL/131:variant"), "UNL-131-variant")


class SerializerTests(unittest.TestCase):
    def test_writes_utf8_json_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "cards.json"
            write_json_bundle({destination: {"name": "遗弃"}})
            self.assertIn("遗弃", destination.read_text(encoding="utf-8"))
            self.assertFalse(list(destination.parent.glob("*.tmp")))


if __name__ == "__main__":
    unittest.main()
