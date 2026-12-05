import pytest
from content.upload_policy import validate_draft_upload, UnsupportedUploadError


@pytest.mark.parametrize("path,expected", [
    ("song.txt", ".txt"), ("song.TXT", ".txt"), ("song.Pdf", ".pdf"),
    ("song.vpc", ".vpc"), ("song.docx", ".docx"), ("song.doc", ".doc"),
])
def test_allowed_extensions(path, expected):
    assert validate_draft_upload(path) == expected


@pytest.mark.parametrize("path", [
    "image.jpg", "image.jpeg", "image.png", "script.exe", "archive.zip",
    "song.docm", "song.txt.exe", "noextension", "trailingdot.", ""
])
def test_rejected_extensions(path):
    with pytest.raises(UnsupportedUploadError) as exc:
        validate_draft_upload(path)
    assert str(exc.value) in (
        "Only TXT, VPC, DOCX, DOC and PDF files are accepted.",
        "File has no extension."
    )


def test_main_import_guard(monkeypatch, tmp_path):
    import main
    calls = []

    class MockWorker:
        def __init__(self, *args, **kwargs):
            calls.append(1)

    monkeypatch.setattr(main, "_ImportWorker", MockWorker)
    monkeypatch.setattr(main, "_ImportUiHandler", lambda *a, **k: None)
    monkeypatch.setattr(main, "QThread", lambda *a, **k: None)

    # Needs operator and library mocks, but we only need to prove the worker
    # is never constructed for a rejected path.
    try:
        main.start_import_job("bad.jpg", "text", library=None, operator=None, import_jobs={})
    except Exception:
        pass  # Ignore UI errors from None operator
    assert not calls, "Worker was constructed for a rejected file"