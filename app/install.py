"""Build the standalone Mac application using the local Xcode command-line tools."""

from pathlib import Path
from build_cli import build
import plistlib
import shutil
import subprocess
import tempfile
import argparse

source = Path(__file__).resolve().parent
helpers = source / "helpers"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output-dir", type=Path, default=Path("dist"))
output = parser.parse_args().output_dir.resolve()
output.mkdir(parents=True, exist_ok=True)
destination = output / "Corvus Scribe.app"
if destination.exists() or destination.is_symlink():
    parser.error("Choose an empty output directory with --output-dir.")
with tempfile.TemporaryDirectory(dir=destination.parent) as work:
    bundle = Path(work) / destination.name
    contents = bundle / "Contents"
    binaries = contents / "MacOS"
    resources = contents / "Resources"
    binaries.mkdir(parents=True)
    resources.mkdir()
    build(resources / "corvus-scribe")
    for name in ("audio_upload", "engine", "render_scribe", "usage", "storage"):
        shutil.copy2(source / (name + ".py"), resources)
    for name in ("subtitles", "media", "reading_transcript", "transcript"):
        shutil.copy2(helpers / (name + ".py"), resources)
    shutil.copy2(source / "transcribe", resources)
    executable = binaries / "Corvus Scribe"
    subprocess.run(["swiftc", "-file-prefix-map", f"{source}=app", "main.swift",
                    "-o", str(executable)], cwd=source, check=True)
    if bytes(source) in executable.read_bytes():
        raise RuntimeError("The executable contains the local source directory.")
    icon = "Corvus-Scribe.icns"
    shutil.copy2(source.parent / "assets" / icon, resources / icon)
    shutil.copy2(source.parent / "assets/Quill-Watermark.png", resources)
    identifier = "io.github.JStMartin.CorvusScribe"
    info = dict(CFBundleDisplayName="Corvus Scribe", CFBundleName="Corvus Scribe", CFBundleIdentifier=identifier, CFBundleExecutable="Corvus Scribe",
                CFBundlePackageType="APPL", CFBundleIconFile=icon, CFBundleVersion="4", CFBundleShortVersionString="1.2.1",
                NSHighResolutionCapable=True, CFBundleDocumentTypes=[dict(CFBundleTypeName="Audio or Video",
                CFBundleTypeRole="Viewer", LSHandlerRank="Alternate", LSItemContentTypes=["public.audio","public.movie"])])
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run(["codesign","--force","--sign","-",str(bundle)],check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(bundle)], check=True)
    bundle.rename(destination)
print(destination)
