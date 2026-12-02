"""Demonstrates wallpaper selection, rendering and approval."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QColor
from content import import_content_file, build_draft, DraftEditor
from content.store import ContentLibrary
from presentation.slide_renderer import SlideRenderer
from content.models import PresentationProfile
import dataclasses
from pathlib import Path


def main(image_path, txt_path):
    app = QApplication(sys.argv)

    # 1. Setup
    lib = ContentLibrary()
    item = import_content_file(txt_path)
    draft = build_draft(item)
    ed = DraftEditor(draft)
    ed.approve()

    # 2. Import wallpaper
    managed_path = lib.import_wallpaper(image_path)
    print(f"Managed wallpaper: {managed_path}")

    # 3. Apply wallpaper to profile
    new_prof = dataclasses.replace(
        ed.draft.profile,
        background_image=managed_path,
        background_overlay_opacity=40
    )
    ed.set_profile(new_prof)
    print(f"Approval invalidated after profile change: {not ed.draft.approved}")

    # 4. Approve again
    ed.approve()
    print(f"Approved again: {ed.draft.approved}")

    # 5. Render
    r = SlideRenderer()
    frame = r.render_slide(ed.draft.slides[0], ed.draft.profile, (1920, 1080))
    out_path = "preview_frame.png"
    frame.save(out_path)
    print(f"Saved rendered frame to {out_path}")
    print("Done.")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])