"""Corvus Scribe CLI. Direct batch Scribe submission and local file delivery."""
import argparse
import math
import time
import zlib
import storage
from storage import fingerprint, publish
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from decimal import Decimal

from audio_upload import prepare
from subtitles import parse_local_cues, subtitle_files, reading_copy, stamp

SETTINGS = dict(model_id="scribe_v3", timestamps_granularity="word", diarize=True,
                language_code="eng", tag_audio_events=True, use_multi_channel=False, no_verbatim=False)


def key():
    value = os.environ.get("CORVUS_ELEVENLABS_API_KEY") or os.environ.get("ELEVENLABS_API_KEY")
    if not value:
        result = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "Corvus Scribe",
                                 "-a", "ElevenLabs", "-w"], capture_output=True, text=True)
        value = result.stdout.strip() if result.returncode == 0 else ""
    if not value or not value.isascii() or any(c.isspace() for c in value):
        raise ValueError("Set your ElevenLabs API key in the app menu (⌘,).")
    return value


def probe(path):
    return json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_format",
                                               "-show_streams", "-of", "json", str(path)], stderr=subprocess.PIPE))


def recording_info(facts):
    tracks = [s for s in facts["streams"] if s["codec_type"] == "audio"]
    if len(tracks) != 1:
        raise ValueError("Choose a file with one audio track.")
    duration = float(facts["format"]["duration"])
    offset = max(0, float(tracks[0].get("start_time", 0)) - float(facts["format"].get("start_time", 0)))
    length = float(tracks[0].get("duration", duration-offset))
    if not all(math.isfinite(v) for v in (duration, length, offset)) or min(length, duration) <= 0:
        raise ValueError("Cannot determine the recording duration.")
    return tracks[0], offset, duration, length


def check_settings(marker, settings, intake_only):
    receipt = json.loads(marker.read_text())
    model = receipt["settings"]["model_id"]
    if model != "scribe_v3" and not (intake_only and model == "scribe_v2"):
        raise ValueError("Existing receipt belongs to another model.")
    actual = receipt["settings"]
    if model == "scribe_v3" and (actual.get("language_code", "eng") != settings["language_code"]
            or (settings["diarize"] and not actual.get("diarize", True))):
        raise ValueError("Saved language or speaker settings differ. Review the receipt before resubmitting.")


def require_clear_outputs(outputs):
    if any(os.path.lexists(p) for p in outputs):
        raise ValueError("Existing transcripts or captions need review before starting a paid job.")


def acquire(path, *, intake_only, offline, settings, outputs, probe_media, prepare_audio,
            authorize, send, expected_digest=None):
    """One locked, receipt-protected submission path for all front ends."""
    track, offset, duration, expected = recording_info(probe_media(path))
    source_hash = fingerprint(path)
    if expected_digest is not None and expected_digest != source_hash:
        raise ValueError("The selected recording changed. Check it again.")
    job = storage.Job(source_hash)
    marker = job.marker
    with job.lock():
        if expected_digest is not None and not offline and os.path.lexists(storage.legacy_path(path)):
            raise ValueError("Older submission records found. Check the recording again.")
        storage.import_adjacent(path, job)
        state = job.state()
        if state == "uncertain":
            raise ValueError("Uncertain Scribe submission. Reconcile the receipt before retrying.")
        if state == "saved":
            check_settings(marker, settings, intake_only)
        else:
            if offline:
                raise ValueError("No saved response for offline recovery.")
            require_clear_outputs(outputs)
            with tempfile.TemporaryDirectory(dir=storage.ROOT / "Temporary", prefix=source_hash + "-") as temporary:
                audio = Path(temporary) / "audio.m4a"
                prepare_audio(path, track, audio)
                length = float(probe_media(audio)["format"]["duration"])
                if not math.isfinite(length) or abs(length - expected) > 0.15 or length <= 0 or fingerprint(path) != source_hash:
                    raise ValueError("Audio coverage or source file changed during preparation.")
                if expected_digest is not None:
                    require_clear_outputs(outputs)
                    if job.state() != "unsubmitted" or os.path.lexists(storage.legacy_path(path)):
                        raise ValueError("Submission records changed. Check the recording again.")
                credential = authorize()
                receipt = dict(source_sha256=source_hash,settings=settings,upload=dict(duration=length))
                publish(marker, json.dumps(receipt).encode(), exclusive=True)
                raw = send(audio, credential, settings)
                if credential.encode() in raw:
                    raise ValueError("Unexpected credential in service response.")
                job.save_reply(raw)
        return job, offset, duration


def curl_send(audio, credential, settings):
    fields = []
    for name,value in settings.items():
        fields.extend(["--form-string", f"{name}={str(value).lower() if isinstance(value,bool) else value}"])
    cmd = ["/usr/bin/curl","-q","--silent","--show-error","--fail","--connect-timeout","30",
           "--max-time","7200","-H","@-",*fields,"-F","file=@audio.m4a;type=audio/mp4",
           "https://api.elevenlabs.io/v1/speech-to-text"]
    return subprocess.check_output(cmd, cwd=audio.parent, input=("xi-api-key: "+credential+"\n").encode())


def text_target(path, verbatim):
    return path.with_name(path.stem + ("_Transcript_Verbatim.txt" if verbatim else "_Transcript.txt"))


def output_candidates(path, verbatim, desktop=False):
    paths = [text_target(path, verbatim), path.with_suffix(".srt"), path.with_suffix(".vtt"),
             path.with_suffix(".txt"), path.with_suffix(".json")]
    if desktop:
        paths.extend([text_target(path, not verbatim), path.with_name(path.stem + "_Transcript_Clean.txt")])
    return paths


def delivery_files(path, verbatim, srt, duration):
    txt = text_target(path, verbatim)
    if txt.is_symlink():
        raise ValueError("Unexpected output link")
    cues = parse_local_cues(srt.decode("utf-8-sig"), Decimal(str(duration)).quantize(Decimal(".001")))
    text = "\n\n".join(f"[{stamp(a)}] {body}" for a,b,body in cues)+"\n"
    files = {path.with_suffix(ext): value for ext,value in subtitle_files(cues).items()}
    files[txt] = text if verbatim else reading_copy(text)
    if not verbatim and text != files[txt] and txt.is_file() and txt.read_bytes() == text.encode():
        cleaned = txt.with_name(path.stem + "_Transcript_Clean.txt")
        files[cleaned] = files.pop(txt)
        txt = cleaned
    return txt, {target: value.encode() for target, value in files.items()}


def missing_files(files):
    missing = []
    for target, data in files.items():
        if not os.path.lexists(target):
            missing.append(target)
        elif target.is_symlink() or not target.is_file() or target.read_bytes() != data:
            raise ValueError(f"A different file already exists: {target.name}")
    return missing


def preview(path, verbatim=False):
    from usage import v3_credit_estimate
    info = {}
    try:
        path = path.expanduser().resolve(strict=True)
        if not path.is_file():
            return dict(state="unsupported")
        _, offset, duration, length = recording_info(probe(path))
        info["seconds"] = round(duration)
        job = storage.Job(fingerprint(path))
        info["digest"] = job.digest
        with job.inspect_lock():
            state = job.state()
            if state == "uncertain":
                return dict(info, state="uncertain")
            if state == "unsubmitted":
                if os.path.lexists(storage.legacy_path(path)):
                    return dict(info, state="legacy")
                if any(os.path.lexists(p) for p in output_candidates(path, verbatim, desktop=True)):
                    return dict(info, state="conflict")
                if not os.access(path.parent, os.W_OK):
                    return dict(info, state="unwritable")
                return dict(info, state="new", credits=max(1, int(v3_credit_estimate(length))))
            try:
                check_settings(job.marker, SETTINGS, False)
            except ValueError:
                return dict(info, state="mismatch")
            rendered = job.rendered_files(offset, duration)
            try:
                missing_files(rendered)
                txt, files = delivery_files(path, verbatim, rendered[job.srt], duration)
                missing = missing_files(files)
            except ValueError:
                return dict(info, state="conflict")
            if missing and not os.access(path.parent, os.W_OK):
                return dict(info, state="unwritable")
            return dict(info, state="recover" if missing else "complete", output=str(txt),
                        missing=[p.suffix for p in missing])
    except BlockingIOError:
        return dict(info, state="busy")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError, OverflowError,
            zlib.error, subprocess.SubprocessError):
        return dict(info, state="damaged" if "digest" in info else "unsupported")


def transcribe(path, intake_only, verbatim=False, offline=False, expected_digest=None):
    path = path.expanduser().resolve(strict=True)
    job, offset, duration = acquire(
        path, intake_only=intake_only, offline=offline, settings=SETTINGS,
        outputs=output_candidates(path, verbatim, desktop=expected_digest is not None),
        expected_digest=expected_digest,
        probe_media=probe, prepare_audio=prepare, authorize=key, send=curl_send)
    with job.lock():
        srt = job.render(offset, duration)
        if intake_only:
            return srt
        txt, files = delivery_files(path, verbatim, srt.read_bytes(), duration)
        missing_files(files)
        for target, data in files.items():
            publish(target, data)
        return txt


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=("file","intake","usage","state","restore","maintain","preview","recover","submit"))
    parser.add_argument("path",type=Path,nargs="?")
    parser.add_argument("--verbatim", action="store_true", help="Turn off Filler Filter and keep spoken fillers in the TXT")
    parser.add_argument("--expected-digest")
    args = parser.parse_args()
    os.umask(0o077)
    os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
    if args.action != "maintain" and args.path is None:
        parser.error("Supply the media or intake path")
    if args.action == "preview":
        print(json.dumps(preview(args.path, args.verbatim)))
        sys.exit(0)
    if args.action in ("recover", "submit") and not args.expected_digest:
        parser.error("Check the recording first.")
    storage.initialize()
    try:
        if args.action in ("recover", "submit"):
            print(transcribe(args.path, False, args.verbatim, offline=args.action == "recover",
                             expected_digest=args.expected_digest))
        elif args.action == "maintain":
            storage.maintain(time.time())
        elif args.action == "state":
            media = args.path.resolve(strict=True)
            job = storage.Job(fingerprint(media))
            with job.lock():
                storage.import_adjacent(media, job)
                state = job.state()
                if state == "saved" and json.loads(job.marker.read_bytes())["settings"]["model_id"] != "scribe_v3":
                    state = "uncertain"
                print(state)
        elif args.action == "usage":
            from usage import check
            check(args.path)
        else:
            storage.maintain(time.time())
            print(transcribe(args.path, args.action != "file", args.verbatim, args.action == "restore"))
        storage.log(args.action + " succeeded")
    except (ValueError, OSError, KeyError, EOFError, TypeError, zlib.error, subprocess.SubprocessError) as error:
        storage.log(args.action + " failed " + type(error).__name__, error=True)
        sys.exit(str(error))
