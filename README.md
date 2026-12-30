<p align="center">
  <img src="docs/Social-Preview.png" width="100%" alt="Corvus Scribe for macOS and Linux — Turn recordings into transcripts and captions. TXT, SRT, VTT and JSON.">
</p>

<p align="center">
  <a href="#mac-app">Mac app</a> &nbsp;·&nbsp;
  <a href="#portable-cli">Portable CLI</a> &nbsp;·&nbsp;
  <a href="#how-recovery-works">Recovery</a> &nbsp;·&nbsp;
  <a href="https://github.com/JStMartin/CorvusScribe/releases">Releases</a>
</p>

<p align="center">
  <a href="https://github.com/JStMartin/CorvusScribe/actions/workflows/offline.yml"><img alt="Offline tests" src="https://github.com/JStMartin/CorvusScribe/actions/workflows/offline.yml/badge.svg?branch=main"></a>
</p>

Drop an interview, lecture or screen recording into the Mac app. Corvus Scribe checks for a saved transcription locally. For a new recording, review the estimated credits and choose **Transcribe** to send audio to a speech-to-text API. The app saves a timestamped transcript and two subtitle files beside the recording.

The Mac app and the command line both request speaker detection and word-level timing. The Mac app uses that data to time captions and label speakers automatically. The CLI also saves the underlying word timings in JSON for use in scripts.

**Current provider:** ElevenLabs Scribe. New transcriptions use your ElevenLabs credits. You can regenerate files from a saved response locally, even after moving or renaming the recording.

| Choose your workflow | Runs on | Output |
| --- | --- | --- |
| [Desktop](#mac-app) · drag and drop | macOS · Swift and AppKit | Speaker-labeled TXT, SRT and WebVTT with timestamps |
| [Command line](#portable-cli) · one file per invocation | macOS and Linux · Python 3.9+ | Timestamped TXT with optional speaker labels, plus word-level JSON |

## Keep the captions faithful

The Mac app’s **Filler Filter** removes standalone “uh” and “um” hesitations from the reading copy. It preserves expressions like “uh-huh.” The captions keep the words returned by the speech model. Turn the filter off to make a separate verbatim TXT from the same saved response.

An illustrative interview excerpt shows the difference.

| Output | Excerpt |
| --- | --- |
| Captions and verbatim TXT | Um, did you keep the original take? |
| Filtered TXT | Did you keep the original take? |
| Both versions | Uh-huh, right down to the last frame. |

## Mac app

<p align="center">
  <img src="docs/Midnight-Quill.png" width="760" alt="Corvus Scribe v1.3.0 on macOS with a navy background, gold Choose File button and Filler Filter enabled">
</p>

Choose File and the enabled Filler Filter switch turn from Champagne Gold to Amber Gold when you move the pointer over them. Moving away restores Champagne Gold.

The footer shows the transcription provider, output formats and installed app version. The provider label does not verify your API key.

Start with a local audio or video file containing **one audio track**. The desktop app uses English. Use the CLI to select another language.

1. Install the Xcode Command Line Tools and FFmpeg with ffprobe. With Homebrew installed, use `brew install ffmpeg`.
2. Download the Apple Silicon ZIP from [Releases](https://github.com/JStMartin/CorvusScribe/releases) when available, or build from source below.
3. Open **Corvus Scribe**. Save your ElevenLabs API key in macOS Keychain when prompted. To change it later, choose **ElevenLabs API Key…** in the app menu or press **⌘,**.
4. Drop a file on the window or click **Choose File…**. Review the preview and choose an action. Opening a recording from Finder also shows a preview. Use Tab, Shift-Tab and Space to operate the controls from the keyboard.

For `Interview.mov`, look beside the original for `Interview_Transcript.txt`, `Interview.srt` and `Interview.vtt`. Switching off the filter produces `Interview_Transcript_Verbatim.txt`.

### Build from source

The Mac build uses system Python 3 and Swift. The app looks for FFmpeg and ffprobe in the standard Homebrew and system paths.

```sh
git clone https://github.com/JStMartin/CorvusScribe.git
cd CorvusScribe
/usr/bin/python3 -B app/install.py
open "dist/Corvus Scribe.app"
```

The build refuses to replace an existing app. Pass `--output-dir` with a fresh directory for another build. The app is ad-hoc signed and has no Apple notarization. If macOS blocks the download, review the source and build locally.

## Portable CLI

Requires Python 3.9+, FFmpeg and ffprobe on your PATH. No pip packages required. From the repository root, build the single executable and inspect its options without an API key.

```sh
python3 -B app/build_cli.py ./corvus-scribe
./corvus-scribe --help
```

Provide `ELEVENLABS_API_KEY` through your secret manager. The CLI needs subscription read access for credit checks and speech-to-text access for new jobs. On macOS it can also read the app’s Keychain entry.

```sh
# Online · sends audio to ElevenLabs and uses credits for a new job
./corvus-scribe Interview.mov --diarize

# Offline · requires a matching local response and unused output names
./corvus-scribe Interview.mov Review.txt --offline --diarize
```

Use `--diarize` to show speaker labels such as `S1` and `S2` in the CLI transcript. Without it, the TXT omits labels. The JSON preserves the speaker IDs and word timings returned by the provider in either mode.

The first command writes `Interview.txt` and `Interview.json`. The second writes `Review.txt` and `Review.json`. Use `--lang` with a language code for another language. Use the same language when recovering a saved job.

Example CLI output with speaker labels

```text
[00:00:04] S1: Um, did you keep the original take?
[00:00:07] S2: Uh-huh, right down to the last frame.
```

## How recovery works

<p align="center">
  <img src="docs/Visible-Recovery.png" width="760" alt="Saved transcription available for a 45-minute example recording. Regenerate Files works offline.">
</p>

Selecting a file on the Mac checks the local receipt, saved response, settings and requested outputs. Change **Filler Filter** to preview a cleaned or verbatim transcript. No audio is sent during this check.

| Preview | What happens next |
| --- | --- |
| New transcription | Review the estimated credits. Only **Transcribe** can start a paid request from the Mac window. |
| Saved transcription available | **Regenerate Files**, **Restore Missing Files** or **Generate Verbatim TXT** creates the missing outputs locally. Recovery cannot fall back to a paid upload. |
| All files are up to date | **Show in Finder** reveals the transcript. |
| Needs review | **View Details** explains uncertain submissions, incompatible settings, damaged records or conflicting files. Existing files stay intact. |

The portable CLI keeps its direct workflow. Use `--offline` for local recovery with fresh output names.

```mermaid
flowchart LR
    A[Recording] --> B{Local receipt}
    B -->|Matching response| C[Render locally]
    B -->|New job authorized| D[Extract mono AAC]
    D --> E[Speech-to-text API]
    E --> F[Save response]
    F --> C
    B -->|Uncertain submission| G[Stop for review]
    C --> H[Mac · TXT + SRT + VTT]
    C --> I[CLI · TXT + JSON]
```

A SHA-256 fingerprint follows a file across renames. Re-encoding changes the fingerprint. A per-file lock prevents simultaneous submissions in the same local store. If a request may have reached the provider but no response was saved, Corvus stops. Check the provider’s usage records before attempting another submission.

## Privacy and billing

- For new transcriptions, Corvus Scribe sends the extracted audio directly to ElevenLabs. Only process recordings you have permission to share. Review the [ElevenLabs privacy policy](https://elevenlabs.io/privacy-policy) before uploading sensitive material.
- Saved responses, timings and exported text can contain the full conversation. Protect them like the source recording. See [storage, credentials and recovery](docs/Operations.md).
- The CLI reports credit estimates and account usage when available. Other activity can affect the difference. Check your provider account for actual charges.

## Development

[Contributing and tests](CONTRIBUTING.md) · [Roadmap](ROADMAP.md) · [Security](SECURITY.md) · [Release notes](CHANGELOG.md)

This distribution preserves earlier development history with environment-specific references removed. Historical revisions may depend on earlier tooling. Use the current branch or a reviewed release for builds.

### License

No open-source license has been granted. See [usage and redistribution](docs/Operations.md#usage-and-redistribution).
