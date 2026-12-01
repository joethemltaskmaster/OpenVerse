"""Demonstrates the integrated workspace without physical projector.

Usage:
    python -m scripts.demo_workspace path/to/hymn.txt

Shows: draft build → preview → split → re-approve → present → end.
"""
import os
import sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from content import import_content_file, build_draft, DraftEditor, ManualPresentationSession
from ui.audience_window import AudienceWindow
from ui.operator_window import OperatorWindow
from ui.preview_window import PreviewWindow


def main(path):
    app = QApplication(sys.argv)

    live = AudienceWindow(embedded=True)
    proj = AudienceWindow(embedded=False)
    op = OperatorWindow(live_monitor=live, projector=proj)

    item = import_content_file(path)
    draft = build_draft(item)
    op.set_draft(draft)
    op.show()

    print(f"[demo] Loaded {len(draft.slides)} slides from {path}")
    print(f"[demo] Draft revision={draft.revision} approved={draft.approved}")

    # Simulate operator: split first slide
    ed = DraftEditor(draft)
    ed.split(0)
    op.set_draft(ed.draft)
    print(f"[demo] After split: {len(ed.draft.slides)} slides, "
          f"revision={ed.draft.revision}, approved={ed.draft.approved}")

    # Approve
    ed.approve()
    op.set_draft(ed.draft)
    print(f"[demo] Approved at revision {ed.draft.revision}")

    # Present via coordinator simulation
    runtime = ed.to_runtime()
    session = ManualPresentationSession(runtime)
    print(f"[demo] Runtime session: {len(runtime.slides)} slides")

    # Show both first slides
    live.show_slide(runtime.slides[0], ed.draft.profile)
    op.preview_widget.show_preview(runtime.slides[0], ed.draft.profile)
    print("[demo] Preview and Live monitor both rendered.")

    app.processEvents()
    print("[demo] Done. (No physical display tested.)")


if __name__ == "__main__":
    main(sys.argv[1])