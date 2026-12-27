"""Optional opt-in AI Photo Categorizer using Gemini Vision REST API (zero extra deps)."""

from __future__ import annotations

import base64
import io
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image

AI_PHOTO_EXTENSIONS: frozenset[str] = frozenset({
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".jfif",
    ".tiff",
    ".tif",
})

AI_PHOTO_CATEGORIES: tuple[str, ...] = (
    "People & Portraits",
    "Travel & Landscapes",
    "Food & Drinks",
    "Pets & Animals",
    "Documents & Receipts",
    "Screenshots & UI",
    "Memes & Art",
    "Products & Shopping",
    "Events & Celebrations",
    "Other Photos",
)

_CATEGORY_LOOKUP: dict[str, str] = {c.lower(): c for c in AI_PHOTO_CATEGORIES}

AVAILABLE_AI_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-helium",
)
DEFAULT_AI_MODEL = AVAILABLE_AI_MODELS[0]
AI_SCOPE_OPTIONS: tuple[str, ...] = (
    "Only unsorted photos (Recommended)",
    "All photos (except screenshots)",
)
DEFAULT_AI_SCOPE = AI_SCOPE_OPTIONS[0]
AI_MAX_PER_RUN_OPTIONS: tuple[str, ...] = ("10", "25", "50", "100")
DEFAULT_AI_MAX_PER_RUN = 25
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_THUMBNAIL_PX = 512
REQUEST_TIMEOUT_SECONDS = 15

_PROMPT = (
    "Classify this photo into EXACTLY ONE of these categories:\n"
    + "\n".join(f"- {c}" for c in AI_PHOTO_CATEGORIES)
    + '\nRespond ONLY with valid JSON: {"category": "<exact category name>", "label": "<2-4 word description>"}'
)


def default_ai_settings_path() -> Path:
    """Return path to local AI settings JSON inside %LOCALAPPDATA%."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / "OneClickOrganizer"
    else:
        base_dir = Path.home() / ".oneclick_organizer"
    return base_dir / "ai_settings.json"


@dataclass(frozen=True)
class AISettings:
    """Stored user-supplied Gemini API settings (BYOK, opt-in)."""

    api_key: str = ""
    model: str = DEFAULT_AI_MODEL
    only_unsorted: bool = True
    max_per_run: int = DEFAULT_AI_MAX_PER_RUN

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key.strip())


@dataclass(frozen=True)
class AIPhotoMatch:
    """Classification returned by Gemini Vision."""

    category: str  # e.g. "Images/AI/Food & Drinks"
    reason: str    # e.g. "ai: plated pasta dish"


class AISettingsStore:
    """Loads and saves user-provided Gemini API credentials locally."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else default_ai_settings_path()

    def load(self) -> AISettings:
        if not self.path.exists():
            return AISettings()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return AISettings()
        if not isinstance(data, dict):
            return AISettings()
        api_key = str(data.get("api_key", "")).strip()
        model = str(data.get("model", DEFAULT_AI_MODEL)).strip() or DEFAULT_AI_MODEL
        only_unsorted = bool(data.get("only_unsorted", True))
        try:
            max_per_run = max(1, int(data.get("max_per_run", DEFAULT_AI_MAX_PER_RUN)))
        except (TypeError, ValueError):
            max_per_run = DEFAULT_AI_MAX_PER_RUN
        return AISettings(
            api_key=api_key,
            model=model,
            only_unsorted=only_unsorted,
            max_per_run=max_per_run,
        )

    def save(self, settings: AISettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "api_key": settings.api_key.strip(),
                    "model": settings.model.strip() or DEFAULT_AI_MODEL,
                    "only_unsorted": bool(settings.only_unsorted),
                    "max_per_run": max(1, int(settings.max_per_run)),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        tmp.replace(self.path)

    def clear(self) -> None:
        try:
            if self.path.exists():
                self.path.unlink()
        except OSError:
            pass


def encode_thumbnail_base64(file_path: Path, max_px: int = MAX_THUMBNAIL_PX) -> str | None:
    """Resize an image to a compact RGB JPEG thumbnail and return base64 text."""
    try:
        with Image.open(file_path) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((max_px, max_px), Image.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=72, optimize=True)
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def _default_gemini_post(url: str, api_key: str, body: dict) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            parsed = json.loads(raw) if raw else {}
            return resp.status, parsed if isinstance(parsed, dict) else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="ignore") if exc.fp else ""
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {}
        return exc.code, parsed if isinstance(parsed, dict) else {}


def _parse_gemini_json(response_body: dict) -> tuple[str | None, str]:
    """Extract validated (category_name, short_label) from a Gemini generateContent response."""
    candidates = response_body.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return None, ""
    parts = candidates[0].get("content", {}).get("parts", [])
    if not isinstance(parts, list) or not parts:
        return None, ""
    text = str(parts[0].get("text", "")).strip()
    if not text:
        return None, ""

    # Strip optional markdown code fences if a model emits them
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:].strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None, ""
    if not isinstance(parsed, dict):
        return None, ""

    raw_cat = str(parsed.get("category", "")).strip().lower()
    canonical = _CATEGORY_LOOKUP.get(raw_cat)
    label = str(parsed.get("label", "")).strip()[:40]
    return canonical, label


class AIPhotoCategorizer:
    """Classifies photos into semantic folders via user-supplied Gemini Vision API."""

    def __init__(
        self,
        settings_store: AISettingsStore | None = None,
        *,
        http_post: Callable[[str, str, dict], tuple[int, dict]] | None = None,
    ) -> None:
        self.settings_store = settings_store or AISettingsStore()
        self._http_post = http_post or _default_gemini_post

    @property
    def settings(self) -> AISettings:
        return self.settings_store.load()

    @property
    def is_configured(self) -> bool:
        return self.settings.is_configured

    def classify_photo(self, file_path: Path) -> AIPhotoMatch | None:
        """Send a compact thumbnail to Gemini Vision and return an AIPhotoMatch or None."""
        if file_path.suffix.lower() not in AI_PHOTO_EXTENSIONS:
            return None

        settings = self.settings
        if not settings.is_configured:
            return None

        b64_img = encode_thumbnail_base64(file_path)
        if not b64_img:
            return None

        url = f"{GEMINI_API_BASE}/{settings.model}:generateContent"
        body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": _PROMPT},
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }

        try:
            status, response = self._http_post(url, settings.api_key, body)
        except (urllib.error.URLError, TimeoutError, OSError):
            return None

        if status != 200:
            return None

        category, label = _parse_gemini_json(response)
        if not category:
            return None

        reason = f"ai: {label}" if label else f"ai: {category.lower()}"
        return AIPhotoMatch(category=f"Images/AI/{category}", reason=reason)
