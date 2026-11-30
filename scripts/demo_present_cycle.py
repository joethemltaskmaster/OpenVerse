"""End-to-end cycle: build draft -> approve -> run coordinator with a fake
audience display, verify presentation ownership behaviour.
"""
from playback.controller import PlaybackController
from playback.coordinator import PresentationCoordinator
from content import import_content_file, build_draft, DraftEditor, ManualPresentationSession


class FakeDisplay:
    def __init__(self):
        self.shown = []
    def display_event(self, e):
        self.shown.append(("bible", f"{e.book} {e.chapter}:{e.verse}"))
    def show_slide(self, s):
        self.shown.append(("slide", s.slide_number))
    def clear(self):
        self.shown.append(("clear", None))


def main(path):
    item = import_content_file(path)
    draft = build_draft(item)
    ed = DraftEditor(draft)
    ed.approve()

    controller = PlaybackController()
    display = FakeDisplay()
    coord = PresentationCoordinator(controller, display)

    session = ManualPresentationSession(ed.to_runtime())
    coord.present_manual(session)
    coord.next()
    coord.end_manual()
    print("Display sequence:", display.shown)


if __name__ == "__main__":
    import sys
    main(sys.argv[1])