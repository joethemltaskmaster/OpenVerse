"""JSON-backed content, draft and global presentation-settings store."""
from __future__ import annotations

import json
from pathlib import Path

from .models import ContentItem, DraftPresentation, PresentationProfile


class ContentLibrary:
    def __init__(self, directory: str | Path | None = None):
        root = Path(__file__).resolve().parent.parent
        self.directory = Path(directory) if directory is not None else root / "content_library"
        self.drafts_directory = self.directory / "drafts"
        self.wallpapers_directory = self.directory / "assets" / "wallpapers"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.drafts_directory.mkdir(parents=True, exist_ok=True)
        self.wallpapers_directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _atomic_json(path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    def save(self, item: ContentItem) -> None:
        self._atomic_json(self.directory / f"{item.id}.json", item.to_dict())

    def load_all(self) -> list[ContentItem]:
        items = []
        for path in sorted(self.directory.glob("*.json")):
            if path.name == "global_presentation_profile.json":
                continue
            try:
                items.append(ContentItem.from_dict(json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError, TypeError, KeyError):
                continue
        return sorted(items, key=lambda item: item.created_at)

    def save_draft(self, draft: DraftPresentation) -> None:
        self._atomic_json(self.drafts_directory / f"{draft.id}.json", draft.to_dict())

    def load_draft(self, draft_or_content_id: str) -> DraftPresentation | None:
        """Load by draft ID or content ID for backward-compatible callers."""
        candidates = [
            self.drafts_directory / f"{draft_or_content_id}.json",
            self.drafts_directory / f"draft-{draft_or_content_id}.json",
        ]
        for path in candidates:
            if path.is_file():
                try:
                    return DraftPresentation.from_dict(json.loads(path.read_text(encoding="utf-8")))
                except (OSError, ValueError, TypeError, KeyError):
                    return None

        # Fallback for drafts whose IDs do not follow the draft-<content_id> convention.
        for path in sorted(self.drafts_directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("content_id") == draft_or_content_id:
                    return DraftPresentation.from_dict(data)
            except (OSError, ValueError, TypeError, KeyError):
                continue
        return None

    def delete(self, content_id: str) -> bool:
        """Delete a content item and all drafts associated with its content ID."""
        removed = False
        item_path = self.directory / f"{content_id}.json"
        if item_path.is_file():
            item_path.unlink()
            removed = True

        for path in self.drafts_directory.glob("*.json"):
            should_delete = path.stem == content_id or path.stem == f"draft-{content_id}"
            if not should_delete:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    should_delete = data.get("content_id") == content_id
                except (OSError, ValueError, TypeError):
                    should_delete = False
            if should_delete:
                path.unlink(missing_ok=True)
                removed = True
        return removed

    def save_global_profile(self, profile: PresentationProfile) -> None:
        self._atomic_json(self.directory / "global_presentation_profile.json", profile.to_dict())

    def load_global_profile(self) -> PresentationProfile:
        path = self.directory / "global_presentation_profile.json"
        if not path.is_file():
            return PresentationProfile(name="Global")
        try:
            return PresentationProfile.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return PresentationProfile(name="Global")

    def import_wallpaper(self, source_path: str) -> str:
        import hashlib
        import shutil
        source = Path(source_path).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        suffix = source.suffix.lower()
        if suffix not in {".jpg", ".jpeg", ".png"}:
            raise ValueError("Wallpaper must be a JPG, JPEG or PNG image.")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        destination = self.wallpapers_directory / f"{digest}{suffix}"
        if not destination.exists():
            shutil.copy2(source, destination)
        return str(destination)
