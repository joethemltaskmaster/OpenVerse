"""Upload validation policy for Draft Review."""
from pathlib import Path

ALLOWED_DRAFT_UPLOADS = frozenset({".txt", ".vpc", ".docx", ".doc", ".pdf"})


class UnsupportedUploadError(ValueError):
    pass


def validate_draft_upload(path: str | Path) -> str:
    """Returns normalized lowercase extension or raises UnsupportedUploadError."""
    p = Path(str(path))
    if p.is_dir():
        raise UnsupportedUploadError("Directories cannot be imported.")

    suffix = p.suffix.lower()
    if not suffix:
        raise UnsupportedUploadError("File has no extension.")

    if suffix not in ALLOWED_DRAFT_UPLOADS:
        raise UnsupportedUploadError("Only TXT, VPC, DOCX, DOC and PDF files are accepted.")

    return suffix