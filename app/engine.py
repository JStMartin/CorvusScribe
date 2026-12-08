"""Corvus Scribe CLI. Direct batch Scribe submission and local file delivery."""
import argparse
import time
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
from subtitles import read_local_cues, subtitle_files, reading_copy, stamp

SETTINGS = dict(model_id="scribe_v3", timestamps_granularity="word", diarize=True,
                language_code="eng", tag_audio_events=True, use_multi_channel=False, no_verbatim=False)


def key():
    value = os.environ.get("CORVUS_ELEVENLABS_API_KEY")
    if not value:
        result = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "Corvus Scribe",
                                 "-a", "ElevenLabs", "-w"], capture_output=True, text=True)
        value = result.stdout.strip() if result.returncode == 0 else ""
    if not value or not value.isascii() or any(c.isspace() for c in value):
        raise ValueError("The ElevenLabs Keychain credential is unavailable.")
    return value


def probe(path):
    return json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format",
                                               "-show_streams", "-of", "json", str(path)]))


def transcribe(path, intake_only, verbatim=False, offline=False):
    path = path.expanduser().resolve(strict=True)
    facts = probe(path)
    tracks = [s for s in facts["streams"] if s["codec_type"] == "audio"]
    if len(tracks) != 1:
        raise ValueError("Choose a file with one audio track.")
    duration = float(facts["format"]["duration"])
    offset = max(0, float(tracks[0].get("start_time", 0)) - float(facts["format"].get("start_time", 0)))
    source_hash = fingerprint(path)
    job = storage.Job(source_hash)
    marker = job.marker
    txt = path.with_name(path.stem + ("_Transcript_Verbatim.txt" if verbatim else "_Transcript.txt"))
    with job.lock():
        storage.import_adjacent(path, job)
        state = job.state()
        if state == "uncertain":
            raise ValueError("Uncertain Scribe submission. Reconcile the receipt before retrying.")
        if state == "saved":
            receipt = json.loads(marker.read_text())
            model = receipt["settings"]["model_id"]
            if model != "scribe_v3" and not (intake_only and model == "scribe_v2"):
                raise ValueError("Existing receipt belongs to another model.")
        else:
            if offline:
                raise ValueError("No saved response for offline recovery.")
            if any(p.exists() for p in (txt, path.with_suffix(".srt"), path.with_suffix(".vtt"))):
                raise ValueError("Existing transcripts or captions need review before starting a paid job.")
            credential = key()
            with tempfile.TemporaryDirectory(dir=storage.ROOT / "Temporary", prefix=source_hash + "-") as temporary:
                audio = Path(temporary) / "audio.m4a"
                prepare(path, tracks[0], audio)
                length = float(probe(audio)["format"]["duration"])
                expected = float(tracks[0].get("duration", duration-offset))
                if abs(length - expected) > 0.15 or length <= 0 or fingerprint(path) != source_hash:
                    raise ValueError("Audio coverage or source file changed during preparation.")
                receipt = dict(source_sha256=source_hash,settings=SETTINGS,upload=dict(duration=length))
                fields = []
                for name,value in SETTINGS.items():
                    fields.extend(["--form-string", f"{name}={str(value).lower() if isinstance(value,bool) else value}"])
                cmd = ["/usr/bin/curl","-q","--silent","--show-error","--fail","--connect-timeout","30",
                       "--max-time","7200","-H","@-",*fields,"-F","file=@audio.m4a;type=audio/mp4",
                       "https://api.elevenlabs.io/v1/speech-to-text"]
                publish(marker, json.dumps(receipt).encode(), exclusive=True)
                raw = subprocess.check_output(cmd, cwd=temporary, input=("xi-api-key: "+credential+"\n").encode())
                if credential.encode() in raw:
                    raise ValueError("Unexpected credential in service response.")
                job.save_reply(raw)
        srt = job.render(offset, duration)
        if intake_only:
            return srt
        cues = read_local_cues(srt,Decimal(str(duration)).quantize(Decimal(".001")))
        text = "\n\n".join(f"[{stamp(a)}] {body}" for a,b,body in cues)+"\n"
        files = {path.with_suffix(ext): value for ext,value in subtitle_files(cues).items()}
        files[txt] = text if verbatim else reading_copy(text)
        # Keep an older verbatim TXT intact when converting a legacy standalone delivery.
        if not verbatim and text != files[txt] and txt.is_file() and txt.read_bytes() == text.encode():
            cleaned = txt.with_name(path.stem + "_Transcript_Clean.txt")
            files[cleaned] = files.pop(txt)
            txt = cleaned
        for target,value in files.items():
            if target.exists() and target.read_bytes() != value.encode():
                raise ValueError(f"A different file already exists: {target.name}")
        for target,value in files.items():
            publish(target,value.encode())
        return txt


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=("file","intake","usage","state","restore","maintain"))
    parser.add_argument("path",type=Path,nargs="?")
    parser.add_argument("--verbatim", action="store_true", help="Keep spoken fillers in the TXT")
    args = parser.parse_args()
    os.umask(0o077)
    os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
    storage.initialize()
    if args.action != "maintain" and args.path is None:
        parser.error("Supply the media or intake path")
    try:
        if args.action == "maintain":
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
    except (ValueError, OSError, KeyError, EOFError, subprocess.SubprocessError) as error:
        storage.log(args.action + " failed " + type(error).__name__, error=True)
        sys.exit(str(error))
