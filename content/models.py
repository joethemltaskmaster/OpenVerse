from dataclasses import dataclass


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


@dataclass(frozen=True)
class ManualSlide:
    slide_id: str
    title: str
    body: str
    slide_number: int
    total_slides: int


@dataclass(frozen=True)
class ManualPresentation:
    id: str
    title: str
    content_type: str
    slides: tuple[ManualSlide, ...]