"""JSON-backed persistence and managed asset storage."""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
from pathlib import Path
from typing import Optional

from .models import ContentItem, DraftPresentation, PresentationProfile

log = logging.getLogger(__name__)


class ContentLibrary:
    def __init__(self, directory: str | Path | None = None):
        if directory is None:
            directory = Path(__file__).resolve().parent.parent / "content_library"
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

        self._items_dir = self.directory / "items"
        self._drafts_dir = self.directory / "drafts"
        self._profiles_dir = self.directory / "profiles"
        self._assets_dir = self.directory / "assets" / "wallpapers"

        for d in (self._items_dir, self._drafts_dir, self._profiles_dir, self._assets_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ---- Content items -------------------------------------------------
    def save(self, item: ContentItem) -> None:
        target = self._items_dir / f"{item.id}.json"
        self._atomic_write(target, item.to_dict())

    def load_all(self) -> list[ContentItem]:
        items: list[ContentItem] = []
        for path in sorted(self._items_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                items.append(ContentItem.from_dict(data))
            except Exception:
                log.exception("Skipping unreadable content record %s", path)
        return sorted(items, key=lambda x: x.created_at)

    def delete(self, item_id: str) -> bool:
        if not item_id or Path(item_id).name != item_id:
            raise ValueError("Invalid content item ID.")
        item_target = self._items_dir / f"{item_id}.json"
        draft_target = self._drafts_dir / f"{item_id}.json"
        removed = False
        for t in (item_target, draft_target):
            if t.exists():
                t.unlink()
                removed = True
        return removed

    # ---- Draft presentations -------------------------------------------
    def save_draft(self, draft: DraftPresentation) -> None:
        target = self._drafts_dir / f"{draft.content_id}.json"
        self._atomic_write(target, draft.to_dict())

    def load_draft(self, content_id: str) -> Optional[DraftPresentation]:
        target = self._drafts_dir / f"{content_id}.json"
        if not target.exists():
            return None
        try:
            return DraftPresentation.from_dict(
                json.loads(target.read_text(encoding="utf-8")))
        except Exception:
            log.exception("Could not read draft %s", content_id)
            return None

    # ---- Profiles ------------------------------------------------------
    def save_profile(self, profile: PresentationProfile) -> None:
        slug = profile.name.replace(" ", "_").lower()
        target = self._profiles_dir / f"{slug}.json"
        self._atomic_write(target, profile.to_dict())

    def load_profiles(self) -> list[PresentationProfile]:
        out: list[PresentationProfile] = []
        for path in sorted(self._profiles_dir.glob("*.json")):
            try:
                out.append(PresentationProfile.from_dict(
                    json.loads(path.read_text(encoding="utf-8"))))
            except Exception:
                log.exception("Skipping bad profile %s", path)
        return out

    # ---- Wallpaper assets ----------------------------------------------
    def import_wallpaper(self, source_path: str) -> str:
        """Copy a wallpaper into managed storage, deduplicating by hash.

        Returns the absolute path to the managed asset.
        """
        src = Path(source_path)
        if not src.is_file():
            raise FileNotFoundError(f"Wallpaper not found: {source_path}")

        suffix = src.suffix.lower()
        if suffix not in (".jpg", ".jpeg", ".png"):
            raise ValueError(f"Unsupported wallpaper format: {suffix}")

        # Hash the file contents to deduplicate
        file_hash = hashlib.sha256(src.read_bytes()).hexdigest()
        managed_path = self._assets_dir / f"{file_hash}{suffix}"

        if not managed_path.exists():
            shutil.copy2(src, managed_path)

        return str(managed_path.resolve())

    @staticmethod
    def _atomic_write(target: Path, data: dict) -> None:
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(target)