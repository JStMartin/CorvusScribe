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

    def test_preview_no_writes_keys_or_network(self):
        with patch.object(storage, "ROOT", self.root / "empty"), \
                patch.object(engine, "curl_send", side_effect=AssertionError), \
                patch.object(engine, "probe", return_value={"streams": [{"codec_type":"audio"}],
                                                          "format":{"duration":"2700"}}):
            result = engine.preview(self.media)
            self.assertEqual((result["state"], result["credits"]), ("new", 825))
            self.assertFalse(storage.ROOT.exists())
            self.assertEqual(result["digest"], self.job.digest)

    def test_preview_recovery_delivery_and_matching_outputs(self):
        self.job.marker.write_bytes(self.receipt)
        words = [dict(text=t, start=i/4, end=(i+1)/4, speaker_id="speaker_0")
                 for i,t in enumerate(["Um,", "uh-huh", "$15.50."])]
        self.job.save_reply(json.dumps(dict(text="Um, uh-huh $15.50.", words=words)).encode())
        moved = self.media.rename(self.root / "renamed.mov")
        result = engine.preview(moved)
        self.assertEqual(result["state"], "recover")
        self.assertFalse(self.job.folder.exists())
        self.assertFalse(Path(result["output"]).exists())
        txt = engine.transcribe(moved, False, offline=True, expected_digest=result["digest"])
        self.assertIn("uh-huh $15.50", txt.read_text())
        self.assertNotIn("Um,", txt.read_text())
        self.assertEqual(engine.preview(moved)["state"], "complete")
        self.assertEqual(engine.preview(moved, True)["missing"], [".txt"])
        captions = [moved.with_suffix(ext) for ext in (".srt", ".vtt")]
        times = [c.stat().st_mtime_ns for c in captions]
        verbatim = engine.transcribe(moved, False, verbatim=True, offline=True, expected_digest=result["digest"])
        for file in [verbatim, *captions]:
            self.assertIn("[speaker_0] Um, uh-huh $15.50.", file.read_text())
        self.assertEqual(times, [c.stat().st_mtime_ns for c in captions])
        self.assertEqual(engine.preview(moved, True)["state"], "complete")
        captions[0].unlink()
        self.assertEqual(engine.preview(moved)["missing"], [".srt"])
        engine.transcribe(moved, False, offline=True, expected_digest=result["digest"])
        self.assertEqual(engine.preview(moved)["state"], "complete")

    def test_preview_busy_legacy_uncertain_and_damaged(self):
        with self.job.lock():
            self.assertEqual(engine.preview(self.media)["state"], "busy")
        old = storage.legacy_path(self.media)
        old.mkdir()
        self.assertEqual(engine.preview(self.media)["state"], "legacy")
        self.assertEqual(list(old.iterdir()), [])
        old.rmdir()
        self.job.marker.write_bytes(self.receipt)
        self.assertEqual(engine.preview(self.media)["state"], "uncertain")
        self.job.save_reply(self.raw)
        self.job.checksum.write_text("corrupt")
        self.assertEqual(engine.preview(self.media)["state"], "damaged")

    def test_preview_settings_and_output_conflicts(self):
        srt = self.media.with_suffix(".srt")
        srt.write_text("my edit")
        self.assertEqual(engine.preview(self.media)["state"], "conflict")
        self.job.marker.write_bytes(self.receipt)
        self.job.save_reply(self.raw)
        self.assertEqual(engine.preview(self.media)["state"], "conflict")
        for option in (dict(language_code="spa"),dict(diarize=False),dict(model_id="scribe_v2")):
            receipt = json.loads(self.receipt)
            receipt["settings"].update(option)
            self.job.marker.write_text(json.dumps(receipt))
            self.assertEqual(engine.preview(self.media)["state"], "mismatch")
        self.assertEqual(srt.read_text(), "my edit")

    def test_recovery_cannot_fall_back_to_submission(self):
        self.job.marker.write_bytes(self.receipt)
        self.job.save_reply(self.raw)
        result = engine.preview(self.media)
        self.assertEqual(result["state"], "recover")
        for p in (self.job.marker, self.job.checksum, self.job.response):
            p.unlink()
        with self.assertRaisesRegex(ValueError, "offline recovery"):
            engine.transcribe(self.media, False, offline=True, expected_digest=result["digest"])

    def test_explicit_submission_rechecks_digest_receipt_and_outputs(self):
        digest = engine.preview(self.media)["digest"]
        self.media.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "changed"):
            engine.transcribe(self.media, False, expected_digest=digest)
        self.media.write_bytes(b"fixture")
        with patch.object(engine, "prepare", side_effect=lambda *_: self.media.with_suffix(".vtt").touch()):
            with self.assertRaisesRegex(ValueError, "need review"):
                engine.transcribe(self.media, False, expected_digest=digest)
        self.job.marker.write_bytes(self.receipt)
        with self.assertRaisesRegex(ValueError, "Uncertain"):
            engine.transcribe(self.media, False, expected_digest=digest)

    def test_only_explicit_submission_uses_transport(self):
        with patch.object(engine, "key", return_value="fixture-secret"), patch.object(engine, "prepare"), \
                patch.object(engine, "curl_send", return_value=self.raw) as send:
            result = engine.preview(self.media)
            send.assert_not_called()
            engine.transcribe(self.media, False, expected_digest=result["digest"])
            self.assertEqual(engine.preview(self.media)["state"], "complete")
            engine.transcribe(self.media, False, offline=True, expected_digest=result["digest"])
            send.assert_called_once()

    def test_preview_rejects_unsupported_media(self):
        for tracks in ([], [{"codec_type": "audio"}]*2):
            with patch.object(engine, "probe", return_value={"streams": tracks, "format": {"duration":"1"}}):
                self.assertEqual(engine.preview(self.media)["state"], "unsupported")

    def test_filter_change_cannot_bypass_existing_transcript_review(self):
        target = engine.text_target(self.media, False)
        target.write_text("prior work")
        self.assertEqual(engine.preview(self.media, True)["state"], "conflict")
        with self.assertRaisesRegex(ValueError, "need review"):
            engine.transcribe(self.media, False, verbatim=True, expected_digest=self.job.digest)
        self.assertEqual(target.read_text(), "prior work")

    def test_unconfirmed_transport_stops_after_first_attempt(self):
        with patch.object(engine, "key", return_value="fixture-secret"), patch.object(engine, "prepare"), \
                patch.object(engine, "curl_send", side_effect=TimeoutError) as send:
            result = engine.preview(self.media)
            with self.assertRaises(TimeoutError):
                engine.transcribe(self.media, False, expected_digest=result["digest"])
            self.assertEqual(engine.preview(self.media)["state"], "uncertain")
            with self.assertRaisesRegex(ValueError, "Uncertain"):
                engine.transcribe(self.media, False, expected_digest=result["digest"])
            send.assert_called_once()
