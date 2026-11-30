"""Extract content and structural blocks from supported file formats.

Supported: TXT, DOCX, DOC (via LibreOffice), PDF (text or page mode),
JPG/JPEG, PNG.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from .analysis import split_preserving_stanzas
from .models import ContentItem, SourceBlock

log = logging.getLogger(__name__)

SUPPORTED_TEXT = {".txt"}
SUPPORTED_DOCX = {".docx"}
SUPPORTED_DOC = {".doc"}
SUPPORTED_PDF = {".pdf"}
SUPPORTED_IMAGES = {".jpg", ".jpeg", ".png"}
MAX_FILE_BYTES = 50 * 1024 * 1024


def _extract_txt(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _extract_docx_blocks(path: Path) -> list[SourceBlock]:
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError(
            "DOCX import requires python-docx. Install with: "
            "python -m pip install python-docx"
        ) from exc
    document = Document(str(path))
    blocks: list[SourceBlock] = []
    for i, paragraph in enumerate(document.paragraphs):
        text = paragraph.text.strip()
        if not text:
            continue
        style = (paragraph.style.name if paragraph.style else "").lower()
        if style.startswith("heading"):
            level = 1
            for c in style:
                if c.isdigit():
                    level = int(c)
                    break
            blocks.append(SourceBlock(
                kind="heading", text=text, level=level,
                line_count=1, source_index=i,
            ))
        else:
            line_count = max(1, text.count("\n") + 1)
            blocks.append(SourceBlock(
                kind="paragraph", text=text,
                line_count=line_count, source_index=i,
            ))
    return blocks


def _convert_doc_via_libreoffice(path: Path) -> Path:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError(
            "DOC import requires LibreOffice. Install LibreOffice or "
            "convert the file to DOCX first."
        )
    tmp_dir = Path(tempfile.mkdtemp(prefix="openverse_doc_"))
    subprocess.run(
        [soffice, "--headless", "--convert-to", "docx",
         "--outdir", str(tmp_dir), str(path)],
        check=True, capture_output=True, timeout=60,
    )
    converted = tmp_dir / (path.stem + ".docx")
    if not converted.exists():
        raise RuntimeError("LibreOffice conversion failed.")
    return converted


def _extract_pdf_text_blocks(path: Path) -> tuple[list[SourceBlock], list[str]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "PDF import requires pypdf. Install with: "
            "python -m pip install pypdf"
        ) from exc
    reader = PdfReader(str(path))
    blocks: list[SourceBlock] = []
    page_texts: list[str] = []
    any_text = False
    for page_idx, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        page_texts.append(text)
        if text:
            any_text = True
            blocks.append(SourceBlock(
                kind="paragraph", text=text, line_count=text.count("\n") + 1,
                source_index=len(blocks), page_number=page_idx + 1,
            ))
    if not any_text:
        raise RuntimeError(
            "This PDF appears to be scanned or image-only. Text extraction "
            "requires OCR. Use original-page presentation mode instead, or "
            "OCR the PDF externally (e.g. with OCRmyPDF) before importing."
        )
    return blocks, page_texts


def _render_pdf_pages(path: Path) -> list[str]:
    try:
        import fitz  # pymupdf
    except ImportError as exc:
        raise RuntimeError(
            "Original-page PDF presentation requires pymupdf. Install with: "
            "python -m pip install pymupdf"
        ) from exc
    out_dir = Path(tempfile.mkdtemp(prefix="openverse_pdf_"))
    doc = fitz.open(str(path))
    rendered = []
    for page_idx in range(doc.page_count):
        pix = doc.load_page(page_idx).get_pixmap(dpi=150)
        target = out_dir / f"page_{page_idx + 1}.png"
        pix.save(str(target))
        rendered.append(str(target))
    return rendered


def _build_text_item(path: Path, kind: str,
                     blocks: list[SourceBlock]) -> ContentItem:
    text = "\n\n".join(b.text for b in blocks)
    now = datetime.now(timezone.utc).isoformat()
    return ContentItem(
        id=uuid4().hex, title=path.stem, content_type=path.suffix.lower().lstrip("."),
        text=text, source_name=path.name,
        checksum=sha256(text.encode("utf-8")).hexdigest(),
        created_at=now, updated_at=now, kind=kind,
        extraction_mode="text",
        blocks=tuple(blocks),
    )


def import_content_file(file_path: str,
                        *,
                        pdf_mode: str = "text") -> ContentItem:
    """Import a file. ``pdf_mode`` is ``"text"`` or ``"page"`` for PDFs."""
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File does not exist: {path}")
    size = path.stat().st_size
    if size == 0:
        raise ValueError("File is empty.")
    if size > MAX_FILE_BYTES:
        raise ValueError(f"File exceeds {MAX_FILE_BYTES // (1024*1024)} MB limit.")

    suffix = path.suffix.lower()

    if suffix in SUPPORTED_TEXT:
        text = _extract_txt(path)
        if not text.strip():
            raise ValueError("No text found in file.")
        return _build_text_item(path, "text", split_preserving_stanzas(text))

    if suffix in SUPPORTED_DOCX:
        blocks = _extract_docx_blocks(path)
        if not blocks:
            raise ValueError("No text found in DOCX file.")
        return _build_text_item(path, "docx", blocks)

    if suffix in SUPPORTED_DOC:
        converted = _convert_doc_via_libreoffice(path)
        blocks = _extract_docx_blocks(converted)
        return _build_text_item(path, "doc", blocks)

    if suffix in SUPPORTED_PDF:
        if pdf_mode == "page":
            pages = _render_pdf_pages(path)
            if not pages:
                raise RuntimeError("PDF has no pages.")
            blocks = [
                SourceBlock(kind="pdf_page", page_number=i + 1,
                            image_path=p, source_index=i)
                for i, p in enumerate(pages)
            ]
            now = datetime.now(timezone.utc).isoformat()
            return ContentItem(
                id=uuid4().hex, title=path.stem, content_type="pdf",
                text="", source_name=path.name,
                checksum=sha256(path.read_bytes()).hexdigest(),
                created_at=now, updated_at=now, kind="pdf",
                extraction_mode="page", blocks=tuple(blocks),
                media_path=str(path), media_pages=tuple(pages),
            )
        blocks, _ = _extract_pdf_text_blocks(path)
        item = _build_text_item(path, "pdf", blocks)
        return ContentItem(**{**item.to_dict(), "blocks": item.blocks,
                              "extraction_mode": "text", "kind": "pdf"})

    if suffix in SUPPORTED_IMAGES:
        from PIL import Image
        try:
            with Image.open(str(path)) as im:
                im.verify()
        except Exception as exc:
            raise ValueError(f"Corrupted image: {exc}") from exc
        now = datetime.now(timezone.utc).isoformat()
        block = SourceBlock(kind="image", image_path=str(path),
                            source_index=0, source_meta={"format": suffix})
        return ContentItem(
            id=uuid4().hex, title=path.stem,
            content_type=suffix.lstrip("."), text="",
            source_name=path.name,
            checksum=sha256(path.read_bytes()).hexdigest(),
            created_at=now, updated_at=now, kind="image",
            extraction_mode="image", blocks=(block,),
            media_path=str(path),
        )

    raise ValueError(f"Unsupported file type: {suffix or 'no extension'}.")