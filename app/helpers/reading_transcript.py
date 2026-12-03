"""Produce a reading copy from timestamped cues without changing the originals."""
import re
import sys
from pathlib import Path

# Preserve compounds, affirmations and explicit ticker symbols.
FILLER = re.compile(
    r"(?<![\w$’'‐‑-])(?:uh+|um+)(?![\w’'‐‑-]|[ \t]+(?:huh|oh)\b)", re.I
)
CUE = re.compile(r"^(\[\d+:\d{2}:\d{2}\.\d{3}\] (?:\[speaker_[^\]]+\] )?)(.*)$")
# A comma introducing a parenthetical filler belongs to the hesitation.
HESITATION = re.compile(r"(?:,[ \t]+)?" + FILLER.pattern + r"(?:,(?=\s|$))?", re.I)


def reading_copy(text):
    rows = []
    for line in text.splitlines():
        match = CUE.fullmatch(line)
        if not match or not FILLER.search(match[2]):
            rows.append(line)
            continue
        body = HESITATION.sub("", match[2])
        body = re.sub(r"[ \t]+([,.;:!?])", r"\1", body)
        body = re.sub(r"[ \t]+", " ", body).strip()
        body = re.sub(r"^[.,;:!?]+\s*", "", body)
        if re.search(r"\w", body):
            rows.append(match[1] + body)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(rows)).strip() + "\n"


if __name__ == "__main__":
    source = Path(sys.argv[1])
    target = source.with_name(source.stem + "_Reading.txt")
    result = reading_copy(source.read_text())
    if target.exists() and target.read_text() != result:
        raise SystemExit("Different reading copy already exists.")
    if not target.exists():
        with target.open("x") as handle:
            handle.write(result)
    print(target)
