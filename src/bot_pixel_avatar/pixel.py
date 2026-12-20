"""Pure image and prompt helpers for bot-pixel-avatar."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from PIL import Image

SIDE = 512

STYLE_PROMPT = (
    "Pixel art game sprite in exactly the same style as the first {n} reference images (they are style "
    "examples only: do not copy their subjects, clothing, hats, accessories or props): chunky visible pixels "
    "(about 48 pixels tall overall), crisp dark 1-pixel outline, flat colors with 2-3 shading tones per color, "
    "no anti-aliasing, no gradients, no text, no letters, no drop shadow, cute chibi proportions, three-quarter "
    "view, centered, filling about 80% of the frame. Solid flat magenta background (#FF00FF) everywhere "
    "outside the sprite, including any gaps and holes inside it; do not use magenta in the sprite. "
    "Nothing else in the scene. {extra}Subject: "
)

REFERENCES_HINT = (
    "The remaining reference images show what the subject looks like: follow their shapes "
    "and colors, redrawn as a pixel art sprite. "
)

MODES = ("icon", "robot")
DEFAULT_MODE = "icon"
_MODE_WORDS = {
    "icon": "icon",
    "ícone": "icon",
    "icone": "icon",
    "object": "icon",
    "objeto": "icon",
    "robot": "robot",
    "robô": "robot",
    "robo": "robot",
    "bot": "robot",
    "character": "robot",
    "personagem": "robot",
}


def normalize_mode(value: Optional[str]) -> Optional[str]:
    """Normalize a mode string (EN/PT aliases) to 'icon' or 'robot'."""
    return _MODE_WORDS.get(str(value or "").strip().casefold())


def split_mode(details: str) -> tuple[Optional[str], str]:
    """Extract a leading mode word from free text: 'robot, holding keys' -> ('robot', 'holding keys')."""
    m = re.match(r"^\s*([^\s,.;:]+)\s*[,.;:]?\s*(.*)$", details or "", re.S)
    if m and (mode := normalize_mode(m.group(1))):
        return mode, m.group(2).strip()
    return None, (details or "").strip()


def subject_for_role(
    name: str,
    description: str = "",
    mode: str = DEFAULT_MODE,
    theme: str = "",
) -> str:
    """Build a subject prompt from a bot's name and role.

    - ``icon``: a single concrete object (like an app icon), no character or face.
    - ``robot``: a small cute robot character personifying the bot, holding tools of its job.
    """
    role = f'an AI assistant called "{name}"' + (f" whose job is: {description}" if description else "")
    hint = f" Theme to use: {theme}." if theme else ""
    if mode == "robot":
        return (
            f"a small cute robot character that personifies {role}, wearing or holding the most "
            f"recognizable tools and props of that job.{hint} Do not copy clothing, hats or props "
            "from the style reference images (no chef hat, apron or backpack unless this job really "
            "uses one); give it a hat or outfit only if it clearly belongs to this job, otherwise a "
            "bare robot head. No text, no screens with writing."
        )
    return (
        f"one single concrete object (or a tight group of two or three objects) that clearly "
        f"symbolizes {role}, like an app icon.{hint} An object only: no character, no robot, no "
        "person, no face, no eyes, no hands. No text, no screens with writing."
    )


def build_subject(
    *,
    name: str = "",
    description: str = "",
    subject: str = "",
    details: str = "",
    mode: Optional[str] = None,
    catalog_subject: str = "",
    default_mode: str = DEFAULT_MODE,
) -> str:
    """Assemble the final subject string from explicit inputs and optional catalog entry."""
    norm_mode = normalize_mode(mode) if mode else None
    if subject:
        main = subject.strip()
        if norm_mode == "robot" and "robot" not in main.casefold():
            main = f"a small cute robot character: {main}"
        elif norm_mode == "icon":
            main = f"{main}. An object only: no character, no robot, no person, no face, no eyes, no hands"
    elif norm_mode:
        main = subject_for_role(name or "bot", description, norm_mode, theme=catalog_subject)
    else:
        main = catalog_subject or subject_for_role(name or "bot", description, default_mode)

    if details and details.strip():
        main = f"{main}. Extra direction from the user: {details.strip()}"
    return main


def build_prompt(subject: str, n_style: int, has_references: bool) -> str:
    """Combine STYLE_PROMPT, optional reference hint, and the subject."""
    return STYLE_PROMPT.format(n=n_style, extra=REFERENCES_HINT if has_references else "") + subject


def _is_magenta(r: int, g: int, b: int) -> bool:
    return r > 170 and b > 170 and g < 100 and abs(r - b) < 80


def remove_background(img: Image.Image, holes: Optional[list] = None, tolerance: int = 40) -> Image.Image:
    """Make the background transparent.

    Magenta background (requested by STYLE_PROMPT): every magenta pixel is removed, including
    enclosed holes. White background fallback (when a model ignores magenta): flood-fill from
    the borders and from any seed coordinates in ``holes`` (``[x, y]``), preserving white inside
    the sprite.
    """
    img = img.convert("RGBA")
    w, h = img.size
    px = img.load()
    if _is_magenta(*px[0, 0][:3]) and _is_magenta(*px[w - 1, h - 1][:3]):
        for y in range(h):
            for x in range(w):
                if _is_magenta(*px[x, y][:3]):
                    px[x, y] = (0, 0, 0, 0)
        return img

    seen = bytearray(w * h)
    stack = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
    stack += [tuple(p) for p in (holes or [])]
    while stack:
        x, y = stack.pop()
        if not (0 <= x < w and 0 <= y < h):
            continue
        i = y * w + x
        if seen[i]:
            continue
        seen[i] = 1
        r, g, b, a = px[x, y]
        if a and min(r, g, b) < 255 - tolerance:
            continue
        px[x, y] = (0, 0, 0, 0)
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx]:
                stack.append((nx, ny))
    return img


def fit_square(sprite: Image.Image, size: int = SIDE, margin: float = 0.02) -> Image.Image:
    """Crop tightly to the sprite and scale (nearest neighbour) to fill a ``size x size`` square."""
    bbox = sprite.getbbox()
    if not bbox:
        raise ValueError("the generated image is empty after removing the background")
    s = sprite.crop(bbox)
    side = max(1, round(max(s.size) * (1 + 2 * margin)))
    frame = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    frame.alpha_composite(s, ((side - s.width) // 2, (side - s.height) // 2))
    return frame.resize((size, size), Image.NEAREST)


def postprocess_sprite(
    raw: Image.Image,
    *,
    size: int = SIDE,
    holes: Optional[list] = None,
    margin: float = 0.02,
) -> Image.Image:
    """Remove background and fit sprite into a crisp transparent square."""
    return fit_square(remove_background(raw, holes=holes), size=size, margin=margin)


def load_catalog(path: Optional[Path]) -> tuple[dict, Path]:
    """Load an optional JSON catalog file, returning ``(data, base_dir)``."""
    if not path:
        return {}, Path.cwd()
    real = path.expanduser().resolve()
    if not real.is_file():
        raise FileNotFoundError(f"catalog file not found: {real}")
    data = json.loads(real.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"catalog must be a JSON object: {real}")
    return data, real.parent


def find_catalog_entry(catalog: dict, name: str) -> Optional[dict]:
    """Find a catalog entry whose key or name/title matches ``name`` (case-insensitive)."""
    t = name.strip().casefold()
    if not t:
        return None
    for key, entry in catalog.items():
        if not isinstance(entry, dict):
            continue
        names = {key, entry.get("name", ""), entry.get("nome", ""), entry.get("title", "")}
        if t in {str(n).strip().casefold() for n in names if n}:
            return entry
    return None


def entry_field(entry: dict, *keys: str):
    """Return the first truthy field among ``keys`` (supports EN and PT catalog keys)."""
    for k in keys:
        if entry.get(k):
            return entry[k]
    return None


def resolve_paths(base: Path, values) -> list[Path]:
    """Resolve relative paths against ``base``."""
    return [(base / v).expanduser().resolve() for v in (values or [])]
