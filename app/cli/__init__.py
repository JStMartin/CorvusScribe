"""Platform-neutral Scribe CLI proposal.

Runs on Linux and on a macOS checkout. The AppKit app and caption export path
still use engine.py. This package is not copied by install.py.
"""

from .run import main, transcribe

__all__ = ["main", "transcribe"]
