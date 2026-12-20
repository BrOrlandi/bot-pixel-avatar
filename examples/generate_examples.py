"""Regenerate the example gallery using bot-pixel-avatar directly (no external framework needed).

    uv run python examples/generate_examples.py icon|robot [name ...]

Images are written to examples/<mode>/<name>.png.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bot_pixel_avatar import pixel, providers, style_reference_paths

HERE = Path(__file__).resolve().parent


def run(name: str, item: dict, mode: str, provider: str = "auto") -> str:
    style_refs = style_reference_paths()
    subject = pixel.build_subject(
        name=item["title"],
        description=item["description"],
        mode=mode,
    )
    prompt = pixel.build_prompt(subject, len(style_refs), has_references=False)
    try:
        res = providers.generate_image(prompt, style_refs, provider=provider)
        sprite = pixel.postprocess_sprite(res.image)
        out_dir = HERE / mode
        out_dir.mkdir(exist_ok=True)
        sprite.save(out_dir / f"{name}.png", "PNG")
        return f"{name}: ok ({res.provider}/{res.model})"
    except Exception as exc:
        return f"{name}: FAILED {exc}"


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("icon", "robot"):
        print("Usage: python examples/generate_examples.py icon|robot [name ...]", file=sys.stderr)
        raise SystemExit(2)
    items = json.loads((HERE / "examples.json").read_text(encoding="utf-8"))
    mode, names = sys.argv[1], sys.argv[2:] or list(items)
    with ThreadPoolExecutor(4) as pool:
        for line in pool.map(lambda n: run(n, items[n], mode), names):
            print(line, flush=True)


if __name__ == "__main__":
    main()
