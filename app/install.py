"""Build the standalone Mac application using the local Xcode command-line tools."""

from pathlib import Path
from build_cli import build
import plistlib
import shutil
import subprocess
import tempfile

source = Path(__file__).resolve().parent
helpers = source / "helpers"
destination = Path.home() / "Applications/Corvus Scribe.app"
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
    subprocess.run(["swiftc", str(source / "main.swift"), "-o", str(binaries / "Corvus Scribe")], check=True)
    icon = "Corvus-Scribe.icns"
    shutil.copy2(source.parent / "assets" / icon, resources / icon)
    shutil.copy2(source.parent / "assets/Quill-Watermark.png", resources)
    identifier = "io.github.JStMartin.CorvusScribe"
    info = dict(CFBundleDisplayName="Corvus Scribe", CFBundleName="Corvus Scribe", CFBundleIdentifier=identifier, CFBundleExecutable="Corvus Scribe",
                CFBundlePackageType="APPL", CFBundleIconFile=icon, CFBundleVersion="2", CFBundleShortVersionString="1.1",
                NSHighResolutionCapable=True, CFBundleDocumentTypes=[dict(CFBundleTypeName="Audio or Video",
                CFBundleTypeRole="Viewer", LSHandlerRank="Alternate", LSItemContentTypes=["public.audio","public.movie"])])
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run(["codesign","--force","--sign","-",str(bundle)],check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(bundle)], check=True)
    previous = Path(work) / "previous.app"
    if destination.exists():
        if plistlib.loads((destination / "Contents/Info.plist").read_bytes())["CFBundleIdentifier"] != identifier:
            raise ValueError("An unrelated Corvus Scribe.app already exists.")
        destination.rename(previous)
    try:
        bundle.rename(destination)
    except OSError:
        if previous.exists():
            previous.rename(destination)
        raise
print(destination)
