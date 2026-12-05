"""Key lookup and HTTPS for the Linux Scribe proposal.

The Mac app still reads Keychain and posts with its curl binary inside
engine.py. This module does not call those. The key is placed only in the
xi-api-key header and is never written into the body, a file, or an error.
"""
from __future__ import annotations

import http.client
import json
import os
import secrets
import ssl
from urllib.parse import urlparse

SPEECH_URL = "https://api.elevenlabs.io/v1/speech-to-text"
SUBSCRIPTION_URL = "https://api.elevenlabs.io/v1/user/subscription"
API_HOST = "api.elevenlabs.io"
CONNECT_TIMEOUT_SECONDS = 30
SPEECH_MAX_SECONDS = 7200
SUBSCRIPTION_MAX_SECONDS = 60
_MODEL_FIELDS = {"model_id", "model", "model_name"}


class CredentialLeak(ValueError):
    """The service body included the API key. The message never repeats it."""


class HTTPCall:
    """One request. repr omits headers so a log cannot show the key."""

    def __init__(self, method, url, headers, body, connect_timeout, max_time):
        self.method = method
        self.url = url
        self.headers = dict(headers)
        self.body = body
        self.connect_timeout = connect_timeout
        self.max_time = max_time

    def __repr__(self):
        return f"HTTPCall({self.method} {self.url})"


def require_key(value) -> str:
    if (
        not isinstance(value, str)
        or not value
        or not value.isascii()
        or any(character.isspace() for character in value)
    ):
        raise ValueError("Set CORVUS_ELEVENLABS_API_KEY or ELEVENLABS_API_KEY.")
    return value


def api_key_from_env(environ=None) -> str:
    """CORVUS_ELEVENLABS_API_KEY, then ELEVENLABS_API_KEY. No Keychain."""
    source = os.environ if environ is None else environ
    if source.get("CORVUS_ELEVENLABS_API_KEY"):
        value = source["CORVUS_ELEVENLABS_API_KEY"]
    else:
        value = source.get("ELEVENLABS_API_KEY") or ""
    return require_key(value)


def form_fields(settings: dict) -> list[tuple[str, str]]:
    """Match engine.py: booleans travel as lowercase true/false form strings."""
    fields = []
    for name, value in settings.items():
        shown = str(value).lower() if isinstance(value, bool) else str(value)
        if any(character in shown for character in "\r\n"):
            raise ValueError("A Scribe setting contains a line break.")
        fields.append((name, shown))
    return fields


def encode_multipart(fields: list[tuple[str, str]], file_bytes: bytes) -> tuple[bytes, str]:
    boundary = ""
    for _ in range(5):
        boundary = "scribe" + secrets.token_hex(16)
        marker = boundary.encode()
        if marker not in file_bytes and all(marker not in value.encode() for _, value in fields):
            break
    else:
        raise ValueError("Could not prepare the upload body.")
    chunks: list[bytes] = []
    for name, value in fields:
        chunks.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    chunks.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="audio.m4a"\r\n'
        f"Content-Type: audio/mp4\r\n\r\n".encode()
    )
    chunks.append(file_bytes)
    chunks.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def speech_request(credential: str, file_bytes: bytes, settings: dict) -> HTTPCall:
    fields = form_fields(settings)
    if any(credential in value for _, value in fields):
        raise ValueError("Refusing to build a request that embeds the API key.")
    body, content_type = encode_multipart(fields, file_bytes)
    return HTTPCall(
        "POST",
        SPEECH_URL,
        {"xi-api-key": credential, "Content-Type": content_type, "Accept": "application/json"},
        body,
        CONNECT_TIMEOUT_SECONDS,
        SPEECH_MAX_SECONDS,
    )


def subscription_request(credential: str) -> HTTPCall:
    return HTTPCall(
        "GET",
        SUBSCRIPTION_URL,
        {"xi-api-key": credential, "Accept": "application/json"},
        None,
        CONNECT_TIMEOUT_SECONDS,
        SUBSCRIPTION_MAX_SECONDS,
    )


class StdlibTransport:
    """HTTPS via the standard library. Connect 30s; the caller sets the read limit."""

    def exchange(self, call: HTTPCall) -> tuple[int, bytes]:
        parsed = urlparse(call.url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != API_HOST
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Refusing a request to an unexpected host.")
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        connection = http.client.HTTPSConnection(
            parsed.hostname,
            parsed.port or 443,
            timeout=call.connect_timeout,
            context=ssl.create_default_context(),
        )
        try:
            connection.connect()
            if connection.sock is None:
                raise ValueError("Could not reach ElevenLabs.")
            connection.sock.settimeout(call.max_time)
            connection.request(call.method, path, body=call.body, headers=call.headers)
            response = connection.getresponse()
            return response.status, response.read()
        except ValueError:
            raise
        except (OSError, http.client.HTTPException):
            raise ValueError("Could not reach ElevenLabs.")
        finally:
            connection.close()


def ensure_no_key(body: bytes, credential: str) -> None:
    if credential.encode() in body:
        raise CredentialLeak("Unexpected credential in service response.")


def raise_for_status(status: int) -> None:
    if status == 401:
        raise ValueError("ElevenLabs rejected the API key (401).")
    if status == 429:
        raise ValueError("ElevenLabs rate limit reached (429).")
    if status < 200 or status >= 300:
        raise ValueError(f"ElevenLabs request failed ({status}).")


def read_json(body: bytes) -> dict:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        raise ValueError("ElevenLabs returned an unreadable response.")
    if not isinstance(data, dict):
        raise ValueError("ElevenLabs returned an unreadable response.")
    return data


def named_models(data) -> list[str]:
    found: list[str] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in _MODEL_FIELDS and isinstance(value, str):
                    found.append(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return found


def assert_scribe_v3(data: dict, credential: str) -> None:
    """Fail when a response names any model other than scribe_v3. No v2 retry."""
    unexpected = [model for model in named_models(data) if model != "scribe_v3"]
    if not unexpected:
        return
    if any(credential in model for model in unexpected):
        raise CredentialLeak("Unexpected credential in service response.")
    names = ", ".join(unexpected)
    raise ValueError(
        f"The response names {names} instead of scribe_v3. "
        "This path does not fall back to scribe_v2."
    )


def credit_counters(data: dict) -> tuple[int, int]:
    """character_count and character_limit are the subscription credit counters."""
    try:
        used = data["character_count"]
        limit = data["character_limit"]
    except (KeyError, TypeError):
        raise ValueError("Subscription response did not include credit counters.")
    if isinstance(used, bool) or isinstance(limit, bool):
        raise ValueError("Subscription response did not include credit counters.")
    if not isinstance(used, int) or not isinstance(limit, int) or used < 0 or limit < 0:
        raise ValueError("Subscription response did not include credit counters.")
    return used, limit


def credits_remaining(used: int, limit: int) -> int:
    return max(limit - used, 0)
