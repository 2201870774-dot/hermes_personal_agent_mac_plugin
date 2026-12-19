"""Configurable OpenAI-compatible background LLM resolver for Péliane plugins.

Resolution priority (process env overrides home/.env):
1. PELIANE_BG_MODE=local -> disabled (pure local fallback, zero API calls)
2. PELIANE_BG_API_BASE / PELIANE_BG_API_KEY / PELIANE_BG_MODEL -> any OpenAI-compatible API
   (OpenAI, DeepSeek, OpenRouter, Ollama, LM Studio, vLLM, etc.)
3. Backwards-compatible fallback: DEEPSEEK_API_KEY -> DeepSeek Chat Completions (deepseek-flash)
"""
import os
from urllib.parse import urlparse


def _read_dotenv(path):
    """Minimal .env parser (avoids hard dependency on python-dotenv in isolated tests)."""
    values = {}
    try:
        raw = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return values
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        if k.startswith("export "):
            k = k[7:].strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        if k:
            values[k] = v
    return values


def _normalize_chat_url(base):
    base = base.strip().rstrip("/")
    if not base:
        return ""
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _is_loopback(url):
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in ("127.0.0.1", "localhost", "::1")


def resolve_bg_llm(home):
    """Return dict(url, key, model, is_deepseek) or None when local-only / unconfigured."""
    env_file = _read_dotenv(home / ".env") if home is not None else {}

    def get(name):
        val = os.environ.get(name)
        if val is not None and val.strip() != "":
            return val.strip()
        return str(env_file.get(name, "")).strip()

    if get("PELIANE_BG_MODE").lower() in ("local", "off", "disabled", "none"):
        return None

    custom_base = get("PELIANE_BG_API_BASE")
    custom_key = get("PELIANE_BG_API_KEY")
    custom_model = get("PELIANE_BG_MODEL")

    if custom_base or custom_key or custom_model:
        url = _normalize_chat_url(custom_base or "https://api.deepseek.com")
        key = custom_key or get("DEEPSEEK_API_KEY") or get("OPENAI_API_KEY")
        if not key:
            if _is_loopback(url):
                key = "local"
            else:
                return None
        model = custom_model or ("deepseek-flash" if "deepseek.com" in url else "gpt-4o-mini")
        return {
            "url": url,
            "key": key,
            "model": model,
            "is_deepseek": ("deepseek" in model.lower() or "deepseek.com" in url.lower()),
        }

    # Backwards-compatible fallback: DEEPSEEK_API_KEY
    ds_key = get("DEEPSEEK_API_KEY")
    if ds_key:
        return {
            "url": "https://api.deepseek.com/chat/completions",
            "key": ds_key,
            "model": "deepseek-flash",
            "is_deepseek": True,
        }
    return None


def build_payload(cfg, *, messages, max_tokens, json_mode=False):
    payload = {
        "model": cfg["model"],
        "max_tokens": max_tokens,
        "messages": messages,
    }
    if cfg.get("is_deepseek"):
        payload["thinking"] = {"type": "disabled"}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    return payload
