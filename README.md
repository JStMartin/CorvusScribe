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


## Cross-platform CLI (proposal)


It reuses `SETTINGS`, mono AAC preparation, the word-timing check and the 18.34 credits/min estimate from this repo. Diarization is off unless `--diarize` is passed. The Mac app still diarizes by default.

The key comes from `CORVUS_ELEVENLABS_API_KEY`, then `ELEVENLABS_API_KEY`. On macOS only, Keychain service `Corvus` / account `ElevenLabs` is an optional fallback when neither env var is set. HTTPS uses the standard library, not `/usr/bin/curl`. The key is not printed or written.


```sh
cd app && python3 -m cli /path/to/recording.mp4
python3 -m cli /path/to/recording.mp4 --diarize
python3 -m cli /path/to/recording.mp4 /path/to/out.txt --lang eng
```

Beside the source (or at `out`) it writes a `.txt` and matching `.json`. The text is `[HH:MM:SS] text`, or `[HH:MM:SS] S1: text` when diarized. The clock is whole seconds. The JSON keeps the word times. Connect timeout 30 s; upload max 7200 s.

## Source and recovery


The private hidden `.<media-name>.scribe/` directory holds the submission marker and original response. For a same-stem package it lives beside the package directory. An interrupted submission without a reply requires reconciliation before another paid attempt. Keep those receipts when moving media. To roll back the app, rebuild the prior Git revision or restore the known-good bundle. Neither operation requires deleting media or Keychain entries.
