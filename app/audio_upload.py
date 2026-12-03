"""Mono AAC preparation extracted from Corvus."""
from __future__ import annotations
import math
import re
import subprocess
from pathlib import Path
from typing import Any


def channel_levels(
    path: Path, stream_index: int, audio_filter: str | None = None
) -> list[dict[str, Any]]:
    filters = ([audio_filter] if audio_filter else []) + ["astats=metadata=0:reset=0"]
    result = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-i",
            str(path.absolute()),
            "-map",
            f"0:{stream_index}",
            "-vn",
            "-af",
            ",".join(filters),
            "-f",
            "null",
            "-",
        ], capture_output=True, text=True, check=True
    )
    levels: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in result.stderr.splitlines():
        match = re.search(r"Channel: (\d+)", line)
        if match:
            current = {"channel": int(match[1]) - 1}
            levels.append(current)
        elif "Overall" in line:
            current = None
        elif current is not None:
            match = re.search(r"(Peak|RMS) level dB: ([\w.+-]+)", line)
            if match:
                value = float(match[2])
                current[match[1].lower() + "_db"] = value if math.isfinite(value) else None
    if not levels or any("peak_db" not in level or "rms_db" not in level for level in levels):
        raise ValueError("Could not verify all channel levels.")
    return levels


def prepare(source_path, track, target):
    levels = channel_levels(source_path, track["index"])
    if len(levels) != track["channels"]:
        raise ValueError("Channel count differs from source inspection.")
    active = [v for v in levels if v["peak_db"] is not None]
    if not active:
        raise ValueError(
            "All channels are digitally silent; provider upload is unnecessary."
        )
    expression = "+".join(f"{1 / len(active):.12f}*c{v['channel']}" for v in active)
    pan = f"pan=mono|c0={expression}"
    mixed = channel_levels(source_path, track["index"], pan)[0]
    if (
        mixed["peak_db"] is None
        or mixed["rms_db"] < max(v["rms_db"] for v in active) - 20 * math.log10(len(active)) - 12
    ):
        raise ValueError(
            "Mono mix loses substantial signal; explicit channel review required.",
        )
    gain = min(0.0, -3.0 - mixed["peak_db"])
    audio_filter = f"{pan},volume={gain:.6f}dB,asetpts=PTS-STARTPTS"
    options = [
        "-map",
        f"0:{track['index']}",
        "-vn",
        "-sn",
        "-dn",
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-af",
        audio_filter,
        "-ac",
        "1",
        "-ar",
        "48000",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
    ]
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-n", "-i", str(source_path),
                    *options, str(target)], check=True)
