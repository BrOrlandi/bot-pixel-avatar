"""bot-pixel-avatar: consistent, transparent pixel art avatars for bots and AI agents."""

from __future__ import annotations

from pathlib import Path

__version__ = "0.1.0"

PACKAGE_DIR = Path(__file__).resolve().parent
STYLE_DIR = PACKAGE_DIR / "assets" / "style"


def style_reference_paths() -> list[Path]:
    """Return the bundled style reference sprite paths in deterministic order."""
    return sorted(STYLE_DIR.glob("*.png"))
