"""Optional cloud vision integration (OpenAI-compatible chat/completions API).

If the photographer sets an API key + base URL in Settings, ShaadiLens can ask a
vision model to caption photos, guess the ceremony, and rate portfolio-worthiness.
Everything is cached in the DB (cloud_analyzed=1) and the app works fully offline
without a key.
"""
import base64
import json
import re
import urllib.request
import urllib.error

from . import db

PROMPT = (
    "You are tagging photos for an Indian wedding photographer's editing pipeline. "
    "Look at this photo and respond with ONLY a JSON object (no markdown) with keys: "
    '"caption" (one vivid sentence, max 20 words), '
    '"ceremony" (best guess of the ceremony/event: one of mehendi, haldi, sangeet, baraat, jaimala, '
    "pheras, muhurtham, anand karaj, nikah, vidaai, reception, portrait, detail, other), "
    '"scene" ("indoor" or "outdoor"), '
    '"people" ("none" | "solo" | "couple" | "group"), '
    '"portfolio_worthy" (true/false — would a photographer put this in the final album?), '
    '"tags" (array of up to 8 short lowercase tags, e.g. candid, bride, details, dance, ritual).'
)


def _call_vision_api(settings, image_bytes: bytes, mime: str = "image/jpeg") -> dict:
    base = (settings.get("api_base") or "https://api.openai.com/v1").rstrip("/")
    key = settings.get("api_key") or ""
    model = settings.get("vision_model") or "gpt-4o-mini"
    b64 = base64.b64encode(image_bytes).decode()
    body = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 400,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    },
                ],
            }
        ],
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = data["choices"][0]["message"]["content"]
    return _parse_json_loose(content)


def _parse_json_loose(text: str) -> dict:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        text = m.group(0)
    try:
        return json.loads(text)
    except Exception:
        return {}


class CloudAIError(RuntimeError):
    """Raised when the cloud vision call fails — the batch should stop and surface the reason."""


def analyze_photo_cloud(path: str, settings: dict = None, thumb_bytes: bytes = None):
    """Returns dict(caption, scene, tags, portfolio_worthy, ceremony_hint).

    Raises CloudAIError on failure — callers must not mark the photo as analyzed.
    """
    settings = settings if settings is not None else db.get_settings()
    if not settings.get("api_key"):
        raise CloudAIError("No API key configured.")
    try:
        if thumb_bytes is None:
            with open(path, "rb") as f:
                thumb_bytes = f.read()
        result = _call_vision_api(settings, thumb_bytes)
    except urllib.error.HTTPError as e:
        reason = {401: "401 Unauthorized — check the API key",
                  403: "403 Forbidden — key lacks access to this model",
                  404: "404 — model or base URL not found",
                  429: "429 rate-limited — slow down / retry later"}.get(e.code, f"HTTP {e.code}")
        raise CloudAIError(reason) from e
    except (TimeoutError, urllib.error.URLError) as e:
        raise CloudAIError(f"network error: {e}") from e
    except Exception as e:
        raise CloudAIError(f"unexpected error: {e}") from e
    if not result:
        raise CloudAIError("vision model returned an unparseable response")
    tags = result.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    tags = [str(t).lower()[:40] for t in tags][:8]
    scene = str(result.get("scene", "")).lower()
    if scene not in ("indoor", "outdoor"):
        scene = None
    return {
        "caption": str(result.get("caption") or "")[:300],
        "scene": scene,
        "tags": tags,
        "ceremony_hint": str(result.get("ceremony") or "").lower().strip(),
        "portfolio_worthy": bool(result.get("portfolio_worthy")),
    }


def test_connection(settings: dict = None) -> dict:
    settings = settings if settings is not None else db.get_settings()
    if not settings.get("api_key"):
        return {"ok": False, "error": "No API key configured."}
    try:
        base = (settings.get("api_base") or "https://api.openai.com/v1").rstrip("/")
        req = urllib.request.Request(
            f"{base}/models",
            headers={"Authorization": f"Bearer {settings['api_key']}"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)[:300]}
