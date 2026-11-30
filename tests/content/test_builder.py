from datetime import datetime, timezone
from uuid import uuid4

from content.models import ContentItem, SourceBlock
from content.builder import build_draft, build_presentation_from_draft
from content.session import DraftEditor


def _hymn_item(stanza_count=5, lines_per_stanza=4):
    blocks = []
    for i in range(stanza_count):
        lines = [f"Stanza {i+1} line {j+1}" for j in range(lines_per_stanza)]
        blocks.append(SourceBlock(kind="stanza", text="\n".join(lines),
                                  line_count=lines_per_stanza, source_index=i))
    now = datetime.now(timezone.utc).isoformat()
    return ContentItem(
        id=uuid4().hex, title="Test Hymn", content_type="txt",
        text="\n\n".join(b.text for b in blocks), source_name="hymn.txt",
        checksum="x", created_at=now, updated_at=now,
        kind="text", extraction_mode="text", blocks=tuple(blocks),
    )


def test_draft_groups_stanzas_as_slides():
    item = _hymn_item()
    draft = build_draft(item)
    assert len(draft.slides) == 5
    assert draft.slides[0].body.startswith("Stanza 1")
    assert not draft.approved


def test_draft_must_be_approved():
    item = _hymn_item()
    draft = build_draft(item)
    try:
        build_presentation_from_draft(draft)
        assert False, "Should have raised"
    except ValueError as exc:
        assert "approved" in str(exc).lower()


def test_split_edit_merge():
    item = _hymn_item()
    draft = build_draft(item)
    ed = DraftEditor(draft)

    # Split first slide
    assert ed.split(0)
    assert len(ed.draft.slides) == 6

    # Merge back
    assert ed.merge(0)
    assert len(ed.draft.slides) == 5

    # Move and edit
    assert ed.move(0, +1)
    assert ed.edit_body(0, "EDITED")

    # Approval after edit
    ed.approve()
    assert ed.draft.approved


def test_split_resets_approval():
    item = _hymn_item()
    ed = DraftEditor(build_draft(item))
    ed.approve()
    assert ed.draft.approved
    ed.split(0)
    assert not ed.draft.approved