"""API key for the CLI. Environment first; Keychain only on macOS."""
from __future__ import annotations

import os
import platform
import subprocess


def require_key(value) -> str:
    if (
        not isinstance(value, str)
        or not value
        or not value.isascii()
        or any(character.isspace() for character in value)
    ):
        raise ValueError("Set CORVUS_ELEVENLABS_API_KEY or ELEVENLABS_API_KEY.")
    return value


def from_env(environ=None) -> str | None:
    """CORVUS_ELEVENLABS_API_KEY, then ELEVENLABS_API_KEY. Empty means unset."""
    source = os.environ if environ is None else environ
    if source.get("CORVUS_ELEVENLABS_API_KEY"):
        return source["CORVUS_ELEVENLABS_API_KEY"]
    if source.get("ELEVENLABS_API_KEY"):
        return source["ELEVENLABS_API_KEY"]
    return None


def from_keychain() -> str | None:
    """macOS Keychain service Corvus Scribe, account ElevenLabs. No-op on other systems."""
    if platform.system() != "Darwin":
        return None
    result = subprocess.run(
        [
            "/usr/bin/security",
            "find-generic-password",
            "-s",
            "Corvus Scribe",
            "-a",
            "ElevenLabs",
            "-w",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None


def resolve(environ=None, *, allow_keychain: bool = True) -> str:
    """Env wins. On macOS, Keychain is an optional fallback for local CLI use."""
    value = from_env(environ)
    if value is None and allow_keychain:
        value = from_keychain()
    return require_key(value)
