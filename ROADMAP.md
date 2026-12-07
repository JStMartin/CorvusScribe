# Corvus Scribe · Standalone distribution roadmap


## 1. Make the existing app portable

Start with the installed app described in [README.md](README.md). Today the build uses Swift command-line tools, the launcher runs system Python, and media preparation finds FFmpeg and ffprobe on PATH. Compile the window at release time. Package a private, pinned Python runtime with the engine, rendering helpers and licensed FFmpeg/ffprobe builds. Resolve executables relative to the bundle. Record versions, architectures, redistribution notices and checksums. Sign nested executables before signing the app, notarize, staple and distribute a DMG. Declare the macOS versions and architectures actually tested.


## 2. Preserve the file and billing contract

Keep the GUI drop target, file picker, default-on filler checkbox and CLI actions `file`, `intake` and `usage`. Keep audio-only mono AAC preparation, batch Scribe, word timings, speakers, recording-relative timestamps, cleaned TXT and faithful SRT/WebVTT. Clearing the checkbox produces a separate verbatim TXT. Preserve existing output conflicts, media fingerprints, per-file locks, submission markers and reuse of saved responses. An ambiguous paid request must remain reviewable.


## 3. Let an LLM request a transcription

Bundle a small Model Context Protocol (MCP) adapter that calls the engine. Proposed operations are estimate, submit, status and read transcript. The local file picker or an explicitly authorized folder supplies an opaque file ID. An estimate returns duration and estimated cost. Submit returns a job ID promptly. Repeated calls for the same authorized job reuse the receipt. Reading a transcript shares text only when the user authorizes that client. Keep media, API keys and unrestricted filesystem paths out of tool responses.


## Release gates

- On a clean supported Mac, install from the release image, choose a file in Finder and produce the three outputs without a shell setup. Check denied folder access and a missing credential produce actionable messages.
- Check same-job retries, an interrupted upload, conflicting files and temporary-audio cleanup. Qualify one fresh paid submission only with explicit test authorization.
- For each advertised client, estimate a job, approve one submission, retrieve the correct result and revoke the pairing. A second user must be unable to read it. A Mac that is offline must report unavailable.

## Cross-platform CLI (proposal, awaiting integration)

`app/cli/` is a modular Scribe v3 command for Linux and macOS checkouts, not part of the Mac app release. It reuses the Scribe settings, mono AAC preparation and the 18.34 credit estimate. It reports cost; it does not refuse long files or monthly totals. Keychain remains a macOS fallback only. `/usr/bin/curl` stays on the Mac engine path. Leave it unshipped until receipts and delivery files are reviewed with the AppKit path.
