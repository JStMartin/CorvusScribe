"""Timed exports extracted from the installed Corvus transcript renderer."""
from __future__ import annotations
import json
import math
from types import SimpleNamespace
from typing import Any


def normalize(raw, offset, limit):
    try:
        data = json.loads(raw)
        words = data["words"]
        if not isinstance(words, list):
            raise ValueError("words must be an array")
        full_text = data["text"]
        if not isinstance(full_text, str):
            raise ValueError("provider text must be a string")
        cursor = 0
        items = []
        starts_by_speaker: dict[str | None, float] = {}
        for index, word in enumerate(words):
            if not isinstance(word, dict) or not isinstance(word.get("text"), str):
                raise ValueError("invalid timed item")
            start = float(word["start"]) + offset
            end = float(word["end"]) + offset
            if (
                not math.isfinite(start)
                or not math.isfinite(end)
                or start < offset
                or end < start
                or end > limit + 0.1
            ):
                raise ValueError("invalid time")
            speaker = word.get("speaker_id")
            if speaker is not None and not isinstance(speaker, str):
                raise ValueError("invalid speaker")
            # Independent speakers may overlap. Preserve raw order/times and enforce
            # monotonic starts only within each speaker's lane.
            if start < starts_by_speaker.get(speaker, -1):
                raise ValueError("nonmonotonic speaker timing")
            starts_by_speaker[speaker] = start
            prefix_start = cursor
            while (
                cursor < len(full_text)
                and not full_text.startswith(word["text"], cursor)
                and full_text[cursor].isspace()
            ):
                cursor += 1
            prefix = full_text[prefix_start:cursor]
            if not full_text.startswith(word["text"], cursor):
                raise ValueError("timed text disagrees with complete provider text")
            cursor += len(word["text"])
            items.append(
                SimpleNamespace(
                    id=f"w{index:07d}",
                    start=start,
                    end=end,
                    text=word["text"],
                    prefix=prefix,
                    speaker_id=speaker,
                    kind=word.get("type", "word"),
                    raw_index=index,
                )
            )
        if full_text[cursor:].strip():
            raise ValueError("untimed substantive provider text")
        if not items or not any(item.text.strip() and item.kind == "word" for item in items):
            raise ValueError("empty speech result requires review")
        return SimpleNamespace(segments=items)
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("Scribe returned invalid timed speech.") from exc


def stamp(seconds: float, comma: bool = False) -> str:
    milliseconds = round(seconds * 1000)
    hours, milliseconds = divmod(milliseconds, 3600000)
    minutes, milliseconds = divmod(milliseconds, 60000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02}{',' if comma else '.'}{milliseconds:03}"


def cues(transcript) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for item in transcript.segments:
        if item.kind == "spacing":
            if current:
                current["text"] += item.prefix + item.text
                current["ids"].append(item.id)
            continue
        if (
            current is None
            or item.speaker_id != current["speaker"]
            or item.kind != current["kind"]
            or item.start - current["start"] > 6
            or len(current["text"]) > 100
        ):
            current = {
                "start": item.start,
                "end": item.end,
                "text": item.prefix + item.text,
                "speaker": item.speaker_id,
                "kind": item.kind,
                "ids": [item.id],
            }
            result.append(current)
        else:
            current["text"] += item.prefix + item.text
            current["end"] = max(current["end"], item.end)
            current["ids"].append(item.id)
    # Raw item order is preserved in JSON; subtitle projections require ordered starts.
    return sorted(result, key=lambda cue: cue["start"])


def _one_line(text: str) -> str:
    """One space for every line boundary `str.splitlines` knows, not only CR and LF."""
    return " ".join(text.splitlines())


def render(transcript, *, numbered: bool = False) -> dict[str, bytes]:
    """`raw.json`, `raw.txt`, `raw.srt` and `raw.vtt`. `numbered` writes `raw.txt` as one line per
    utterance, `N | start --> end | speaker | words`: line N is cue N of the subtitles, so a package
    can link to it. The default, `[start --> end] [speaker] words`, is the frozen pipeline's."""
    txt: list[str] = []
    srt: list[str] = []
    vtt = ["WEBVTT\n"]
    for index, cue in enumerate(cues(transcript), 1):
        text = cue["text"].strip()
        body = text.replace("\r", " ").replace("\n", " ")
        label = cue["speaker"] or "unassigned"
        # Subtitle markup is escaped; faithful text remains exact in raw JSON/TXT.
        subtitle = (
            f"[{label}] {body}".replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        )
        start, end = cue["start"], cue["end"]
        # Subtitle formats require a visible interval. Raw timings are untouched.
        end = max(round(end * 1000), round(start * 1000) + 1) / 1000
        times = f"{stamp(start)} --> {stamp(end)}"
        if numbered:
            speaker = _one_line(label).replace("|", "/")  # the one field a bar would split
            txt.append(f"{index} | {times} | {speaker} | {_one_line(text)}")
        else:
            txt.append(f"[{times}] [{label}] {body}")
        srt.append(f"{index}\n{stamp(start, True)} --> {stamp(end, True)}\n{subtitle}\n")
        vtt.append(f"{index}\n{stamp(start)} --> {stamp(end)}\n{subtitle}\n")
    return {
        "raw.txt": ("\n".join(txt) + "\n").encode(),
        "raw.srt": ("\n".join(srt) + "\n").encode(),
        "raw.vtt": ("\n".join(vtt) + "\n").encode(),
    }
