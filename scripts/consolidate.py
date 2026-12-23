"""Verified local migration and retention. Run between jobs, never call a provider."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import storage


def retain(latest):
    root = storage.ROOT / "Backups"
    previous = Path.home() / "Backups/CorvusScribe"
    pattern = re.compile(r"corvus-scribe-deploy-[A-Za-z0-9]{6}")

    def releases(directory):
        for path in directory.glob("corvus-scribe-deploy-*"):
            if (pattern.fullmatch(path.name) and path.is_dir() and not path.is_symlink()
                    and (path / "Corvus Scribe.app/Contents/Info.plist").is_file()):
                yield path

    if latest not in list(releases(root)):
        raise ValueError("Verify latest backup before retention")
    for path in releases(previous):
        target = root / path.name
        if os.path.lexists(target):
            raise FileExistsError(target)
        path.rename(target)
    others = sorted((p for p in releases(root) if p != latest),
                    key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for path in [latest, *others[:2]]:
        subprocess.run(["/usr/bin/codesign", "--verify", path / "Corvus Scribe.app"], check=True)
    for path in others[2:]:
        storage.trash(path)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--backup", type=Path)
    source.add_argument("--directory", type=Path)
    parser.add_argument("--retire", action="store_true")
    args = parser.parse_args()
    storage.initialize()
    if args.backup:
        retain(args.backup)
    else:
        queue = args.directory.resolve(strict=True)
        jobs = sorted(queue.rglob(".*.scribe"))
        for path in jobs:
            storage.migrate(path)
        print("Verified legacy jobs:", len(jobs))
        if args.retire:
            for path in jobs:
                storage.migrate(path, retire=True)
            print("Moved verified originals to Trash:", len(jobs))
