"""One local file through Scribe v3.

No duration or monthly spend caps. The user tracks their own account usage.
Cost is reported after the run.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from pathlib import Path

_APP = Path(__file__).resolve().parents[1]
for _entry in (_APP, _APP / "helpers"):
    _text = str(_entry)
    if _text not in sys.path:
        sys.path.insert(0, _text)

from audio_upload import prepare as prepare_aac
import storage
from engine import SETTINGS, acquire, probe as probe_media_file, publish
from render_scribe import normalize
from usage import V3_CREDITS_PER_MINUTE, v3_credit_estimate

from .key import require_key, resolve as resolve_key
from .transcript import format_payload, language_code
from .transport import (
    CredentialLeak,
    StdlibTransport,
    assert_scribe_v3,
    credit_counters,
    credits_remaining,
    ensure_no_key,
    raise_for_status,
    read_json,
    speech_request,
    subscription_request,
)


def speech_settings(*, diarize: bool, lang: str | None = None) -> dict:
    settings = dict(SETTINGS)
    settings["diarize"] = bool(diarize)
    settings["language_code"] = language_code(lang)
    if settings.get("model_id") != "scribe_v3":
        raise ValueError("scribe_v3 is required.")
    return settings


def publish_private(path: Path, data: bytes) -> None:
    previous = os.umask(0o077)
    try:
        publish(path, data, exclusive=True)
    finally:
        os.umask(previous)



def fetch_credits(transport, credential: str) -> tuple[int, int]:
    status, body = transport.exchange(subscription_request(credential))
    ensure_no_key(body, credential)
    raise_for_status(status)
    return credit_counters(read_json(body))


def cost_line(before: tuple[int, int], after: tuple[int, int] | None, seconds) -> str:
    used_before, limit_before = before
    remaining_before = credits_remaining(used_before, limit_before)
    estimate = v3_credit_estimate(seconds)
    estimate_line = f"Estimate: {estimate} credits at {V3_CREDITS_PER_MINUTE} per minute."
    if after is None:
        return (
            f"Credits {remaining_before} before. "
            f"Used {used_before} of {limit_before}. {estimate_line} "
            "The after balance was unavailable."
        )
    used_after, limit_after = after
    remaining_after = credits_remaining(used_after, limit_after)
    return (
        f"Credits {remaining_before} before, {remaining_after} after. "
        f"Used {used_before} -> {used_after} of {limit_after}. {estimate_line}"
    )


def refuse_existing(transcript_path: Path, response_path: Path) -> None:
    if os.path.lexists(transcript_path) or os.path.lexists(response_path):
        raise ValueError("Existing transcript or response needs review before another paid job.")


def transcribe(
    path,
    *,
    out=None,
    diarize=False,
    lang="eng",
    transport=None,
    credential=None,
    prepare_audio=None,
    probe_media=None,
    allow_keychain=True,
    offline=False,
):
    path = Path(path).expanduser().resolve(strict=True)
    transcript_path = Path(out).expanduser().absolute() if out else path.with_suffix(".txt")
    response_path = transcript_path.with_suffix(".json")
    if transcript_path == path or response_path == path:
        raise ValueError("Choose a media file whose transcript names do not replace it.")
    refuse_existing(transcript_path, response_path)

    if transcript_path.suffix.lower() != ".txt" or transcript_path == response_path:
        raise ValueError("Choose a .txt output.")
    storage.initialize()
    transport = transport or StdlibTransport()
    # Preserve speakers for later caption export even when the reading copy omits labels.
    settings = speech_settings(diarize=True, lang=lang)
    before = None

    def authorize():
        nonlocal before, credential
        credential = (resolve_key(allow_keychain=allow_keychain)
                      if credential is None else require_key(credential))
        before = fetch_credits(transport, credential)
        return credential

    def send(audio, secret, fields):
        status, body = transport.exchange(speech_request(secret, audio.read_bytes(), fields))
        ensure_no_key(body, secret)
        raise_for_status(status)
        assert_scribe_v3(read_json(body), secret)
        return body

    job, offset, duration = acquire(
        path, intake_only=False, offline=offline, settings=settings,
        outputs=(transcript_path, response_path, path.with_suffix(".srt"),
                 path.with_suffix(".vtt"), path.with_name(path.stem + "_Transcript.txt")),
        probe_media=probe_media or probe_media_file, prepare_audio=prepare_audio or prepare_aac,
        authorize=authorize, send=send)
    body = job.reply()
    payload = read_json(body)
    length = json.loads(job.marker.read_bytes())["upload"]["duration"]
    # Shared timing check; reading TXT uses the CLI segmenter.
    normalize(body, offset, duration)
    text = format_payload(payload, diarize=bool(diarize))
    if credential and credential in text:
        raise CredentialLeak("Unexpected credential in service response.")
    publish_private(response_path, json.dumps(payload, indent=2).encode() + b"\n")
    publish_private(transcript_path, text.encode())

    if before is None:
        return transcript_path, "Recovered from local receipt. No upload."
    after = None
    try:
        after = fetch_credits(transport, credential)
    except CredentialLeak:
        raise
    except ValueError:
        after = None
    return transcript_path, cost_line(before, after, length)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Transcribe one local file with ElevenLabs Scribe v3."
    )
    parser.add_argument("path", type=Path)
    parser.add_argument("out", nargs="?", type=Path, help="output .txt (default: <file stem>.txt)")
    parser.add_argument("--diarize", action="store_true", help="Label speakers as S1, S2, ...")
    parser.add_argument("--offline", action="store_true", help="Only use an existing local receipt")
    parser.add_argument("--lang", default="eng", help="language code (default: eng; en maps to eng)")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        transcript, cost = transcribe(
            args.path,
            out=args.out,
            diarize=args.diarize,
            lang=args.lang,
            offline=args.offline,
        )
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        message = str(error).strip() or "Transcription failed."
        sys.exit(message)
    print(transcript)
    print(cost)


if __name__ == "__main__":
    main()
