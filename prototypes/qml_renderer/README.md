# QML Renderer Prototype

Standalone demonstration that OpenVerse's real `ManualSlide` structures render
through Qt Quick. Not part of the production application.

## Run

    cd C:\Users\Joseph\Desktop\OpenVerse
    .\.venv\Scripts\Activate.ps1
    python -m prototypes.qml_renderer.prototype

A 1280×720 window opens showing the first verse of "Amazing Grace".

- **← / →** step through the five verses.
- **Esc** quits.

## What it proves

- Real `ManualSlide` objects produced by `content.builder.build_presentation_from_draft`
- The same `QmlSlideAdapter` the production QML preview uses
- The same `SlideView.qml` the production QML preview uses

## Pre-req

`presentation/qml/SlideView.qml` must be copied into this directory
(`prototypes/qml_renderer/SlideView.qml`), or the prototype is run from the repo
root with the file accessible on the import path. `python -m prototypes.qml_renderer.prototype`
expects `SlideView.qml` to sit beside `prototype.py`.

## Limitations

- Single-slide fixture (5-stanza hymn), not a full presentation.
- No projector integration — see Phase 3.
- Fitting is done against the 1920×1080 reference canvas regardless of window
  size (matches production renderer semantics).