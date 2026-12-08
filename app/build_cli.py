"""Build a deterministic, single-file Python executable without local state."""
from pathlib import Path
import sys
import zipfile


def build(target):
    source = Path(__file__).resolve().parent
    files = [source / (name + ".py") for name in
             ("audio_upload", "engine", "render_scribe", "usage", "storage")]
    files += [source / "helpers" / (name + ".py") for name in
              ("subtitles", "media", "reading_transcript", "transcript")]
    files += [source / "cli" / (name + ".py") for name in
              ("__init__", "__main__", "key", "run", "transcript", "transport")]
    with target.open("xb") as output:
        output.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr(zipfile.ZipInfo("__main__.py"), "from cli import main\nmain()\n")
            for file in files:
                name = "cli/" + file.name if file.parent.name == "cli" else file.name
                archive.writestr(zipfile.ZipInfo(name), file.read_bytes())
    target.chmod(0o755)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
