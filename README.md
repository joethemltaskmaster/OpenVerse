# OpenVerse audience edge + scripture detection fix

This overlay contains three replacements:

- `ui/audience_window.py` — removes the hard-coded outer audience margins, removes the native projector frame, renders to the exact audience-canvas viewport, and redraws Bible events as well as manual slides after a resize.
- `main.py` — routes detection results through a GUI-thread `QObject` slot before updating the Operator window or playback controller. Errors are surfaced in the Operator status area.
- `ui/detection_worker.py` — keeps PyAudio optional at import time, validates file input, and supports both continuous microphone mode and one-pass file mode.

## Why scripture results stopped updating

The previous `main.py` connected a `QThread` signal to a plain nested Python function. That function called `operator.enqueue()` (a QWidget update) and sometimes `controller.append()` directly. This is not a safe GUI-thread boundary. The replacement connects the worker signals to decorated slots on `_DetectionUiBridge`, a `QObject` created in the main GUI thread, using `Qt.ConnectionType.QueuedConnection`.

There was also a second behaviour that looked like a stopped update: the previous constant always pointed to `C:\Users\Joseph\Desktop\OpenVerse\sermon.mp3`. File mode scans that file once and then the worker exits; it does not continue listening for newly spoken references. The replacement uses continuous microphone mode by default.

## Audio source configuration

- Default: continuous microphone listening (`AUDIO_SOURCE=None`).
- One prerecorded file: set the environment variable `OPENVERSE_AUDIO_SOURCE` to its full path before starting OpenVerse. File mode is intentionally one-pass.

For microphone mode, install the audio extras:

```powershell
python -m pip install -r requirements-audio.txt
```

If `Auto-run (skip approval)` is checked, detected verses are appended directly to Bible playback instead of appearing in the Pending Scripture Approval list. Uncheck it when you want detected verses to appear in the operator approval queue.

## Install

Back up or commit the current project first. Extract this overlay into a temporary folder. Copy the included `main.py` to the OpenVerse project root and the `ui` folder contents into `OpenVerse\ui`, overwriting the matching files.

Then run from the project root:

```powershell
python -m compileall -q main.py ui\audience_window.py ui\detection_worker.py
pytest -q tests\ui\test_audience_full_bleed.py
pytest -q
```

The GUI test needs PySide6. A real projector edge-to-edge check still needs to be performed on the Windows display because window frame behaviour and monitor scaling are OS/display dependent.
