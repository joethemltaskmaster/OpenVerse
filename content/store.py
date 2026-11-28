"""Small JSON-backed persistent library for imported ContentItem records."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .models import ContentItem


class ContentLibrary:
    def __init__(self, directory: str | Path | None = None):
        if directory is None:
            project_root = Path(__file__).resolve().parent.parent
            directory = project_root / "content_library"
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, item: ContentItem) -> None:
        destination = self.directory / f"{item.id}.json"
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(asdict(item), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(destination)

    def load_all(self) -> list[ContentItem]:
        items = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                items.append(ContentItem(**data))
            except (OSError, ValueError, TypeError, KeyError):
                # A damaged library entry should not prevent the app starting.
                continue
        return sorted(items, key=lambda item: item.created_at)
