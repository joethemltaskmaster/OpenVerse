"""Content models: sources, blocks, slides, drafts, profiles."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional


BlockKind = Literal["heading", "paragraph", "stanza", "line_group",
                    "image", "pdf_page", "empty"]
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
    blocks: tuple = ()
    media_path: Optional[str] = None
    media_pages: tuple = ()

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
    """A slide ready for audience rendering.

    ``blocks`` is preserved from the source ``SlideContent`` so the renderer
    can distinguish stanzas from paragraphs (rather than guessing from
    punctuation).
    """
    slide_id: str
    title: str
    body: str
    slide_number: int
    total_slides: int
    kind: str = "text"
    image_path: Optional[str] = None
    page_number: Optional[int] = None
    source_block_indices: tuple = ()
    blocks: tuple = ()


@dataclass(frozen=True)
class ManualPresentation:
    id: str
    title: str
    content_type: str
    slides: tuple


@dataclass(frozen=True)
class SlideContent:
    slide_id: str
    body: str
    blocks: tuple = ()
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
    name: str
    font_family: str = "Georgia"
    base_point_size: int = 48
    weight: int = 400
    alignment: str = "center"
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
    image_fit: str = "contain"

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}

    @classmethod
    def from_dict(cls, d: dict) -> "PresentationProfile":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


@dataclass
class DraftPresentation:
    """Operator-editable draft.

    Approval is revision-bound: ``approved`` is True only while
    ``approved_revision == revision``. Any structural or textual edit
    increments ``revision`` and invalidates approval.
    """
    id: str
    content_id: str
    title: str
    slides: list
    profile: PresentationProfile
    source_blocks: tuple = ()
    revision: int = 0
    approved_revision: Optional[int] = None
    approved_at: Optional[str] = None
    modified_at: Optional[str] = None
    extraction_mode: str = "text"

    @property
    def approved(self) -> bool:
        return (self.approved_revision is not None
                and self.approved_revision == self.revision)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "content_id": self.content_id,
            "title": self.title,
            "slides": [s.to_dict() for s in self.slides],
            "profile": self.profile.to_dict(),
            "source_blocks": [b.to_dict() for b in self.source_blocks],
            "revision": self.revision,
            "approved_revision": self.approved_revision,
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
            revision=d.get("revision", 0),
            approved_revision=d.get("approved_revision"),
            approved_at=d.get("approved_at"),
            modified_at=d.get("modified_at"),
            extraction_mode=d.get("extraction_mode", "text"),
        )