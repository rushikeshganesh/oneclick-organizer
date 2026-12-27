"""Offline image organizer classifier using EXIF metadata and screenshot detection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image

IMAGE_INSPECT_EXTENSIONS: frozenset[str] = frozenset({
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".tiff",
    ".tif",
    ".bmp",
    ".heic",
    ".heif",
    ".jfif",
    ".avif",
})

# Common filename patterns for Windows, macOS, Linux, and mobile screenshots.
_SCREENSHOT_NAME_RE = re.compile(
    r"(?:^|[\s_\-.])(screenshot|screen\s?shot|screen\s?capture|snip|scrshot)(?:[\s_\-.0-9]|$)",
    re.IGNORECASE,
)

# Exact desktop/laptop screen dimensions used to detect unnamed PNG screenshots (without camera EXIF).
_COMMON_SCREEN_SIZES: frozenset[tuple[int, int]] = frozenset({
    (1280, 720),
    (1280, 800),
    (1366, 768),
    (1440, 900),
    (1536, 864),
    (1600, 900),
    (1680, 1050),
    (1920, 1080),
    (1920, 1200),
    (2048, 1152),
    (2256, 1504),
    (2560, 1440),
    (2560, 1600),
    (2880, 1800),
    (3000, 2000),
    (3200, 1800),
    (3440, 1440),
    (3840, 2160),
    (3840, 2400),
})

# Standard EXIF tag IDs
_TAG_MAKE = 271
_TAG_MODEL = 272
_TAG_DATETIME = 306
_TAG_EXIF_IFD = 0x8769
_TAG_DATETIME_ORIGINAL = 36867
_TAG_DATETIME_DIGITIZED = 36868

_MONTH_NAMES = (
    "",
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


@dataclass(frozen=True)
class ImageMatch:
    """Smart classification result for an image file."""

    category: str
    reason: str


def _clean_exif_str(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip().strip("\x00").strip()
    return text


def _parse_exif_datetime(raw: str) -> datetime | None:
    """Parse EXIF timestamp string like '2026:12:22 16:58:53' safely."""
    cleaned = _clean_exif_str(raw)
    if len(cleaned) < 10:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y:%m:%d", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(cleaned[: len(fmt) + 2].strip(), fmt)
            if 1990 <= dt.year <= 2100:
                return dt
        except ValueError:
            continue
    return None


def _read_image_metadata(file_path: Path) -> tuple[tuple[int, int] | None, datetime | None, str]:
    """Return (size_wh, date_taken, camera_model) without decoding pixel buffers."""
    size_wh: tuple[int, int] | None = None
    date_taken: datetime | None = None
    camera_model = ""

    try:
        with Image.open(file_path) as img:
            size_wh = img.size
            exif = img.getexif()
            if exif:
                make = _clean_exif_str(exif.get(_TAG_MAKE))
                model = _clean_exif_str(exif.get(_TAG_MODEL))
                if model:
                    if make and not model.lower().startswith(make.lower()):
                        camera_model = f"{make} {model}"
                    else:
                        camera_model = model
                elif make:
                    camera_model = make

                # Prefer DateTimeOriginal / DateTimeDigitized from ExifIFD over generic ModifyDate
                raw_date = ""
                try:
                    exif_ifd = exif.get_ifd(_TAG_EXIF_IFD)
                    if exif_ifd:
                        raw_date = (
                            exif_ifd.get(_TAG_DATETIME_ORIGINAL)
                            or exif_ifd.get(_TAG_DATETIME_DIGITIZED)
                            or ""
                        )
                except Exception:
                    pass

                if not raw_date:
                    raw_date = exif.get(_TAG_DATETIME) or ""

                if raw_date:
                    date_taken = _parse_exif_datetime(str(raw_date))
    except Exception:
        pass

    return size_wh, date_taken, camera_model


def classify_image(file_path: Path) -> ImageMatch | None:
    """Classify an image offline via screenshot rules and EXIF Date Taken metadata.

    Returns None if the image should remain in its normal extension subcategory.
    """
    ext = file_path.suffix.lower()
    if ext not in IMAGE_INSPECT_EXTENSIONS:
        return None

    stem = file_path.stem
    size_wh, date_taken, camera_model = _read_image_metadata(file_path)

    # 1. Screenshot detection by filename (highest confidence)
    if _SCREENSHOT_NAME_RE.search(stem):
        return ImageMatch(category="Images/Screenshots", reason="screenshot: filename")

    # 2. Unnamed PNG matching an exact desktop screen resolution with no camera EXIF
    if ext == ".png" and not camera_model and size_wh in _COMMON_SCREEN_SIZES:
        w, h = size_wh
        return ImageMatch(category="Images/Screenshots", reason=f"screenshot: {w}x{h}")

    # 3. Camera / EXIF date taken -> Images/Photos/YYYY/MM - Mon
    if date_taken is not None:
        month_label = f"{date_taken.month:02d} - {_MONTH_NAMES[date_taken.month]}"
        category = f"Images/Photos/{date_taken.year}/{month_label}"
        date_str = date_taken.strftime("%Y-%m-%d")
        if camera_model:
            reason = f"photo: {date_str}, {camera_model}"
        else:
            reason = f"photo: {date_str}"
        return ImageMatch(category=category, reason=reason)

    return None
