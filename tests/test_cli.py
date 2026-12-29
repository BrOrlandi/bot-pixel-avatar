import base64
import json
from pathlib import Path

from PIL import Image

from bot_pixel_avatar import auth, cli, providers


def _fake_jwt(payload: dict) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b"=").decode("ascii")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).rstrip(b"=").decode("ascii")
    return f"{header}.{body}.sig"


def test_jwt_account_id_and_exp_extraction():
    tok = _fake_jwt({
        "exp": 1999999999,
        "https://api.openai.com/auth": {"chatgpt_account_id": "acct_test_123"},
    })
    assert auth.extract_account_id(tok) == "acct_test_123"
    assert auth.extract_exp(tok) == 1999999999.0


def test_auth_set_key_status_and_logout(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BOT_PIXEL_AVATAR_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "no-codex"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    assert cli.main(["auth", "set-key", "gemini", "--key", "test-gem-key", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["success"] is True

    assert cli.main(["auth", "status", "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["providers"]["gemini"]["configured"] is True
    assert status["providers"]["openai"]["configured"] is False
    assert status["providers"]["chatgpt"]["configured"] is False
    assert providers.resolve_provider("auto") == "gemini"

    assert cli.main(["auth", "logout", "--provider", "gemini", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["removed"] == ["gemini"]


def test_codex_sse_extraction():
    b64 = base64.b64encode(b"fake-png-bytes").decode("ascii")
    sse = "\n".join([
        'event: response.output_item.done',
        f'data: {json.dumps({"type": "response.output_item.done", "item": {"type": "image_generation_call", "result": b64}})}',
        'data: [DONE]',
    ])
    assert providers._extract_codex_sse_image(sse) == b64


def test_generate_dry_run_json(tmp_path, capsys):
    out_file = tmp_path / "out.png"
    code = cli.main([
        "generate",
        "--name", "Finance Bot",
        "--description", "Tracks my bills",
        "--mode", "robot",
        "--output", str(out_file),
        "--dry-run",
        "--json",
    ])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["dry_run"] is True
    assert data["mode"] == "robot"
    assert len(data["style_references"]) == 3
    assert "robot character" in data["prompt"]


def test_generate_end_to_end_with_mock_provider(tmp_path, monkeypatch, capsys):
    fake_raw = Image.new("RGB", (64, 64), (255, 0, 255))
    for x in range(24, 40):
        for y in range(12, 52):
            fake_raw.putpixel((x, y), (30, 180, 90))

    monkeypatch.setattr(
        providers,
        "generate_image",
        lambda prompt, refs, provider=None, model=None, chat_model=None: providers.GenerationResult(
            image=fake_raw, provider="gemini", model="gemini-2.5-flash-image"
        ),
    )

    out_file = tmp_path / "avatar.png"
    code = cli.main([
        "generate",
        "--name", "Plant Bot",
        "--description", "Waters my plants",
        "--mode", "icon",
        "--size", "256",
        "--output", str(out_file),
        "--json",
    ])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["success"] is True
    assert data["provider"] == "gemini"
    assert Path(data["output"]).is_file()

    saved = Image.open(out_file)
    assert saved.size == (256, 256)
    assert saved.mode == "RGBA"
    assert saved.getpixel((0, 0))[3] == 0
