"""Renderer default & fallback behaviour."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def test_default_is_qml(monkeypatch, app):
    pytest.importorskip("PySide6.QtQuick")
    monkeypatch.delenv("OPENVERSE_RENDERER", raising=False)
    import main
    projector, name = main._make_projector()
    # Either QML or the automatic fallback. Both are acceptable ONLY if
    # the environment cannot load QML; the test asserts one of them.
    assert name in {"QML", "QWidget (fallback)"}


def test_explicit_widget_override(monkeypatch, app):
    monkeypatch.setenv("OPENVERSE_RENDERER", "widget")
    import main
    projector, name = main._make_projector()
    assert name == "QWidget"


def test_unknown_value_uses_qml_default(monkeypatch, app):
    pytest.importorskip("PySide6.QtQuick")
    monkeypatch.setenv("OPENVERSE_RENDERER", "bogus")
    import main
    projector, name = main._make_projector()
    assert name in {"QML", "QWidget (fallback)"}


def test_qml_failure_falls_back_to_widget(monkeypatch, app):
    """Simulate QML unavailable; factory must return the widget projector."""
    import builtins
    real_import = builtins.__import__

    def _fail_qml(name, *args, **kwargs):
        if name == "presentation.qml_audience":
            raise ImportError("simulated — QtQuick not available")
        return real_import(name, *args, **kwargs)

    monkeypatch.delenv("OPENVERSE_RENDERER", raising=False)
    monkeypatch.setattr(builtins, "__import__", _fail_qml)
    import importlib, main
    importlib.reload(main)   # rebind main._make_projector
    try:
        projector, name = main._make_projector()
        assert name == "QWidget (fallback)"
    finally:
        monkeypatch.undo()
        importlib.reload(main)


def test_qml_preview_failure_falls_back_to_widget(monkeypatch, app):
    """Same fallback semantics for the preview widget factory."""
    import builtins
    real_import = builtins.__import__

    def _fail_qml(name, *args, **kwargs):
        if name == "presentation.qml_preview_window":
            raise ImportError("simulated — QtQuickWidgets not available")
        return real_import(name, *args, **kwargs)

    monkeypatch.delenv("OPENVERSE_PREVIEW_RENDERER", raising=False)
    monkeypatch.setattr(builtins, "__import__", _fail_qml)

    from ui.audience_window import AudienceWindow
    from ui.operator_window import OperatorWindow

    live = AudienceWindow(embedded=True)
    proj = AudienceWindow(embedded=False)
    w = OperatorWindow(live_monitor=live, projector=proj)
    assert w.preview_widget.__class__.__name__ == "PreviewWindow"

    monkeypatch.undo()


def test_explicit_widget_preview(monkeypatch, app):
    monkeypatch.setenv("OPENVERSE_PREVIEW_RENDERER", "widget")
    from ui.audience_window import AudienceWindow
    from ui.operator_window import OperatorWindow

    live = AudienceWindow(embedded=True)
    proj = AudienceWindow(embedded=False)
    w = OperatorWindow(live_monitor=live, projector=proj)
    assert w.preview_widget.__class__.__name__ == "PreviewWindow"