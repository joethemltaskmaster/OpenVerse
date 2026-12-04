from pathlib import Path

from content.importer import _videopsalm_songbook_to_items, import_content_file
from content.builder import build_draft
from content.store import ContentLibrary
from content.models import ContentItem, SourceBlock


def _sample_book():
    return {
        "Abbreviation": "SOFC",
        "Songs": [
            {
                "ID": 1,
                "Guid": "song-guid-1",
                "Text": "A child is born tonight",
                "Key": "Steven Curtis Chapman",
                "Copyright": "© Example Publisher",
                "Verses": [
                    {"Text": "Verse one\nline two"},
                    {"Tag": 1, "ID": 0, "Text": "Chorus text"},
                    {"ID": 2, "Text": "Verse two"},
                    {"Tag": 1, "ID": 0, "Text": "Repeated chorus text"},
                ],
            },
            {
                "ID": 1,  # Numeric IDs can repeat in real VPC books.
                "Guid": "song-guid-2",
                "Text": "A child is born tonight",  # Titles can repeat too.
                "Verses": [{"Text": "A distinct arrangement."}],
            },
        ],
        "IsProtected": 1,
        "Guid": "book-guid",
        "VersionDate": "20221227000000",
        "Language": "en-US",
        "Text": "Songs of Fellowship - Christmas",
    }


def test_videopsalm_maps_one_library_item_per_song_and_keeps_order(tmp_path: Path):
    items = _videopsalm_songbook_to_items(_sample_book(), tmp_path / "SOF Christmas.vpc")

    assert len(items) == 2
    assert items[0].title == items[1].title
    assert items[0].id != items[1].id
    assert [block.text for block in items[0].blocks] == [
        "Verse one\nline two",
        "Chorus text",
        "Verse two",
        "Repeated chorus text",
    ]
    assert [block.source_index for block in items[0].blocks] == [0, 1, 2, 3]
    assert items[0].blocks[1].source_meta["videopsalm_section"] == {"ID": 0, "Tag": 1}
    assert items[0].blocks[3].source_meta["videopsalm_section"] == {"ID": 0, "Tag": 1}
    assert items[0].metadata["videopsalm"]["songbook"]["abbreviation"] == "SOFC"
    assert items[0].metadata["videopsalm"]["song"]["attribution"] == "Steven Curtis Chapman"
    assert items[0].metadata["videopsalm"]["song"]["copyright"] == "© Example Publisher"
    assert items[0].content_type == "vpc"


def test_videopsalm_import_ids_are_stable_for_repeat_imports(tmp_path: Path):
    first = _videopsalm_songbook_to_items(_sample_book(), tmp_path / "SOF Christmas.vpc")
    second = _videopsalm_songbook_to_items(_sample_book(), tmp_path / "SOF Christmas.vpc")
    assert [item.id for item in first] == [item.id for item in second]


def test_content_item_metadata_round_trips_and_legacy_defaults():
    item = ContentItem(
        id="stable-id", title="Test hymn", content_type="vpc", text="Line",
        source_name="book.vpc", checksum="abc", created_at="now", updated_at="now",
        blocks=(SourceBlock(kind="stanza", text="Line"),),
        metadata={"videopsalm": {"song_index": 4}},
    )
    restored = ContentItem.from_dict(item.to_dict())
    assert restored.metadata == item.metadata
    assert restored.display_title == "Test hymn [VPC · entry 5]"

    legacy = ContentItem.from_dict({
        "id": "legacy", "title": "Legacy", "content_type": "txt", "text": "x",
        "source_name": "x.txt", "checksum": "", "created_at": "", "updated_at": "",
    })
    assert legacy.metadata == {}
    assert legacy.display_title == "Legacy"


def test_videopsalm_sections_become_ordered_draft_slides(tmp_path: Path):
    items = _videopsalm_songbook_to_items(_sample_book(), tmp_path / "SOF Christmas.vpc")
    draft = build_draft(items[0])
    assert [slide.body for slide in draft.slides] == [block.text for block in items[0].blocks]


def test_videopsalm_items_persist_with_metadata(tmp_path: Path):
    items = _videopsalm_songbook_to_items(_sample_book(), tmp_path / "SOF Christmas.vpc")
    library = ContentLibrary(tmp_path / "library")
    for item in items:
        library.save(item)
    loaded = library.load_all()
    assert len(loaded) == 2
    assert loaded[0].metadata["videopsalm"]["songbook"]["guid"] == "book-guid"
    assert loaded[0].blocks[1].source_meta["videopsalm_section"] == {"ID": 0, "Tag": 1}


def test_import_content_file_dispatches_vpc_to_songbook_import(tmp_path: Path, monkeypatch):
    source = tmp_path / "test.vpc"
    source.write_bytes(b"fake archive bytes")
    monkeypatch.setattr("content.importer._load_videopsalm_songbook", lambda _path: _sample_book())
    items = import_content_file(str(source))
    assert len(items) == 2
    assert items[0].source_name == "test.vpc"
