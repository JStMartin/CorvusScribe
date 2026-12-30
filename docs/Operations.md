# Operating Corvus Scribe

## Credentials

Both front ends check `CORVUS_ELEVENLABS_API_KEY`, then `ELEVENLABS_API_KEY`. On macOS, the fallback is a generic Keychain password under service **Corvus Scribe**, account **ElevenLabs**. The app menu can save or replace that entry. Keychain Access can remove it. A shell variable takes precedence only when inherited by the process.

Saving a key does not validate it or send audio. A provider request can incur charges. The Mac app checks files locally on selection. Click **Transcribe** to authorize a new request. Estimates use a fixed rate that may differ from your plan. Direct CLI jobs do not wait for this window. Neither interface sets a monthly spending cap.

## Storage and recovery

| Platform | Local job store |
| --- | --- |
| macOS | `~/Library/Application Support/Corvus Scribe/` |
| Linux | `~/.local/share/corvus-scribe/` |

Keep the store together when backing up. **Receipts** record submission state, **Recovery** holds compressed provider responses and checksums, and **Jobs** holds locks and render metadata. The store belongs to the local user. It is not scoped to an API key. Switching machines or removing receipts can defeat duplicate protection.

- **Preview** — A busy recording can be checked again. Resolve older records and permission errors before proceeding. A changed recording requires a fresh check.
- **Already submitted** — A compatible saved response lets both front ends render locally. Use a fresh CLI output name.
- **Uncertain submission** — Preserve the receipt. Check the provider account for the original request. Avoid retrying while the charge or result is unresolved.
- **Output conflict** — Inspect and preserve existing files before choosing a new destination. The CLI requires unused TXT and JSON names.
- **Missing track or multiple tracks** — Export a copy with one audio track. Changing media bytes creates a new fingerprint and may result in a new charge.
- **Missing tools** — Check `ffmpeg -version` and `ffprobe -version`. On macOS install both in `/opt/homebrew/bin` or `/usr/local/bin`.

The desktop engine can retire verified reproducible internal caption and text files after 30 days. This does not remove delivered outputs or saved provider replies. Temporary audio is normally removed on exit. Keep backups of valuable recordings and transcripts.

## Verify a release

In a fresh directory, download the two release artifacts and the checksum file from the same release.

```sh
shasum -a 256 -c SHA256SUMS
chmod +x corvus-scribe
./corvus-scribe --help
```

On Linux use `sha256sum -c SHA256SUMS`. Checksums confirm file integrity against the published list. The macOS ZIP targets Apple Silicon and uses ad-hoc signing.

## Usage and redistribution

The repository provides source for inspection. There is currently no general license to reuse, modify or redistribute the code or artwork. Obtain permission before redistribution. Third-party tools and services remain subject to their own terms.
