"""Approval is tied to a specific draft revision."""
from datetime import datetime, timezone
from uuid import uuid4

from content.models import ContentItem, SourceBlock, PresentationProfile
from content.builder import build_draft
from content.session import DraftEditor


def _hymn_item(stanza_count=3):
    blocks = []
    for i in range(stanza_count):
        lines = [f"Stanza {i+1} line {j+1}" for j in range(4)]
        blocks.append(SourceBlock(
            kind="stanza", text="\n".join(lines),
            line_count=4, source_index=i))
    now = datetime.now(timezone.utc).isoformat()
    return ContentItem(
        id=uuid4().hex, title="Amazing Grace", content_type="txt",
        text="\n\n".join(b.text for b in blocks), source_name="hymn.txt",
        checksum="x", created_at=now, updated_at=now, kind="text",
        extraction_mode="text", blocks=tuple(blocks),
    )


def test_fresh_draft_is_not_approved():
    draft = build_draft(_hymn_item())
    assert draft.approved is False


def test_approve_sets_approved_revision():
    draft = build_draft(_hymn_item())
    ed = DraftEditor(draft)
    ed.approve()
    assert ed.draft.approved is True
    assert ed.draft.approved_revision == ed.draft.revision


def test_edit_invalidates_approval():
    ed = DraftEditor(build_draft(_hymn_item()))
    ed.approve()
    assert ed.draft.approved
    ed.split(0)
    assert not ed.draft.approved, "Edit must invalidate prior approval"


def test_profile_change_invalidates_approval():
    ed = DraftEditor(build_draft(_hymn_item()))
    ed.approve()
    assert ed.draft.approved
    ed.set_profile(PresentationProfile(name="TestChange"))
    assert not ed.draft.approved


def test_editor_init_does_not_invalidate():
    """Opening an editor must not increment revision or clear approval."""
    draft = build_draft(_hymn_item())
    ed = DraftEditor(draft)
    ed.approve()

    # Re-opening the editor
    ed2 = DraftEditor(ed.draft)
    assert ed2.draft.approved is True
    assert ed2.draft.revision == ed.draft.revision


def test_approval_round_trips_json():
    ed = DraftEditor(build_draft(_hymn_item()))
    ed.approve()
    data = ed.draft.to_dict()
    from content.models import DraftPresentation
    restored = DraftPresentation.from_dict(data)
    assert restored.approved is True
    assert restored.approved_revision == restored.revision