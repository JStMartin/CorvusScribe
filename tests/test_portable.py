"""Exercise a copied release file with real FFmpeg and a simulated Scribe reply."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "app"
sys.path[:0] = [str(APP), str(APP / "helpers")]
import engine
import storage
from build_cli import build


class PortableTests(unittest.TestCase):
    def test_archive_replays_mac_receipt_without_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cli = home / "corvus-scribe"
            build(cli)
            env = dict(HOME=tmp, PATH=os.environ["PATH"])
            movie = home / "test audio.wav"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            "sine=frequency=400:duration=2", str(movie)], check=True)
            def run():
                return subprocess.run([cli, movie, "--offline"], cwd=home, env=env,
                                      capture_output=True, text=True)
            first = run()
            self.assertNotEqual(first.returncode, 0)
            self.assertIn("No saved response", first.stderr)
            root = home / storage.ROOT.relative_to(Path.home())
            reply = json.dumps(dict(text="Hello", words=[dict(text="Hello", type="word",
                               start=0.1, end=0.6, speaker_id="speaker_0")])).encode()
            with patch.object(storage, "ROOT", root), patch.object(engine, "key", return_value="fake-key"), \
                    patch.object(engine, "curl_send", return_value=reply) as send:
                srt = engine.transcribe(movie, True)
                self.assertIn("Hello", srt.read_text())
                send.assert_called_once()
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Hello", movie.with_suffix(".txt").read_text())
            self.assertEqual(json.loads(movie.with_suffix(".json").read_bytes()), json.loads(reply))
