import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app_secrets


class BundledDefaultsTest(unittest.TestCase):
    def test_bundled_key_is_last_resort_and_user_key_wins(self):
        with tempfile.TemporaryDirectory() as d:
            bundled = Path(d) / "default_secrets.json"
            bundled.write_text(json.dumps({"groq_api_key": "factory"}), encoding="utf-8")
            user = Path(d) / "secrets.json"
            with mock.patch.object(app_secrets, "_BUNDLED_DEFAULTS_PATH", bundled), \
                 mock.patch.object(app_secrets, "_SECRETS_PATH", user), \
                 mock.patch.object(app_secrets, "_LEGACY_SECRETS_PATH", Path(d) / "none.json"), \
                 mock.patch.object(app_secrets, "_CONFIG_PATH", Path(d) / "none2.json"), \
                 mock.patch.dict("os.environ", {}, clear=False):
                import os
                os.environ.pop("GROQ_API_KEY", None)
                app_secrets._invalidate_secrets_cache()
                self.assertEqual(app_secrets.get("groq_api_key"), "factory")
                user.write_text(json.dumps({"groq_api_key": "mine"}), encoding="utf-8")
                app_secrets._invalidate_secrets_cache()
                self.assertEqual(app_secrets.get("groq_api_key"), "mine")
                app_secrets._invalidate_secrets_cache()


if __name__ == "__main__":
    unittest.main()
