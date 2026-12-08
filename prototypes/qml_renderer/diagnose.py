"""Diagnostic: is data reaching QML, and is QML rendering at all?"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView

from prototypes.qml_renderer.prototype import (
    _fixture_presentation, _qml_path,
)
from presentation.qml_adapter import QmlSlideAdapter


def main() -> None:
    app = QGuiApplication(sys.argv)

    presentation = _fixture_presentation()
    profile = presentation.profile
    slides = presentation.slides

    adapter = QmlSlideAdapter()
    view = QQuickView()
    view.setResizeMode(QQuickView.SizeRootObjectToView)
    view.rootContext().setContextProperty("slideAdapter", adapter)
    view.setSource(QUrl.fromLocalFile(str(_qml_path())))
    view.resize(1280, 720)
    view.show()
    view.requestActivate()

    # Push slide data AFTER the event loop starts, so QML's Connections
    # element exists when `changed` fires. This is diagnostic only; the
    # production prototype currently pushes before exec().
    def push():
        print("=== Adapter state before push ===")
        print(f"  hasSlide   : {adapter.hasSlide}")
        print(f"  paragraphs : {len(adapter.paragraphs)}")
        print(f"  effective_pt: {adapter._effective_pt}")

        adapter.update(slides[0], profile)
        print("\n=== Adapter state after push ===")
        print(f"  hasSlide   : {adapter.hasSlide}")
        print(f"  title      : {adapter.title!r}")
        print(f"  body       : {adapter.body!r}")
        print(f"  paragraphs : {adapter.paragraphs}")

    QTimer.singleShot(200, push)

    def report():
        print("\n=== QML state (1000ms after push) ===")
        print(f"  view.status()  : {view.status()}")
        print(f"  view.errors()  : {[e.toString() for e in view.errors()]}")
        root = view.rootObject()
        print(f"  rootObject     : {root}")
        if root is not None:
            # Can QML even see `adapter` from the context property?
            print(f"  root.adapter   : {root.property('adapter')!r}")
            print(f"  root.opacity   : {root.property('opacity')!r}")
            # Walk children looking for visible Text
            found_text = []
            def walk(obj):
                if obj.metaObject().className().startswith("QQuickText"):
                    found_text.append({
                        "text": obj.property("text"),
                        "visible": obj.property("visible"),
                        "opacity": obj.property("opacity"),
                        "color": obj.property("color"),
                        "pixelSize": obj.property("font").pixelSize()
                                     if obj.property("font") else None,
                    })
                for child in obj.children():
                    walk(child)
            walk(root)
            print(f"\n  Text items in QML tree: {len(found_text)}")
            for t in found_text:
                print(f"    {t}")
        app.quit()

    QTimer.singleShot(1200, report)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()