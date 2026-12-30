"""Private content-addressed Corvus jobs. No network or Keychain access."""
from contextlib import contextmanager
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import sys

from render_scribe import normalize, render

ROOT = (Path.home() / "Library/Application Support/Corvus Scribe" if sys.platform == "darwin"
        else Path.home() / ".local/share/corvus-scribe")
DAY = 86400
CACHE = ("transcript.txt", "transcript.srt", "transcript.vtt")


def initialize():
    for path in [ROOT, *(ROOT / name for name in
                        ("Jobs", "Receipts", "Recovery", "Temporary", "Logs", "Backups"))]:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.is_symlink():
            raise ValueError("Unexpected Corvus storage link")


def fingerprint(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def publish(path, data, timestamp=None, *, exclusive=False):
    if path.is_symlink():
        raise ValueError("Unexpected output link")
    if path.is_file():
        if exclusive:
            raise FileExistsError(path)
        if path.read_bytes() != data:
            raise ValueError(f"Conflicting output: {path.name}")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent) as staged:
        staged.write(data)
        staged.flush()
        if timestamp is not None:
            os.utime(staged.name, (timestamp, timestamp))
        os.fsync(staged.fileno())
        os.link(staged.name, path)


def trash(path):
    if path.is_symlink():
        raise ValueError("Refusing to retire a link")
    subprocess.run(["/usr/bin/trash", "-s", str(path)], check=True)
    if os.path.lexists(path):
        raise OSError("Trash move unconfirmed")


@contextmanager
def locked(path):
    with path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class Job:
    def __init__(self, digest):
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid recording fingerprint")
        self.digest = digest
        self.folder = ROOT / "Jobs" / digest
        self.intake = self.folder / "intake"
        self.marker = ROOT / "Receipts" / (digest + ".json")
        self.response = ROOT / "Recovery" / (digest + ".json.gz")
        self.checksum = ROOT / "Recovery" / (digest + ".sha256")
        self.srt = self.intake / "transcript.srt"

    def lock(self):
        self.intake.mkdir(parents=True, mode=0o700, exist_ok=True)
        return locked(self.folder / "intake.lock")

    @contextmanager
    def inspect_lock(self):
        path = self.folder / "intake.lock"
        try:
            handle = path.open("rb")
        except FileNotFoundError:
            yield
        else:
            with handle:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
                yield

    def save_reply(self, raw, timestamp=None):
        publish(self.checksum, hashlib.sha256(raw).hexdigest().encode())
        if not self.response.exists():
            publish(self.response, gzip.compress(raw, mtime=0), timestamp)
        if self.reply() != raw:
            raise ValueError("Response verification failed")

    def reply(self):
        receipt = json.loads(self.marker.read_bytes())
        if receipt["source_sha256"] != self.digest:
            raise ValueError("Submission fingerprint mismatch")
        raw = gzip.decompress(self.response.read_bytes())
        if hashlib.sha256(raw).hexdigest() != self.checksum.read_text():
            raise ValueError("Saved response checksum mismatch")
        return raw

    def state(self):
        if self.marker.exists():
            if not self.response.is_file() or not self.checksum.is_file():
                return "uncertain"
            reply = json.loads(self.reply())
            if not isinstance(reply, dict) or not isinstance(reply.get("words"), list) or not reply["words"]:
                return "uncertain"
            return "saved"
        if (self.response.exists() or self.checksum.exists() or (self.folder / "render.json").exists()
                or (self.intake.exists() and any(self.intake.iterdir()))):
            return "uncertain"
        return "unsubmitted"

    def rendered_files(self, offset, duration):
        outputs = render(normalize(self.reply(), offset, duration), numbered=True)
        return {self.intake / name.replace("raw.", "transcript."): data for name, data in outputs.items()}

    def render(self, offset, duration):
        for target, data in self.rendered_files(offset, duration).items():
            publish(target, data)
        context = json.dumps(dict(offset=offset, duration=duration), sort_keys=True).encode()
        if not (self.folder / "render.json").exists():
            publish(self.folder / "render.json", context)
        return self.srt


def legacy_path(media):
    parent = media.parent.parent if media.parent.name == media.stem else media.parent
    return parent / ("." + media.name + ".scribe")


def import_adjacent(media, job):
    old = legacy_path(media)
    if old.is_symlink() or (old / "intake.lock").is_symlink():
        raise ValueError("Unexpected legacy link")
    if old.exists():
        with locked(old / "intake.lock"):
            import_job(old, job)


def import_job(old, job):
    """Caller holds the digest lock. Retain legacy evidence until independently verified."""
    if old.is_symlink() or any(p.is_symlink() for p in old.rglob("*")):
        raise ValueError("Unexpected legacy link")
    marker = old / "scribe-call/scribe-submitted.json"
    response = old / "intake/scribe-response.json"
    metadata = old / "intake/intake.json"
    if json.loads(marker.read_bytes())["source_sha256"] != job.digest:
        raise ValueError("Legacy recording changed")
    publish(job.marker, marker.read_bytes(), marker.stat().st_mtime)
    if not response.is_file():
        raise ValueError("Legacy submission has no response. Reconcile before retrying.")
    raw = response.read_bytes()
    if metadata.is_file():
        record = json.loads(metadata.read_bytes())
        if (record["source"]["sha256"] != job.digest or
                record["scribe"]["response_sha256"] != hashlib.sha256(raw).hexdigest()):
            raise ValueError("Legacy evidence mismatch")
    job.save_reply(raw, response.stat().st_mtime)
    for path in (old / "intake").iterdir():
        if path.name == "transcript.json":
            archive = job.folder / "legacy-transcript.json.gz"
            if not archive.exists():
                publish(archive, gzip.compress(path.read_bytes(), mtime=0))
            if gzip.decompress(archive.read_bytes()) != path.read_bytes():
                raise ValueError("Legacy structured transcript differs")
        elif path.name in (*CACHE, "intake.json"):
            publish(job.intake / path.name, path.read_bytes(), path.stat().st_mtime)


def migrate(old, retire=False):
    marker = old / "scribe-call/scribe-submitted.json"
    job = Job(json.loads(marker.read_bytes())["source_sha256"])
    media = old.parent / old.name[1:-7]
    packaged = media.parent / media.stem / media.name
    if old.is_symlink() or (old / "intake.lock").is_symlink():
        raise ValueError("Unexpected legacy link")
    with job.lock(), locked(old / "intake.lock"):
        for source in (media, packaged):
            if source.exists() and fingerprint(source) != job.digest:
                raise ValueError("Source differs from receipt")
        import_job(old, job)
        metadata = job.intake / "intake.json"
        if metadata.exists():
            source = json.loads(metadata.read_bytes())["source"]
            job.render(float(source["time_map"]["offset_seconds"]), float(source["duration"]))
        allowed = {"intake.lock", "scribe-call", "intake", "scribe-call/scribe-submitted.json",
                   "intake/scribe-response.json", "intake/intake.json", "intake/transcript.json",
                   *("intake/" + name for name in CACHE)}
        if any(str(p.relative_to(old)) not in allowed for p in old.rglob("*")):
            raise ValueError("Review extra legacy files before retiring this folder")
        if retire:
            trash(old)
    return job


def log(message, error=False):
    path = ROOT / "Logs" / ("errors.log" if error else "application.log")
    with (ROOT / "Logs/.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        if path.exists() and path.stat().st_size >= 1024 * 1024:
            copies = [path, *(path.with_name(f"{path.name}.{n}") for n in range(1, 4))]
            if copies[-1].exists():
                trash(copies[-1])
            for src, dest in reversed(list(zip(copies, copies[1:]))):
                if src.exists():
                    src.rename(dest)
        with path.open("a") as handle_out:
            print(time.strftime("%Y-%m-%dT%H:%M:%S%z"), message, file=handle_out)


def maintain(now):
    for folder in (ROOT / "Temporary").iterdir():
        if folder.is_dir() and not folder.is_symlink() and folder.stat().st_mtime < now - 7 * DAY:
            log("Review abandoned temporary workspace " + folder.name, error=True)
    for folder in (ROOT / "Jobs").iterdir():
        if folder.is_symlink() or not re.fullmatch("[a-f0-9]{64}", folder.name):
            continue
        job = Job(folder.name)
        context = folder / "render.json"
        if not context.exists():
            continue
        if not any((job.intake / name).is_file() and (job.intake / name).stat().st_mtime < now - 30 * DAY
                   for name in CACHE):
            continue
        try:
            with job.lock():
                info = json.loads(context.read_bytes())
                expected = render(normalize(job.reply(), info["offset"], info["duration"]), numbered=True)
                for name in CACHE:
                    path = job.intake / name
                    if (path.is_file() and path.stat().st_mtime < now - 30 * DAY
                            and path.read_bytes() == expected[name.replace("transcript.", "raw.")]):
                        trash(path)
        except BlockingIOError:
            continue
        except (OSError, ValueError, KeyError, EOFError, subprocess.SubprocessError):
            log("Retention deferred " + job.digest[:12], error=True)
