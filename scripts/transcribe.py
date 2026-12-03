"""Transcribe the selected file and report matching credit analytics when available."""
import argparse
from decimal import Decimal, ROUND_HALF_UP
import os
from pathlib import Path
import subprocess

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    media = parser.parse_args().media.expanduser().resolve(strict=True)
    app = Path.home() / "Applications/Corvus Scribe.app/Contents/Resources/transcribe"
    os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
    duration = Decimal(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "default=nw=1:nk=1", media], text=True).strip())
    estimate = (duration * Decimal("18.34") / 60).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    print(f"Duration {duration} s. Estimated credits for a new request: {estimate}.", flush=True)
    result = subprocess.run([app, "file", media])
    if result.returncode:
        raise SystemExit(result.returncode)
    parent = media.parent.parent if media.parent.name == media.stem else media.parent
    srt = parent / ("." + media.name + ".scribe") / "intake/transcript.srt"
    subprocess.run([app, "usage", srt])
