"""Create timed SRT and WebVTT sidecars and package one reconciled webinar on macOS."""
import argparse
from decimal import Decimal
from html import escape, unescape
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap

from media import probe
from reading_transcript import reading_copy
from transcript import stamp


def build_cues(transcript, words, duration):
    """Align the saved passage text to Scribe tokens, retaining punctuation and spacing."""
    cues = []
    index = 0
    previous_start = Decimal(0)
    for row in transcript.splitlines():
        if not row.strip():
            continue
        if index >= len(words):
            raise ValueError("Transcript continues after the timed words.")
        first = words[index]
        prefix = f"[{stamp(first['start'])}] "
        if first.get("speaker_id") is not None:
            prefix += first["speaker_id"] + ": "
        if not row.startswith(prefix):
            raise ValueError(f"Transcript passage does not match timing at word {index + 1}.")
        body = row[len(prefix):]
        if not body:
            raise ValueError("Empty transcript passage.")
        cursor = 0
        cue_text = ""
        while cursor < len(body):
            if index == len(words):
                raise ValueError("Incomplete word list.")
            word = words[index]
            start, end = word["start"], word["end"]
            if not (previous_start <= start <= end <= duration):
                raise ValueError(f"Invalid recording-relative timing at word {index + 1}.")
            previous_start = start
            token = " ".join(word["text"].split())
            space = body[cursor:cursor + 1] == " "
            cursor += int(space)
            if not token or not body.startswith(token, cursor):
                raise ValueError(f"Subtitle text disagrees with the transcript at word {index + 1}.")
            addition = (" " if space else "") + token
            if cue_text and (len(cue_text + addition) > 76 or end - cue_start > 5
                             or start - cue_end >= 1):
                cues.append((cue_start, cue_end, cue_text))
                cue_text = ""
            if not cue_text:
                cue_start = start
                cue_end = end
            cue_text = (cue_text + addition).lstrip()
            cue_end = max(cue_end, end)
            cursor += len(token)
            index += 1
        cues.append((cue_start, cue_end, cue_text))
    if not cues or index != len(words):
        raise ValueError("The transcript does not cover the complete word list.")
    return cues


def read_local_cues(path, duration):
    """Use MacWhisper's exported SRT segment times directly."""
    def seconds(value):
        hours, minutes, rest = value.replace(",", ".").split(":")
        return 3600 * int(hours) + 60 * int(minutes) + Decimal(rest)

    text = path.read_text(encoding="utf-8-sig").strip()
    clock = r"\d{2,}:[0-5]\d:[0-5]\d,\d{3}"
    cues = []
    for block in re.split(r"\n[ \t]*\n", text):
        lines = block.splitlines()
        if len(lines) < 3 or not lines[0].strip().isdigit():
            raise ValueError("Expected a numbered SRT cue with timing and text.")
        match = re.fullmatch(rf"({clock})\s+-->\s+({clock})", lines[1].strip())
        if not match:
            raise ValueError(f"Invalid SRT timing for cue {lines[0]}.")
        start, end = map(seconds, match.groups())
        body = unescape(" ".join(line.strip() for line in lines[2:])).strip()
        if not body or not (0 <= start < end <= duration) or (cues and start < cues[-1][0]):
            raise ValueError(f"Invalid text or recording-relative interval at cue {lines[0]}.")
        cues.append((start, end, body))
    return cues


def subtitle_files(cues):
    srt, vtt = [], ["WEBVTT"]
    for number, (start, end, body) in enumerate(cues, 1):
        # Both players need a positive display interval even for a zero-length word.
        begin = stamp(start)
        end_ms = max(round(end * 1000), round(start * 1000) + 1)
        finish = stamp(Decimal(end_ms) / 1000)
        lines = textwrap.wrap(body, width=42, break_long_words=False, break_on_hyphens=False)
        payload = escape("\n".join(lines), quote=False)
        vtt.append(f"{number}\n{begin} --> {finish}\n{payload}")
        srt.append(f"{number}\n{begin.replace('.', ',')} --> {finish.replace('.', ',')}\n{payload}")
    return {".srt": "\n\n".join(srt) + "\n", ".vtt": "\n\n".join(vtt) + "\n"}


def move_new(source, target):
    if source == target:
        return
    subprocess.run(["/bin/mv", "-n", str(source), str(target)], check=True)
    if source.exists() or not target.is_file():
        raise FileExistsError(f"Could not move {source} to {target} without overwriting.")


def package(movie, timings, transcript=None, expected_count=None, beside_video=False):
    movie = movie.absolute()
    directory = movie.parent
    if not beside_video and directory.name != movie.stem:
        directory = directory / movie.stem
    transcript = (transcript or movie.with_name(movie.stem + "_Transcript.txt")).absolute()
    if not movie.exists() and (directory / movie.name).is_file():
        movie = directory / movie.name
    if not transcript.exists() and (directory / transcript.name).is_file():
        transcript = directory / transcript.name  # Resume a partially packaged job.
    duration = Decimal(probe(movie)["format"]["duration"])
    if timings.suffix.lower() == ".srt":
        if expected_count is not None:
            raise ValueError("--word-count applies to word timing JSON.")
        cues = read_local_cues(timings, duration)
        text = "\n\n".join(f"[{stamp(start)}] {body}" for start, _, body in cues) + "\n"
        outputs = {movie.stem + ext: data for ext, data in subtitle_files(cues).items()}
        count = f"{len(cues)} timed segments"
    else:
        data = json.loads(timings.read_text(encoding="utf-8-sig"), parse_float=Decimal)
        words = data["words"]
        if data.get("words_truncated") or (expected_count is not None and expected_count != len(words)):
            raise ValueError("Retrieve the complete word timings before packaging.")
        text = transcript.read_text(encoding="utf-8-sig")
        try:
            cues = build_cues(text, words, duration)
        except ValueError:
            # A retry can find the already-cleaned TXT. Recover the source from the word export.
            from transcript import render
            original = render(data["text"], words, expected_count)
            if text != reading_copy(original):
                raise
            text = original
            cues = build_cues(text, words, duration)
        outputs = {movie.stem + ext: data for ext, data in subtitle_files(cues).items()}
        count = f"{len(cues)} cues, {len(words)} words"
    cleaned = reading_copy(text)
    directory.mkdir(exist_ok=True)
    dest = directory / transcript.name
    if dest == movie or dest.suffix.lower() != ".txt":
        raise ValueError("Expected a distinct transcript TXT.")
    old_texts = []
    for candidate in dict.fromkeys((transcript, dest)):
        if candidate.is_symlink():
            raise ValueError(f"Unexpected symlink: {candidate}")
        if candidate.exists():
            value = candidate.read_text(encoding="utf-8-sig")
            if value not in (text, cleaned):
                raise FileExistsError(candidate)
            if candidate != dest or value != cleaned:
                old_texts.append(candidate)
    legacy = directory / (transcript.stem + "_Reading.txt")
    if legacy.is_symlink() or (legacy.exists() and legacy.read_text() != cleaned):
        raise FileExistsError(legacy)
    if movie != directory / movie.name and (directory / movie.name).exists():
        raise FileExistsError(directory / movie.name)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        pending = []
        for filename, content in outputs.items():
            target = directory / filename
            if target.exists():
                if target.read_bytes() != content.encode("utf-8"):
                    raise FileExistsError(target)
                continue
            staged = Path(tmp) / target.name
            staged.write_text(content, encoding="utf-8")
            pending.append((staged, target))
        for staged, target in pending:
            move_new(staged, target)
        if dest in old_texts:
            # Trash a link to the original inode before atomically publishing the clean TXT.
            saved = Path(tmp) / dest.name
            os.link(dest, saved)
            subprocess.run(["/usr/bin/trash", "-s", saved], check=True)
            staged = Path(tmp) / "clean.txt"
            staged.write_text(cleaned, encoding="utf-8")
            staged.replace(dest)
        elif not dest.exists():
            staged = Path(tmp) / "clean.txt"
            staged.write_text(cleaned, encoding="utf-8")
            move_new(staged, dest)
        if dest.read_text() != cleaned:
            raise RuntimeError("Cleaned transcript verification failed.")
    for retired in old_texts:
        if retired != dest:
            subprocess.run(["/usr/bin/trash", "-s", retired], check=True)
    if legacy.exists():
        subprocess.run(["/usr/bin/trash", "-s", legacy], check=True)
    move_new(movie, directory / movie.name)
    print(f"{count}: {directory}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("timings", type=Path, help="Full Scribe words JSON or a local MacWhisper SRT export")
    parser.add_argument("--transcript", type=Path, help="Use a reconciled TXT with a custom name.")
    parser.add_argument("--word-count", type=int)
    parser.add_argument("--beside-video", action="store_true", help="Write replay sidecars in the existing video folder.")
    args = parser.parse_args()
    package(args.movie, args.timings, args.transcript, args.word_count, args.beside_video)
