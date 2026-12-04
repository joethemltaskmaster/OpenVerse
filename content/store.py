"""JSON-backed content, draft and global presentation-settings store."""
from __future__ import annotations

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .models import ContentItem, DraftPresentation, PresentationProfile
from .songbook_models import Songbook, Song, SongSection


class ContentLibrary:
    def __init__(self, directory: str | Path | None = None):
        root = Path(__file__).resolve().parent.parent
        self.directory = Path(directory) if directory is not None else root / "content_library"
        self.drafts_directory = self.directory / "drafts"
        self.songbooks_directory = self.directory / "songbooks"
        self.legacy_vpc_directory = self.directory / "legacy_vpc_items"
        self.wallpapers_directory = self.directory / "assets" / "wallpapers"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.drafts_directory.mkdir(parents=True, exist_ok=True)
        self.songbooks_directory.mkdir(parents=True, exist_ok=True)
        self.wallpapers_directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _atomic_json(path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    def save(self, item: ContentItem) -> None:
        self._atomic_json(self.directory / f"{item.id}.json", item.to_dict())

    def save_songbook(self, songbook: Songbook) -> None:
        """Persist one complete songbook aggregate atomically."""
        if not isinstance(songbook, Songbook):
            raise TypeError("save_songbook expects a Songbook instance.")
        self._atomic_json(self.songbooks_directory / f"{songbook.id}.json", songbook.to_dict())

    def load_songbooks(self) -> list[Songbook]:
        songbooks: list[Songbook] = []
        for path in sorted(self.songbooks_directory.glob("*.json")):
            try:
                songbooks.append(Songbook.from_dict(json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError, TypeError, KeyError):
                continue
        return sorted(songbooks, key=lambda book: (book.title.casefold(), book.imported_at))

    def get_songbook(self, songbook_id: str) -> Songbook | None:
        path = self.songbooks_directory / f"{songbook_id}.json"
        if not path.is_file():
            return None
        try:
            return Songbook.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def delete_songbook(self, songbook_id: str) -> bool:
        path = self.songbooks_directory / f"{songbook_id}.json"
        if path.is_file():
            path.unlink()
            return True
        return False

    @staticmethod
    def _legacy_vpc_item_to_song(item: ContentItem, songbook_id: str) -> Song:
        source = item.metadata.get("videopsalm", {}) if isinstance(item.metadata, dict) else {}
        song_meta = source.get("song", {}) if isinstance(source, dict) else {}
        sections: list[SongSection] = []
        chorus_count = 0
        for block_index, block in enumerate(item.blocks):
            raw = block.source_meta.get("videopsalm_section", {}) if isinstance(block.source_meta, dict) else {}
            tag = raw.get("Tag") if isinstance(raw, dict) else None
            source_id = raw.get("ID") if isinstance(raw, dict) else None
            if tag == 1 or str(tag) == "1":
                chorus_count += 1
                label = "Chorus" if chorus_count == 1 else f"Chorus (repeat {chorus_count})"
                section_type = "chorus"
            elif tag is not None:
                label, section_type = f"Tagged section {tag}", "tagged"
            elif source_id not in (None, "", 0, "0"):
                label, section_type = f"Verse {source_id}", "verse"
            else:
                label, section_type = f"Verse {block_index + 1}", "verse"
            sections.append(SongSection(
                id=f"{item.id}:section:{block_index}", position=block.source_index,
                label=label, section_type=section_type, content=block.text,
                source_id=source_id, source_tag=tag,
                source_metadata=dict(block.source_meta or {}),
            ))
        return Song(
            id=item.id, title=item.title, sections=tuple(sections),
            collection_number=song_meta.get("source_id"),
            attribution=song_meta.get("attribution"),
            copyright=song_meta.get("copyright"),
            guid=song_meta.get("guid"),
            source_metadata={"legacy_content_item_id": item.id, "legacy_song_index": source.get("song_index")},
        )

    def migrate_legacy_vpc_items(self) -> int:
        """Group older flat VPC imports into Songbooks without deleting originals.

        Original item JSON is moved to legacy_vpc_items only after the new
        aggregate has been saved. This migration is idempotent and reversible.
        """
        groups: dict[str, list[ContentItem]] = {}
        for path in sorted(self.directory.glob("*.json")):
            if path.name == "global_presentation_profile.json":
                continue
            try:
                item = ContentItem.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError, KeyError):
                continue
            metadata = item.metadata if isinstance(item.metadata, dict) else {}
            source = metadata.get("videopsalm")
            if not isinstance(source, dict):
                continue
            book_meta = source.get("songbook") or {}
            identity = str(book_meta.get("guid") or (
                f"{book_meta.get('abbreviation') or ''}:{book_meta.get('title') or item.source_name}:{item.source_name}"
            ))
            groups.setdefault(identity, []).append(item)

        migrated = 0
        for identity, items in groups.items():
            items.sort(key=lambda it: int((it.metadata.get("videopsalm", {}).get("song_index") or 0)))
            first_source = items[0].metadata.get("videopsalm", {}).get("songbook", {})
            book_id = uuid5(NAMESPACE_URL, f"openverse:songbook:videopsalm:{identity}").hex
            existing = self.get_songbook(book_id)
            songs = tuple(self._legacy_vpc_item_to_song(item, book_id) for item in items)
            if existing is None:
                book = Songbook(
                    id=book_id,
                    title=str(first_source.get("title") or Path(items[0].source_name).stem),
                    abbreviation=str(first_source.get("abbreviation") or ""),
                    source_name=str(first_source.get("source_filename") or items[0].source_name),
                    source_format="videopsalm_vpc",
                    imported_at=items[0].created_at,
                    guid=first_source.get("guid"),
                    language=first_source.get("language"),
                    version_date=first_source.get("version_date"),
                    is_protected=bool(first_source.get("is_protected")) if first_source.get("is_protected") is not None else None,
                    songs=songs,
                    source_metadata={"migrated_from_flat_content_items": True},
                )
                self.save_songbook(book)
                migrated += len(items)

            self.legacy_vpc_directory.mkdir(parents=True, exist_ok=True)
            for item in items:
                old_path = self.directory / f"{item.id}.json"
                if old_path.is_file():
                    target = self.legacy_vpc_directory / old_path.name
                    if not target.exists():
                        old_path.replace(target)
        return migrated

    def load_all(self) -> list[ContentItem]:
        items = []
        for path in sorted(self.directory.glob("*.json")):
            if path.name == "global_presentation_profile.json":
                continue
            try:
                item = ContentItem.from_dict(json.loads(path.read_text(encoding="utf-8")))
                metadata = item.metadata if isinstance(item.metadata, dict) else {}
                if metadata.get("source_format") == "videopsalm_vpc" or "videopsalm" in metadata:
                    # Legacy flat VPC song records are surfaced through the
                    # migrated Songbook aggregate, not as duplicate root items.
                    continue
                items.append(item)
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
