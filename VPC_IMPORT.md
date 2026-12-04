# VideoPsalm `.vpc` import

OpenVerse accepts native VideoPsalm `.vpc` songbooks through the existing
**＋ Upload** workflow. The importer creates one OpenVerse library content item
per source song so each hymn can be selected and drafted independently.

## Requirements and current implementation boundary

- Windows with PowerShell available.
- VideoPsalm installed locally. The default path is
  `C:\Program Files (x86)\VideoPsalm\VideoPsalm.exe` or
  `C:\Program Files\VideoPsalm\VideoPsalm.exe`.
- If VideoPsalm is installed elsewhere, set `VIDEOPSALM_EXE` to the full path
  of `VideoPsalm.exe` before starting OpenVerse.

For this first implementation, OpenVerse delegates archive decoding and
songbook deserialization to VideoPsalm's own `VideoPsalmJSon.FromFile<T>()`
method using a short PowerShell bridge. This deliberately reuses the same
password derivation, WinZip AES handling, and VideoPsalm JSON parser that were
verified against the supplied `.vpc` file. It does not require users to type a
songbook password. A standalone decoder that does not depend on a local
VideoPsalm installation is not included in this version.

## Import mapping

- One `ContentItem` is created for each song in source order.
- The song title becomes the OpenVerse content title.
- Each non-empty source `Verses[]` entry becomes one `SourceBlock(kind="stanza")`.
- Section order is preserved. The original section `ID` and `Tag` values are
  retained in `SourceBlock.source_meta`; repeated chorus/refrain blocks are
  not deduplicated.
- The song's `Guid`, numeric `ID`, `Key` value (stored as `attribution`) and
  optional `Copyright` are retained in `ContentItem.metadata`.
- Songbook title, abbreviation, GUID, version date, language, protection flag,
  and source filename are retained with each imported song.
- Deterministic content IDs make re-importing the same book update the same
  library entries rather than creating duplicates.
- Duplicate song titles and repeated numeric IDs remain separate entries.

The current mapping is lyric/text-focused. It does not yet apply VideoPsalm's
per-song `Style`/background formatting to OpenVerse's presentation profile.
The original source songbook remains unchanged.

## Tests

The importer mapping is tested independently of the Windows bridge with a
small synthetic songbook, including duplicate titles/IDs and repeated tagged
sections. The bridge itself must be verified on a Windows machine with
VideoPsalm installed.
