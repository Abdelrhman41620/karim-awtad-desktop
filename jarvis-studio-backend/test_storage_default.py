import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class StorageDefaultTest(unittest.TestCase):
    def test_unset_storage_dir_uses_and_creates_the_default(self):
        with tempfile.TemporaryDirectory() as cfg, tempfile.TemporaryDirectory() as home:
            import jarvis_paths
            import storage
            with mock.patch.object(jarvis_paths, "read_config", return_value={}), \
                 mock.patch.object(storage, "DEFAULT_ROOT", Path(home) / "Jarvis"):
                self.assertTrue(storage.is_configured())
                self.assertTrue((Path(home) / "Jarvis").is_dir())
                self.assertEqual(storage.get_root(), Path(home) / "Jarvis")

    def test_explicit_missing_path_is_still_unconfigured(self):
        with tempfile.TemporaryDirectory() as cfg, tempfile.TemporaryDirectory() as home:
            import jarvis_paths
            import storage
            missing = str(Path(home) / "nope")
            with mock.patch.object(jarvis_paths, "read_config", return_value={"storage_dir": missing}), \
                 mock.patch.object(storage, "DEFAULT_ROOT", Path(home) / "Jarvis"):
                self.assertFalse(storage.is_configured())


if __name__ == "__main__":
    unittest.main()
