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


## Linux command line (proposal)

Awaiting integration. This is not the Mac app, and `app/install.py` does not bundle it. `app/linux_cli.py` transcribes one local file with the Scribe v3 settings from `app/engine.py`. Diarization stays off unless `--diarize` is passed. The Mac app still diarizes by default.

The key comes from `CORVUS_ELEVENLABS_API_KEY`, or from `ELEVENLABS_API_KEY` when that is unset. The Linux path does not read Keychain and does not call `/usr/bin/curl` or `/usr/bin/security`. It does not print or write the key.

```sh
python3 app/linux_cli.py /path/to/recording.mp4
python3 app/linux_cli.py /path/to/recording.mp4 --diarize
python3 app/linux_cli.py /path/to/recording.mp4 --allow-long
```

Beside the source it writes `recording.txt` and `recording.json`. The text is `[HH:MM:SS] text`, or `[HH:MM:SS] S1: text` when diarized. The clock is whole seconds. The JSON is the raw response and keeps the word times. Fillers are left as Scribe returned them. The upload waits 30 seconds to connect and 7200 seconds overall. A cost line prints credits remaining before and after the upload, from `GET /v1/user/subscription` (`character_count` and `character_limit`), and the v3 estimate of 18.34 credits per minute from `app/usage.py`.

A file over 120 minutes, or a calendar month that would pass 600 minutes in `~/.config/scribe/usage.json`, stops before upload unless `--allow-long` is set.

Shared with the Mac path: `SETTINGS`, mono AAC preparation, the word-timing check, and the 18.34 credit rate. Linux-only: the environment key, standard-library HTTPS, this reading TXT, the spend guards, and the subscription line. Receipts, cleaned TXT, and SRT/WebVTT stay on the Mac path until this proposal is integrated.

## Source and recovery


The private hidden `.<media-name>.scribe/` directory holds the submission marker and original response. For a same-stem package it lives beside the package directory. An interrupted submission without a reply requires reconciliation before another paid attempt. Keep those receipts when moving media. To roll back the app, rebuild the prior Git revision or restore the known-good bundle. Neither operation requires deleting media or Keychain entries.
