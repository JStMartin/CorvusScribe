"""Linux command line for one local Scribe v3 file.

Proposal, awaiting integration. The Mac app does not call this module.
Install does not bundle it. Diarization is off unless requested. The reading
clock is whole seconds; word times stay in the raw JSON.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
for _entry in (_ROOT / "helpers", _ROOT):
    _text = str(_entry)
    if _text not in sys.path:
        sys.path.insert(0, _text)

import argparse
import fcntl
import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal, InvalidOperation

from audio_upload import prepare as prepare_aac
from engine import SETTINGS, fingerprint, probe as probe_media_file, publish
from render_scribe import cues, normalize, stamp
from scribe_io import (
    CredentialLeak,
    StdlibTransport,
    api_key_from_env,
    require_key,
    assert_scribe_v3,
    credit_counters,
    credits_remaining,
    ensure_no_key,
    raise_for_status,
    read_json,
    speech_request,
    subscription_request,
)
from usage import V3_CREDITS_PER_MINUTE, v3_credit_estimate

FILE_LIMIT_MINUTES = Decimal(120)
MONTH_LIMIT_MINUTES = Decimal(600)


def default_usage_path() -> Path:
    return Path.home() / ".config" / "scribe" / "usage.json"


def current_month(moment: datetime | None = None) -> str:
    moment = moment or datetime.now().astimezone()
    return f"{moment.year:04d}-{moment.month:02d}"


def speech_settings(diarize: bool) -> dict:
    settings = dict(SETTINGS)
    settings["diarize"] = bool(diarize)
    if settings.get("model_id") != "scribe_v3":
        raise ValueError("scribe_v3 is required.")
    return settings


def clock(seconds: float) -> str:
    """[HH:MM:SS], rounded half up from the shared millisecond stamp."""
    base, milliseconds = stamp(float(seconds)).split(".")
    hours, minutes, secs = (int(part) for part in base.split(":"))
    if int(milliseconds) >= 500:
        secs += 1
        if secs == 60:
            secs = 0
            minutes += 1
            if minutes == 60:
                minutes = 0
                hours += 1
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def speaker_label(speaker_id: str) -> str:
    prefix = "speaker_"
    if speaker_id.startswith(prefix) and speaker_id[len(prefix):].isdigit():
        return f"S{int(speaker_id[len(prefix):]) + 1}"
    return speaker_id


def format_transcript(transcript, *, diarize: bool) -> str:
    rows = []
    for cue in cues(transcript):
        body = cue["text"].replace("\r", " ").replace("\n", " ").strip()
        if not body:
            continue
        prefix = f"[{clock(cue['start'])}]"
        speaker = cue.get("speaker")
        if diarize and isinstance(speaker, str) and speaker:
            rows.append(f"{prefix} {speaker_label(speaker)}: {body}")
        else:
            rows.append(f"{prefix} {body}")
    if not rows:
        raise ValueError("Scribe returned invalid timed speech.")
    return "\n\n".join(rows) + "\n"


def media_minutes(seconds) -> Decimal:
    try:
        length = Decimal(str(seconds)) / Decimal(60)
    except InvalidOperation:
        raise ValueError("Choose a file with a positive duration.")
    if not length.is_finite():
        raise ValueError("Choose a file with a positive duration.")
    return length


def guard_file(length: Decimal, allow_long: bool) -> None:
    if length <= 0:
        raise ValueError("Choose a file with a positive duration.")
    if not allow_long and length > FILE_LIMIT_MINUTES:
        raise ValueError(
            f"File is {length:.2f} min. Refusing anything over 120 min without --allow-long."
        )


def guard_month(length: Decimal, used: Decimal, allow_long: bool) -> None:
    if not allow_long and used + length > MONTH_LIMIT_MINUTES:
        raise ValueError(
            f"This month is {used:.2f} min. Refusing past 600 min without --allow-long."
        )


def month_total(data: dict, month: str) -> Decimal:
    try:
        value = Decimal(str(data["months"].get(month, "0")))
    except (InvalidOperation, AttributeError, TypeError):
        raise ValueError("Usage record needs review.")
    if not value.is_finite() or value < 0:
        raise ValueError("Usage record needs review.")
    return value


@contextmanager
def locked_usage(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    os.chmod(path, 0o600)
    handle = os.fdopen(descriptor, "r+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        raw = handle.read()
        try:
            data = {"months": {}} if not raw.strip() else json.loads(raw)
        except json.JSONDecodeError:
            raise ValueError("Usage record needs review.")
        if not isinstance(data, dict) or not isinstance(data.get("months"), dict):
            raise ValueError("Usage record needs review.")
        state = {"data": data, "save": False}
        yield state
        if state["save"]:
            handle.seek(0)
            handle.truncate()
            json.dump(state["data"], handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        handle.close()


def refuse_existing(transcript_path: Path, response_path: Path) -> None:
    if transcript_path.exists() or response_path.exists():
        raise ValueError("Existing transcript or response needs review before another paid job.")


def publish_private(path: Path, data: bytes) -> None:
    previous = os.umask(0o077)
    try:
        publish(path, data)
    finally:
        os.umask(previous)
    os.chmod(path, 0o600)


def audio_facts(path: Path, probe_media):
    facts = probe_media(path)
    tracks = [stream for stream in facts["streams"] if stream.get("codec_type") == "audio"]
    if len(tracks) != 1:
        raise ValueError("Choose a file with one audio track.")
    duration = float(facts["format"]["duration"])
    offset = max(
        0.0,
        float(tracks[0].get("start_time", 0)) - float(facts["format"].get("start_time", 0)),
    )
    return tracks[0], duration, offset


def fetch_credits(transport, credential: str) -> tuple[int, int]:
    status, body = transport.exchange(subscription_request(credential))
    ensure_no_key(body, credential)
    raise_for_status(status)
    return credit_counters(read_json(body))


def cost_line(before: tuple[int, int], after: tuple[int, int] | None, estimate) -> str:
    used_before, limit_before = before
    remaining_before = credits_remaining(used_before, limit_before)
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


def transcribe(
    path,
    *,
    diarize=False,
    allow_long=False,
    transport=None,
    credential=None,
    usage_path=None,
    moment=None,
    prepare_audio=None,
    probe_media=None,
):
    path = Path(path).expanduser().resolve(strict=True)
    credential = require_key(api_key_from_env() if credential is None else credential)
    transport = transport or StdlibTransport()
    prepare_audio = prepare_audio or prepare_aac
    probe_media = probe_media or probe_media_file
    usage_path = default_usage_path() if usage_path is None else Path(usage_path)
    month = current_month(moment)
    transcript_path = path.with_suffix(".txt")
    response_path = path.with_suffix(".json")
    if transcript_path == path or response_path == path:
        raise ValueError("Choose a media file whose transcript names do not replace it.")
    refuse_existing(transcript_path, response_path)

    _track, duration, _offset = audio_facts(path, probe_media)
    guard_file(media_minutes(duration), allow_long)

    with locked_usage(usage_path) as ledger:
        refuse_existing(transcript_path, response_path)
        used = month_total(ledger["data"], month)
        guard_month(media_minutes(duration), used, allow_long)
        source_hash = fingerprint(path)
        with tempfile.TemporaryDirectory(prefix=".scribe-") as temporary:
            audio = Path(temporary) / "audio.m4a"
            track, duration, offset = audio_facts(path, probe_media)
            prepare_audio(path, track, audio)
            length = float(probe_media(audio)["format"]["duration"])
            expected = float(track.get("duration", duration - offset))
            if abs(length - expected) > 0.15 or length <= 0 or fingerprint(path) != source_hash:
                raise ValueError("Audio coverage or source file changed during preparation.")
            prepared_minutes = media_minutes(length)
            guard_file(prepared_minutes, allow_long)
            guard_month(prepared_minutes, used, allow_long)
            file_bytes = audio.read_bytes()
        settings = speech_settings(diarize)
        before = fetch_credits(transport, credential)
        status, body = transport.exchange(speech_request(credential, file_bytes, settings))
        ensure_no_key(body, credential)
        raise_for_status(status)
        payload = read_json(body)
        assert_scribe_v3(payload, credential)
        text = format_transcript(normalize(body, offset, duration), diarize=bool(diarize))
        if credential in text:
            raise CredentialLeak("Unexpected credential in service response.")
        publish_private(response_path, body)
        publish_private(transcript_path, text.encode())
        updated = used + prepared_minutes
        ledger["data"]["months"][month] = format(updated, "f")
        ledger["save"] = True

    after = None
    try:
        after = fetch_credits(transport, credential)
    except CredentialLeak:
        raise
    except ValueError:
        after = None
    estimate = v3_credit_estimate(length)
    return transcript_path, cost_line(before, after, estimate)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Transcribe one local file with ElevenLabs Scribe v3 (Linux proposal)."
    )
    parser.add_argument("path", type=Path)
    parser.add_argument("--diarize", action="store_true", help="Label speakers as S1, S2, ...")
    parser.add_argument(
        "--allow-long",
        action="store_true",
        help="Allow a file over 120 min or a month past 600 min",
    )
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        transcript, cost = transcribe(args.path, diarize=args.diarize, allow_long=args.allow_long)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        message = str(error).strip() or "Transcription failed."
        sys.exit(message)
    print(transcript)
    print(cost)


if __name__ == "__main__":
    main()
