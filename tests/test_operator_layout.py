"""The operator workspace shows preview and live monitor simultaneously."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ui.audience_window import AudienceWindow
from ui.operator_window import OperatorWindow


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    yield a


@pytest.fixture
def operator(app):
    live_monitor = AudienceWindow(embedded=True)
    projector = AudienceWindow(embedded=False)
    return OperatorWindow(live_monitor=live_monitor, projector=projector)


def test_preview_and_live_monitor_both_present(operator):
    assert operator.preview_widget is not None
    assert operator.live_monitor is not None
    # They are distinct objects, not tabs of the same widget
    assert operator.preview_widget is not operator.live_monitor


def test_no_qtabs_used(operator):
    from PySide6.QtWidgets import QTabWidget
    tabs = operator.findChildren(QTabWidget)
    assert not tabs, "Operator must use splitter, not tabs"


def test_status_initialised(operator):
    # After construction, _status exists and shows a message
    assert operator._status.text() == "Ready."


def test_preview_does_not_change_live_monitor(operator):
    """The live_monitor holds its own state; preview writes are independent."""
    from content.models import ManualSlide, PresentationProfile
    slide = ManualSlide(
        slide_id="s1", title="T", body="preview only",
        slide_number=1, total_slides=1, kind="text",
    )
    prof = PresentationProfile(name="Test")
    operator.preview_widget.show_preview(slide, prof)
    # Live monitor still has no slide
    assert operator.live_monitor._current_slide is None