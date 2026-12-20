"""Command-line interface for bot-pixel-avatar."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

from PIL import Image

from . import __version__, animation, auth, pixel, providers, style_reference_paths


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "avatar").strip().lower()).strip("-")
    return slug or "avatar"


def _default_output_path(name: str, subject: str, mode: str) -> Path:
    stem = _slugify(name or subject or "bot-avatar")
    return Path.cwd() / f"{stem}-{mode}.png"


def _cmd_animate(args: argparse.Namespace) -> int:
    source = Path(args.input).expanduser()
    path = Path(args.output).expanduser() if args.output else source.with_suffix(".gif")
    if path.suffix.lower() != ".gif" or source.resolve() == path.resolve():
        raise ValueError("Choose a separate .gif output file.")
    with Image.open(source, formats=["PNG"]) as sprite:
        path.parent.mkdir(parents=True, exist_ok=True)
        animation.save_gif(sprite, path, args.eyes)
    result = {"success": True, "output": str(path.resolve())}
    print(json.dumps(result) if args.json else f"Saved animation to {path}")
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    catalog, base = pixel.load_catalog(Path(args.catalog)) if args.catalog else ({}, Path.cwd())
    lookup = args.entry or args.name or ""
    entry = pixel.find_catalog_entry(catalog, lookup) if lookup else None
    entry = entry or {}

    name = args.name or pixel.entry_field(entry, "name", "nome", "title") or ""
    description = args.description or pixel.entry_field(entry, "description", "descricao") or ""
    subject = args.subject or ""
    details = args.details or ""

    mode_arg = args.mode
    if not mode_arg and details:
        parsed_mode, rest = pixel.split_mode(details)
        if parsed_mode:
            mode_arg, details = parsed_mode, rest
    if not mode_arg and subject:
        parsed_mode, rest = pixel.split_mode(subject)
        if parsed_mode and rest:
            mode_arg, subject = parsed_mode, rest

    env_default_mode = pixel.normalize_mode(os.environ.get("BOT_PIXEL_AVATAR_MODE")) or pixel.DEFAULT_MODE
    effective_mode = pixel.normalize_mode(mode_arg) if mode_arg else None
    if mode_arg and not effective_mode:
        raise ValueError(f"Invalid mode '{mode_arg}'. Use 'icon' or 'robot'.")

    if not any((name, description, subject, details, entry)):
        if sys.stdin.isatty() and not args.json:
            print("Let's create your pixel art avatar!\n")
            name = input("Bot name (e.g. Finance Bot): ").strip()
            description = input("What does the bot do? (optional): ").strip()
            raw_mode = input("Style — 'icon' (single object) or 'robot' (cute robot character) [icon]: ").strip()
            effective_mode = pixel.normalize_mode(raw_mode) or env_default_mode
            details = input("Extra details (optional): ").strip()
        else:
            raise ValueError("Provide at least one of --name, --description, --subject, or --entry.")

    out_mode = effective_mode or env_default_mode
    output_path = Path(args.output).expanduser() if args.output else _default_output_path(name, subject, out_mode)
    if args.gif and not args.output:
        output_path = output_path.with_suffix(".gif")
    if args.gif and output_path.suffix.lower() != ".gif":
        raise ValueError("Use a .gif output with --gif.")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    custom = bool(details or subject or effective_mode or args.ref)
    fixed = pixel.entry_field(entry, "image", "solto_fixo")
    raw_fixed = pixel.entry_field(entry, "raw", "sprite_fixo")
    holes = pixel.entry_field(entry, "holes", "furos")

    if fixed and not custom:
        sprite = Image.open(base / fixed).convert("RGBA")
        used_provider, used_model = "catalog", "fixed"
        final_prompt = f"fixed:{fixed}"
    elif raw_fixed and not custom:
        raw_img = Image.open(base / raw_fixed)
        sprite = pixel.postprocess_sprite(raw_img, size=args.size, holes=holes)
        used_provider, used_model = "catalog", "fixed-raw"
        final_prompt = f"fixed-raw:{raw_fixed}"
    else:
        style_refs = style_reference_paths()
        catalog_refs = pixel.resolve_paths(base, pixel.entry_field(entry, "references", "referencias"))
        cli_refs = [Path(r).expanduser().resolve() for r in (args.ref or [])]
        extra_refs = catalog_refs + cli_refs
        for ref in extra_refs:
            if not ref.is_file():
                raise FileNotFoundError(f"Reference image not found: {ref}")

        catalog_subject = pixel.entry_field(entry, "subject", "assunto") or ""
        final_subject = pixel.build_subject(
            name=name,
            description=description,
            subject=subject,
            details=details,
            mode=effective_mode,
            catalog_subject=catalog_subject,
            default_mode=env_default_mode,
        )
        final_prompt = pixel.build_prompt(final_subject, len(style_refs), bool(extra_refs))

        if args.dry_run:
            info = {
                "success": True,
                "dry_run": True,
                "mode": out_mode,
                "output": str(output_path.resolve()),
                "style_references": [str(p) for p in style_refs],
                "subject_references": [str(p) for p in extra_refs],
                "prompt": final_prompt,
            }
            if args.json:
                print(json.dumps(info, indent=2))
            else:
                print(f"Mode:   {out_mode}")
                print(f"Output: {output_path.resolve()}")
                print(f"Prompt:\n{final_prompt}")
            return 0

        res = providers.generate_image(
            final_prompt,
            style_refs + extra_refs,
            provider=args.provider,
            model=args.model,
        )
        sprite = pixel.postprocess_sprite(res.image, size=args.size, holes=holes)
        used_provider, used_model = res.provider, res.model

    if output_path.suffix.lower() == ".gif":
        animation.save_gif(sprite, output_path)
    else:
        sprite.save(output_path, "PNG")
    result = {
        "success": True,
        "output": str(output_path.resolve()),
        "mode": out_mode,
        "size": args.size,
        "provider": used_provider,
        "model": used_model,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Saved avatar to {result['output']} ({used_provider}/{used_model}, {out_mode}, {args.size}x{args.size})")
    return 0


def _cmd_auth_login(args: argparse.Namespace) -> int:
    if args.import_codex:
        creds = auth.import_codex_credentials()
        msg = f"Imported ChatGPT credentials from Codex CLI into {auth.auth_file_path()}"
    else:
        creds = auth.login_chatgpt(open_browser=not args.no_browser, timeout=args.timeout)
        msg = f"Signed in with ChatGPT subscription! Credentials saved to {auth.auth_file_path()}"

    if args.json:
        print(json.dumps({
            "success": True,
            "provider": "chatgpt",
            "account_id": creds.account_id or None,
            "auth_file": str(auth.auth_file_path()),
        }, indent=2))
    else:
        print(msg)
    return 0


def _cmd_auth_set_key(args: argparse.Namespace) -> int:
    key = args.key
    if not key:
        key = getpass.getpass(f"Enter {args.provider} API key: ").strip()
    path = auth.set_api_key(args.provider, key)
    if args.json:
        print(json.dumps({"success": True, "provider": args.provider, "auth_file": str(path)}, indent=2))
    else:
        print(f"Saved {args.provider} API key to {path}")
    return 0


def _cmd_auth_status(args: argparse.Namespace) -> int:
    status = auth.auth_status()
    if args.json:
        print(json.dumps(status, indent=2))
        return 0
    print(f"Auth file: {status['auth_file']}\n")
    for name, info in status["providers"].items():
        mark = "✓" if info["configured"] else "✗"
        detail = f"({info['source']})" if info["configured"] and info.get("source") else "(not configured)"
        if name == "chatgpt" and info.get("expired"):
            detail += " [expired — will auto-refresh]" if info.get("has_refresh_token") else " [expired]"
        print(f"  {mark} {name:<8} {detail}")
    return 0


def _cmd_auth_logout(args: argparse.Namespace) -> int:
    removed = auth.logout(args.provider)
    if args.json:
        print(json.dumps({"success": True, "removed": removed}, indent=2))
    elif removed:
        print(f"Removed saved credentials for: {', '.join(removed)}")
    else:
        print("No saved credentials found to remove.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bot-pixel-avatar",
        description="Generate consistent, transparent pixel art avatars (icon or robot mode) for bots and AI agents.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    animate = sub.add_parser("animate", help="Animate an existing PNG locally")
    animate.add_argument("input", help="Source PNG")
    animate.add_argument("-o", "--output", help="Destination GIF (defaults to input stem + .gif)")
    animate.add_argument("--eyes", default="", help="Blink and glance: x,y,w,h:x,y,w,h on a plain visor")
    animate.add_argument("--json", action="store_true")
    animate.set_defaults(func=_cmd_animate)

    # --- generate ---
    gen = sub.add_parser("generate", aliases=["gen"], help="Generate a pixel art avatar PNG or GIF")
    gen.add_argument("--name", "-n", default="", help="Bot or agent name (e.g. 'Finance Bot')")
    gen.add_argument("--description", "-d", default="", help="What the bot does (e.g. 'Tracks bills and budget')")
    gen.add_argument(
        "--mode", "-m",
        default="",
        help="Drawing style: 'icon' (single object, like an app icon) or 'robot' (cute robot character). "
             "Also accepts PT aliases (ícone, objeto, robô).",
    )
    gen.add_argument("--subject", "-s", default="", help="Explicit subject to draw (overrides name/description)")
    gen.add_argument("--details", default="", help="Extra direction appended to the subject (e.g. 'holding a piggy bank')")
    gen.add_argument("--ref", action="append", default=[], help="Extra subject reference image path (repeatable)")
    gen.add_argument("--catalog", default="", help="Optional path to a JSON catalog with per-bot entries")
    gen.add_argument("--entry", default="", help="Catalog key/name to look up (defaults to --name)")
    gen.add_argument("--gif", action="store_true", help="Generate a gently floating GIF")
    gen.add_argument("--output", "-o", default="", help="Output PNG or GIF path (defaults to ./<slug>-<mode>.png)")
    gen.add_argument("--size", type=int, default=pixel.SIDE, help=f"Output square size in pixels (default: {pixel.SIDE})")
    gen.add_argument(
        "--provider", "-p",
        default="auto",
        choices=("auto", *providers.PROVIDERS),
        help="Image backend: auto, chatgpt (ChatGPT OAuth), gemini (Nano Banana), or openai (API key)",
    )
    gen.add_argument("--model", default="", help="Override the provider's default image model")
    gen.add_argument("--dry-run", action="store_true", help="Print the resolved prompt and references without calling any API")
    gen.add_argument("--json", action="store_true", help="Print machine-readable JSON output")
    gen.set_defaults(func=_cmd_generate)

    # --- auth ---
    auth_p = sub.add_parser("auth", help="Manage authentication (ChatGPT subscription OAuth or API keys)")
    auth_sub = auth_p.add_subparsers(dest="auth_command", required=True)

    login_p = auth_sub.add_parser("login", help="Sign in with your ChatGPT subscription (OAuth PKCE)")
    login_p.add_argument("--no-browser", action="store_true", help="Print the sign-in URL instead of opening a browser")
    login_p.add_argument("--import-codex", action="store_true", help="Import existing credentials from ~/.codex/auth.json")
    login_p.add_argument("--timeout", type=int, default=180, help="Seconds to wait for OAuth callback (default: 180)")
    login_p.add_argument("--json", action="store_true", help="Print JSON output")
    login_p.set_defaults(func=_cmd_auth_login)

    key_p = auth_sub.add_parser("set-key", help="Save an API key for openai or gemini")
    key_p.add_argument("provider", choices=("openai", "gemini"), help="Provider name")
    key_p.add_argument("--key", default="", help="API key (omit to be prompted securely)")
    key_p.add_argument("--json", action="store_true", help="Print JSON output")
    key_p.set_defaults(func=_cmd_auth_set_key)

    status_p = auth_sub.add_parser("status", help="Show which providers are configured")
    status_p.add_argument("--json", action="store_true", help="Print JSON output")
    status_p.set_defaults(func=_cmd_auth_status)

    logout_p = auth_sub.add_parser("logout", help="Remove saved credentials")
    logout_p.add_argument("--provider", choices=providers.PROVIDERS, default=None, help="Remove only this provider")
    logout_p.add_argument("--json", action="store_true", help="Print JSON output")
    logout_p.set_defaults(func=_cmd_auth_logout)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (auth.AuthError, providers.ProviderError, OSError, ValueError) as exc:
        if getattr(args, "json", False):
            print(json.dumps({"success": False, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
