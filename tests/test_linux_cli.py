import inspect
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from io import StringIO
from pathlib import Path
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

import linux_cli
from engine import SETTINGS
from linux_cli import main, speech_settings, transcribe
from scribe_io import (
    API_HOST,
    HTTPCall,
    SPEECH_URL,
    StdlibTransport,
    api_key_from_env,
    form_fields,
)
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


class LinuxCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.media = self.root / "interview.mp4"
        self.media.write_bytes(b"source-bytes")
        self.usage = self.root / "usage.json"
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
            usage_path=self.usage,
            probe_media=self.probe(),
            prepare_audio=self.prepare(),
            moment=datetime(2026, 12, 5, tzinfo=timezone.utc),
        )
        opts.update(overrides)
        return transport, opts

    def test_env_key_prefers_corvus_name_and_rejects_a_bad_value(self):
        self.assertEqual(
            api_key_from_env({"CORVUS_ELEVENLABS_API_KEY": "primary-key", "ELEVENLABS_API_KEY": "other-key"}),
            "primary-key",
        )
        self.assertEqual(
            api_key_from_env({"CORVUS_ELEVENLABS_API_KEY": "", "ELEVENLABS_API_KEY": "fallback-key"}),
            "fallback-key",
        )
        with self.assertRaises(ValueError) as caught:
            api_key_from_env({"CORVUS_ELEVENLABS_API_KEY": " bad", "ELEVENLABS_API_KEY": "good-key"})
        self.assertEqual(str(caught.exception), "Set CORVUS_ELEVENLABS_API_KEY or ELEVENLABS_API_KEY.")
        self.assertNotIn("good-key", str(caught.exception))
        with self.assertRaises(ValueError):
            api_key_from_env({"ELEVENLABS_API_KEY": "café-key"})

    def test_form_booleans_are_lowercase_and_model_stays_v3(self):
        original = dict(SETTINGS)
        fields = dict(form_fields(speech_settings(False)))
        self.assertEqual(fields["model_id"], "scribe_v3")
        self.assertEqual(fields["timestamps_granularity"], "word")
        self.assertEqual(fields["language_code"], "eng")
        self.assertEqual(fields["tag_audio_events"], "true")
        self.assertEqual(fields["use_multi_channel"], "false")
        self.assertEqual(fields["no_verbatim"], "false")
        self.assertEqual(fields["diarize"], "false")
        self.assertEqual(dict(form_fields(speech_settings(True)))["diarize"], "true")
        self.assertEqual(SETTINGS, original)
        self.assertTrue(SETTINGS["diarize"])

    def test_success_writes_txt_json_cost_and_usage_without_the_key(self):
        transport, opts = self.options([subscription(1000), speech(HELLO), subscription(1500)])
        transcript, cost = transcribe(self.media, **opts)
        self.assertEqual(transcript.read_text(), "[00:00:00] Hello\n")
        self.assertEqual(transcript.with_suffix(".json").read_bytes(), speech(HELLO)[1])
        self.assertEqual(
            cost,
            "Credits 9000 before, 8500 after. "
            "Used 1000 -> 1500 of 10000. "
            "Estimate: 28 credits at 18.34 per minute.",
        )
        saved = json.loads(self.usage.read_text())
        self.assertEqual(Decimal(saved["months"]["2026-12"]), Decimal("1.5"))
        self.assertEqual(self.tracks, [1])
        post = transport.calls[1]
        self.assertEqual([call.method for call in transport.calls], ["GET", "POST", "GET"])
        self.assertEqual(post.url, SPEECH_URL)
        self.assertEqual(transport.calls[0].url, "https://api.elevenlabs.io/v1/user/subscription")
        self.assertEqual(post.connect_timeout, 30)
        self.assertEqual(post.max_time, 7200)
        self.assertEqual(transport.calls[0].connect_timeout, 30)
        self.assertEqual(transport.calls[0].max_time, 60)
        body = post.body
        self.assertIn(b'name="model_id"\r\n\r\nscribe_v3\r\n', body)
        self.assertIn(b'name="diarize"\r\n\r\nfalse\r\n', body)
        self.assertIn(b'name="tag_audio_events"\r\n\r\ntrue\r\n', body)
        self.assertIn(b'name="use_multi_channel"\r\n\r\nfalse\r\n', body)
        self.assertIn(b'name="no_verbatim"\r\n\r\nfalse\r\n', body)
        self.assertIn(b'name="timestamps_granularity"\r\n\r\nword\r\n', body)
        self.assertIn(b'name="language_code"\r\n\r\neng\r\n', body)
        self.assertIn(b'filename="audio.m4a"', body)
        self.assertIn(b"Content-Type: audio/mp4\r\n", body)
        self.assertIn(b"AACDATA", body)
        for call in transport.calls:
            self.assertEqual(call.headers["xi-api-key"], KEY)
            self.assertNotIn(KEY.encode(), call.body or b"")
        blob = transcript.read_text() + cost + self.usage.read_text() + transcript.with_suffix(".json").read_text()
        self.assertNotIn(KEY, blob)
        for path in (transcript, transcript.with_suffix(".json"), self.usage):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_diarize_labels_s1_and_s2(self):
        transport, opts = self.options(
            [subscription(1000), speech(DIALOGUE), subscription(1000)], diarize=True
        )
        transcript, _cost = transcribe(self.media, **opts)
        self.assertEqual(
            transcript.read_text(),
            "[00:00:00] S1: Hi.\n\n[00:00:02] S2: Yes.\n",
        )
        self.assertIn(b'name="diarize"\r\n\r\ntrue\r\n', transport.calls[1].body)

    def test_spoken_model_name_is_not_a_model_field(self):
        payload = {
            "text": "scribe_v2",
            "words": [{"text": "scribe_v2", "start": 0.0, "end": 0.2, "type": "word"}],
        }
        _transport, opts = self.options([subscription(1), speech(payload), subscription(1)])
        transcript, _cost = transcribe(self.media, **opts)
        self.assertIn("scribe_v2", transcript.read_text())

    def test_named_model_other_than_v3_is_rejected(self):
        payload = json.loads(json.dumps(HELLO))
        payload["extra"] = {"model_name": "scribe_v2"}
        transport, opts = self.options([subscription(1), speech(payload)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(
            str(caught.exception),
            "The response names scribe_v2 instead of scribe_v3. "
            "This path does not fall back to scribe_v2.",
        )
        self.assertFalse(self.media.with_suffix(".txt").exists())
        self.assertFalse(self.media.with_suffix(".json").exists())
        self.assertEqual(len(transport.calls), 2)

    def test_scribe_v3_model_field_is_accepted(self):
        payload = json.loads(json.dumps(HELLO))
        payload["model_id"] = "scribe_v3"
        _transport, opts = self.options([subscription(1), speech(payload), subscription(1)])
        transcript, _cost = transcribe(self.media, **opts)
        self.assertTrue(transcript.is_file())

    def test_401_and_429_are_clear_and_do_not_echo_the_body(self):
        transport, opts = self.options([subscription(0, status=401)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "ElevenLabs rejected the API key (401).")
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(transport.calls[0].method, "GET")

        transport, opts = self.options([subscription(1), (429, b"slow down please")])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "ElevenLabs rate limit reached (429).")
        self.assertNotIn("slow down", str(caught.exception))
        self.assertFalse(self.media.with_suffix(".json").exists())

        transport, opts = self.options([subscription(1), (500, b"provider exploded")])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "ElevenLabs request failed (500).")
        self.assertNotIn("exploded", str(caught.exception))

    def test_response_containing_the_key_is_rejected(self):
        body = speech(HELLO)[1] + KEY.encode()
        _transport, opts = self.options([subscription(1), (200, body)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Unexpected credential in service response.")
        self.assertNotIn(KEY, str(caught.exception))
        self.assertFalse(self.media.with_suffix(".json").exists())
        recorded = self.usage.read_text().strip()
        self.assertTrue(recorded == "" or json.loads(recorded)["months"] == {})
        self.assertNotIn(KEY, recorded)

    def test_duration_mismatch_and_source_change_skip_upload(self):
        transport, opts = self.options([], probe_media=self.probe("90", "91"))
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Audio coverage or source file changed during preparation.")
        self.assertEqual(transport.calls, [])

        def tamper(source, track, target):
            source.write_bytes(b"changed")
            target.write_bytes(b"AACDATA")

        transport, opts = self.options([], prepare_audio=tamper)
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Audio coverage or source file changed during preparation.")
        self.assertEqual(transport.calls, [])

    def test_invalid_timing_uses_the_shared_renderer(self):
        payload = {
            "text": "Hello",
            "words": [{"text": "Hello", "start": 0.0, "end": 1000, "type": "word"}],
        }
        transport, opts = self.options([subscription(1), speech(payload)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Scribe returned invalid timed speech.")
        self.assertEqual(transport.calls[-1].method, "POST")
        self.assertFalse(self.media.with_suffix(".txt").exists())

    def test_spend_guards_and_allow_long(self):
        transport, opts = self.options([], probe_media=self.probe("7260"))
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertIn("over 120 min", str(caught.exception))
        self.assertNotIn(KEY, str(caught.exception))
        self.assertFalse(self.usage.exists())
        self.assertEqual(transport.calls, [])
        self.assertEqual(self.tracks, [])

        self.usage.write_text(json.dumps({"months": {"2026-12": "599"}}))
        transport, opts = self.options([])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertIn("past 600 min", str(caught.exception))
        self.assertEqual(transport.calls, [])
        self.assertEqual(json.loads(self.usage.read_text())["months"]["2026-12"], "599")

        self.usage.write_text(json.dumps({"months": {"2026-11": "999", "2026-12": "598.5"}}))
        transport, opts = self.options([subscription(10), speech(HELLO), subscription(10)])
        _transcript, _cost = transcribe(self.media, **opts)
        saved = json.loads(self.usage.read_text())["months"]
        self.assertEqual(Decimal(saved["2026-12"]), Decimal("600"))
        self.assertEqual(saved["2026-11"], "999")
        self.assertTrue(transport.calls)

    def test_allow_long_records_the_overage(self):
        self.usage.write_text(json.dumps({"months": {"2026-12": "600"}}))
        _transport, opts = self.options(
            [subscription(1), speech(HELLO), subscription(2)],
            probe_media=self.probe("7260"),
            allow_long=True,
        )
        transcribe(self.media, **opts)
        saved = json.loads(self.usage.read_text())
        self.assertEqual(Decimal(saved["months"]["2026-12"]), Decimal("721"))

    def test_existing_output_blocks_a_second_paid_call(self):
        _transport, opts = self.options([subscription(1), speech(HELLO), subscription(1)])
        transcribe(self.media, **opts)
        transport, opts = self.options([subscription(1), speech(HELLO), subscription(1)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertIn("needs review", str(caught.exception))
        self.assertEqual(transport.calls, [])

    def test_corrupt_usage_stops_before_upload(self):
        self.usage.write_text("{")
        transport, opts = self.options([subscription(1)])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Usage record needs review.")
        self.assertEqual(transport.calls, [])

    def test_after_balance_failure_keeps_the_transcript(self):
        _transport, opts = self.options([subscription(1000), speech(HELLO), (500, b"later")])
        transcript, cost = transcribe(self.media, **opts)
        self.assertEqual(transcript.read_text(), "[00:00:00] Hello\n")
        self.assertIn("Credits 9000 before.", cost)
        self.assertIn("The after balance was unavailable.", cost)
        self.assertIn("Estimate: 28 credits", cost)
        self.assertNotIn("later", cost)

    def test_key_in_the_after_balance_keeps_the_file_and_hides_the_key(self):
        _transport, opts = self.options([subscription(1000), speech(HELLO), (200, KEY.encode())])
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Unexpected credential in service response.")
        self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(self.media.with_suffix(".txt").read_text(), "[00:00:00] Hello\n")

    def test_one_audio_track_is_required(self):
        def two_tracks(path):
            return {
                "streams": [
                    {"index": 0, "codec_type": "audio", "channels": 1, "duration": "1"},
                    {"index": 1, "codec_type": "audio", "channels": 1, "duration": "1"},
                ],
                "format": {"duration": "1", "start_time": "0"},
            }

        _transport, opts = self.options([], probe_media=two_tracks)
        with self.assertRaises(ValueError) as caught:
            transcribe(self.media, **opts)
        self.assertEqual(str(caught.exception), "Choose a file with one audio track.")

    def test_linux_path_does_not_call_keychain_or_curl(self):
        bindir = self.root / "bin"
        bindir.mkdir()
        flag = self.root / "called"
        for name in ("security", "curl"):
            tool = bindir / name
            tool.write_text(f"#!/bin/sh\ntouch {flag}\n")
            tool.chmod(0o755)
        transport, opts = self.options([subscription(1), speech(HELLO), subscription(1)])
        with patch.dict(os.environ, {"PATH": str(bindir)}):
            transcribe(self.media, **opts)
        self.assertFalse(flag.exists())

    def test_mac_engine_still_owns_keychain_and_curl(self):
        import engine

        self.assertIn('"/usr/bin/security"', inspect.getsource(engine.key))
        self.assertIn('"/usr/bin/curl"', inspect.getsource(engine.transcribe))
        for name in ("linux_cli.py", "scribe_io.py"):
            text = (APP / name).read_text()
            self.assertNotIn("/usr/bin/curl", text)
            self.assertNotIn("/usr/bin/security", text)

    def test_v3_estimate_matches_the_usage_formula(self):
        self.assertEqual(V3_CREDITS_PER_MINUTE, Decimal("18.34"))
        for seconds in ("1", "60", "90", "7200", "0.4"):
            value = Decimal(seconds)
            expected = (value / 60 * Decimal("18.34")).quantize(Decimal(1), rounding=ROUND_HALF_UP)
            self.assertEqual(v3_credit_estimate(value), expected)
        self.assertEqual(v3_credit_estimate(Decimal(90)), Decimal(28))

    def test_stdlib_transport_timeouts_and_host_lock(self):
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
                calls["port"] = port
                calls["connect_timeout"] = timeout
                self.sock = Sock()

            def connect(self):
                calls["connected"] = True

            def request(self, method, path, body=None, headers=None):
                calls["method"] = method
                calls["path"] = path

            def getresponse(self):
                return Response()

            def close(self):
                calls["closed"] = True

        call = HTTPCall("POST", SPEECH_URL, {"xi-api-key": KEY}, b"body", 30, 7200)
        with patch("scribe_io.http.client.HTTPSConnection", Connection):
            status, body = StdlibTransport().exchange(call)
        self.assertEqual(status, 200)
        self.assertEqual(body, b"{}")
        self.assertEqual(calls["host"], API_HOST)
        self.assertEqual(calls["connect_timeout"], 30)
        self.assertEqual(calls["read_timeout"], 7200)
        self.assertEqual(calls["path"], "/v1/speech-to-text")
        self.assertTrue(calls["closed"])
        self.assertNotIn(KEY, repr(call))

        def explode(*_args, **_kwargs):
            raise AssertionError("connected")

        with patch("scribe_io.http.client.HTTPSConnection", explode):
            with self.assertRaises(ValueError) as caught:
                StdlibTransport().exchange(HTTPCall("GET", "https://example.com/x", {}, None, 30, 60))
        self.assertIn("unexpected host", str(caught.exception))

        class TimeoutConnection(Connection):
            def connect(self):
                raise TimeoutError("timed out")

        with patch("scribe_io.http.client.HTTPSConnection", TimeoutConnection):
            with self.assertRaises(ValueError) as caught:
                StdlibTransport().exchange(call)
        self.assertEqual(str(caught.exception), "Could not reach ElevenLabs.")
        self.assertNotIn(KEY, str(caught.exception))

    def test_cli_wires_diarize_allow_long_and_hides_the_key(self):
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in {"CORVUS_ELEVENLABS_API_KEY", "ELEVENLABS_API_KEY"}
        }
        env["ELEVENLABS_API_KEY"] = "cli-key"
        refused = FakeTransport([])
        output = StringIO()
        with patch.dict(os.environ, env, clear=True), \
                patch.object(linux_cli, "StdlibTransport", lambda: refused), \
                patch.object(linux_cli, "probe_media_file", self.probe("7260")), \
                patch.object(linux_cli, "prepare_aac", self.prepare()), \
                patch.object(linux_cli, "default_usage_path", lambda: self.usage), \
                patch("sys.stdout", output):
            with self.assertRaises(SystemExit) as caught:
                main([str(self.media)])
        self.assertIn("over 120 min", str(caught.exception.code))
        self.assertNotIn("cli-key", str(caught.exception.code))
        self.assertEqual(refused.calls, [])

        allowed = FakeTransport([subscription(1000), speech(DIALOGUE), subscription(1100)])
        output = StringIO()
        with patch.dict(os.environ, env, clear=True), \
                patch.object(linux_cli, "StdlibTransport", lambda: allowed), \
                patch.object(linux_cli, "probe_media_file", self.probe("90")), \
                patch.object(linux_cli, "prepare_aac", self.prepare()), \
                patch.object(linux_cli, "default_usage_path", lambda: self.usage), \
                patch("sys.stdout", output):
            main([str(self.media), "--diarize", "--allow-long"])
        text = self.media.with_suffix(".txt").read_text()
        self.assertIn("[00:00:00] S1: Hi.", text)
        self.assertIn("[00:00:02] S2: Yes.", text)
        self.assertIn(b'name="diarize"\r\n\r\ntrue\r\n', allowed.calls[1].body)
        self.assertEqual(allowed.calls[1].headers["xi-api-key"], "cli-key")
        shown = output.getvalue()
        self.assertIn("Credits", shown)
        self.assertNotIn("cli-key", shown)
        self.assertNotIn("cli-key", text)
        self.assertNotIn("cli-key", self.usage.read_text())


if __name__ == "__main__":
    unittest.main()
