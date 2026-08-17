from __future__ import annotations

import tempfile
from pathlib import Path
import unittest

from riftbound_sync.config import ConfigError, load_config


class ConfigTests(unittest.TestCase):
    def test_loads_valid_config_relative_to_config_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "config.toml"
            config_path.write_text(
                """
[riot]
api_key = "RGAPI-test-key"
region = "asia"

[output]
directory = "generated"

[images]
concurrency = 3
""".strip(),
                encoding="utf-8",
            )

            config = load_config(config_path)

            self.assertEqual(config.riot.region, "asia")
            self.assertEqual(config.output.directory, (root / "generated").resolve())
            self.assertEqual(config.images.concurrency, 3)

    def test_rejects_placeholder_key(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.toml"
            config_path.write_text(
                '[riot]\napi_key = "RGAPI-请替换为你的Key"\n', encoding="utf-8"
            )
            with self.assertRaises(ConfigError):
                load_config(config_path)

    def test_rejects_unknown_region(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.toml"
            config_path.write_text(
                '[riot]\napi_key = "RGAPI-test-key"\nregion = "cn"\n',
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_config(config_path)


if __name__ == "__main__":
    unittest.main()
