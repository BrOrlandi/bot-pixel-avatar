"""The chat model used by the ChatGPT provider: flag, then env var, then default."""

import base64
import io
import json

import pytest
from PIL import Image

from bot_pixel_avatar import auth, cli, providers


@pytest.fixture
def sent_bodies(monkeypatch):
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, "PNG")
    item = {"type": "image_generation_call", "result": base64.b64encode(buffer.getvalue()).decode()}
    stream = "data: " + json.dumps({"type": "response.output_item.done", "item": item})
    bodies = []

    class FakeResponse:
        status_code = 200
        text = stream

    class FakeClient:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *exc): return False

        def post(self, url, headers=None, json=None):
            bodies.append(json)
            return FakeResponse()

    class FakeCredentials:
        access_token = "token"
        account_id = ""
        refresh_token = ""

    monkeypatch.setattr(auth, "get_valid_chatgpt_credentials", FakeCredentials)
    monkeypatch.setattr(providers.httpx, "Client", FakeClient)
    monkeypatch.delenv("BOT_PIXEL_AVATAR_CODEX_MODEL", raising=False)
    monkeypatch.delenv("BOT_PIXEL_AVATAR_MODEL", raising=False)
    return bodies


def _generate(tmp_path, *extra):
    return cli.main(["generate", "--name", "Dev", "--provider", "chatgpt", "-o", str(tmp_path / "a.png"), "--json", *extra])


def test_default_chat_model(sent_bodies, tmp_path):
    assert _generate(tmp_path) == 0
    assert sent_bodies[0]["model"] == "gpt-6.2-sol"
    assert sent_bodies[0]["tools"][0]["model"] == "gpt-image-2"


def test_env_var_overrides_default(sent_bodies, tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_PIXEL_AVATAR_CODEX_MODEL", "from-env")
    assert _generate(tmp_path) == 0
    assert sent_bodies[0]["model"] == "from-env"


def test_flag_overrides_env_var(sent_bodies, tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_PIXEL_AVATAR_CODEX_MODEL", "from-env")
    assert _generate(tmp_path, "--chat-model", "from-flag") == 0
    assert sent_bodies[0]["model"] == "from-flag"
