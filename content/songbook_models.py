"""Canonical, format-independent songbook data models for OpenVerse.

VideoPsalm and future songbook importers map their source data into these
models. The original source identifiers and properties are retained so the
normalised representation remains traceable and loss-aware.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class SongSection:
    id: str
    position: int
    label: str
    section_type: str
    content: str
    source_id: int | str | None = None
    source_tag: int | str | None = None
    chords: str | None = None
    source_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SongSection":
        return cls(
            id=str(data["id"]),
            position=int(data.get("position", 0)),
            label=str(data.get("label") or f"Section {int(data.get('position', 0)) + 1}"),
            section_type=str(data.get("section_type") or "other"),
            content=str(data.get("content") or ""),
            source_id=data.get("source_id"),
            source_tag=data.get("source_tag"),
            chords=data.get("chords"),
            source_metadata=dict(data.get("source_metadata") or {}),
        )


@dataclass(frozen=True)
class Song:
    id: str
    title: str
    sections: tuple[SongSection, ...]
    collection_number: int | str | None = None
    attribution: str | None = None
    copyright: str | None = None
    guid: str | None = None
    source_metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def section_count(self) -> int:
        return len(self.sections)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "sections": [section.to_dict() for section in self.sections],
            "collection_number": self.collection_number,
            "attribution": self.attribution,
            "copyright": self.copyright,
            "guid": self.guid,
            "source_metadata": self.source_metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Song":
        return cls(
            id=str(data["id"]),
            title=str(data.get("title") or "Untitled song"),
            sections=tuple(SongSection.from_dict(s) for s in data.get("sections", [])),
            collection_number=data.get("collection_number"),
            attribution=data.get("attribution"),
            copyright=data.get("copyright"),
            guid=data.get("guid"),
            source_metadata=dict(data.get("source_metadata") or {}),
        )


@dataclass(frozen=True)
class Songbook:
    id: str
    title: str
    songs: tuple[Song, ...]
    abbreviation: str = ""
    source_name: str = ""
    source_format: str = "unknown"
    imported_at: str = ""
    source_checksum: str = ""
    guid: str | None = None
    language: str | None = None
    version_date: str | None = None
    is_protected: bool | None = None
    source_metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def song_count(self) -> int:
        return len(self.songs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "id": self.id,
            "title": self.title,
            "abbreviation": self.abbreviation,
            "source_name": self.source_name,
            "source_format": self.source_format,
            "imported_at": self.imported_at,
            "source_checksum": self.source_checksum,
            "guid": self.guid,
            "language": self.language,
            "version_date": self.version_date,
            "is_protected": self.is_protected,
            "songs": [song.to_dict() for song in self.songs],
            "source_metadata": self.source_metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Songbook":
        return cls(
            id=str(data["id"]),
            title=str(data.get("title") or "Untitled songbook"),
            songs=tuple(Song.from_dict(s) for s in data.get("songs", [])),
            abbreviation=str(data.get("abbreviation") or ""),
            source_name=str(data.get("source_name") or ""),
            source_format=str(data.get("source_format") or "unknown"),
            imported_at=str(data.get("imported_at") or ""),
            source_checksum=str(data.get("source_checksum") or ""),
            guid=data.get("guid"),
            language=data.get("language"),
            version_date=data.get("version_date"),
            is_protected=data.get("is_protected"),
            source_metadata=dict(data.get("source_metadata") or {}),
        )
