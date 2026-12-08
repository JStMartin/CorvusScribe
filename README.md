# Corvus Scribe

Drop one local audio or video file into the window, or click **Choose File…**. Corvus Scribe prepares mono AAC, sends it directly to ElevenLabs batch Scribe v3 and saves timestamped TXT, SRT and WebVTT alongside the source. New submissions use ElevenLabs credits.

**Remove uh and um from transcript** starts enabled. Clear it for a separate `_Transcript_Verbatim.txt`. The cleaned TXT preserves affirmations such as “uh-huh.” Captions always preserve the words returned by Scribe. A matching saved response can regenerate the outputs without a second upload.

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


## Source and recovery


Corvus stores private data under `~/Library/Application Support/Corvus Scribe/`. SHA-256 of the original media identifies the job across moves and renames. A re-encode is a different file. Receipts holds the permanent submission markers. Recovery holds compressed provider replies and SHA-256 checksums. Jobs holds locks, timing data and render metadata. A legacy structured transcript without an identical current renderer is archived losslessly. Keep these directories together.


Maintenance runs during transcription and restore, or explicitly with `maintain`. Verified reproducible internal TXT, SRT and VTT older than 30 days go to Trash. Delivered files stay beside the media. Temporary upload workspaces are removed on normal exit. Review workspaces flagged after seven days in Logs/errors.log. Logs rotate at 1 MiB with three archives each. Successful deployments keep three Corvus deployment backups in Backups. Expired copies go to Trash. No scheduled background service is required.
