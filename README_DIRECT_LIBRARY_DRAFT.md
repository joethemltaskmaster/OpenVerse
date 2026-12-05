# OpenVerse — Direct Library-to-Draft songbook hierarchy

This patch changes native VideoPsalm `.vpc` imports from a flat list of independent `ContentItem` records into a first-class hierarchical songbook.

## User-facing behaviour

### Library

- One `.vpc` import appears as one top-level songbook row using the songbook's own title.
- The songbook is collapsed by default.
- Expanding it shows its songs in source order.
- Ordinary TXT, DOC/DOCX, PDF and image imports remain independent Library items.
- Songbook rows show the song count and preserve the original source filename/format in their tooltip.

### Draft Slides tree (no separate Draft Content Browser)

- Select a Library songbook and choose **Load selected into Draft**.
- The Draft Slides tree opens the songbook root and lists its songs; each song starts collapsed.
- Section rows are populated lazily when a song is expanded, so loading a large songbook does not immediately create every section row.
- Expand a song to see its ordered sections (verse, chorus, tagged/other sections).
- Select a song to add all of its lyric sections, or Ctrl/Shift-select individual sections from one or more songs.
- Select a separate Chords child when the importer exposes chord data separately.
- Press **Add selected song / section to Draft**. A song produces one slide per selected non-empty section by default. Adding another song appends to the current song-selection draft.
- The same Draft Slides tree shows the originating song and section, and marks content already turned into slides. Double-click an included section/slide to preview it.
- Split/edit operations retain source references so slides remain traceable to the imported song and section.
- The songbook name is Library provenance and navigation context only. It is retained in source metadata, but it is not inserted as a title slide or used as the generated presentation title. The generated draft uses a neutral title; actual slide bodies contain only the selected song sections.
- The shared `OperatorWindow.current_draft_slide_index()` reads the selected item from the unified Draft Slides tree. It returns a valid index only for a row that maps unambiguously to one slide; songbook/song navigation rows and multi-slide section parents return `None`. This is used consistently by preview refresh and draft selection.

Loading a songbook does **not** generate slides for every song automatically. The operator chooses the songs/sections that belong in the presentation.

## Canonical data model

`content/songbook_models.py` introduces three dataclasses:

- `Songbook`: source-level identity, title, abbreviation, source filename/format, import timestamp, source checksum, language/version metadata and ordered songs.
- `Song`: stable identity, title, collection number, attribution, copyright, GUID, ordered sections and source metadata.
- `SongSection`: stable identity, source position, label/type, lyric or chord content, original VideoPsalm IDs/tags and raw section metadata.

The full original VideoPsalm section object is retained in `source_metadata["raw_section"]`. Unknown fields and unknown tag values are therefore not discarded.

The inspected VPC sample uses `Tag: 1` on chorus-like sections. This patch labels `Tag: 1` as `Chorus`; other tags are shown as `Tagged section N` until their meanings are confirmed. The original tag is always retained. Untagged section IDs are displayed as verse numbers where available; source position remains separately stored.

The current inspected sample did not establish a separate chord schema. The model and browser support a separate chord value if exposed by a source adapter, but aligned chord-over-lyric rendering is not implemented by this patch. Chord data is not appended blindly to lyric text.

## Persistence and migration

Songbooks are saved as one aggregate JSON document per book:

```text
content_library/
    songbooks/
        <songbook-id>.json
    drafts/
    assets/
    <ordinary-content-item-id>.json
```

This keeps a book's songs and sections together and makes the parent/child relationship durable across restarts.

At startup, `ContentLibrary.migrate_legacy_vpc_items()` detects older flat VPC song items in the existing Library. It groups them using their saved VideoPsalm songbook metadata, writes a Songbook aggregate, and then moves the old item JSON files into:

```text
content_library/legacy_vpc_items/
```

The old records are **moved, not deleted**. The migration is idempotent. Back up `content_library/` before first launch with this patch. If you need to roll back, restore that backup; the legacy flat files are also retained in the migration folder.

## Files in this patch

Replace these files in the OpenVerse project root:

```text
main.py
content/importer.py
content/store.py
content/builder.py
content/session.py
ui/operator_window.py
```

Add this new file:

```text
content/songbook_models.py
```

The patch also includes portable tests under `tests/content/`.

**Do not replace `content/videopsalm_bridge.ps1`.** The existing working extraction bridge is retained unchanged. This patch consumes its decoded JSON through the existing importer bridge.

## Installation

1. Close OpenVerse.
2. Back up the project files listed above and the complete `content_library/` directory.
3. Extract the patch ZIP into the OpenVerse project root, preserving folders, and allow the listed files to be replaced.
4. Keep the current `content/videopsalm_bridge.ps1` and the installed VideoPsalm application as they are.
5. Run OpenVerse normally:

```powershell
cd C:\Users\Joseph\Desktop\OpenVerse
python main.py
```

6. Import a `.vpc` file. It should appear as one collapsed songbook row. Select it and choose **Load selected into Draft**. Its songs then appear directly in the Draft Slides tree, initially collapsed; expand any song to inspect its sections.

## Validation performed

- Python compilation of patched modules: passed.
- Portable songbook model/import/store/builder/session tests: 7 passed.
- The supplied normalized `SOF Christmas` data was mapped separately as a sanity check: 219 songs, 932 section records, 175 `Tag: 1` chorus-like sections, and 219 distinct song IDs.

The working environment used to prepare this patch did not have PySide6 installed, so the actual Qt window could not be launched here. Please validate the tree interactions on the Windows installation after applying the patch. The VPC extraction bridge itself is unchanged.


## Direct Library-to-Draft interaction

There is one hierarchy in the Draft Slides area; the former intermediate Draft Content Browser is removed. Loading a songbook from the Library displays the songbook root and its songs directly in Draft Slides. Songs start collapsed and their sections are populated only when expanded. Available sections are marked as available; once added, the same rows show their corresponding slide numbers. Generic documents and media continue to show a normal slide outline in the same widget.

Loading a songbook does not automatically turn every song into a slide. The operator selects a whole song or one or more sections and uses **Add selected song / section to Draft**. This avoids creating hundreds of slides from an entire songbook unintentionally. Double-clicking an already-included section/slide previews it; double-clicking an available song/section adds it.
