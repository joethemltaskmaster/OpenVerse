"""Typed content and presentation models for OpenVerse.

New profile fields are optional on deserialization so existing saved drafts
remain readable. Geometry fractions are measured against the 1920x1080
reference canvas; legacy margins remain reference-canvas pixels.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal, Optional

BlockKind = Literal["heading", "paragraph", "stanza", "line_group", "image", "pdf_page", "empty"]
ContentKind = Literal["text", "docx", "doc", "pdf", "image"]
ExtractionMode = Literal["text", "page", "image"]


@dataclass(frozen=True)
class SourceBlock:
    kind: BlockKind
    text: str = ""
    level: int = 0
    line_count: int = 0
    source_index: int = 0
    page_number: Optional[int] = None
    image_path: Optional[str] = None
    source_meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SourceBlock":
        return cls(
            kind=data.get("kind", "paragraph"),
            text=data.get("text", ""),
            level=int(data.get("level", 0)),
            line_count=int(data.get("line_count", 0)),
            source_index=int(data.get("source_index", 0)),
            page_number=data.get("page_number"),
            image_path=data.get("image_path"),
            source_meta=dict(data.get("source_meta") or {}),
        )


@dataclass(frozen=True)
class ContentItem:
    id: str
    title: str
    content_type: str
    text: str
    source_name: str
    checksum: str
    created_at: str
    updated_at: str
    kind: ContentKind = "text"
    extraction_mode: ExtractionMode = "text"
    blocks: tuple[SourceBlock, ...] = ()
    media_path: Optional[str] = None
    media_pages: tuple[str, ...] = ()
    metadata: dict = field(default_factory=dict)

    @property
    def display_title(self) -> str:
        """Library label; keeps duplicate imported hymn titles distinguishable."""
        source = self.metadata.get("videopsalm") if isinstance(self.metadata, dict) else None
        if isinstance(source, dict):
            songbook = source.get("songbook") or {}
            song = source.get("song") or {}
            abbreviation = songbook.get("abbreviation") or "VPC"
            song_number = song.get("source_id")
            order = source.get("song_index")
            if song_number is not None and order is not None:
                return f"{self.title} [{abbreviation} #{song_number} · entry {int(order) + 1}]"
            if song_number is not None:
                return f"{self.title} [{abbreviation} #{song_number}]"
            if order is not None:
                return f"{self.title} [{abbreviation} · entry {int(order) + 1}]"
        return self.title

    def to_dict(self) -> dict:
        return {
            "id": self.id, "title": self.title,
            "content_type": self.content_type, "text": self.text,
            "source_name": self.source_name, "checksum": self.checksum,
            "created_at": self.created_at, "updated_at": self.updated_at,
            "kind": self.kind, "extraction_mode": self.extraction_mode,
            "blocks": [block.to_dict() for block in self.blocks],
            "media_path": self.media_path, "media_pages": list(self.media_pages),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ContentItem":
        return cls(
            id=data["id"], title=data["title"],
            content_type=data.get("content_type", "text"),
            text=data.get("text", ""), source_name=data.get("source_name", ""),
            checksum=data.get("checksum", ""), created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""), kind=data.get("kind", "text"),
            extraction_mode=data.get("extraction_mode", "text"),
            blocks=tuple(SourceBlock.from_dict(b) for b in data.get("blocks", [])),
            media_path=data.get("media_path"),
            media_pages=tuple(data.get("media_pages", [])),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(frozen=True)
class ManualSlide:
    slide_id: str
    title: str
    body: str
    slide_number: int
    total_slides: int
    kind: str = "text"
    image_path: Optional[str] = None
    page_number: Optional[int] = None
    source_block_indices: tuple[int, ...] = ()
    blocks: tuple[SourceBlock, ...] = ()


@dataclass(frozen=True)
class ManualPresentation:
    id: str
    title: str
    content_type: str
    slides: tuple[ManualSlide, ...]
    profile: Optional["PresentationProfile"] = None


@dataclass(frozen=True)
class SlideContent:
    slide_id: str
    body: str
    blocks: tuple[SourceBlock, ...] = ()
    kind: str = "text"
    image_path: Optional[str] = None
    page_number: Optional[int] = None
    source_block_indices: tuple[int, ...] = ()

    def to_dict(self) -> dict:
        return {
            "slide_id": self.slide_id, "body": self.body,
            "blocks": [b.to_dict() for b in self.blocks],
            "kind": self.kind, "image_path": self.image_path,
            "page_number": self.page_number,
            "source_block_indices": list(self.source_block_indices),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SlideContent":
        return cls(
            slide_id=data["slide_id"], body=data.get("body", ""),
            blocks=tuple(SourceBlock.from_dict(b) for b in data.get("blocks", [])),
            kind=data.get("kind", "text"), image_path=data.get("image_path"),
            page_number=data.get("page_number"),
            source_block_indices=tuple(data.get("source_block_indices", [])),
        )


@dataclass(frozen=True)
class PresentationProfile:
    """A named set of visual rules for one hymn/Bible presentation.

    Font sizes and legacy margins are expressed on the 1920x1080 reference
    canvas. The renderer scales them proportionally for other output sizes.
    """
    name: str
    font_family: str = "Georgia"
    base_point_size: int = 48
    weight: int = 400
    alignment: str = "center"                 # left, center, right
    vertical_alignment: str = "middle"       # top, middle, bottom
    line_leading: float = 1.0                 # normal leading by default
    paragraph_spacing: int = 12
    stanza_spacing: int = 24
    margin_top: int = 64
    margin_bottom: int = 64
    margin_left: int = 100
    margin_right: int = 100
    background_color: str = "#0b0d10"
    background_image: Optional[str] = None
    background_fit: str = "cover"             # cover, contain, stretch
    background_overlay_opacity: int = 20      # black overlay, 0-100
    foreground_color: str = "#f4f1ea"
    accent_color: str = "#d8c48a"
    image_fit: str = "contain"

    # Rendering/fitting policy.
    word_wrap: bool = True
    auto_font_reduction: bool = True
    min_font_point_size: int = 22
    break_long_words: bool = False

    # Body region on the reference canvas, as fractions of width/height.
    # Keeping the defaults at the full canvas preserves old margin behaviour.
    body_x_fraction: float = 0.0
    body_y_fraction: float = 0.03
    body_width_fraction: float = 1.0
    body_height_fraction: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "PresentationProfile":
        allowed = cls.__dataclass_fields__
        values = {key: data[key] for key in allowed if key in data}
        # Normalise legacy/invalid values rather than failing to load a draft.
        values.setdefault("line_leading", 1.0)
        return cls(**values)


@dataclass
class DraftPresentation:
    id: str
    content_id: str
    title: str
    slides: list[SlideContent]
    profile: PresentationProfile
    source_blocks: tuple[SourceBlock, ...] = ()
    revision: int = 0
    approved_revision: Optional[int] = None
    approved_at: Optional[str] = None
    modified_at: Optional[str] = None
    extraction_mode: str = "text"

    @property
    def approved(self) -> bool:
        return self.approved_revision is not None and self.approved_revision == self.revision

    def to_dict(self) -> dict:
        return {
            "id": self.id, "content_id": self.content_id, "title": self.title,
            "slides": [s.to_dict() for s in self.slides],
            "profile": self.profile.to_dict(),
            "source_blocks": [b.to_dict() for b in self.source_blocks],
            "revision": self.revision, "approved_revision": self.approved_revision,
            "approved_at": self.approved_at, "modified_at": self.modified_at,
            "extraction_mode": self.extraction_mode,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DraftPresentation":
        return cls(
            id=data["id"], content_id=data["content_id"], title=data["title"],
            slides=[SlideContent.from_dict(s) for s in data.get("slides", [])],
            profile=PresentationProfile.from_dict(data.get("profile", {"name": "Default"})),
            source_blocks=tuple(SourceBlock.from_dict(b) for b in data.get("source_blocks", [])),
            revision=int(data.get("revision", 0)),
            approved_revision=data.get("approved_revision"),
            approved_at=data.get("approved_at"), modified_at=data.get("modified_at"),
            extraction_mode=data.get("extraction_mode", "text"),
        )
