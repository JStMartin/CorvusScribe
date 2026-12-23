# Contributing

For bug reports, include the OS, app version, Python and FFmpeg versions, and steps using synthetic media. Remove credentials, file paths and private transcript content. Follow [Security](SECURITY.md) for sensitive reports.

Discuss substantial changes in an issue before sending code. No open-source license has been selected.

## Test locally

Install FFmpeg and ffprobe, then run from the repository root.

```sh
python3 -B -m unittest discover -s tests -v
```

The tests use synthetic audio and simulated provider responses. Keep provider credentials out of CI.

## Code map

- `app/main.swift` owns the native window and Keychain setup.
- `app/engine.py` coordinates media checks, locks, submission and replay.
- `app/storage.py` owns receipts and recoverable responses.
- `app/helpers/` formats reading copies and timed subtitles.
- `app/cli/` implements the portable interface and HTTPS transport.
- `app/build_cli.py` builds the executable embedded in the Mac bundle.

Preserve word timings and speaker labels, protect existing files, and stop on uncertain submission state. Test both first-use and recovery paths with offline fixtures. For a Mac release, verify the signature and compare the embedded CLI byte-for-byte with a separate build.
