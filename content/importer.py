"""Extract text from supported presentation source files."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from .models import ContentItem


def _extract_text(path: Path) -> str:
    suffix = path.suffix.lower()

    if suffix == ".txt":
        return path.read_text(encoding="utf-8-sig")

    if suffix == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise RuntimeError(
                "DOCX import requires python-docx. Install it with: "
                "python -m pip install python-docx"
            ) from exc
        document = Document(str(path))
        return "\n\n".join(
            paragraph.text.strip()
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        )

    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError(
                "PDF import requires pypdf. Install it with: "
                "python -m pip install pypdf"
            ) from exc
        reader = PdfReader(str(path))
        return "\n\n".join(
            (page.extract_text() or "").strip()
            for page in reader.pages
            if (page.extract_text() or "").strip()
        )

    raise ValueError(
        f"Unsupported file type: {suffix or 'no extension'}. "
        "Choose TXT, DOCX, or PDF."
    )


def import_content_file(file_path: str) -> ContentItem:
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File does not exist: {path}")

    raw_text = _extract_text(path)
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError(
            "No extractable text was found. Scanned/image-only PDFs "
            "need OCR before they can be imported."
        )

    now = datetime.now(timezone.utc).isoformat()
    return ContentItem(
        id=uuid4().hex,
        title=path.stem,
        content_type=path.suffix.lower().lstrip("."),
        text=text,
        source_name=path.name,
        checksum=sha256(text.encode("utf-8")).hexdigest(),
        created_at=now,
        updated_at=now,
    )
