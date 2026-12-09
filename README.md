# Corvus Scribe

The Midnight Quill window pairs a navy background and raven watermark with native macOS controls. Drop one local audio or video file into the window, or click **Choose File…**. Corvus Scribe prepares mono AAC, sends it directly to ElevenLabs batch Scribe v3 and saves timestamped TXT, SRT and WebVTT alongside the source. New submissions use ElevenLabs credits.

Use Tab or Shift-Tab to move between **Choose File…** and **Filler Filter**. Press Space to activate the focused control.

**Filler Filter** starts enabled and omits standalone “uh” and “um” sounds from the TXT transcript. Clear it for a separate `_Transcript_Verbatim.txt`. The cleaned TXT preserves affirmations such as “uh-huh.” Captions always preserve the words returned by Scribe. A matching saved response can regenerate the outputs without a second upload.

## Install

Requires macOS, the Xcode command-line tools (Swift and system Python 3), and FFmpeg/ffprobe on the app’s executable search path. The installer builds and ad-hoc signs a native AppKit window. Install between transcription jobs.

```sh
/usr/bin/python3 -B -m unittest discover -s tests
```

The app uses the existing **Keychain service `Corvus`, account `ElevenLabs`**. It also accepts the existing environment variable `CORVUS_ELEVENLABS_API_KEY` when supplied to its process. Corvus itself is unnecessary. macOS may ask the new build for access to the folder holding the input and outputs.

## Production releases


## Command line

```sh
scribe="$HOME/Applications/Corvus Scribe.app/Contents/Resources/transcribe"
"$scribe" file "/path/to/recording.mp4"
"$scribe" file "/path/to/recording.mp4" --verbatim
```


## Portable command line


Use Python 3.9+ with FFmpeg and FFprobe on PATH. No pip install or Mac GUI is required for the CLI. From an authenticated GitHub CLI in a fresh directory, download and check the executable. Alternatively copy just the one file from the Mac app.

```sh
grep '  corvus-scribe$' SHA256SUMS | shasum -a 256 -c -
chmod +x corvus-scribe
./corvus-scribe --help
```

```sh
cp "$HOME/Applications/Corvus Scribe.app/Contents/Resources/corvus-scribe" ./
./corvus-scribe --offline recording.mp4 recovered.txt --diarize
```

A new online submission uses paid ElevenLabs credits. Use `./corvus-scribe recording.mp4 --diarize` only with approval. For another language supply `--lang` with its language code. Agents must enforce their own approval and spending rules. The CLI reads CORVUS_ELEVENLABS_API_KEY then ELEVENLABS_API_KEY, with macOS Keychain fallback. Supply secrets through the host secret manager. Online preflight needs subscription read access and new jobs need speech-to-text access. Credit differences can include other concurrent usage.


The CLI shares the engine, lock, submission receipts and saved responses with the Mac app on the same account. Linux uses ~/.local/share/corvus-scribe/. Receipts are local and do not travel inside the executable. Coordinate job ownership before changing machines. Use --offline to recover from the local store with no upload. An uncertain submission requires reconciliation before any retry.

Build a fresh standalone file with `python3 -B app/build_cli.py ./corvus-scribe`. Package the app with the same revision and compare its embedded executable against this file before publishing.

## Source and recovery


Corvus stores private data under `~/Library/Application Support/Corvus Scribe/`. SHA-256 of the original media identifies the job across moves and renames. A re-encode is a different file. Receipts holds the permanent submission markers. Recovery holds compressed provider replies and SHA-256 checksums. Jobs holds locks, timing data and render metadata. A legacy structured transcript without an identical current renderer is archived losslessly. Keep these directories together.


Maintenance runs during transcription and restore, or explicitly with `maintain`. Verified reproducible internal TXT, SRT and VTT older than 30 days go to Trash. Delivered files stay beside the media. Temporary upload workspaces are removed on normal exit. Review workspaces flagged after seven days in Logs/errors.log. Logs rotate at 1 MiB with three archives each. Successful deployments keep three Corvus deployment backups in Backups. Expired copies go to Trash. No scheduled background service is required.
