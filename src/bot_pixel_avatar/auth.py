"""Authentication & credential storage for bot-pixel-avatar.

Supports:
- ChatGPT subscription OAuth (PKCE flow, same public client as Codex CLI), with automatic token
  refresh and fallback detection of existing Codex CLI credentials (~/.codex/auth.json).
- OpenAI API key (OPENAI_API_KEY or saved via ``bot-pixel-avatar auth set-key openai``).
- Gemini / Nano Banana API key (GEMINI_API_KEY / GOOGLE_API_KEY or saved via ``auth set-key gemini``).
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import httpx

CODEX_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
CODEX_AUTH_URL = "https://auth.openai.com/oauth/authorize"
CODEX_TOKEN_URL = "https://auth.openai.com/oauth/token"
CODEX_CALLBACK_PORT = 1455
CODEX_REDIRECT_URI = f"http://localhost:{CODEX_CALLBACK_PORT}/auth/callback"
CODEX_SCOPES = "openid profile email offline_access"

REFRESH_LEEWAY_SECONDS = 300


class AuthError(RuntimeError):
    """Raised when credentials are missing, invalid, or cannot be refreshed."""


@dataclass
class ChatGPTCredentials:
    access_token: str
    refresh_token: str = ""
    id_token: str = ""
    account_id: str = ""
    expires_at: float = 0.0
    source: str = "bot-pixel-avatar"


def config_dir() -> Path:
    env = os.environ.get("BOT_PIXEL_AVATAR_CONFIG_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "bot-pixel-avatar"


def auth_file_path() -> Path:
    return config_dir() / "auth.json"


def codex_auth_path() -> Path:
    codex_home = os.environ.get("CODEX_HOME", "").strip()
    base = Path(codex_home).expanduser() if codex_home else Path.home() / ".codex"
    return base / "auth.json"


def load_auth_store() -> dict[str, Any]:
    path = auth_file_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_auth_store(data: dict[str, Any]) -> Path:
    path = auth_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def decode_jwt_payload(token: str) -> dict[str, Any]:
    """Decode a JWT payload without verifying signature (to read exp and account_id claims)."""
    if not token or token.count(".") < 2:
        return {}
    try:
        payload_b64 = token.split(".")[1]
        padding = "=" * (-len(payload_b64) % 4)
        raw = base64.urlsafe_b64decode(payload_b64 + padding)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def extract_account_id(access_token: str, id_token: str = "") -> str:
    """Extract chatgpt_account_id from OpenAI OAuth JWT claims."""
    for tok in (access_token, id_token):
        claims = decode_jwt_payload(tok)
        auth_claim = claims.get("https://api.openai.com/auth")
        if isinstance(auth_claim, dict) and auth_claim.get("chatgpt_account_id"):
            return str(auth_claim["chatgpt_account_id"])
        if claims.get("chatgpt_account_id"):
            return str(claims["chatgpt_account_id"])
    return ""


def extract_exp(access_token: str, expires_in: Optional[float] = None) -> float:
    claims = decode_jwt_payload(access_token)
    if isinstance(claims.get("exp"), (int, float)):
        return float(claims["exp"])
    if expires_in:
        return time.time() + float(expires_in)
    return 0.0


def _load_codex_cli_credentials() -> Optional[ChatGPTCredentials]:
    """Read existing OAuth credentials from ~/.codex/auth.json if present."""
    path = codex_auth_path()
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    tokens = raw.get("tokens") if isinstance(raw, dict) else None
    if not isinstance(tokens, dict):
        return None
    access = str(tokens.get("access_token") or "").strip()
    if not access:
        return None
    refresh = str(tokens.get("refresh_token") or "").strip()
    id_tok = str(tokens.get("id_token") or "").strip()
    account_id = str(tokens.get("account_id") or "").strip() or extract_account_id(access, id_tok)
    expires_at = extract_exp(access)
    return ChatGPTCredentials(
        access_token=access,
        refresh_token=refresh,
        id_token=id_tok,
        account_id=account_id,
        expires_at=expires_at,
        source=f"codex-cli ({path})",
    )


def load_chatgpt_credentials() -> Optional[ChatGPTCredentials]:
    """Load ChatGPT OAuth credentials from bot-pixel-avatar store, or fall back to Codex CLI."""
    store = load_auth_store()
    entry = store.get("chatgpt")
    if isinstance(entry, dict) and entry.get("access_token"):
        access = str(entry["access_token"]).strip()
        refresh = str(entry.get("refresh_token") or "").strip()
        id_tok = str(entry.get("id_token") or "").strip()
        account_id = str(entry.get("account_id") or "").strip() or extract_account_id(access, id_tok)
        expires_at = float(entry.get("expires_at") or 0) or extract_exp(access)
        return ChatGPTCredentials(
            access_token=access,
            refresh_token=refresh,
            id_token=id_tok,
            account_id=account_id,
            expires_at=expires_at,
            source=str(auth_file_path()),
        )
    return _load_codex_cli_credentials()


def save_chatgpt_credentials(creds: ChatGPTCredentials) -> Path:
    store = load_auth_store()
    store["chatgpt"] = {
        "access_token": creds.access_token,
        "refresh_token": creds.refresh_token,
        "id_token": creds.id_token,
        "account_id": creds.account_id,
        "expires_at": creds.expires_at,
        "updated_at": int(time.time()),
    }
    return save_auth_store(store)


def refresh_chatgpt_credentials(creds: ChatGPTCredentials) -> ChatGPTCredentials:
    """Refresh an expired ChatGPT OAuth access token using its refresh token."""
    if not creds.refresh_token:
        raise AuthError("ChatGPT access token expired and no refresh token is available. Run `bot-pixel-avatar auth login`.")
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            CODEX_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": CODEX_CLIENT_ID,
                "refresh_token": creds.refresh_token,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    if resp.status_code >= 400:
        raise AuthError(
            f"Failed to refresh ChatGPT token (HTTP {resp.status_code}). "
            "Run `bot-pixel-avatar auth login` to sign in again."
        )
    data = resp.json()
    access = str(data.get("access_token") or "").strip()
    if not access:
        raise AuthError("Token refresh response did not contain an access_token.")
    refresh = str(data.get("refresh_token") or creds.refresh_token).strip()
    id_tok = str(data.get("id_token") or creds.id_token).strip()
    account_id = extract_account_id(access, id_tok) or creds.account_id
    expires_at = extract_exp(access, data.get("expires_in"))
    refreshed = ChatGPTCredentials(
        access_token=access,
        refresh_token=refresh,
        id_token=id_tok,
        account_id=account_id,
        expires_at=expires_at,
        source=str(auth_file_path()),
    )
    save_chatgpt_credentials(refreshed)
    return refreshed


def get_valid_chatgpt_credentials() -> ChatGPTCredentials:
    """Return valid ChatGPT OAuth credentials, refreshing automatically if near expiry."""
    creds = load_chatgpt_credentials()
    if not creds:
        raise AuthError(
            "Not signed in to ChatGPT. Run `bot-pixel-avatar auth login` to connect your ChatGPT subscription."
        )
    if creds.expires_at and time.time() >= creds.expires_at - REFRESH_LEEWAY_SECONDS:
        if creds.refresh_token:
            return refresh_chatgpt_credentials(creds)
    return creds


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _build_authorize_url(challenge: str, state: str) -> str:
    params = {
        "response_type": "code",
        "client_id": CODEX_CLIENT_ID,
        "redirect_uri": CODEX_REDIRECT_URI,
        "scope": CODEX_SCOPES,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
        "id_token_add_organizations": "true",
        "codex_cli_simplified_flow": "true",
        "originator": "bot_pixel_avatar",
    }
    return f"{CODEX_AUTH_URL}?{urllib.parse.urlencode(params)}"


def _exchange_code(code: str, verifier: str) -> ChatGPTCredentials:
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            CODEX_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "client_id": CODEX_CLIENT_ID,
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": CODEX_REDIRECT_URI,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    if resp.status_code >= 400:
        raise AuthError(f"OAuth token exchange failed (HTTP {resp.status_code}): {resp.text[:300]}")
    data = resp.json()
    access = str(data.get("access_token") or "").strip()
    if not access:
        raise AuthError("OAuth token response did not include an access_token.")
    refresh = str(data.get("refresh_token") or "").strip()
    id_tok = str(data.get("id_token") or "").strip()
    account_id = extract_account_id(access, id_tok)
    expires_at = extract_exp(access, data.get("expires_in"))
    return ChatGPTCredentials(
        access_token=access,
        refresh_token=refresh,
        id_token=id_tok,
        account_id=account_id,
        expires_at=expires_at,
        source=str(auth_file_path()),
    )


def login_chatgpt(*, open_browser: bool = True, timeout: int = 180) -> ChatGPTCredentials:
    """Run the interactive OAuth PKCE browser login flow for a ChatGPT subscription."""
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(24)
    url = _build_authorize_url(challenge, state)

    result: dict[str, Optional[str]] = {"code": None, "state": None, "error": None}
    done = threading.Event()

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/auth/callback":
                self.send_response(404)
                self.end_headers()
                return
            qs = urllib.parse.parse_qs(parsed.query)
            result["code"] = (qs.get("code") or [None])[0]
            result["state"] = (qs.get("state") or [None])[0]
            result["error"] = (qs.get("error_description") or qs.get("error") or [None])[0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if result["error"]:
                body = f"<h2>Authentication failed</h2><p>{result['error']}</p><p>You may close this tab.</p>"
            else:
                body = "<h2>Signed in to bot-pixel-avatar!</h2><p>You can close this tab and return to your terminal.</p>"
            self.wfile.write(body.encode("utf-8"))
            done.set()

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    try:
        server = http.server.HTTPServer(("127.0.0.1", CODEX_CALLBACK_PORT), CallbackHandler)
    except OSError as exc:
        raise AuthError(
            f"Could not bind local callback server on http://localhost:{CODEX_CALLBACK_PORT} ({exc}). "
            "Close any other Codex/OAuth login process using port 1455 and try again."
        ) from exc

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        print(f"Open this URL in your browser to sign in with your ChatGPT account:\n\n  {url}\n", flush=True)
        if open_browser:
            webbrowser.open(url)
        print("Waiting for browser callback...", flush=True)
        if not done.wait(timeout=timeout):
            raise AuthError(f"Timed out after {timeout}s waiting for browser sign-in.")
    finally:
        server.shutdown()
        server.server_close()

    if result["error"]:
        raise AuthError(f"OAuth sign-in failed: {result['error']}")
    if not result["code"]:
        raise AuthError("OAuth callback did not include an authorization code.")
    if result["state"] != state:
        raise AuthError("OAuth state mismatch; please try logging in again.")

    creds = _exchange_code(result["code"], verifier)
    save_chatgpt_credentials(creds)
    return creds


def import_codex_credentials() -> ChatGPTCredentials:
    """Import existing credentials from ~/.codex/auth.json into bot-pixel-avatar's auth store."""
    creds = _load_codex_cli_credentials()
    if not creds:
        raise AuthError(f"No Codex CLI credentials found at {codex_auth_path()}.")
    save_chatgpt_credentials(creds)
    return creds


def get_api_key(provider: str) -> Optional[str]:
    """Return an API key for 'openai' or 'gemini' (env vars take precedence over saved config)."""
    p = provider.strip().lower()
    if p == "openai":
        env = os.environ.get("OPENAI_API_KEY", "").strip()
        if env:
            return env
    elif p == "gemini":
        for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            env = os.environ.get(var, "").strip()
            if env:
                return env
    else:
        return None
    store = load_auth_store()
    entry = store.get(p)
    if isinstance(entry, dict) and entry.get("api_key"):
        return str(entry["api_key"]).strip()
    return None


def set_api_key(provider: str, api_key: str) -> Path:
    p = provider.strip().lower()
    if p not in ("openai", "gemini"):
        raise ValueError("provider must be 'openai' or 'gemini'")
    key = api_key.strip()
    if not key:
        raise ValueError("API key cannot be empty")
    store = load_auth_store()
    store[p] = {"api_key": key, "updated_at": int(time.time())}
    return save_auth_store(store)


def logout(provider: Optional[str] = None) -> list[str]:
    """Remove stored credentials for a specific provider, or all providers if omitted."""
    store = load_auth_store()
    if not store:
        return []
    if provider:
        p = provider.strip().lower()
        if p in store:
            del store[p]
            save_auth_store(store)
            return [p]
        return []
    removed = list(store.keys())
    path = auth_file_path()
    if path.is_file():
        path.unlink()
    return removed


def auth_status() -> dict[str, Any]:
    """Inspect which providers are currently authenticated and ready to use."""
    chatgpt = load_chatgpt_credentials()
    openai_key = get_api_key("openai")
    gemini_key = get_api_key("gemini")

    chatgpt_info: dict[str, Any] = {"configured": bool(chatgpt)}
    if chatgpt:
        chatgpt_info["source"] = chatgpt.source
        chatgpt_info["has_refresh_token"] = bool(chatgpt.refresh_token)
        chatgpt_info["account_id"] = chatgpt.account_id or None
        if chatgpt.expires_at:
            chatgpt_info["expired"] = time.time() >= chatgpt.expires_at

    return {
        "auth_file": str(auth_file_path()),
        "providers": {
            "chatgpt": chatgpt_info,
            "openai": {
                "configured": bool(openai_key),
                "source": "OPENAI_API_KEY" if os.environ.get("OPENAI_API_KEY") else (str(auth_file_path()) if openai_key else None),
            },
            "gemini": {
                "configured": bool(gemini_key),
                "source": (
                    "GEMINI_API_KEY" if os.environ.get("GEMINI_API_KEY")
                    else ("GOOGLE_API_KEY" if os.environ.get("GOOGLE_API_KEY")
                          else (str(auth_file_path()) if gemini_key else None))
                ),
            },
        },
    }
