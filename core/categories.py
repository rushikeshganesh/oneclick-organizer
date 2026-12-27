"""File category, subcategory, and smart rule definitions."""

from __future__ import annotations

import time
from pathlib import Path

# Ordered mapping of main category -> tuple of lowercase extensions (with dot).
FILE_CATEGORIES: dict[str, tuple[str, ...]] = {
    "Images": (
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg",
        ".ico", ".tiff", ".tif", ".heic", ".heif", ".raw", ".cr2",
        ".nef", ".arw", ".dng", ".psd", ".ai", ".fig", ".sketch",
        ".xd", ".xcf", ".avif", ".jfif",
    ),
    "Documents": (
        ".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt",
        ".xls", ".xlsx", ".csv", ".ods", ".tsv",
        ".ppt", ".pptx", ".odp", ".md", ".epub", ".mobi",
        ".azw", ".azw3", ".djvu", ".tex",
    ),
    "Videos": (
        ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv",
        ".webm", ".m4v", ".mpg", ".mpeg", ".3gp", ".ts",
        ".srt", ".vtt", ".ass", ".sub",
    ),
    "Audio": (
        ".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma",
        ".m4a", ".opus", ".aiff", ".alac", ".mid", ".midi",
    ),
    "Archives": (
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2",
        ".xz", ".cab", ".tgz", ".zst",
    ),
    "Disk Images": (
        ".iso", ".img", ".dmg", ".vhd", ".vhdx", ".vmdk",
    ),
    "Installers": (
        ".exe", ".msi", ".msix", ".appx", ".appxbundle",
        ".apk", ".xapk", ".bat", ".cmd", ".reg", ".vbs",
    ),
    "Code": (
        ".py", ".pyw", ".ipynb",
        ".js", ".mjs", ".cjs", ".jsx", ".tsx",
        ".html", ".htm", ".css", ".scss", ".sass", ".less",
        ".json", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".sql",
        ".java", ".c", ".cpp", ".cc", ".h", ".hpp", ".cs",
        ".go", ".rs", ".php", ".rb", ".sh", ".ps1",
        ".kt", ".swift", ".dart", ".lua", ".r",
    ),
    "3D & CAD": (
        ".stl", ".obj", ".fbx", ".blend", ".3mf",
        ".step", ".stp", ".dwg", ".dxf",
    ),
    "Fonts": (
        ".ttf", ".otf", ".woff", ".woff2", ".eot",
    ),
}

# Detailed subcategory folder paths (relative to target folder) per extension.
FILE_SUBCATEGORIES: dict[str, tuple[str, ...]] = {
    # Documents
    "Documents/PDFs": (".pdf",),
    "Documents/Word & Text": (".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".tex"),
    "Documents/Spreadsheets": (".xls", ".xlsx", ".csv", ".ods", ".tsv"),
    "Documents/Presentations": (".ppt", ".pptx", ".odp"),
    "Documents/E-Books": (".epub", ".mobi", ".azw", ".azw3", ".djvu"),
    # Images
    "Images/Photos": (
        ".jpg", ".jpeg", ".png", ".bmp", ".webp",
        ".tiff", ".tif", ".heic", ".heif", ".avif", ".jfif",
    ),
    "Images/RAW": (".raw", ".cr2", ".nef", ".arw", ".dng"),
    "Images/GIFs": (".gif",),
    "Images/Vectors & Icons": (".svg", ".ico"),
    "Images/Design Files": (".psd", ".ai", ".fig", ".sketch", ".xd", ".xcf"),
    # Videos
    "Videos/Subtitles": (".srt", ".vtt", ".ass", ".sub"),
    # Audio
    "Audio/Lossless": (".wav", ".flac", ".aiff", ".alac"),
    "Audio/Music & Voice": (".mp3", ".aac", ".ogg", ".wma", ".m4a", ".opus", ".mid", ".midi"),
    # Installers
    "Installers/Apps": (".exe", ".msi", ".msix", ".appx", ".appxbundle", ".apk", ".xapk"),
    "Installers/Scripts": (".bat", ".cmd", ".reg", ".vbs"),
    # Code
    "Code/Python": (".py", ".pyw", ".ipynb"),
    "Code/Web": (".js", ".mjs", ".cjs", ".jsx", ".tsx", ".html", ".htm", ".css", ".scss", ".sass", ".less"),
    "Code/Data & Config": (".json", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".sql"),
    "Code/Source": (
        ".java", ".c", ".cpp", ".cc", ".h", ".hpp", ".cs",
        ".go", ".rs", ".php", ".rb", ".sh", ".ps1",
        ".kt", ".swift", ".dart", ".lua", ".r",
    ),
    # Special miscellaneous
    "Others/Torrents": (".torrent",),
}

# Build fast lowercase extension lookups.
EXTENSION_TO_CATEGORY: dict[str, str] = {}
for _category, _extensions in FILE_CATEGORIES.items():
    for _ext in _extensions:
        EXTENSION_TO_CATEGORY.setdefault(_ext.lower(), _category)

EXTENSION_TO_SUBCATEGORY: dict[str, str] = {}
for _subcat, _extensions in FILE_SUBCATEGORIES.items():
    for _ext in _extensions:
        EXTENSION_TO_SUBCATEGORY.setdefault(_ext.lower(), _subcat)

# Temporary / partial download extensions that should never be moved mid-write.
TEMP_EXTENSIONS: frozenset[str] = frozenset({
    ".crdownload",
    ".part",
    ".tmp",
    ".temp",
    ".opdownload",
    ".download",
    ".partial",
})

# Windows shortcut extensions (skipped by default so Desktop icons stay intact).
SHORTCUT_EXTENSIONS: frozenset[str] = frozenset({
    ".lnk",
    ".url",
})

# Special OS metadata filenames to always skip.
SYSTEM_FILENAMES: frozenset[str] = frozenset({
    "desktop.ini",
    "thumbs.db",
    "ehthumbs.db",
    "iconcache.db",
    ".ds_store",
    "ntuser.dat",
})

OTHERS_CATEGORY = "Others"
BIG_FILES_CATEGORY = "Big Files"
OLD_FILES_CATEGORY = "Old Files"
FOLDERS_CATEGORY = "Folders"

# Top-level folders created by this organizer — never re-sort these inside Folders/.
RESERVED_ORGANIZER_FOLDERS: frozenset[str] = frozenset(
    name.lower()
    for name in (
        *FILE_CATEGORIES.keys(),
        OTHERS_CATEGORY,
        BIG_FILES_CATEGORY,
        OLD_FILES_CATEGORY,
        FOLDERS_CATEGORY,
    )
)

# Files/subfolders indicating a code or software project (checked at depth 0 and 1).
PROJECT_MARKER_NAMES: frozenset[str] = frozenset({
    ".git",
    ".svn",
    ".hg",
    ".venv",
    "venv",
    "node_modules",
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "cargo.toml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "go.mod",
    "makefile",
    "cmakelists.txt",
    "composer.json",
    "gemfile",
    "pubspec.yaml",
    "dockerfile",
    ".gitignore",
})

PROJECT_MARKER_EXTENSIONS: frozenset[str] = frozenset({
    ".sln",
    ".csproj",
    ".vcxproj",
    ".xcodeproj",
    ".code-workspace",
})

# Common Windows software/app bundle extensions inside extracted app folders.
APP_BUNDLE_EXTENSIONS: frozenset[str] = frozenset({
    ".dll",
    ".sys",
    ".so",
    ".dylib",
    ".pdb",
})

# Preset size thresholds offered in the UI (label -> threshold in MB).
BIG_FILE_PRESETS_MB: dict[str, int] = {
    "50 MB": 50,
    "100 MB": 100,
    "250 MB": 250,
    "500 MB": 500,
    "1 GB": 1024,
}

_MB = 1024 * 1024
_GB = 1024 * _MB


def format_file_size(num_bytes: int) -> str:
    """Format a byte count into a concise human-readable string (e.g. '1.4 GB')."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < _MB:
        return f"{num_bytes / 1024:.0f} KB"
    if num_bytes < _GB:
        value = num_bytes / _MB
        return f"{value:.0f} MB" if value >= 100 else f"{value:.1f} MB"
    value = num_bytes / _GB
    return f"{value:.2f} GB" if value < 10 else f"{value:.1f} GB"


def get_big_file_tier(size_bytes: int, threshold_mb: int = 100) -> str | None:
    """Return the Big Files subcategory path for size_bytes, or None if below threshold."""
    if threshold_mb <= 0 or size_bytes < threshold_mb * _MB:
        return None

    if threshold_mb < 100:
        if size_bytes >= _GB:
            return f"{BIG_FILES_CATEGORY}/Huge (1 GB+)"
        if size_bytes >= 250 * _MB:
            return f"{BIG_FILES_CATEGORY}/Very Big (250 MB-1 GB)"
        return f"{BIG_FILES_CATEGORY}/Large ({threshold_mb}-250 MB)"

    if threshold_mb < 500:
        if size_bytes >= _GB:
            return f"{BIG_FILES_CATEGORY}/Huge (1 GB+)"
        if size_bytes >= 500 * _MB:
            return f"{BIG_FILES_CATEGORY}/Very Big (500 MB-1 GB)"
        return f"{BIG_FILES_CATEGORY}/Large ({threshold_mb}-500 MB)"

    if threshold_mb < 1024:
        if size_bytes >= 2 * _GB:
            return f"{BIG_FILES_CATEGORY}/Huge (2 GB+)"
        return f"{BIG_FILES_CATEGORY}/Very Big ({threshold_mb} MB-2 GB)"

    # Threshold is 1 GB or higher
    threshold_gb = max(1, round(threshold_mb / 1024))
    huge_gb = max(threshold_gb * 2, 5)
    if size_bytes >= huge_gb * _GB:
        return f"{BIG_FILES_CATEGORY}/Huge ({huge_gb} GB+)"
    return f"{BIG_FILES_CATEGORY}/Very Big ({threshold_gb}-{huge_gb} GB)"


def get_base_category(
    file_path: Path,
    *,
    include_others: bool = True,
    use_subcategories: bool = True,
) -> str | None:
    """Return the type-based category (or subcategory path) for a file, or None."""
    ext = file_path.suffix.lower()
    if use_subcategories and ext in EXTENSION_TO_SUBCATEGORY:
        if not include_others and EXTENSION_TO_SUBCATEGORY[ext].startswith(f"{OTHERS_CATEGORY}/"):
            return None
        return EXTENSION_TO_SUBCATEGORY[ext]
    if ext in EXTENSION_TO_CATEGORY:
        return EXTENSION_TO_CATEGORY[ext]
    return OTHERS_CATEGORY if include_others else None


def get_category(
    file_path: Path,
    include_others: bool = True,
    *,
    use_subcategories: bool = False,
    separate_big_files: bool = False,
    big_file_mb: int = 100,
    separate_old_files: bool = False,
    old_file_days: int = 180,
) -> str | None:
    """Resolve the destination folder path (relative, POSIX slashes) for a file.

    Priority order:
      1. Big Files (size >= big_file_mb) -> 'Big Files/<MainType>' (or 'Big Files')
      2. Old Files (mtime older than old_file_days) -> 'Old Files/<MainType>' (or 'Old Files')
      3. Standard file type category (with optional subcategory)
    """
    ext = file_path.suffix.lower()
    main_type = EXTENSION_TO_CATEGORY.get(ext, OTHERS_CATEGORY)

    if separate_big_files and big_file_mb > 0:
        try:
            size_bytes = file_path.stat().st_size
        except OSError:
            size_bytes = 0
        tier = get_big_file_tier(size_bytes, threshold_mb=big_file_mb)
        if tier is not None:
            if not include_others and main_type == OTHERS_CATEGORY and ext != ".torrent":
                return None
            if use_subcategories:
                return tier
            return BIG_FILES_CATEGORY

    if separate_old_files and old_file_days > 0:
        try:
            mtime = file_path.stat().st_mtime
        except OSError:
            mtime = time.time()
        age_seconds = time.time() - mtime
        if age_seconds >= old_file_days * 86400:
            if not include_others and main_type == OTHERS_CATEGORY and ext != ".torrent":
                return None
            if use_subcategories:
                return f"{OLD_FILES_CATEGORY}/{main_type}"
            return OLD_FILES_CATEGORY

    return get_base_category(
        file_path,
        include_others=include_others,
        use_subcategories=use_subcategories,
    )


def classify_subfolder(
    folder_path: Path,
    *,
    use_subcategories: bool = True,
    separate_big_files: bool = True,
    big_file_mb: int = 100,
    separate_old_files: bool = False,
    old_file_days: int = 180,
    max_entries: int = 500,
) -> tuple[str, int]:
    """Classify an existing subfolder and return (relative_dest_category, sampled_size_bytes).

    Walks at most `max_entries` files for speed so massive directories stay responsive.
    """
    import os
    from collections import Counter

    if not use_subcategories:
        # Still compute bounded size for display/logging.
        size_bytes = 0
        scanned = 0
        for _root, _dirs, files in os.walk(folder_path):
            for fname in files:
                try:
                    size_bytes += (Path(_root) / fname).stat().st_size
                except OSError:
                    pass
                scanned += 1
                if scanned >= max_entries:
                    return FOLDERS_CATEGORY, size_bytes
        return FOLDERS_CATEGORY, size_bytes

    try:
        top_entries = list(folder_path.iterdir())
    except OSError:
        return f"{FOLDERS_CATEGORY}/Other Folders", 0

    if not top_entries:
        return f"{FOLDERS_CATEGORY}/Empty Folders", 0

    is_project = False
    for entry in top_entries:
        name_lower = entry.name.lower()
        if name_lower in PROJECT_MARKER_NAMES:
            is_project = True
            break
        if entry.is_file() and entry.suffix.lower() in PROJECT_MARKER_EXTENSIONS:
            is_project = True
            break

    file_count = 0
    total_size = 0
    latest_mtime = 0.0
    try:
        latest_mtime = folder_path.stat().st_mtime
    except OSError:
        pass

    type_counts: Counter[str] = Counter()
    app_bundle_files = 0
    big_threshold_bytes = big_file_mb * _MB if (separate_big_files and big_file_mb > 0) else 0

    for root, dirs, files in os.walk(folder_path):
        # Skip scanning deep dependency trees once recognized, and ignore hidden VCS internals.
        if not is_project:
            for dname in dirs:
                if dname.lower() in PROJECT_MARKER_NAMES:
                    is_project = True
                    break

        dirs[:] = [d for d in dirs if d.lower() not in {"node_modules", ".git", ".venv", "venv", "__pycache__"}]

        for fname in files:
            fpath = Path(root) / fname
            ext = fpath.suffix.lower()
            if not is_project and ext in PROJECT_MARKER_EXTENSIONS:
                is_project = True
            if ext in APP_BUNDLE_EXTENSIONS:
                app_bundle_files += 1
            else:
                main_cat = EXTENSION_TO_CATEGORY.get(ext, OTHERS_CATEGORY)
                type_counts[main_cat] += 1

            try:
                st = fpath.stat()
                total_size += st.st_size
                if st.st_mtime > latest_mtime:
                    latest_mtime = st.st_mtime
            except OSError:
                pass

            file_count += 1
            if file_count >= max_entries:
                break
        if file_count >= max_entries:
            break

    if is_project:
        return f"{FOLDERS_CATEGORY}/Code & Projects", total_size

    if big_threshold_bytes and total_size >= big_threshold_bytes:
        return f"{FOLDERS_CATEGORY}/Big Folders", total_size

    if separate_old_files and old_file_days > 0 and latest_mtime > 0:
        if (time.time() - latest_mtime) >= old_file_days * 86400:
            return f"{FOLDERS_CATEGORY}/Old Folders", total_size

    total_typed = sum(type_counts.values()) + app_bundle_files
    if total_typed == 0:
        return f"{FOLDERS_CATEGORY}/Other Folders", total_size

    media_count = type_counts["Images"] + type_counts["Videos"] + type_counts["Audio"]
    if media_count / total_typed >= 0.6:
        return f"{FOLDERS_CATEGORY}/Media & Photos", total_size
    if type_counts["Documents"] / total_typed >= 0.6:
        return f"{FOLDERS_CATEGORY}/Documents", total_size
    if (type_counts["Archives"] + type_counts["Disk Images"]) / total_typed >= 0.6:
        return f"{FOLDERS_CATEGORY}/Archives & Backups", total_size
    if (type_counts["Installers"] + app_bundle_files) / total_typed >= 0.6:
        return f"{FOLDERS_CATEGORY}/Installers & Apps", total_size
    if type_counts["Code"] / total_typed >= 0.6:
        return f"{FOLDERS_CATEGORY}/Code & Projects", total_size
    if type_counts["3D & CAD"] / total_typed >= 0.6:
        return f"{FOLDERS_CATEGORY}/3D & CAD", total_size

    return f"{FOLDERS_CATEGORY}/Other Folders", total_size
