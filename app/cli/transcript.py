"""Reading TXT for the CLI: [HH:MM:SS] text, or [HH:MM:SS] S1: text when diarized.

Whole-second clock. Word times stay in the raw JSON. Segment breaks follow the
same gap and punctuation rules as the reference renderer and
helpers/transcript.py.
"""
from __future__ import annotations

from decimal import Decimal


def clock(seconds) -> str:
    value = max(0, int(float(seconds)))
    hours, rem = divmod(value, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def speaker_labels(words) -> dict:
    order = []
    for word in words:
        speaker = word.get("speaker_id")
        if speaker and speaker not in order:
            order.append(speaker)
    return {speaker: f"S{index}" for index, speaker in enumerate(order, 1)}


def format_words(words, *, diarize: bool) -> str:
    spoken = [
        word
        for word in words
        if isinstance(word, dict)
        and word.get("type", "word") == "word"
        and str(word.get("text", "")).strip()
    ]
    if not spoken:
        return ""
    labels = speaker_labels(spoken) if diarize else {}
    rows = []
    start = 0
    for index, word in enumerate(spoken):
        nxt = spoken[index + 1] if index + 1 < len(spoken) else None
        elapsed = float(word.get("end", 0) or 0) - float(spoken[start].get("start", 0) or 0)
        tail = str(word.get("text", "")).rstrip("”\"’')")
        split = nxt is None
        if nxt is not None:
            gap = float(nxt.get("start", 0) or 0) - float(word.get("end", 0) or 0)
            if (
                word.get("speaker_id") != nxt.get("speaker_id")
                or gap >= 1.5
                or (elapsed >= 6 and tail.endswith((".", "?", "!")))
                or (elapsed >= 12 and tail.endswith((",", ";", ":")))
                or elapsed >= 18
            ):
                split = True
        if not split:
            continue
        text = " ".join(item["text"].strip() for item in spoken[start : index + 1])
        stamp = clock(spoken[start].get("start", 0) or 0)
        if diarize:
            label = labels.get(spoken[start].get("speaker_id"))
            rows.append(f"[{stamp}] {label}: {text}" if label else f"[{stamp}] {text}")
        else:
            rows.append(f"[{stamp}] {text}")
        start = index + 1
    return ("\n".join(rows) + "\n") if rows else ""


def format_payload(payload: dict, *, diarize: bool) -> str:
    words = payload.get("words") or []
    if not isinstance(words, list):
        raise ValueError("Scribe returned invalid timed speech.")
    text = format_words(words, diarize=diarize)
    if text:
        return text
    fallback = (payload.get("text") or "").strip()
    if fallback:
        return f"[00:00:00] {fallback}\n"
    raise ValueError("Scribe returned invalid timed speech.")


def language_code(lang: str | None) -> str:
    raw = (lang or "eng").strip()
    return {"en": "eng"}.get(raw.lower(), raw)


def as_decimal_seconds(value) -> Decimal:
    return Decimal(str(value))
