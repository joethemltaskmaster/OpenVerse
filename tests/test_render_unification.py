"""Rendering consistency: Preview, Live Monitor and QML projector produce
identical compositions from the same slide + profile."""
import os
import base64
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage

from content.models import (
    ManualSlide,
    PresentationProfile,
    SourceBlock,
)
from presentation.qml_adapter import QmlSlideAdapter
from presentation.slide_renderer import (
    get_shared_renderer,
    REFERENCE_SIZE,
)


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def _slide(title="Amazing Grace", body="Line one\nLine two"):
    block = SourceBlock(kind="stanza", text=body, line_count=2, source_index=0)
    return ManualSlide(
        slide_id="t", title=title, body=body,
        slide_number=1, total_slides=1, kind="text",
        blocks=(block,),
    )


def _profile():
    return PresentationProfile(
        name="Test", base_point_size=56,
        background_color="#0b0d10", foreground_color="#f4f1ea",
        accent_color="#d8c48a",
    )


def test_renderer_output_identical_for_same_inputs(app):
    r = get_shared_renderer()
    slide = _slide()
    prof = _profile()
    a = r.render_slide(slide, prof, REFERENCE_SIZE)
    b = r.render_slide(slide, prof, REFERENCE_SIZE)
    assert a is b  # cache hit returns same pixmap


def test_title_band_present_in_pixmap(app):
    """Title pixels must appear in the top band of the pixmap."""
    r = get_shared_renderer()
    prof = _profile()
    with_title = r.render_slide(_slide(title="Hymn X"), prof, REFERENCE_SIZE)
    without_title = r.render_slide(_slide(title=""), prof, REFERENCE_SIZE)

    a = with_title.toImage()
    b = without_title.toImage()
    # Sample the title band region — should differ
    diff_count = 0
    for y in range(10, 80, 5):
        for x in range(200, 1700, 50):
            ca = a.pixelColor(x, y)
            cb = b.pixelColor(x, y)
            if (ca.red(), ca.green(), ca.blue()) != (cb.red(), cb.green(), cb.blue()):
                diff_count += 1
    assert diff_count > 0, "Title band should differ between titled and untitled slides"


def test_pixmap_cached_after_first_render(app):
    r = get_shared_renderer()
    slide = _slide()
    prof = _profile()
    a = r.render_slide(slide, prof, REFERENCE_SIZE)
    b = r.render_slide(slide, prof, REFERENCE_SIZE)
    assert a is b


def test_qml_adapter_slide_image_is_data_url(app):
    a = QmlSlideAdapter()
    r = get_shared_renderer()
    pixmap = r.render_slide(_slide(), _profile(), REFERENCE_SIZE)
    a.update_from_pixmap(pixmap)
    assert a.slideImage.startswith("data:image/png;base64,")
    assert len(a.slideImage) > 1000


def test_qml_adapter_clear_removes_pixmap(app):
    a = QmlSlideAdapter()
    r = get_shared_renderer()
    a.update_from_pixmap(r.render_slide(_slide(), _profile(), REFERENCE_SIZE))
    assert a.hasSlide is True
    assert a.slideImage != ""
    a.clear()
    assert a.hasSlide is False
    assert a.slideImage == ""


def test_qml_adapter_update_background_clears_pixmap(app):
    a = QmlSlideAdapter()
    r = get_shared_renderer()
    a.update_from_pixmap(r.render_slide(_slide(), _profile(), REFERENCE_SIZE))
    a.update_background(_profile())
    assert a.slideImage == ""
    assert a.hasSlide is False


def test_pixmap_roundtrip_matches_original(app):
    """The data URL decodes to the same pixels as the source pixmap."""
    r = get_shared_renderer()
    pixmap = r.render_slide(_slide(), _profile(), REFERENCE_SIZE)
    a = QmlSlideAdapter()
    a.update_from_pixmap(pixmap)
    # Extract base64 part
    b64 = a.slideImage.split(",", 1)[1]
    raw = base64.b64decode(b64)
    decoded = QImage.fromData(raw, "PNG")
    assert decoded.size() == pixmap.size()
    # Sample pixels
    original = pixmap.toImage()
    for x, y in [(10, 10), (960, 540), (1500, 900)]:
        assert original.pixelColor(x, y) == decoded.pixelColor(x, y)


def test_image_slide_skips_title_band(app, tmp_path):
    """Image slides have no title band; the pixmap is just the image."""
    from PySide6.QtGui import QColor, QImage
    img = tmp_path / "x.png"
    source_image = QImage(
        100, 100, QImage.Format.Format_RGB32
    )
    source_color = QColor(1, 2, 3)

    source_image.fill(source_color)
    assert source_image.save(str(img))

    image_slide = ManualSlide(
        slide_id="img", title="Some Title", body="",
        slide_number=1, total_slides=1, kind="image",
        image_path=str(img),
    )
    r = get_shared_renderer()
    frame = r.render_slide(image_slide, _profile(), REFERENCE_SIZE)
    # Top band should be background color (no title text drawn)
    rendered = frame.toImage()

    img_color = rendered.pixelColor(960, 30)
    bg = rendered.pixelColor(10, 10)

    assert img_color == source_color, (
        "Image should extend to the top of the slide without "
        "being displaced by a title band."
    )