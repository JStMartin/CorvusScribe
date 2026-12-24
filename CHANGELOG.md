# Release notes

## 1.2.2 · Midnight Quill

- The Mac window uses Corvus Navy. Choose File and the enabled Filler Filter switch use Champagne Gold at rest and Amber Gold on hover.
- The app icon, CLI behavior and transcription formats are unchanged.

## 1.2.1 · Midnight Quill

- The Mac window shows the provider on the left, TXT · SRT · VTT in the center and the installed version on the right.
- Transcripts and captions still save beside the recording. The CLI and transcription behavior are unchanged.

## 1.2.0 · Midnight Quill

- Drop an audio or video file onto the native Mac window, or use the keyboard to choose a file and toggle Filler Filter.
- Save an ElevenLabs key in macOS Keychain at first launch or from the app menu.
- Get automatic speaker labels in the Mac app’s cleaned or verbatim TXT, SRT and WebVTT files.
- Export word timings as JSON on macOS or Linux. Add `--diarize` to show speaker labels in the CLI transcript.
- Recover compatible saved responses locally. Uncertain submissions stop for review.
- Build into a separate directory without replacing an installed app.

The Apple Silicon ZIP requires system Python 3, FFmpeg and ffprobe. The app is ad-hoc signed and has no Apple notarization. The portable CLI requires Python 3.9+ and FFmpeg with ffprobe. New transcription requests send audio to ElevenLabs and use credits.

See [the setup guide](README.md) and [download verification](docs/Operations.md#verify-a-release).
