from __future__ import annotations

from pathlib import Path

from content.builder import build_presentation_from_draft, build_songbook_selection_draft
from content.models import ContentItem, DraftPresentation, SlideContent, SourceBlock
from content.profiles import builtin_profiles
from content.session import DraftEditor
from content.store import ContentLibrary
from content.importer import _videopsalm_songbook_to_model


def _sample_book() :
    source_path = Path("sample.vpc")
    data = {
        "Text": "Sample Christmas Songs",
        "Abbreviation": "SCS",
        "Guid": "sample-book-guid",
        "Language": "en-US",
        "VersionDate": "20240101000000",
        "IsProtected": 1,
        "Songs": [
            {
                "ID": 1, "Text": "Angels from the Realms of Glory", "Guid": "song-guid-a",
                "Key": "Traditional author", "Copyright": "Copyright A",
                "Verses": [
                    {"Text": "Verse one lyrics"},
                    {"ID": 0, "Tag": 1, "Text": "First chorus"},
                    {"ID": 2, "Text": "Verse two lyrics"},
                    {"ID": 0, "Tag": 1, "Text": "Repeated chorus"},
                ],
            },
            {
                "ID": 1, "Text": "Angels from the Realms of Glory", "Guid": "song-guid-b",
                "Key": "Different author", "Verses": [
                    {"Text": "Different arrangement verse"},
                ],
            },
        ],
    }
    return _videopsalm_songbook_to_model(data, source_path)


def test_vpc_maps_to_one_songbook_with_ordered_songs_and_sections():
    book = _sample_book()
    assert book.title == "Sample Christmas Songs"
    assert book.abbreviation == "SCS"
    assert len(book.songs) == 2
    assert len({song.id for song in book.songs}) == 2
    assert [section.position for section in book.songs[0].sections] == [0, 1, 2, 3]
    assert [section.section_type for section in book.songs[0].sections] == [
        "verse", "chorus", "verse", "chorus"
    ]
    assert book.songs[0].sections[1].label == "Chorus"
    assert book.songs[0].sections[3].label == "Chorus (repeat 2)"


def test_duplicate_titles_and_duplicate_numeric_ids_are_not_merged():
    book = _sample_book()
    assert book.songs[0].title == book.songs[1].title
    assert book.songs[0].collection_number == book.songs[1].collection_number == 1
    assert book.songs[0].id != book.songs[1].id


def test_songbook_store_roundtrip(tmp_path):
    book = _sample_book()
    library = ContentLibrary(tmp_path)
    library.save_songbook(book)
    loaded = library.load_songbooks()
    assert len(loaded) == 1
    assert loaded[0].id == book.id
    assert loaded[0].songs[0].sections[0].content == book.songs[0].sections[0].content
    raw = loaded[0].songs[0].sections[0].source_metadata["raw_section"]
    assert raw["Text"] == book.songs[0].sections[0].content


def test_selection_draft_builds_ordered_slides_with_source_links():
    book = _sample_book()
    song = book.songs[0]
    selection = [(song, [song.sections[0], song.sections[2]])]
    draft = build_songbook_selection_draft(
        book, selection, profile=builtin_profiles()["Hymn"]
    )
    assert len(draft.slides) == 2
    first = draft.slides[0].blocks[0].source_meta
    assert first["songbook_id"] == book.id
    assert first["song_id"] == song.id
    assert first["song_title"] == song.title
    assert first["section_position"] == 0
    assert first["section_label"] == song.sections[0].label

    draft.approved_revision = draft.revision
    presentation = build_presentation_from_draft(draft)
    assert presentation.slides[0].title == song.title
    assert presentation.slides[1].title == song.title


def test_append_to_song_selection_draft_invalidates_approval():
    book = _sample_book()
    first_song, second_song = book.songs
    profile = builtin_profiles()["Hymn"]
    draft = build_songbook_selection_draft(
        book, [(first_song, [first_song.sections[0]])], profile=profile
    )
    draft.approved_revision = draft.revision
    appended = build_songbook_selection_draft(
        book, [(second_song, [second_song.sections[0]])], existing_draft=draft, profile=profile
    )
    assert len(appended.slides) == 2
    assert appended.revision == draft.revision + 1
    assert appended.approved_revision is None
    assert appended.content_id == f"songbook:{book.id}"
    assert appended.title == book.title
    assert appended.slides[1].blocks[0].source_meta["song_title"] == second_song.title


def test_draft_split_preserves_song_section_source_reference():
    book = _sample_book()
    song = book.songs[0]
    section = song.sections[0]
    source_meta = {
        "songbook_id": book.id,
        "song_id": song.id,
        "song_title": song.title,
        "section_id": section.id,
        "section_label": section.label,
    }
    block = SourceBlock(kind="stanza", text="line one\n\nline two", source_meta=source_meta)
    draft = DraftPresentation(
        id="draft-test", content_id="songbook-selection", title="Selected Songs",
        slides=[SlideContent(slide_id="slide-1", body=block.text, blocks=(block,))],
        profile=builtin_profiles()["Hymn"], source_blocks=(block,),
    )
    assert DraftEditor(draft).split(0)
    assert len(draft.slides) == 2
    for slide in draft.slides:
        metadata = slide.blocks[0].source_meta
        assert metadata["songbook_id"] == book.id
        assert metadata["song_title"] == song.title
        assert metadata["edited_from_source"] is True


def test_legacy_flat_vpc_items_migrate_into_one_book(tmp_path):
    library = ContentLibrary(tmp_path)
    common_book = {
        "title": "Legacy VPC Book", "abbreviation": "LVB", "guid": "book-guid",
        "source_filename": "legacy.vpc", "language": "en-US", "version_date": "20240101000000",
    }
    for index, title in enumerate(("Song One", "Song Two")):
        item = ContentItem(
            id=f"old-{index}", title=title, content_type="vpc", text=f"Lyrics {index}",
            source_name="legacy.vpc", checksum=f"checksum-{index}",
            created_at=f"2024-01-01T00:00:0{index}+00:00", updated_at="",
            blocks=(SourceBlock(kind="stanza", text=f"Lyrics {index}", source_index=0,
                                source_meta={"videopsalm_section": {"ID": 1}}),),
            metadata={"videopsalm": {"songbook": common_book,
                                     "song": {"source_id": index + 1, "guid": f"song-{index}"},
                                     "song_index": index}},
        )
        library.save(item)

    migrated = library.migrate_legacy_vpc_items()
    assert migrated == 2
    books = library.load_songbooks()
    assert len(books) == 1
    assert [song.title for song in books[0].songs] == ["Song One", "Song Two"]
    assert library.load_all() == []
    assert len(list(library.legacy_vpc_directory.glob("*.json"))) == 2
    assert library.migrate_legacy_vpc_items() == 0
    assert len(library.load_songbooks()) == 1
