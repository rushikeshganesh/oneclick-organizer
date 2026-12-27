"""Core file organization and undo engine."""

from __future__ import annotations

import ctypes
import os
import shutil
import sys
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from core.ai_photo import (
    AI_PHOTO_EXTENSIONS,
    AIPhotoCategorizer,
    AIPhotoMatch,
)
from core.categories import (
    RESERVED_ORGANIZER_FOLDERS,
    SHORTCUT_EXTENSIONS,
    SYSTEM_FILENAMES,
    TEMP_EXTENSIONS,
    classify_subfolder,
    format_file_size,
    get_category,
)
from core.content_reader import (
    READABLE_EXTENSIONS,
    ContentMatch,
    classify_document_content,
)
from core.history import HistoryStore, MoveRecord, OrganizeBatch
from core.image_reader import (
    IMAGE_INSPECT_EXTENSIONS,
    ImageMatch,
    classify_image,
)
from core.licensing import LicenseManager

# Windows file attribute flags
_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400


@dataclass
class PlannedMove:
    """A planned file or subfolder move before execution."""

    source: Path
    category: str
    size_bytes: int = 0
    is_folder: bool = False
    reason: str = ""


@dataclass
class OrganizeOptions:
    """Configurable rules for scanning and organizing files and subfolders."""

    skip_shortcuts: bool = True
    include_others: bool = True
    use_subcategories: bool = True
    separate_big_files: bool = True
    big_file_mb: int = 100
    separate_old_files: bool = False
    old_file_days: int = 180
    sort_subfolders: bool = False
    smart_content: bool = False
    smart_images: bool = False
    ai_photos: bool = False


def enforce_options_for_tier(options: OrganizeOptions, *, is_pro: bool) -> OrganizeOptions:
    """Clamp OrganizeOptions to the Free tier when no active Pro license is present."""
    if is_pro:
        return options
    return OrganizeOptions(
        skip_shortcuts=options.skip_shortcuts,
        include_others=options.include_others,
        use_subcategories=False,
        separate_big_files=False,
        big_file_mb=options.big_file_mb,
        separate_old_files=False,
        old_file_days=options.old_file_days,
        sort_subfolders=False,
        smart_content=False,
        smart_images=False,
        ai_photos=False,
    )


@dataclass
class OrganizeResult:
    """Summary of a completed organize operation."""

    target_folder: Path
    moved_count: int = 0
    folders_moved_count: int = 0
    total_size_bytes: int = 0
    skipped_count: int = 0
    error_count: int = 0
    duration_seconds: float = 0.0
    category_counts: dict[str, int] = field(default_factory=dict)
    moved_entries: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    batch_id: str | None = None


@dataclass
class UndoResult:
    """Summary of a completed undo operation."""

    target_folder: Path
    restored_count: int = 0
    renamed_count: int = 0
    missing_count: int = 0
    error_count: int = 0
    removed_folders: list[str] = field(default_factory=list)
    entries: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def get_common_folders() -> dict[str, Path]:
    """Return user quick-preset folders that exist on this system."""
    home = Path.home()
    candidates = {
        "Downloads": home / "Downloads",
        "Desktop": home / "Desktop",
        "Documents": home / "Documents",
    }
    return {name: path for name, path in candidates.items() if path.exists()}


def _get_self_paths() -> set[Path]:
    """Return resolved paths of the running executable/entrypoint to avoid moving it."""
    paths: set[Path] = set()
    try:
        paths.add(Path(sys.executable).resolve())
    except OSError:
        pass
    if sys.argv and sys.argv[0]:
        try:
            paths.add(Path(sys.argv[0]).resolve())
        except OSError:
            pass
    return paths


def is_hidden_or_system(path: Path) -> bool:
    """Return True if a file is hidden or a Windows system file."""
    if path.name.startswith("."):
        return True
    if os.name == "nt":
        try:
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            if attrs != -1 and (attrs & (_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM)):
                return True
        except (AttributeError, OSError):
            pass
    return False


def is_reparse_point(path: Path) -> bool:
    """Return True if path is a symlink, directory junction, or reparse point."""
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    if os.name == "nt":
        try:
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            if attrs != -1 and (attrs & _FILE_ATTRIBUTE_REPARSE_POINT):
                return True
        except (AttributeError, OSError):
            pass
    return False


def should_skip_folder(
    path: Path,
    *,
    self_paths: set[Path] | None = None,
) -> bool:
    """Return True if a top-level subfolder should never be moved."""
    if path.name.lower() in RESERVED_ORGANIZER_FOLDERS:
        return True
    if is_hidden_or_system(path):
        return True
    if is_reparse_point(path):
        return True
    if self_paths:
        try:
            resolved = path.resolve()
            for sp in self_paths:
                if sp == resolved or resolved in sp.parents:
                    return True
        except OSError:
            return True
    return False


def should_skip_file(
    path: Path,
    *,
    skip_shortcuts: bool = True,
    self_paths: set[Path] | None = None,
) -> bool:
    """Return True if the file should never be moved by the organizer."""
    name_lower = path.name.lower()
    if name_lower in SYSTEM_FILENAMES:
        return True
    if path.name.startswith("~$"):  # Office lock files
        return True
    ext_lower = path.suffix.lower()
    if ext_lower in TEMP_EXTENSIONS:
        return True
    if skip_shortcuts and ext_lower in SHORTCUT_EXTENSIONS:
        return True
    if is_hidden_or_system(path):
        return True
    if self_paths:
        try:
            if path.resolve() in self_paths:
                return True
        except OSError:
            pass
    return False


def get_unique_destination(dest_path: Path) -> Path:
    """Return a non-colliding file path by appending ' (1)', ' (2)', etc. if needed."""
    if not dest_path.exists():
        return dest_path

    stem = dest_path.stem
    suffix = dest_path.suffix
    parent = dest_path.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def _missing_folder_chain(root: Path, category_rel: str) -> list[Path]:
    """Return missing folders from root down to root/category_rel (parent-first)."""
    parts = [p for p in category_rel.replace("\\", "/").split("/") if p]
    missing: list[Path] = []
    current = root
    for part in parts:
        current = current / part
        if not current.exists():
            missing.append(current)
    return missing


class FileOrganizer:
    """Scans, organizes, and undoes file moves inside a target directory."""

    def __init__(
        self,
        history_store: HistoryStore | None = None,
        license_manager: LicenseManager | None = None,
        ai_categorizer: AIPhotoCategorizer | None = None,
    ) -> None:
        self.history = history_store or HistoryStore()
        self.license_manager = license_manager
        self.ai_categorizer = ai_categorizer or AIPhotoCategorizer()
        self._content_cache: dict[tuple[str, int, float], ContentMatch | None] = {}
        self._image_cache: dict[tuple[str, int, float], ImageMatch | None] = {}
        self._ai_photo_cache: dict[tuple[str, int, float, str], AIPhotoMatch | None] = {}

    def _effective_options(self, options: OrganizeOptions) -> OrganizeOptions:
        if self.license_manager is None:
            return options
        return enforce_options_for_tier(options, is_pro=self.license_manager.is_pro)

    def _classify_content_cached(self, entry: Path, size_bytes: int, mtime: float) -> ContentMatch | None:
        cache_key = (str(entry), size_bytes, mtime)
        if cache_key in self._content_cache:
            return self._content_cache[cache_key]
        match = classify_document_content(entry)
        # Keep cache bounded
        if len(self._content_cache) > 2000:
            self._content_cache.clear()
        self._content_cache[cache_key] = match
        return match

    def _classify_image_cached(self, entry: Path, size_bytes: int, mtime: float) -> ImageMatch | None:
        cache_key = (str(entry), size_bytes, mtime)
        if cache_key in self._image_cache:
            return self._image_cache[cache_key]
        match = classify_image(entry)
        if len(self._image_cache) > 2000:
            self._image_cache.clear()
        self._image_cache[cache_key] = match
        return match

    def _classify_ai_photo_cached(self, entry: Path, size_bytes: int, mtime: float) -> AIPhotoMatch | None:
        model = self.ai_categorizer.settings.model
        cache_key = (str(entry), size_bytes, mtime, model)
        if cache_key in self._ai_photo_cache:
            return self._ai_photo_cache[cache_key]
        match = self.ai_categorizer.classify_photo(entry)
        if len(self._ai_photo_cache) > 2000:
            self._ai_photo_cache.clear()
        self._ai_photo_cache[cache_key] = match
        return match

    def scan_folder(
        self,
        folder: Path,
        *,
        options: OrganizeOptions | None = None,
        skip_shortcuts: bool = True,
        include_others: bool = True,
        allow_remote_ai: bool = False,
    ) -> list[PlannedMove]:
        """Inspect top-level files in folder and return planned moves."""
        folder = Path(folder)
        if not folder.exists() or not folder.is_dir():
            return []

        opts = options or OrganizeOptions(
            skip_shortcuts=skip_shortcuts,
            include_others=include_others,
            use_subcategories=False,
            separate_big_files=False,
            separate_old_files=False,
        )
        opts = self._effective_options(opts)

        self_paths = _get_self_paths()
        planned: list[PlannedMove] = []
        ai_calls_this_run = 0
        try:
            entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return []

        for entry in entries:
            try:
                if is_reparse_point(entry):
                    continue
                is_file = entry.is_file()
                is_dir = entry.is_dir()
            except OSError:
                continue

            if is_file:
                if should_skip_file(entry, skip_shortcuts=opts.skip_shortcuts, self_paths=self_paths):
                    continue

                category = get_category(
                    entry,
                    include_others=opts.include_others,
                    use_subcategories=opts.use_subcategories,
                    separate_big_files=opts.separate_big_files,
                    big_file_mb=opts.big_file_mb,
                    separate_old_files=opts.separate_old_files,
                    old_file_days=opts.old_file_days,
                )
                if category is None:
                    continue

                try:
                    st = entry.stat()
                    size_bytes = st.st_size
                    mtime = st.st_mtime
                except OSError:
                    size_bytes = 0
                    mtime = 0.0

                reason = ""
                ext_lower = entry.suffix.lower()
                if (
                    opts.use_subcategories
                    and not category.startswith("Big Files")
                    and not category.startswith("Old Files")
                ):
                    if opts.smart_content and ext_lower in READABLE_EXTENSIONS:
                        content_match = self._classify_content_cached(entry, size_bytes, mtime)
                        if content_match is not None:
                            category = content_match.category
                            reason = content_match.reason
                    elif opts.smart_images and ext_lower in IMAGE_INSPECT_EXTENSIONS:
                        image_match = self._classify_image_cached(entry, size_bytes, mtime)
                        if image_match is not None:
                            category = image_match.category
                            reason = image_match.reason

                    # Optional AI Photo Categorizer:
                    # - Respects `only_unsorted` (skips EXIF-dated photos too by default!)
                    # - Respects per-run safety cap (`max_per_run`) so quota can never blow up
                    # - Never runs remote calls during preview (only reuses cached results)
                    if (
                        opts.ai_photos
                        and ext_lower in AI_PHOTO_EXTENSIONS
                        and self.ai_categorizer.is_configured
                        and category != "Images/Screenshots"
                    ):
                        ai_cfg = self.ai_categorizer.settings
                        already_date_sorted = category.startswith("Images/Photos/")
                        if not (ai_cfg.only_unsorted and already_date_sorted):
                            cache_key = (str(entry), size_bytes, mtime, ai_cfg.model)
                            ai_match = None
                            if cache_key in self._ai_photo_cache:
                                ai_match = self._ai_photo_cache[cache_key]
                            elif allow_remote_ai and ai_calls_this_run < ai_cfg.max_per_run:
                                ai_calls_this_run += 1
                                ai_match = self._classify_ai_photo_cached(entry, size_bytes, mtime)
                            if ai_match is not None:
                                category = ai_match.category
                                reason = ai_match.reason

                planned.append(
                    PlannedMove(
                        source=entry,
                        category=category,
                        size_bytes=size_bytes,
                        is_folder=False,
                        reason=reason,
                    )
                )
            elif is_dir and opts.sort_subfolders:
                if should_skip_folder(entry, self_paths=self_paths):
                    continue

                category, size_bytes = classify_subfolder(
                    entry,
                    use_subcategories=opts.use_subcategories,
                    separate_big_files=opts.separate_big_files,
                    big_file_mb=opts.big_file_mb,
                    separate_old_files=opts.separate_old_files,
                    old_file_days=opts.old_file_days,
                )
                planned.append(
                    PlannedMove(
                        source=entry,
                        category=category,
                        size_bytes=size_bytes,
                        is_folder=True,
                    )
                )

        return planned

    def preview_details(
        self,
        folder: Path,
        *,
        options: OrganizeOptions | None = None,
        skip_shortcuts: bool = True,
        include_others: bool = True,
    ) -> tuple[dict[str, int], int, int]:
        """Return (category_counts, total_size_bytes, folder_count) for ready items."""
        planned = self.scan_folder(
            folder,
            options=options,
            skip_shortcuts=skip_shortcuts,
            include_others=include_others,
        )
        counts = Counter(item.category for item in planned)
        total_bytes = sum(item.size_bytes for item in planned)
        folder_count = sum(1 for item in planned if item.is_folder)
        return (
            dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            total_bytes,
            folder_count,
        )

    def preview_summary(
        self,
        folder: Path,
        *,
        options: OrganizeOptions | None = None,
        skip_shortcuts: bool = True,
        include_others: bool = True,
    ) -> dict[str, int]:
        """Return a mapping of category/subcategory -> item count for ready items."""
        counts, _, _ = self.preview_details(
            folder,
            options=options,
            skip_shortcuts=skip_shortcuts,
            include_others=include_others,
        )
        return counts

    def organize_folder(
        self,
        folder: Path,
        *,
        options: OrganizeOptions | None = None,
        skip_shortcuts: bool = True,
        include_others: bool = True,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> OrganizeResult:
        """Organize all eligible top-level files inside folder into category subfolders."""
        start_time = time.perf_counter()
        folder = Path(folder)
        result = OrganizeResult(target_folder=folder)

        if not folder.exists() or not folder.is_dir():
            result.errors.append(f"Folder not found: {folder}")
            result.error_count = 1
            return result

        opts = options or OrganizeOptions(
            skip_shortcuts=skip_shortcuts,
            include_others=include_others,
            use_subcategories=False,
            separate_big_files=False,
            separate_old_files=False,
        )
        opts = self._effective_options(opts)

        planned = self.scan_folder(folder, options=opts, allow_remote_ai=True)
        total = len(planned)
        if total == 0:
            result.duration_seconds = time.perf_counter() - start_time
            return result

        moves: list[MoveRecord] = []
        created_folders: list[str] = []
        created_set: set[str] = set()
        cat_counts: Counter[str] = Counter()

        for index, item in enumerate(planned, start=1):
            src = item.source
            category_rel = item.category.replace("\\", "/")
            category_dir = folder.joinpath(*category_rel.split("/"))

            if not category_dir.exists():
                to_record = _missing_folder_chain(folder, category_rel)
                try:
                    category_dir.mkdir(parents=True, exist_ok=True)
                    for new_dir in to_record:
                        dir_str = str(new_dir)
                        if dir_str not in created_set:
                            created_set.add(dir_str)
                            created_folders.append(dir_str)
                except OSError as exc:
                    result.error_count += 1
                    result.errors.append(f"Could not create '{category_rel}': {exc}")
                    continue

            dest = get_unique_destination(category_dir / src.name)
            try:
                shutil.move(str(src), str(dest))
                moves.append(
                    MoveRecord(
                        source=str(src),
                        destination=str(dest),
                        category=category_rel,
                    )
                )
                cat_counts[category_rel] += 1
                result.moved_count += 1
                if item.is_folder:
                    result.folders_moved_count += 1
                result.total_size_bytes += item.size_bytes
                prefix = "[FOLDER] " if item.is_folder else ""
                size_tag = f" ({format_file_size(item.size_bytes)})" if item.size_bytes >= 10 * 1024 * 1024 else ""
                reason_tag = f"  [{item.reason}]" if item.reason else ""
                if dest.name != src.name:
                    label = f"{prefix}{src.name}{size_tag}  ->  {category_rel}/{dest.name} (renamed){reason_tag}"
                else:
                    label = f"{prefix}{src.name}{size_tag}  ->  {category_rel}/{dest.name}{reason_tag}"
                result.moved_entries.append(label)
            except (PermissionError, OSError) as exc:
                result.error_count += 1
                result.errors.append(f"Skipped '{src.name}': {exc}")

            if progress_callback:
                progress_callback(index, total, src.name)

        result.category_counts = dict(sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0])))
        result.duration_seconds = time.perf_counter() - start_time

        if moves:
            batch = OrganizeBatch(
                batch_id=uuid.uuid4().hex[:10],
                timestamp=datetime.now().isoformat(timespec="seconds"),
                target_folder=str(folder),
                moves=moves,
                created_folders=created_folders,
            )
            self.history.push(batch)
            result.batch_id = batch.batch_id

        return result

    def undo_last(
        self,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> UndoResult | None:
        """Undo the most recent organize batch, restoring files to original paths."""
        batch = self.history.pop_last()
        if batch is None:
            return None

        result = UndoResult(target_folder=Path(batch.target_folder))
        total = len(batch.moves)

        for index, move in enumerate(reversed(batch.moves), start=1):
            current_path = Path(move.destination)
            original_path = Path(move.source)

            if not current_path.exists():
                result.missing_count += 1
                result.errors.append(f"Missing (already moved/deleted): {current_path.name}")
                if progress_callback:
                    progress_callback(index, total, current_path.name)
                continue

            try:
                original_path.parent.mkdir(parents=True, exist_ok=True)
                restore_path = get_unique_destination(original_path)
                shutil.move(str(current_path), str(restore_path))
                result.restored_count += 1
                if restore_path != original_path:
                    result.renamed_count += 1
                    result.entries.append(
                        f"{current_path.name}  ->  {restore_path.name} (original existed)"
                    )
                else:
                    result.entries.append(
                        f"{move.category}/{current_path.name}  ->  {original_path.name}"
                    )
            except (PermissionError, OSError) as exc:
                result.error_count += 1
                result.errors.append(f"Could not restore '{current_path.name}': {exc}")

            if progress_callback:
                progress_callback(index, total, current_path.name)

        # Clean up created category/subcategory folders deepest-first if empty.
        sorted_folders = sorted(
            batch.created_folders,
            key=lambda p: len(Path(p).parts),
            reverse=True,
        )
        target_root = Path(batch.target_folder)
        for folder_str in sorted_folders:
            folder_path = Path(folder_str)
            try:
                if folder_path.exists() and folder_path.is_dir() and not any(folder_path.iterdir()):
                    folder_path.rmdir()
                    try:
                        rel_name = folder_path.relative_to(target_root).as_posix()
                    except ValueError:
                        rel_name = folder_path.name
                    result.removed_folders.append(rel_name)
            except OSError:
                pass

        return result
