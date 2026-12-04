# OpenVerse VideoPsalm VPC Bridge Hotfix v4

## Fix

The v3 bridge assumed the runtime song object exposed its section list as a CLR property named `Verses`. The decoded VPC JSON uses the key `Verses`, but VideoPsalm's in-memory object model can expose the underlying section collection under a different CLR member name. This caused the first song to be exported with an empty `Verses` array, and the Python importer correctly rejected it instead of silently losing song text.

This update resolves section collections by trying `Verses`, `Items`, `Sections`, `Stanzas`, and `Blocks`, then (if necessary) reflecting over enumerable properties/fields and choosing the collection whose elements expose text. It also reads exact-case fields as well as properties. If no suitable collection is found, the bridge now reports the Song CLR type, member names, and enumerable candidates to make the next diagnostic conclusive.

All VideoPsalm object access remains inside C# reflection. PowerShell receives only plain file paths and a status string. The bridge continues using VideoPsalm's own `FromFile<SongBook>()` reader and the dependency-free JSON writer.

## Install

1. Close OpenVerse.
2. Extract this ZIP into the OpenVerse project root, preserving folders.
3. Replace only `content/videopsalm_bridge.ps1`.
4. Keep the existing `main.py` from the v2 UI-thread patch and the rest of the current VPC importer files.
5. Restart OpenVerse and import the same `.vpc` file.

## Validation

The bridge was reviewed for the collection-name assumption and its fallback/diagnostic logic. Live VideoPsalm execution still needs to be confirmed on the Windows machine.
