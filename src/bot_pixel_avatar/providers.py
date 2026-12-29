"""Image generation providers with reference-image support.

Supported providers:
- ``chatgpt``: ChatGPT subscription via OAuth (Codex backend, ``gpt-image-2``).
- ``openai``: OpenAI Images API (``OPENAI_API_KEY``, ``gpt-image-1``).
- ``gemini``: Google Gemini / Nano Banana (``GEMINI_API_KEY`` or ``GOOGLE_API_KEY``, ``gemini-2.5-flash-image``).
"""

from __future__ import annotations

import base64
import io
import json
import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx
from PIL import Image

from . import auth

PROVIDERS = ("chatgpt", "openai", "gemini")

CODEX_RESPONSES_URL = "https://chatgpt.com/backend-api/codex/responses"
CODEX_DEFAULT_WRAPPER_MODEL = "gpt-6.2-sol"
CODEX_DEFAULT_IMAGE_MODEL = "gpt-image-2"

OPENAI_EDITS_URL = "https://api.openai.com/v1/images/edits"
OPENAI_GENERATIONS_URL = "https://api.openai.com/v1/images/generations"
OPENAI_DEFAULT_MODEL = "gpt-image-1"

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_DEFAULT_MODEL = "gemini-2.5-flash-image"


class ProviderError(RuntimeError):
    """Raised when an image generation provider fails."""


@dataclass
class GenerationResult:
    image: Image.Image
    provider: str
    model: str


def _mime_type(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    return mime or "image/png"


def _file_to_data_url(path: Path) -> str:
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{_mime_type(path)};base64,{data}"


def _decode_image_b64(b64_data: str) -> Image.Image:
    raw_bytes = base64.b64decode(b64_data)
    img = Image.open(io.BytesIO(raw_bytes))
    img.load()
    return img


def resolve_provider(requested: Optional[str] = None) -> str:
    """Pick the active provider from explicit flag, env var, or available credentials."""
    choice = (requested or os.environ.get("BOT_PIXEL_AVATAR_PROVIDER") or "auto").strip().lower()
    if choice in PROVIDERS:
        return choice
    if choice != "auto":
        raise ProviderError(f"Unknown provider '{choice}'. Choose one of: auto, {', '.join(PROVIDERS)}.")

    status = auth.auth_status()["providers"]
    for candidate in ("chatgpt", "gemini", "openai"):
        if status[candidate]["configured"]:
            return candidate

    raise auth.AuthError(
        "No image generation provider is configured.\n"
        "Choose one of:\n"
        "  • ChatGPT subscription (no API key):  bot-pixel-avatar auth login\n"
        "  • Gemini / Nano Banana API key:       export GEMINI_API_KEY=... (or `bot-pixel-avatar auth set-key gemini`)\n"
        "  • OpenAI API key:                     export OPENAI_API_KEY=... (or `bot-pixel-avatar auth set-key openai`)"
    )


def _extract_codex_sse_image(sse_text: str) -> Optional[str]:
    """Extract the base64 image from a Codex Responses API SSE stream."""
    final_b64: Optional[str] = None
    partial_b64: Optional[str] = None
    error_msg: Optional[str] = None

    for line in sse_text.splitlines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue

        etype = event.get("type", "")
        if etype in ("error", "response.failed"):
            err = event.get("error") or (event.get("response") or {}).get("error") or event
            error_msg = err.get("message") if isinstance(err, dict) else str(err)
        elif etype == "response.output_item.done":
            item = event.get("item") or {}
            if item.get("type") == "image_generation_call" and item.get("result"):
                final_b64 = str(item["result"])
        elif etype == "response.completed":
            outputs = (event.get("response") or {}).get("output") or []
            for item in outputs:
                if isinstance(item, dict) and item.get("type") == "image_generation_call" and item.get("result"):
                    final_b64 = str(item["result"])
        elif etype == "response.image_generation_call.partial_image" and event.get("partial_image_b64"):
            partial_b64 = str(event["partial_image_b64"])

    if final_b64:
        return final_b64
    if partial_b64:
        return partial_b64
    if error_msg:
        raise ProviderError(f"ChatGPT Codex backend error: {error_msg}")
    return None


def generate_chatgpt(
    prompt: str,
    reference_images: list[Path],
    *,
    model: Optional[str] = None,
    chat_model: Optional[str] = None,
    timeout: float = 180.0,
) -> GenerationResult:
    """Generate an image via ChatGPT OAuth (Codex Responses API + image_generation tool)."""
    creds = auth.get_valid_chatgpt_credentials()
    image_model = model or os.environ.get("BOT_PIXEL_AVATAR_MODEL") or CODEX_DEFAULT_IMAGE_MODEL
    wrapper_model = chat_model or os.environ.get("BOT_PIXEL_AVATAR_CODEX_MODEL") or CODEX_DEFAULT_WRAPPER_MODEL

    content: list[dict] = [
        {"type": "input_image", "image_url": _file_to_data_url(p)}
        for p in reference_images
    ]
    content.append({"type": "input_text", "text": prompt})

    body = {
        "model": wrapper_model,
        "instructions": (
            "You are an image generation assistant. Always call the image_generation tool to fulfill "
            "the user's request faithfully, matching the reference images as instructed. Do not reply "
            "with text only."
        ),
        "input": [{"role": "user", "content": content}],
        "tools": [
            {
                "type": "image_generation",
                "model": image_model,
                "size": "1024x1024",
                "quality": "medium",
                "output_format": "png",
            }
        ],
        "tool_choice": {"type": "image_generation"},
        "store": False,
        "stream": True,
    }

    headers = {
        "Authorization": f"Bearer {creds.access_token}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "OpenAI-Beta": "responses=experimental",
    }
    if creds.account_id:
        headers["chatgpt-account-id"] = creds.account_id

    with httpx.Client(timeout=timeout) as client:
        resp = client.post(CODEX_RESPONSES_URL, headers=headers, json=body)
        if resp.status_code == 401 and creds.refresh_token:
            creds = auth.refresh_chatgpt_credentials(creds)
            headers["Authorization"] = f"Bearer {creds.access_token}"
            if creds.account_id:
                headers["chatgpt-account-id"] = creds.account_id
            resp = client.post(CODEX_RESPONSES_URL, headers=headers, json=body)

    if resp.status_code >= 400:
        raise ProviderError(f"ChatGPT Codex API returned HTTP {resp.status_code}: {resp.text[:400]}")

    b64 = _extract_codex_sse_image(resp.text)
    if not b64:
        raise ProviderError("ChatGPT Codex API did not return an image in the response stream.")
    return GenerationResult(image=_decode_image_b64(b64), provider="chatgpt", model=image_model)


def generate_openai(
    prompt: str,
    reference_images: list[Path],
    *,
    model: Optional[str] = None,
    timeout: float = 180.0,
) -> GenerationResult:
    """Generate an image via OpenAI Images API (edits with reference images, or generations)."""
    api_key = auth.get_api_key("openai")
    if not api_key:
        raise auth.AuthError(
            "OpenAI API key not found. Set OPENAI_API_KEY or run `bot-pixel-avatar auth set-key openai`."
        )
    used_model = model or os.environ.get("BOT_PIXEL_AVATAR_MODEL") or OPENAI_DEFAULT_MODEL
    headers = {"Authorization": f"Bearer {api_key}"}

    with httpx.Client(timeout=timeout) as client:
        if reference_images:
            files = [
                ("image[]", (p.name, p.read_bytes(), _mime_type(p)))
                for p in reference_images
            ]
            data = {
                "model": used_model,
                "prompt": prompt,
                "size": "1024x1024",
                "quality": "medium",
                "output_format": "png",
            }
            resp = client.post(OPENAI_EDITS_URL, headers=headers, data=data, files=files)
        else:
            body = {
                "model": used_model,
                "prompt": prompt,
                "size": "1024x1024",
                "quality": "medium",
                "output_format": "png",
            }
            resp = client.post(OPENAI_GENERATIONS_URL, headers=headers, json=body)

    if resp.status_code >= 400:
        raise ProviderError(f"OpenAI Images API returned HTTP {resp.status_code}: {resp.text[:400]}")

    payload = resp.json()
    items = payload.get("data") or []
    if not items or not items[0].get("b64_json"):
        raise ProviderError("OpenAI Images API did not return base64 image data.")
    return GenerationResult(image=_decode_image_b64(items[0]["b64_json"]), provider="openai", model=used_model)


def generate_gemini(
    prompt: str,
    reference_images: list[Path],
    *,
    model: Optional[str] = None,
    timeout: float = 180.0,
) -> GenerationResult:
    """Generate an image via Google Gemini (Nano Banana / gemini-2.5-flash-image) REST API."""
    api_key = auth.get_api_key("gemini")
    if not api_key:
        raise auth.AuthError(
            "Gemini API key not found. Set GEMINI_API_KEY (or GOOGLE_API_KEY) "
            "or run `bot-pixel-avatar auth set-key gemini`."
        )
    used_model = model or os.environ.get("BOT_PIXEL_AVATAR_MODEL") or GEMINI_DEFAULT_MODEL
    url = f"{GEMINI_API_BASE}/{used_model}:generateContent"

    parts: list[dict] = []
    for p in reference_images:
        parts.append({
            "inlineData": {
                "mimeType": _mime_type(p),
                "data": base64.b64encode(p.read_bytes()).decode("ascii"),
            }
        })
    parts.append({"text": prompt})

    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {"aspectRatio": "1:1"},
        },
    }
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, headers=headers, json=body)

    if resp.status_code >= 400:
        raise ProviderError(f"Gemini API returned HTTP {resp.status_code}: {resp.text[:400]}")

    payload = resp.json()
    for candidate in payload.get("candidates") or []:
        for part in (candidate.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict) and inline.get("data"):
                mime = inline.get("mimeType") or inline.get("mime_type") or ""
                if not mime or "image" in mime:
                    return GenerationResult(
                        image=_decode_image_b64(inline["data"]),
                        provider="gemini",
                        model=used_model,
                    )

    raise ProviderError("Gemini API did not return an image in its response.")


def generate_image(
    prompt: str,
    reference_images: list[Path],
    *,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    chat_model: Optional[str] = None,
) -> GenerationResult:
    """Dispatch image generation to the selected (or auto-detected) provider."""
    chosen = resolve_provider(provider)
    if chosen == "chatgpt":
        return generate_chatgpt(prompt, reference_images, model=model, chat_model=chat_model)
    if chosen == "openai":
        return generate_openai(prompt, reference_images, model=model)
    if chosen == "gemini":
        return generate_gemini(prompt, reference_images, model=model)
    raise ProviderError(f"Unsupported provider: {chosen}")
