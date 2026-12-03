"""Save a timestamped Scribe v3 transcript beside the selected media."""
import argparse
from decimal import Decimal, ROUND_HALF_UP
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from corvus.models import Provider

SHARED = Path(__file__).resolve().parents[2] / "media-tools" / "scripts"
sys.path.insert(0, str(SHARED))
from media import probe
from reading_transcript import reading_copy
from subtitles import read_local_cues
from transcript import stamp


def transcribe(media):
    media = media.expanduser().resolve(strict=True)
    if not media.is_file():
        raise ValueError("Select an audio or video file.")
    output = media.with_name(media.stem + "_Transcript.txt")
    # corvus_scribe also recognizes media already in a same-stem webinar package.
    parent = media.parent.parent if media.parent.name == media.stem else media.parent
    work = parent / f".{media.name}.scribe"
    marker = work / "scribe-call" / "scribe-submitted.json"
    srt = work / "intake" / "transcript.srt"
    reply = srt.with_name("scribe-response.json")
    if os.path.lexists(output) and (output.is_symlink() or not output.is_file() or not reply.is_file()):
        raise ValueError(f"Existing transcript destination has no verifiable match: {output}")
    if reply.exists() and not marker.is_file():
        raise ValueError("Saved response lacks a receipt identifying the model.")
    if marker.exists() and json.loads(marker.read_text())["settings"]["model_id"] != "scribe_v3":
        raise ValueError("Existing receipt is for a different Scribe model.")
    if Provider().settings["model_id"] != "scribe_v3":
        raise ValueError("Installed Corvus is not configured for scribe_v3.")
    info = probe(media)
    if not any(stream["codec_type"] == "audio" for stream in info["streams"]):
        raise ValueError("Selected media contains no audio stream.")
    duration = Decimal(info["format"]["duration"])
    estimate = (duration * Decimal("18.34") / 60).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    print(f"Duration {duration} s. Estimated credits for a new request: {estimate}.", flush=True)
    if reply.is_file():
        print("Reusing the saved reply after Corvus verifies its source.", flush=True)

    with tempfile.NamedTemporaryFile(dir=media.parent, prefix=".transcribe-") as staged:
        subprocess.run([sys.executable, "-B", SHARED / "corvus_scribe.py", media], check=True)
        rows = read_local_cues(srt, duration.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))
        if not rows:
            raise ValueError("Corvus returned no timed segments.")
        content = ("\n\n".join(f"[{stamp(start)}] {body}" for start, _, body in rows) + "\n").encode()
        staged.write(content)
        staged.flush()
        try:
            os.link(staged.name, output)
        except FileExistsError:
            expected = [content]
            if media.parent.name == media.stem and media.with_suffix(".vtt").is_file() and media.with_suffix(".srt").is_file():
                expected.append(reading_copy(content.decode()).encode())
            if output.is_symlink() or not output.is_file() or output.read_bytes() not in expected:
                raise ValueError(f"Different transcript already exists: {output}") from None
    print(f"{len(rows)} timed segments. Transcript: {output}", flush=True)
    # Analytics is read-only and its availability does not determine delivery.
    subprocess.run([sys.executable, "-B", SHARED / "scribe_usage.py", srt], check=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        transcribe(args.media)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
