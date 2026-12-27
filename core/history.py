"""Persistent undo history storage for OneClick File Organizer."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

MAX_HISTORY_BATCHES = 20


def default_history_path() -> Path:
    """Return the default JSON history file path inside %LOCALAPPDATA%."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / "OneClickOrganizer"
    else:
        base_dir = Path.home() / ".oneclick_organizer"
    return base_dir / "history.json"


@dataclass
class MoveRecord:
    """Represents a single file move performed during an organize batch."""

    source: str
    destination: str
    category: str


@dataclass
class OrganizeBatch:
    """Represents one completed organize action that can be undone."""

    batch_id: str
    timestamp: str
    target_folder: str
    moves: list[MoveRecord] = field(default_factory=list)
    created_folders: list[str] = field(default_factory=list)

    @property
    def file_count(self) -> int:
        return len(self.moves)

    @property
    def display_time(self) -> str:
        try:
            dt = datetime.fromisoformat(self.timestamp)
            return dt.strftime("%b %d, %I:%M %p")
        except ValueError:
            return self.timestamp

    def to_dict(self) -> dict:
        return {
            "batch_id": self.batch_id,
            "timestamp": self.timestamp,
            "target_folder": self.target_folder,
            "moves": [asdict(m) for m in self.moves],
            "created_folders": list(self.created_folders),
        }

    @classmethod
    def from_dict(cls, data: dict) -> OrganizeBatch:
        moves = [
            MoveRecord(
                source=m["source"],
                destination=m["destination"],
                category=m.get("category", "Others"),
            )
            for m in data.get("moves", [])
        ]
        return cls(
            batch_id=data["batch_id"],
            timestamp=data["timestamp"],
            target_folder=data["target_folder"],
            moves=moves,
            created_folders=list(data.get("created_folders", [])),
        )


class HistoryStore:
    """Manages reading, writing, pushing, and popping organize batches."""

    def __init__(self, path: Path | None = None, max_batches: int = MAX_HISTORY_BATCHES) -> None:
        self.path = Path(path) if path else default_history_path()
        self.max_batches = max_batches

    def load_all(self) -> list[OrganizeBatch]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        batches: list[OrganizeBatch] = []
        if isinstance(raw, list):
            for item in raw:
                try:
                    batches.append(OrganizeBatch.from_dict(item))
                except (KeyError, TypeError):
                    continue
        return batches

    def _save_all(self, batches: list[OrganizeBatch]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        trimmed = batches[-self.max_batches :]
        payload = [b.to_dict() for b in trimmed]
        tmp_path = self.path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_path.replace(self.path)

    def push(self, batch: OrganizeBatch) -> None:
        batches = self.load_all()
        batches.append(batch)
        self._save_all(batches)

    def peek_last(self) -> OrganizeBatch | None:
        batches = self.load_all()
        return batches[-1] if batches else None

    def pop_last(self) -> OrganizeBatch | None:
        batches = self.load_all()
        if not batches:
            return None
        last = batches.pop()
        self._save_all(batches)
        return last

    def count(self) -> int:
        return len(self.load_all())
