## Renderer defaults (Phase 7)

OpenVerse now defaults to the QML renderer for both projector and preview.
The QWidget renderer remains fully supported and can be selected per session.

| Env var | Value | Effect |
|---|---|---|
| `OPENVERSE_RENDERER` | unset (or `qml`) | QML projector (default) |
| `OPENVERSE_RENDERER` | `widget` | QWidget projector — legacy |
| `OPENVERSE_PREVIEW_RENDERER` | unset (or `qml`) | QML preview (default) |
| `OPENVERSE_PREVIEW_RENDERER` | `widget` | QWidget preview — legacy |

### Automatic fallback

If QML cannot be constructed for any reason (QtQuick not installed, QML file
missing from the build, QML syntax error, missing QML module), the app
**falls back to the QWidget renderer automatically** and the status bar
shows `Projector: QWidget (fallback)`. The operator is never left with a
blank or broken surface.

Check `%APPDATA%\OpenVerse\openverse.log` (or stdout) for the warning line
`QML projector unavailable (...). Falling back to QWidget.` — it names the
exact reason.

### Rolling back

To restore the pre-Phase-7 behaviour for a session:

    $env:OPENVERSE_RENDERER = "widget"
    $env:OPENVERSE_PREVIEW_RENDERER = "widget"
    python main.py

Both variables can be set independently — for example, `OPENVERSE_RENDERER=widget`
with QML preview gives you a QWidget projector with the QML preview, which is
useful for isolating whether a rendering issue is in the projector or preview
path.

## Migration note for existing deployments

Existing installations that relied on the QWidget projector as the default
should be given either:

- `OPENVERSE_RENDERER=widget` in their launcher, or
- Acceptance of the QML projector after a packaged-build verification run.

The QML renderer requires the packaged build to include `Qt6Quick.dll`,
`Qt6Qml.dll` and the QML files under `presentation/qml/`. Verify with:

    .\dist\OpenVerse\OpenVerse.exe
    # Status bar shows "Projector: QML | Preview: QML"

If it shows `QWidget (fallback)`, the packaged build is missing QML resources.
Re-run `scripts/build.ps1` (which includes `--collect-qt-plugins qtquick`) and
confirm `.qml` files exist under `dist\OpenVerse\_internal\presentation\qml\`.