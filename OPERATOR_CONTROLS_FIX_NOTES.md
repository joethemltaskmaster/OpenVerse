# Operator controls repair notes

## Architecture retained

The existing flow remains:

`OperatorWindow -> main.py signal handlers -> PresentationCoordinator / ContentLibrary -> DisplayGroup -> AudienceWindow`

The Operator Window still owns widgets and emits signals; `main.py` still owns application orchestration; playback and presentation responsibilities remain in their existing services.

## Repairs

- The projector display selector now reflects the same default display that `main.py` assigns at startup. Previously, the actual projector could be placed on a secondary monitor while the combo box still showed the first screen; pressing **Select Display** could then move it to the wrong monitor.
- Bible-only **Start**, **Pause**, and **Restart** controls are disabled while a manual slide presentation owns the audience displays. **Next** and **Previous** remain available because the coordinator routes them to the active manual session. **End** is enabled only during a manual presentation.
- **Present selected** and **Update Live** now show an explanatory status message when the current tree selection is a songbook/navigation node rather than a Draft slide.
- Playback **Restart** is now a no-op when the Bible event queue is empty. Navigating backward after playback completion clears the finished flag so the selected event can be resumed rather than being treated as completed.
- A static regression test checks that every OperatorWindow signal emitted by the UI is connected in `main.py`.
- Playback test packaging/imports and stale assertions were corrected so the non-GUI tests can collect and run.

## Verification

- Python compilation: passed.
- Non-GUI tests: 96 passed.
- Qt GUI tests could not run in this environment because PySide6 is not installed and package installation is unavailable. Run the full suite on the Windows development machine with the project requirements installed, then manually verify projector placement and live output on the actual multi-monitor setup.

`request_content_delete` remains a declared compatibility signal but is not emitted by a visible control and has no current application handler. No library-delete behaviour was invented.
