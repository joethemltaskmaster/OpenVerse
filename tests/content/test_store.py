from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from content.models import ContentItem, DraftPresentation, SourceBlock
from content.builder import build_draft
from content.session import DraftEditor
from content.store import ContentLibrary


def _item():
    now = datetime.now(timezone.utc).isoformat()
    blocks = (SourceBlock(kind="stanza", text="L1\nL2", line_count=2,
                          source_index=0),)
    return ContentItem(id=uuid4().hex, title="H", content_type="txt",
                       text="L1\nL2", source_name="h.txt", checksum="c",
                       created_at=now, updated_at=now, kind="text",
                       extraction_mode="text", blocks=blocks)


def test_draft_survives_restart(tmp_path: Path):
    lib1 = ContentLibrary(tmp_path)
    item = _item()
    lib1.save(item)
    draft = build_draft(item)
    ed = DraftEditor(draft)
    ed.split(0) if len(draft.slides) else None
    ed.approve()
    lib1.save_draft(ed.draft)

    lib2 = ContentLibrary(tmp_path)
    restored = lib2.load_draft(item.id)
    assert restored is not None
    assert restored.approved
    assert restored.title == "H"
    assert len(restored.slides) == len(ed.draft.slides)


def test_delete_removes_both(tmp_path: Path):
    lib = ContentLibrary(tmp_path)
    item = _item()
    lib.save(item)
    lib.save_draft(build_draft(item))
    assert lib.delete(item.id)
    assert lib.load_draft(item.id) is None