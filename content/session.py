from .models import ManualPresentation


class ManualPresentationSession:
    def __init__(self, presentation: ManualPresentation):
        self.presentation = presentation
        self._index = 0
        self._ended = False

    def current(self):
        if self._ended or not self.presentation.slides:
            return None

        return self.presentation.slides[self._index]

    def next(self) -> bool:
        if self._ended:
            return False

        if self._index >= len(self.presentation.slides) - 1:
            return False

        self._index += 1
        return True

    def previous(self) -> bool:
        if self._ended or self._index <= 0:
            return False

        self._index -= 1
        return True

    def end(self) -> None:
        self._ended = True

    def countdown_label(self) -> str:
        return "Manual advance"

    def progress_label(self) -> str:
        if self._ended:
            return "Presentation ended"

        return (
            f"Slide {self._index + 1} "
            f"of {len(self.presentation.slides)}"
        )