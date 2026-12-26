import os
import tempfile
import unittest
from unittest.mock import patch

from utils import env_config


class TestEnvConfig(unittest.TestCase):
    def test_load_env_file_skips_empty_keys_and_loads_valid_pairs(self):
        content = (
            "# comment line\n"
            "\n"
            "=missing_key\n"
            "  =also_missing\n"
            "line_without_equals\n"
            "TEST_ENV_KEY_A = value_a\n"
            "TEST_ENV_KEY_B=part1=part2\n"
            "TEST_ENV_KEY_EMPTY=\n"
        )
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
            tf.write(content)
            env_path = tf.name

        try:
            with patch.dict(os.environ, {}, clear=False):
                env_config.load_env_file(env_path)
                self.assertEqual(os.environ.get("TEST_ENV_KEY_A"), "value_a")
                self.assertEqual(os.environ.get("TEST_ENV_KEY_B"), "part1=part2")
                self.assertEqual(os.environ.get("TEST_ENV_KEY_EMPTY"), "")
                self.assertNotIn("", os.environ)
        finally:
            os.unlink(env_path)

    def test_load_env_file_missing_path_is_noop(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = os.path.join(tmpdir, "does_not_exist.env")
            env_config.load_env_file(missing)

    def test_get_env_var_returns_value_or_default(self):
        with patch.dict(os.environ, {"TEST_ENV_EXISTING": "ok"}, clear=False):
            self.assertEqual(env_config.get_env_var("TEST_ENV_EXISTING"), "ok")
            self.assertIsNone(env_config.get_env_var("TEST_ENV_DEFINITELY_MISSING"))
            self.assertEqual(
                env_config.get_env_var("TEST_ENV_DEFINITELY_MISSING", "fallback"),
                "fallback",
            )


if __name__ == "__main__":
    unittest.main()
