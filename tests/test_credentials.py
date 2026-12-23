"""Desktop credentials without accessing a local Keychain."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

app = Path(__file__).resolve().parents[1] / "app"
sys.path[:0] = [str(app), str(app / "helpers")]
import engine


class DesktopKeys(unittest.TestCase):
    @patch.dict(os.environ, {"ELEVENLABS_API_KEY": "example"}, clear=True)
    @patch("engine.subprocess.run")
    def test_environment_takes_priority(self, run):
        self.assertEqual(engine.key(), "example")
        os.environ["CORVUS_ELEVENLABS_API_KEY"] = "override"
        self.assertEqual(engine.key(), "override")
        run.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    @patch("engine.subprocess.run")
    def test_keychain_lookup(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = "example\n"
        self.assertEqual(engine.key(), "example")
        self.assertIn("Corvus Scribe", run.call_args.args[0])
        run.return_value.returncode = 44
        with self.assertRaises(ValueError):
            engine.key()
