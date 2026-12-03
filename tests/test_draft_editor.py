from content.models import DraftPresentation, PresentationProfile, SlideContent
from content.session import DraftEditor, ManualPresentationSession
from content.builder import build_presentation_from_draft


def make_draft():
    return DraftPresentation(
        id="draft-1", content_id="item-1", title="Test",
        slides=[
            SlideContent("s1", "First verse\nline two"),
            SlideContent("s2", "Second verse\nline two"),
        ],
        profile=PresentationProfile(name="Test"),
    )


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
