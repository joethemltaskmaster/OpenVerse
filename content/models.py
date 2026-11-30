"""Content models: sources, blocks, slides, drafts, profiles."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional


BlockKind = Literal[
    "heading", "paragraph", "stanza", "line_group",
    "image", "pdf_page", "empty",
]
ContentKind = Literal["text", "docx", "doc", "pdf", "image"]
ExtractionMode = Literal["text", "page", "image"]


@dataclass(frozen=True)
class SourceBlock:
    """A single structural block recovered from a source document.

    ``source_index`` is the ordinal position of this block in the source,
    so any generated slide can be traced back to its origin.
    """
    kind: BlockKind
    text: str = ""
    level: int = 0                       # heading level (1..6), else 0
    line_count: int = 0                  # number of source lines (stanzas)
    source_index: int = 0
    page_number: Optional[int] = None    # for pdf_page blocks
    image_path: Optional[str] = None     # for image blocks
    source_meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind, "text": self.text, "level": self.level,
            "line_count": self.line_count, "source_index": self.source_index,
            "page_number": self.page_number, "image_path": self.image_path,
            "source_meta": dict(self.source_meta),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "SourceBlock":
        return cls(
            kind=d["kind"], text=d.get("text", ""), level=d.get("level", 0),
            line_count=d.get("line_count", 0),
            source_index=d.get("source_index", 0),
            page_number=d.get("page_number"),
            image_path=d.get("image_path"),
            source_meta=dict(d.get("source_meta") or {}),
        )


@dataclass(frozen=True)
class ContentItem:
    """An imported source file plus the structured blocks recovered from it."""
    id: str
    title: str
    content_type: str                    # "txt", "docx", "pdf", "png", ...
    text: str                            # canonical flattened text (kept for compat)
    source_name: str
    checksum: str
    created_at: str
    updated_at: str
    kind: ContentKind = "text"
    extraction_mode: ExtractionMode = "text"
    blocks: tuple = ()                   # tuple[SourceBlock, ...]
    media_path: Optional[str] = None     # image path or original PDF path
    media_pages: tuple = ()              # tuple[str, ...] rendered page PNG paths

    def to_dict(self) -> dict:
        return {
            "id": self.id, "title": self.title,
            "content_type": self.content_type, "text": self.text,
            "source_name": self.source_name, "checksum": self.checksum,
            "created_at": self.created_at, "updated_at": self.updated_at,
            "kind": self.kind, "extraction_mode": self.extraction_mode,
            "blocks": [b.to_dict() for b in self.blocks],
            "media_path": self.media_path,
            "media_pages": list(self.media_pages),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ContentItem":
        return cls(
            id=d["id"], title=d["title"], content_type=d["content_type"],
            text=d.get("text", ""), source_name=d.get("source_name", ""),
            checksum=d.get("checksum", ""),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
            kind=d.get("kind", "text"),
            extraction_mode=d.get("extraction_mode", "text"),
            blocks=tuple(SourceBlock.from_dict(b) for b in d.get("blocks", [])),
            media_path=d.get("media_path"),
            media_pages=tuple(d.get("media_pages", [])),
        )


@dataclass(frozen=True)
class ManualSlide:
    """One slide ready for audience rendering."""
    slide_id: str
    title: str
    body: str                                   # rendered text (empty for image/pdf_page)
    slide_number: int
    total_slides: int
    kind: str = "text"                          # "text" | "image" | "pdf_page"
    image_path: Optional[str] = None
    page_number: Optional[int] = None
    source_block_indices: tuple = ()            # traceability


@dataclass(frozen=True)
class ManualPresentation:
    id: str
    title: str
    content_type: str
    slides: tuple


@dataclass(frozen=True)
class SlideContent:
    """Mutable-logical unit; individual instances are frozen but lists are
    rebuilt by the session/builder to keep mutation explicit."""
    slide_id: str
    body: str
    blocks: tuple = ()                # tuple[SourceBlock, ...]
    kind: str = "text"
    image_path: Optional[str] = None
    page_number: Optional[int] = None
    source_block_indices: tuple = ()

    def to_dict(self) -> dict:
        return {
            "slide_id": self.slide_id, "body": self.body,
            "blocks": [b.to_dict() for b in self.blocks],
            "kind": self.kind, "image_path": self.image_path,
            "page_number": self.page_number,
            "source_block_indices": list(self.source_block_indices),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "SlideContent":
        return cls(
            slide_id=d["slide_id"], body=d.get("body", ""),
            blocks=tuple(SourceBlock.from_dict(b) for b in d.get("blocks", [])),
            kind=d.get("kind", "text"),
            image_path=d.get("image_path"),
            page_number=d.get("page_number"),
            source_block_indices=tuple(d.get("source_block_indices", [])),
        )


@dataclass(frozen=True)
class PresentationProfile:
    """Reusable typography/layout preset. Frozen; use ``replace`` to edit."""
    name: str
    font_family: str = "Georgia"
    base_point_size: int = 48
    weight: int = 400
    alignment: str = "center"           # center | left | right
    line_leading: float = 1.35
    paragraph_spacing: int = 12
    stanza_spacing: int = 24
    margin_top: int = 80
    margin_bottom: int = 80
    margin_left: int = 80
    margin_right: int = 80
    background_color: str = "#0b0d10"
    foreground_color: str = "#f4f1ea"
    accent_color: str = "#d8c48a"
    image_fit: str = "contain"          # contain | cover

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}

    @classmethod
    def from_dict(cls, d: dict) -> "PresentationProfile":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


@dataclass
class DraftPresentation:
    """Operator-editable draft derived from a ContentItem."""
    id: str
    content_id: str
    title: str
    slides: list                              # list[SlideContent]
    profile: PresentationProfile
    source_blocks: tuple = ()                 # tuple[SourceBlock, ...]
    approved: bool = False
    approved_at: Optional[str] = None
    modified_at: Optional[str] = None
    extraction_mode: str = "text"

    def to_dict(self) -> dict:
        return {
            "id": self.id, "content_id": self.content_id,
            "title": self.title,
            "slides": [s.to_dict() for s in self.slides],
            "profile": self.profile.to_dict(),
            "source_blocks": [b.to_dict() for b in self.source_blocks],
            "approved": self.approved,
            "approved_at": self.approved_at,
            "modified_at": self.modified_at,
            "extraction_mode": self.extraction_mode,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "DraftPresentation":
        return cls(
            id=d["id"], content_id=d["content_id"], title=d["title"],
            slides=[SlideContent.from_dict(s) for s in d.get("slides", [])],
            profile=PresentationProfile.from_dict(d["profile"]),
            source_blocks=tuple(SourceBlock.from_dict(b)
                                for b in d.get("source_blocks", [])),
            approved=d.get("approved", False),
            approved_at=d.get("approved_at"),
            modified_at=d.get("modified_at"),
            extraction_mode=d.get("extraction_mode", "text"),
        )