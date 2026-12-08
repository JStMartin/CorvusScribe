import inspect
import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal, ROUND_HALF_UP
from io import StringIO
from pathlib import Path
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

from cli import key as key_mod
from cli import run as run_mod
from cli.key import from_env, resolve
from cli.run import main, speech_settings, transcribe
from cli.transcript import format_payload
from cli.transport import (
    API_HOST,
    HTTPCall,
    SPEECH_URL,
    StdlibTransport,
    form_fields,
)
from engine import SETTINGS
from usage import V3_CREDITS_PER_MINUTE, v3_credit_estimate

KEY = "test-key-value"
HELLO = {
    "language_code": "eng",
    "language_probability": 1,
    "text": "Hello",
    "words": [
        {"text": "Hello", "start": 0.0, "end": 0.4, "type": "word", "speaker_id": "speaker_0"},
    ],
}
DIALOGUE = {
    "language_code": "eng",
    "language_probability": 1,
    "text": "Hi. Yes.",
    "words": [
        {"text": "Hi.", "start": 0.0, "end": 0.3, "type": "word", "speaker_id": "speaker_0"},
        {"text": " ", "start": 0.3, "end": 0.3, "type": "spacing", "speaker_id": "speaker_0"},
        {"text": "Yes.", "start": 1.5, "end": 1.9, "type": "word", "speaker_id": "speaker_1"},
    ],
}


def speech(payload, status=200):
    return status, json.dumps(payload).encode()


def subscription(used, limit=10000, status=200):
    body = json.dumps({"character_count": used, "character_limit": limit, "tier": "starter"}).encode()
    return status, body


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def exchange(self, call):
        self.calls.append(call)
        if not self.responses:
            raise AssertionError(f"unexpected {call}")
        return self.responses.pop(0)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        root_patch = patch.object(run_mod.storage, "ROOT", self.root / "data")
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.media = self.root / "interview.mp4"
        self.media.write_bytes(b"source-bytes")
        self.tracks = []

    def probe(self, source="90", prepared=None):
        prepared = source if prepared is None else prepared

        def probe_media(path):
            duration = prepared if Path(path).name == "audio.m4a" else source
            return {
                "streams": [
                    {"index": 0, "codec_type": "video"},
                    {
                        "index": 1,
                        "codec_type": "audio",
                        "channels": 1,
                        "duration": duration,
                        "start_time": "0",
                    },
                ],
                "format": {"duration": duration, "start_time": "0"},
            }

        return probe_media

    def prepare(self, payload=b"AACDATA"):
        def prepare_audio(source, track, target):
            self.tracks.append(track["index"])
            target.write_bytes(payload)

        return prepare_audio

    def options(self, responses, **overrides):
        transport = FakeTransport(responses)
        opts = dict(
            transport=transport,
            credential=KEY,
            probe_media=self.probe(),
            prepare_audio=self.prepare(),
            allow_keychain=False,
        )
        opts.update(overrides)
        return transport, opts

    def test_env_key_prefers_corvus_name(self):
        self.assertEqual(
            from_env({"CORVUS_ELEVENLABS_API_KEY": "primary-key", "ELEVENLABS_API_KEY": "other-key"}),
            "primary-key",
        )
        self.assertEqual(
            from_env({"CORVUS_ELEVENLABS_API_KEY": "", "ELEVENLABS_API_KEY": "fallback-key"}),
            "fallback-key",
        )
        with self.assertRaises(ValueError) as caught:
            resolve({"CORVUS_ELEVENLABS_API_KEY": " bad"}, allow_keychain=False)
        self.assertEqual(str(caught.exception), "Set CORVUS_ELEVENLABS_API_KEY or ELEVENLABS_API_KEY.")

    def test_keychain_is_darwin_only(self):
        with patch.object(key_mod.platform, "system", return_value="Linux"):
            self.assertIsNone(key_mod.from_keychain())
        with patch.object(key_mod.platform, "system", return_value="Darwin"), patch(
            "cli.key.subprocess.run"
        ) as run:
            run.return_value = type("R", (), {"returncode": 0, "stdout": "keychain-secret\n"})()
            self.assertEqual(key_mod.from_keychain(), "keychain-secret")
            self.assertEqual(run.call_args.args[0][0], "/usr/bin/security")

    def test_form_booleans_and_opt_in_diarize(self):
        original = dict(SETTINGS)
        fields = dict(form_fields(speech_settings(diarize=False)))
        self.assertEqual(fields["model_id"], "scribe_v3")
        self.assertEqual(fields["diarize"], "false")
        self.assertEqual(fields["tag_audio_events"], "true")
        self.assertEqual(fields["use_multi_channel"], "false")
        self.assertEqual(fields["no_verbatim"], "false")
        self.assertEqual(dict(form_fields(speech_settings(diarize=True)))["diarize"], "true")
        self.assertEqual(dict(form_fields(speech_settings(diarize=False, lang="en")))["language_code"], "eng")
        self.assertEqual(SETTINGS, original)
        self.assertTrue(SETTINGS["diarize"])

    def test_success_writes_txt_json_and_cost_without_spend_caps(self):
        transport, opts = self.options([subscription(1000), speech(HELLO), subscription(1500)])
        # Long file would have been refused by the old proposal; this path allows it.
        opts["probe_media"] = self.probe("7260")
        transcript, cost = transcribe(self.media, **opts)
        self.assertEqual(transcript.read_text(), "[00:00:00] Hello\n")
        saved = json.loads(transcript.with_suffix(".json").read_text())
        self.assertEqual(saved["text"], "Hello")
        self.assertIn("Credits 9000 before, 8500 after.", cost)
        self.assertIn("Estimate: 2219 credits at 18.34 per minute.", cost)
        self.assertEqual(self.tracks, [1])
        post = transport.calls[1]
        self.assertEqual(post.url, SPEECH_URL)
        self.assertEqual(post.connect_timeout, 30)
        self.assertEqual(post.max_time, 7200)
        self.assertIn(b'name="model_id"\r\n\r\nscribe_v3\r\n', post.body)
        self.assertIn(b"AACDATA", post.body)
        for call in transport.calls:
            self.assertEqual(call.headers["xi-api-key"], KEY)
            self.assertNotIn(KEY.encode(), call.body or b"")
        self.assertNotIn(KEY, transcript.read_text() + cost)

    def test_no_allow_long_flag_and_no_usage_ledger(self):
        source = inspect.getsource(run_mod)
        self.assertNotIn("allow-long", source)
        self.assertNotIn("allow_long", source)
        self.assertNotIn("usage.json", source)
        self.assertNotIn("FILE_LIMIT", source)
        self.assertNotIn("MONTH_LIMIT", source)
        self.assertNotIn("MAX_FILE_MINUTES", source)
        self.assertNotIn("MAX_MONTH_MINUTES", source)

    def test_diarize_labels_s1_and_s2(self):
        transport, opts = self.options(
            [subscription(1000), speech(DIALOGUE), subscription(1000)], diarize=True
        )
        transcript, _cost = transcribe(self.media, **opts)
        self.assertEqual(transcript.read_text(), "[00:00:00] S1: Hi.\n[00:00:01] S2: Yes.\n")
        self.assertIn(b'name="diarize"\r\n\r\ntrue\r\n', transport.calls[1].body)

    def test_format_matches_media_analysis_segmenting(self):
        text = format_payload(DIALOGUE, diarize=True)
        self.assertEqual(text, "[00:00:00] S1: Hi.\n[00:00:01] S2: Yes.\n")

    def test_named_model_other_than_v3_is_rejected(self):
        payload = json.loads(json.dumps(HELLO))
        payload["extra"] = {"model_name": "scribe_v2"}
        transport, opts = self.options([subscription(1), speech(payload)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertIn("does not fall back to scribe_v2", str(caught.exception))
        self.assertFalse(self.media.with_suffix(".txt").exists())
        self.assertEqual(len(transport.calls), 2)

    def test_401_and_429_are_clear(self):
        _transport, opts = self.options([subscription(0, status=401)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "ElevenLabs rejected the API key (401).")

        _transport, opts = self.options([subscription(1), (429, b"slow down please")])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "ElevenLabs rate limit reached (429).")
        self.assertNotIn("slow down", str(caught.exception))

    def test_response_containing_the_key_is_rejected(self):
        body = speech(HELLO)[1] + KEY.encode()
        _transport, opts = self.options([subscription(1), (200, body)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Unexpected credential in service response.")
        self.assertNotIn(KEY, str(caught.exception))
        self.assertFalse(self.media.with_suffix(".json").exists())

    def test_duration_mismatch_skips_upload(self):
        transport, opts = self.options([], probe_media=self.probe("90", "91"))
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Audio coverage or source file changed during preparation.")
        self.assertEqual(transport.calls, [])

    def test_existing_output_blocks_a_second_paid_call(self):
        _transport, opts = self.options([subscription(1), speech(HELLO), subscription(1)])
        transcribe(self.media, **opts)
        transport, opts = self.options([subscription(1), speech(HELLO), subscription(1)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertIn("needs review", str(caught.exception))
        self.assertEqual(transport.calls, [])

    def test_mac_engine_still_owns_curl_and_default_diarize(self):
        import engine

        self.assertIn('"/usr/bin/curl"', inspect.getsource(engine.curl_send))
        self.assertIn('"/usr/bin/security"', inspect.getsource(engine.key))
        self.assertTrue(engine.SETTINGS["diarize"])
        for path in (APP / "cli").rglob("*.py"):
            text = path.read_text()
            self.assertNotIn('["/usr/bin/curl"', text)
            self.assertNotIn("subprocess.run([\"/usr/bin/curl\"", text)

    def test_restore_after_move_uses_no_network(self):
        _, opts = self.options([subscription(1), speech(HELLO), subscription(2)])
        transcribe(self.media, **opts)
        moved = self.media.rename(self.root / "renamed.mp4")
        transport, opts = self.options([])
        output, cost = transcribe(moved, **opts)
        self.assertIn("Hello", output.read_text())
        self.assertIn("No upload", cost)
        self.assertFalse(transport.calls)

    def test_interrupted_cli_blocks_both_paths(self):
        import engine
        _, opts = self.options([subscription(1), (429, b"limited")])
        with self.assertRaises(ValueError):
            transcribe(self.media, **opts)
        transport, opts = self.options([])
        with self.assertRaisesRegex(ValueError, "Uncertain"):
            transcribe(self.media, **opts)
        with patch.object(engine, "probe", self.probe()), self.assertRaisesRegex(ValueError, "Uncertain"):
            engine.transcribe(self.media, True)
        self.assertFalse(transport.calls)

    def test_v3_estimate_matches_usage_formula(self):
        self.assertEqual(V3_CREDITS_PER_MINUTE, Decimal("18.34"))
        self.assertEqual(
            v3_credit_estimate(Decimal(90)),
            (Decimal(90) / 60 * Decimal("18.34")).quantize(Decimal(1), rounding=ROUND_HALF_UP),
        )

    def test_stdlib_transport_host_lock(self):
        calls = {}

        class Sock:
            def settimeout(self, value):
                calls["read_timeout"] = value

        class Response:
            status = 200

            def read(self):
                return b"{}"

        class Connection:
            def __init__(self, host, port=None, timeout=None, context=None):
                calls["host"] = host
                calls["connect_timeout"] = timeout
                self.sock = Sock()

            def connect(self):
                return None

            def request(self, method, path, body=None, headers=None):
                return None

            def getresponse(self):
                return Response()

            def close(self):
                calls["closed"] = True

        call = HTTPCall("POST", SPEECH_URL, {"xi-api-key": KEY}, b"body", 30, 7200)
        with patch("cli.transport.http.client.HTTPSConnection", Connection):
            status, body = StdlibTransport().exchange(call)
        self.assertEqual((status, body), (200, b"{}"))
        self.assertEqual(calls["host"], API_HOST)
        self.assertEqual(calls["connect_timeout"], 30)
        self.assertEqual(calls["read_timeout"], 7200)
        self.assertNotIn(KEY, repr(call))

        with patch("cli.transport.http.client.HTTPSConnection", Connection):
            with self.assertRaises(ValueError) as caught:
                StdlibTransport().exchange(HTTPCall("GET", "https://example.com/x", {}, None, 30, 60))
        self.assertIn("unexpected host", str(caught.exception))

    def test_cli_entry_wires_diarize_and_hides_the_key(self):
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in {"CORVUS_ELEVENLABS_API_KEY", "ELEVENLABS_API_KEY"}
        }
        env["ELEVENLABS_API_KEY"] = "cli-key"
        allowed = FakeTransport([subscription(1000), speech(DIALOGUE), subscription(1100)])
        output = StringIO()
        with patch.dict(os.environ, env, clear=True), \
                patch.object(run_mod, "StdlibTransport", lambda: allowed), \
                patch.object(run_mod, "probe_media_file", self.probe("90")), \
                patch.object(run_mod, "prepare_aac", self.prepare()), \
                patch("sys.stdout", output):
            main([str(self.media), "--diarize"])
        text = self.media.with_suffix(".txt").read_text()
        self.assertIn("[00:00:00] S1: Hi.", text)
        self.assertEqual(allowed.calls[1].headers["xi-api-key"], "cli-key")
        self.assertNotIn("cli-key", output.getvalue())
        self.assertNotIn("cli-key", text)


if __name__ == "__main__":
    unittest.main()
