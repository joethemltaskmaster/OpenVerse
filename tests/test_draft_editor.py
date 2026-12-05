from content.session import DraftEditor, ManualPresentationSession
from content.builder import build_presentation_from_draft
from content.models import DraftPresentation, PresentationProfile, SlideContent, SourceBlock


def make_draft():
    return DraftPresentation(
        id="draft-1", content_id="item-1", title="Test",
        slides=[
            SlideContent("s1", "First verse\nline two"),
            SlideContent("s2", "Second verse\nline two"),
        ],
        profile=PresentationProfile(name="Test"),
    )


def test_clear_empty_and_nonempty():
    draft = DraftPresentation(id="d", content_id="c", title="T", slides=[], profile=PresentationProfile(name="T"))
    ed = DraftEditor(draft)
    assert ed.clear() is False  # no-op on empty
    assert draft.revision == 0

    draft.slides = [SlideContent("s1", "text")]
    draft.source_blocks = (SourceBlock(kind="paragraph", text="text"),)
    assert ed.clear() is True
    assert not draft.slides
    assert not draft.source_blocks
    assert draft.revision == 1


def test_remove_song_preserves_other_songs_and_mixed_slides():
    meta_a = {"song_id": "A"}
    meta_b = {"song_id": "B"}
    b_a = SourceBlock(kind="stanza", text="A content", source_meta=meta_a, source_index=0)
    b_b = SourceBlock(kind="stanza", text="B content", source_meta=meta_b, source_index=1)

    draft = DraftPresentation(
        id="d", content_id="c", title="T",
        slides=[
            SlideContent("s1", "A content", blocks=(b_a,)),
            SlideContent("s2", "A content\n\nB content", blocks=(b_a, b_b)),
            SlideContent("s3", "B content", blocks=(b_b,)),
        ],
        profile=PresentationProfile(name="T"),
        source_blocks=(b_a, b_a, b_b, b_b)
    )
    ed = DraftEditor(draft)
    assert ed.remove_song("A") == 2  # 2 slides changed (s1 deleted, s2 stripped)
    assert len(draft.slides) == 2
    assert draft.slides[0].body == "B content"  # s2 remains, stripped of A
    assert draft.slides[1].body == "B content"  # s3 remains


def test_remove_song_unknown_id_no_touch():
    draft = DraftPresentation(id="d", content_id="c", title="T", slides=[SlideContent("s1", "text")],
                              profile=PresentationProfile(name="T"))
    ed = DraftEditor(draft)
    assert ed.remove_song("non_existent") == 0
    assert draft.revision == 0


def test_editor_constructor_does_not_mutate_revision_or_approval():
    draft = make_draft()
    draft.approved_revision = 0
    editor = DraftEditor(draft)
    assert editor.draft.revision == 0
    assert editor.draft.approved


def test_mutation_invalidates_approval_and_approve_does_not_increment_revision():
    draft = make_draft()
    draft.approved_revision = 0
    editor = DraftEditor(draft)
    assert editor.edit_body(0, "Changed text")
    assert draft.revision == 1
    assert not draft.approved
    editor.approve()
    assert draft.revision == 1
    assert draft.approved


def test_manual_session_can_start_on_selected_slide():
    draft = make_draft()
    draft.approved_revision = 0
    presentation = build_presentation_from_draft(draft)
    session = ManualPresentationSession(presentation, start_index=1)
    assert session.current().slide_id == "s2"


def test_manual_session_explicitly_replaces_current_slide():
    draft = make_draft()
    draft.approved_revision = 0
    presentation = build_presentation_from_draft(draft)
    session = ManualPresentationSession(presentation)
    updated = presentation.slides[0]
    from dataclasses import replace
    updated = replace(updated, body="Live revision")
    assert session.replace_current(updated)
    assert session.current().body == "Live revision"


def test_edit_body_rebuilds_stanza_metadata():
    draft = make_draft()
    editor = DraftEditor(draft)
    assert editor.edit_body(0, "First stanza line one\nFirst stanza line two\n\nSecond stanza line")
    assert len(draft.slides[0].blocks) == 2
    assert all(block.kind == "stanza" for block in draft.slides[0].blocks)
