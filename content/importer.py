"""Extract content and structural blocks from supported file formats.

Supported: TXT, DOCX, DOC (via LibreOffice), PDF (text or page mode),
JPG/JPEG, PNG, and VideoPsalm VPC songbooks (Windows + VideoPsalm install).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from .analysis import split_preserving_stanzas
from .models import ContentItem, SourceBlock
from .songbook_models import Songbook, Song, SongSection

log = logging.getLogger(__name__)

SUPPORTED_TEXT = {".txt"}
SUPPORTED_DOCX = {".docx"}
SUPPORTED_DOC = {".doc"}
SUPPORTED_PDF = {".pdf"}
SUPPORTED_IMAGES = {".jpg", ".jpeg", ".png"}
SUPPORTED_VIDEOPSALM = {".vpc"}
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



def _find_videopsalm_executable() -> Path:
    """Locate the installed VideoPsalm executable used by its own VPC reader.

    The first release of this importer delegates VPC decoding to VideoPsalm's
    public FromFile<T>() implementation. This keeps the legacy password and
    Ionic.Zip AES handling exact without reimplementing those algorithms.
    """
    candidates: list[Path] = []
    configured = os.environ.get("VIDEOPSALM_EXE")
    if configured:
        candidates.append(Path(configured).expanduser())

    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    candidates.extend([
        Path(program_files_x86) / "VideoPsalm" / "VideoPsalm.exe",
        Path(program_files) / "VideoPsalm" / "VideoPsalm.exe",
    ])
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()

    raise RuntimeError(
        "VideoPsalm could not be found. Install VideoPsalm, or set the "
        "VIDEOPSALM_EXE environment variable to the full path of VideoPsalm.exe."
    )


def _load_videopsalm_songbook(path: Path) -> dict:
    """Use VideoPsalm's own generic FromFile<SongBook>() to read a .vpc file."""
    if os.name != "nt":
        raise RuntimeError(
            "Direct .vpc import currently requires Windows with VideoPsalm installed. "
            "The source JSON mapper is platform-independent, but archive decoding "
            "uses VideoPsalm's installed .NET reader."
        )

    powershell = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        raise RuntimeError("PowerShell was not found. Windows PowerShell is required for .vpc import.")

    video_psalm_exe = _find_videopsalm_executable()
    bridge = Path(__file__).with_name("videopsalm_bridge.ps1")
    if not bridge.is_file():
        raise RuntimeError(f"VideoPsalm import helper is missing: {bridge}")

    with tempfile.TemporaryDirectory(prefix="openverse_vpc_") as temp_dir:
        output_json = Path(temp_dir) / "songbook.json"
        command = [
            powershell, "-NoLogo", "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-File", str(bridge),
            "-VideoPsalmExe", str(video_psalm_exe),
            "-InputVpc", str(path),
            "-OutputJson", str(output_json),
        ]
        try:
            completed = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=180, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("VideoPsalm did not finish reading the .vpc file within 180 seconds.") from exc

        if completed.returncode != 0:
            details = (completed.stderr or completed.stdout or "No diagnostic output.").strip()
            raise RuntimeError(f"VideoPsalm could not read this .vpc file: {details[-4000:]}")
        if not output_json.is_file():
            details = (completed.stdout or completed.stderr or "No diagnostic output.").strip()
            raise RuntimeError(f"VideoPsalm did not produce songbook data. {details[-2000:]}")

        try:
            return json.loads(output_json.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"VideoPsalm returned invalid songbook JSON: {exc}") from exc


def _videopsalm_songbook_to_items(data: dict, source_path: Path) -> list[ContentItem]:
    """Map a decoded VideoPsalm SongBook into one existing library item per song.

    Song/section source identifiers and order are retained in metadata. In
    particular, repeated section tags and duplicate song titles are not merged.
    """
    if not isinstance(data, dict):
        raise ValueError("The decoded VideoPsalm songbook root must be an object.")
    songs = data.get("Songs")
    if not isinstance(songs, list) or not songs:
        raise ValueError("The VideoPsalm songbook contains no Songs array or the array is empty.")

    book_meta = {
        "title": str(data.get("Text") or source_path.stem),
        "abbreviation": data.get("Abbreviation"),
        "guid": data.get("Guid"),
        "version_date": data.get("VersionDate"),
        "language": data.get("Language"),
        "is_protected": data.get("IsProtected"),
        "source_filename": source_path.name,
    }
    book_identity = str(book_meta.get("guid") or (
        f"{book_meta.get('abbreviation') or ''}:{book_meta['title']}:{source_path.name}"
    ))
    now = datetime.now(timezone.utc)
    imported: list[ContentItem] = []

    for song_index, song in enumerate(songs):
        if not isinstance(song, dict):
            raise ValueError(f"VideoPsalm song at position {song_index + 1} is not an object.")
        title = str(song.get("Text") or "").strip()
        if not title:
            title = f"Untitled song {song.get('ID', song_index + 1)}"
        sections = song.get("Verses") or []
        if not isinstance(sections, list):
            raise ValueError(f"The Verses field for '{title}' is not an array.")

        blocks: list[SourceBlock] = []
        for section_index, section in enumerate(sections):
            if not isinstance(section, dict):
                raise ValueError(
                    f"Section {section_index + 1} in '{title}' is not an object."
                )
            section_text = section.get("Text")
            if section_text is None:
                section_text = ""
            if not isinstance(section_text, str):
                section_text = str(section_text)
            if not section_text.strip():
                # Keep the original position in source_meta; avoid generating
                # an empty presentation slide for a blank source section.
                continue

            section_source = {key: section[key] for key in ("ID", "Tag") if key in section}
            blocks.append(SourceBlock(
                kind="stanza",
                text=section_text,
                line_count=max(1, section_text.count("\n") + 1),
                source_index=section_index,
                source_meta={
                    "source_format": "videopsalm_vpc",
                    "source_section_index": section_index,
                    "videopsalm_section": section_source,
                },
            ))

        if not blocks:
            raise ValueError(
                f"Song '{title}' has no non-empty verse/section text; import was stopped "
                "to avoid silently dropping a song."
            )

        song_guid = song.get("Guid")
        song_source_id = song.get("ID")
        identity_suffix = (
            f"guid:{song_guid}" if song_guid
            else f"id:{song_source_id}:index:{song_index}"
        )
        item_id = uuid5(
            NAMESPACE_URL,
            f"openverse:videopsalm:{book_identity}:{identity_suffix}",
        ).hex
        song_meta = {
            "source_id": song_source_id,
            "guid": song_guid,
            "attribution": song.get("Key"),
            "copyright": song.get("Copyright"),
        }
        metadata = {
            "source_format": "videopsalm_vpc",
            "videopsalm": {
                "songbook": book_meta,
                "song": song_meta,
                "song_index": song_index,
            },
        }
        text = "\n\n".join(block.text for block in blocks)
        checksum_payload = json.dumps(song, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        timestamp = (now + timedelta(microseconds=song_index)).isoformat()
        imported.append(ContentItem(
            id=item_id,
            title=title,
            content_type="vpc",
            text=text,
            source_name=source_path.name,
            checksum=sha256(checksum_payload.encode("utf-8")).hexdigest(),
            created_at=timestamp,
            updated_at=timestamp,
            kind="text",
            extraction_mode="text",
            blocks=tuple(blocks),
            metadata=metadata,
        ))

    return imported



def _vpc_section_classification(section: dict, position: int, chorus_counts: dict) -> tuple[str, str]:
    """Return a readable label/type while retaining original VideoPsalm tags.

    The inspected VPC sample consistently uses Tag=1 for refrain/chorus
    sections. Other tags remain generic rather than being guessed.
    """
    tag = section.get("Tag")
    source_id = section.get("ID")
    if tag == 1 or str(tag) == "1":
        chorus_counts[1] = chorus_counts.get(1, 0) + 1
        occurrence = chorus_counts[1]
        label = "Chorus" if occurrence == 1 else f"Chorus (repeat {occurrence})"
        return label, "chorus"
    if tag is not None:
        return f"Tagged section {tag}", "tagged"
    if source_id not in (None, "", 0, "0"):
        return f"Verse {source_id}", "verse"
    return f"Verse {position + 1}", "verse"


def _videopsalm_songbook_to_model(data: dict, source_path: Path) -> Songbook:
    """Convert decoded VideoPsalm data into one hierarchical Songbook model."""
    if not isinstance(data, dict):
        raise ValueError("The decoded VideoPsalm songbook root must be an object.")
    source_songs = data.get("Songs")
    if not isinstance(source_songs, list) or not source_songs:
        raise ValueError("The VideoPsalm songbook contains no Songs array or the array is empty.")

    now = datetime.now(timezone.utc).isoformat()
    try:
        source_checksum = sha256(source_path.read_bytes()).hexdigest()
    except OSError:
        source_checksum = ""
    book_guid = data.get("Guid")
    book_identity = str(book_guid or source_checksum or f"{data.get('Abbreviation', '')}:{source_path.name}")
    book_id = uuid5(NAMESPACE_URL, f"openverse:songbook:videopsalm:{book_identity}").hex

    songs: list[Song] = []
    for song_index, source_song in enumerate(source_songs):
        if not isinstance(source_song, dict):
            raise ValueError(f"VideoPsalm song at position {song_index + 1} is not an object.")
        title = str(source_song.get("Text") or "").strip()
        if not title:
            title = f"Untitled song {source_song.get('ID', song_index + 1)}"

        song_guid = source_song.get("Guid")
        source_song_id = source_song.get("ID")
        song_identity = str(song_guid or f"{source_song_id!r}:{song_index}")
        song_id = uuid5(NAMESPACE_URL, f"openverse:song:{book_id}:{song_identity}").hex
        raw_sections = source_song.get("Verses") or []
        if not isinstance(raw_sections, list):
            raise ValueError(f"The Verses field for '{title}' is not an array.")

        sections: list[SongSection] = []
        chorus_counts: dict = {}
        for section_index, raw_section in enumerate(raw_sections):
            if not isinstance(raw_section, dict):
                raise ValueError(f"Section {section_index + 1} in '{title}' is not an object.")
            content = raw_section.get("Text")
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)
            # Empty source sections are preserved as structured data. The
            # slide builder omits blank slides, but the library retains them.
            label, section_type = _vpc_section_classification(raw_section, section_index, chorus_counts)
            section_identity = f"{song_id}:section:{section_index}:{raw_section.get('ID')}:{raw_section.get('Tag')}"
            section_id = uuid5(NAMESPACE_URL, section_identity).hex
            chords_value = raw_section.get("Chords", raw_section.get("ChordText"))
            sections.append(SongSection(
                id=section_id,
                position=section_index,
                label=label,
                section_type=section_type,
                content=content,
                source_id=raw_section.get("ID"),
                source_tag=raw_section.get("Tag"),
                chords=str(chords_value) if chords_value is not None else None,
                source_metadata={
                    "source_format": "videopsalm_vpc",
                    "source_section_index": section_index,
                    "raw_section": raw_section,
                },
            ))

        if not sections:
            raise ValueError(f"Song '{title}' has no section records.")
        songs.append(Song(
            id=song_id,
            title=title,
            sections=tuple(sections),
            collection_number=source_song_id,
            attribution=source_song.get("Key"),
            copyright=source_song.get("Copyright"),
            guid=str(song_guid) if song_guid else None,
            source_metadata={
                "source_index": song_index,
                "style": source_song.get("Style"),
                "raw_fields": {
                    key: value for key, value in source_song.items()
                    if key not in {"ID", "Text", "Key", "Copyright", "Guid", "Verses", "Style"}
                },
            },
        ))

    return Songbook(
        id=book_id,
        title=str(data.get("Text") or source_path.stem),
        songs=tuple(songs),
        abbreviation=str(data.get("Abbreviation") or ""),
        source_name=source_path.name,
        source_format="videopsalm_vpc",
        imported_at=now,
        source_checksum=source_checksum,
        guid=str(book_guid) if book_guid else None,
        language=data.get("Language"),
        version_date=data.get("VersionDate"),
        is_protected=bool(data.get("IsProtected")) if data.get("IsProtected") is not None else None,
        source_metadata={
            "raw_fields": {
                key: value for key, value in data.items()
                if key not in {"Songs", "Text", "Abbreviation", "Guid", "VersionDate", "Language", "IsProtected"}
            }
        },
    )


def import_videopsalm_vpc(file_path: str) -> Songbook:
    """Import a native VideoPsalm .vpc songbook as individual OpenVerse songs."""
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File does not exist: {path}")
    size = path.stat().st_size
    if size == 0:
        raise ValueError("VPC file is empty.")
    if size > MAX_FILE_BYTES:
        raise ValueError(f"File exceeds {MAX_FILE_BYTES // (1024*1024)} MB limit.")
    if path.suffix.lower() not in SUPPORTED_VIDEOPSALM:
        raise ValueError("VideoPsalm import expects a .vpc file.")
    data = _load_videopsalm_songbook(path)
    return _videopsalm_songbook_to_model(data, path)

def import_content_file(file_path: str,
                        *,
                        pdf_mode: str = "text") -> ContentItem | Songbook:
    """Import a file; a VideoPsalm .vpc returns one hierarchical Songbook.

    ``pdf_mode`` is ``"text"`` or ``"page"`` for PDFs.
    """
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File does not exist: {path}")
    size = path.stat().st_size
    if size == 0:
        raise ValueError("File is empty.")
    if size > MAX_FILE_BYTES:
        raise ValueError(f"File exceeds {MAX_FILE_BYTES // (1024*1024)} MB limit.")

    suffix = path.suffix.lower()

    if suffix in SUPPORTED_VIDEOPSALM:
        data = _load_videopsalm_songbook(path)
        return _videopsalm_songbook_to_model(data, path)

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