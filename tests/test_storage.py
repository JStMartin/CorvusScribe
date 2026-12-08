import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "app"
sys.path[:0] = [str(APP), str(APP / "helpers")]
import engine
import storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.media = self.root / "sample.mp4"
        self.media.write_bytes(b"fixture")
        self.bin = self.root / "Trash"
        self.bin.mkdir()
        for mock in (patch.object(storage, "ROOT", self.root / "Corvus"),
                     patch.object(storage, "trash", side_effect=lambda p: p.rename(self.bin / p.name)),
                     patch.object(engine, "key", side_effect=AssertionError("unexpected paid path")),
                     patch.object(engine, "probe", return_value={"streams": [{"codec_type": "audio"}],
                                                                 "format": {"duration": "2"}})):
            mock.start()
            self.addCleanup(mock.stop)
        storage.initialize()
        self.job = storage.Job(storage.fingerprint(self.media))
        self.receipt = json.dumps(dict(source_sha256=self.job.digest, settings=engine.SETTINGS)).encode()
        self.raw = json.dumps(dict(text="Hello.", words=[dict(text="Hello.", start=0.1, end=1)])).encode()

    def test_relocation_expiry_and_offline_restore(self):
        old = storage.legacy_path(self.media)
        (old / "scribe-call").mkdir(parents=True)
        (old / "intake").mkdir()
        (old / "scribe-call/scribe-submitted.json").write_bytes(self.receipt)
        (old / "intake/scribe-response.json").write_bytes(self.raw)
        storage.migrate(old, retire=True)
        self.assertFalse(old.exists())
        moved = self.media.rename(self.root / "new.mp4")
        txt = engine.transcribe(moved, False)
        self.assertTrue(txt.is_file())
        original = self.job.srt.read_bytes()
        storage.maintain(time.time() + 31 * storage.DAY)
        self.assertFalse(self.job.srt.exists())
        self.assertTrue(txt.is_file())
        self.assertEqual(self.job.reply(), self.raw)
        self.assertEqual(engine.transcribe(moved, True, offline=True).read_bytes(), original)
        self.assertFalse(storage.legacy_path(moved).exists())

    def test_unconfirmed_or_corrupt_response_never_submits(self):
        self.job.marker.write_bytes(self.receipt)
        with self.assertRaises(ValueError):
            engine.transcribe(self.media, True)
        self.job.save_reply(self.raw)
        self.job.checksum.write_text("wrong")
        with self.assertRaises(ValueError):
            engine.transcribe(self.media, False)

    def test_locked_and_modified_intermediates_survive(self):
        self.job.marker.write_bytes(self.receipt)
        self.job.save_reply(self.raw)
        with self.job.lock():
            self.job.render(0, 2)
        later = time.time() + 31 * storage.DAY
        with self.job.lock():
            storage.maintain(later)
        self.assertTrue(self.job.srt.is_file())
        self.job.srt.write_text("different")
        storage.maintain(later)
        self.assertEqual(self.job.srt.read_text(), "different")

    def test_logs_and_abandoned_upload_review(self):
        folder = storage.ROOT / "Temporary/old"
        folder.mkdir()
        os.utime(folder, (1, 1))
        storage.maintain(time.time())
        self.assertTrue(folder.exists())
        self.assertIn("Review", (storage.ROOT / "Logs/errors.log").read_text())
        log = storage.ROOT / "Logs/application.log"
        for _ in range(4):
            log.write_bytes(b"x" * 1048576)
            storage.log("test")
        self.assertEqual(len(list(log.parent.glob("application.log.*"))), 3)
        self.assertTrue((self.bin / "application.log.3").exists())

    def test_offline_miss_never_submits(self):
        with self.assertRaises(ValueError):
            engine.transcribe(self.media, True, offline=True)

    def test_backup_limit_ignores_other_app(self):
        sys.path.insert(0, str(APP.parent / "scripts"))
        from consolidate import retain
        root = storage.ROOT / "Backups"
        for n in range(5):
            folder = root / f"corvus-scribe-deploy-{n:06}"
            info = folder / "Corvus Scribe.app/Contents/Info.plist"
            info.parent.mkdir(parents=True)
            info.touch()
            os.utime(folder, (n, n))
        other = root / "other-app-deploy-123456"
        other.mkdir()
        with patch.object(Path, "home", return_value=self.root), patch("subprocess.run"):
            retain(folder)
        self.assertEqual(len(list(root.glob("corvus-scribe-deploy-*"))), 3)
        self.assertTrue(folder.exists() and other.exists())
        self.assertEqual(len(list(self.bin.iterdir())), 2)

    def test_first_batch_and_retry_use_one_local_transport(self):
        with patch.object(engine, "key", return_value="fixture-secret"), \
                patch.object(engine, "prepare") as prepare, \
                patch.object(engine.subprocess, "check_output", return_value=self.raw) as transport:
            engine.transcribe(self.media, True)
            engine.transcribe(self.media, False)
            prepare.assert_called_once()
            transport.assert_called_once()
        self.assertEqual(self.job.reply(), self.raw)
        self.assertEqual(list((storage.ROOT / "Temporary").iterdir()), [])
        self.assertFalse(storage.legacy_path(self.media).exists())
