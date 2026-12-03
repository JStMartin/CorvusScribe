"""Render a readable webinar transcript from full Scribe text and word timings."""
import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile


def stamp(seconds):
    milliseconds = round(seconds * 1000)
    seconds, milliseconds = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{milliseconds:03}"


def render(text, words, expected_count=None):
    if not words or (expected_count is not None and len(words) != expected_count):
        raise ValueError("Missing or incomplete word timings. Retrieve the full word list.")
    # Match the provider's wording, punctuation and spacing, including adjacent tokens.
    text = " ".join(text.split())
    cursor = 0
    previous_start = 0
    spans = []
    for i, word in enumerate(words):
        start, end = word["start"], word["end"]
        if start < previous_start or end < start:
            raise ValueError(f"Invalid timing at word {i + 1}.")
        token = " ".join(word["text"].split())
        if text[cursor:cursor + 1] == " ":
            cursor += 1
        if not token or not text.startswith(token, cursor):
            raise ValueError(f"Text and timing disagree at word {i + 1}. Check the full exports.")
        spans.append((cursor, cursor + len(token)))
        cursor += len(token)
        previous_start = start
    if cursor != len(text):
        raise ValueError("The timed words end before the full transcript.")

    rows = []
    first = 0
    for i, word in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else None
        elapsed = word["end"] - words[first]["start"]
        tail = word["text"].rstrip('”"’\')')
        if nxt is not None and not (
            word.get("speaker_id") != nxt.get("speaker_id")
            or nxt["start"] - word["end"] >= Decimal("1.5")
            or (elapsed >= 6 and tail.endswith((".", "?", "!")))
            or (elapsed >= 12 and tail.endswith((",", ";", ":")))
            or elapsed >= 18
        ):
            continue
        speaker = words[first].get("speaker_id")
        label = f"{speaker}: " if speaker is not None else ""
        passage = text[spans[first][0]:spans[i][1]]
        rows.append(f"[{stamp(words[first]['start'])}] {label}{passage}")
        first = i + 1
    return "\n\n".join(rows) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", type=Path, help="Full plain-text export from the same generation")
    parser.add_argument("timings", type=Path, help="JSON object containing the complete words array")
    parser.add_argument("output", type=Path, help="Destination transcript beside the recording")
    parser.add_argument("--word-count", type=int, help="Provider's total word_count, when available")
    args = parser.parse_args()
    data = json.loads(args.timings.read_text(encoding="utf-8-sig"), parse_float=Decimal)
    if data.get("words_truncated"):
        parser.error("The timing preview is truncated. Use the full word download.")
    content = render(args.text.read_text(encoding="utf-8-sig"), data["words"], args.word_count)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        staged = Path(tmp) / "transcript.txt"
        staged.write_text(content, encoding="utf-8")
        try:
            os.link(staged, args.output)
        except FileExistsError:
            if args.output.read_bytes() != staged.read_bytes():
                parser.error(f"Another file already exists at {args.output}. Choose a separate output.")


if __name__ == "__main__":
    main()
