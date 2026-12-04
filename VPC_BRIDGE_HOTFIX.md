# OpenVerse VideoPsalm bridge hotfix

## What this fixes

The previous bridge still returned the VideoPsalm `SongBook` CLR instance to PowerShell and then passed it through a PowerShell function. That caused PowerShell's Extended Type System to inspect the non-CLS-compliant `isDisplayed` / `IsDisplayed` members before the C# property-reflection helper could run.

This bridge changes the boundary: **PowerShell passes only file-path strings to a C# helper**. The C# helper loads VideoPsalm, invokes `FromFile<SongBook>()`, reads `Items`, `Verses`, and scalar fields using exact-case CLR reflection, and serializes the resulting plain dictionaries/lists to JSON. No VideoPsalm object crosses into PowerShell's object adapter.

The patch also changes import-result handling in `main.py` to a GUI-thread `QObject` with `@Slot` methods. This addresses the `QObject::setParent` warning risk by ensuring status updates and message boxes are handled by a receiver with GUI-thread affinity.

## Apply

From the OpenVerse project root, replace:

- `content/videopsalm_bridge.ps1`
- `main.py`

with the files in this patch, preserving the folder structure. Restart OpenVerse and retry the same `.vpc` file.

## Requirements and limits

- Windows PowerShell 5.1 (`powershell.exe`)
- VideoPsalm installed; the bridge uses the installed VideoPsalm assembly and adjacent DLLs.
- .NET Framework `System.Web.Extensions` (used for JSON serialization; normally present on Windows with .NET Framework).

The patch has been statically reviewed and Python syntax-checked in this build environment. Live execution against the user's Windows/VideoPsalm installation still needs confirmation.
