"""Regression tests for the single text layout/fitting engine."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from content.models import PresentationProfile
from presentation.layout_engine import LayoutEngine


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


def test_word_wrap_on_wraps_long_text(app):
    profile = PresentationProfile(
        name="wrap", base_point_size=64, word_wrap=True,
        auto_font_reduction=False, margin_left=120, margin_right=120,
        margin_top=100, margin_bottom=100,
    )
    result = LayoutEngine(profile).calculate(
        "This is a deliberately long sentence that should wrap into multiple lines on the slide.",
        (900, 506),
    )
    assert result.wrapped_line_count > 1


def test_word_wrap_off_preserves_long_line_and_reports_width_overflow(app):
    profile = PresentationProfile(
        name="no-wrap", base_point_size=64, word_wrap=False,
        auto_font_reduction=False,
    )
    text = "This sentence is deliberately very long and must remain a single line when wrapping is disabled."
    result = LayoutEngine(profile).calculate(text, (800, 450))
    assert result.wrapped_line_count == 1
    assert result.overflow_width
    assert not result.fits


def test_auto_reduction_never_exceeds_requested_size(app):
    profile = PresentationProfile(
        name="fit", base_point_size=100, min_font_point_size=20,
        word_wrap=False, auto_font_reduction=True,
    )
    text = "A very long line " * 35
    result = LayoutEngine(profile).calculate(text, (900, 506))
    assert result.font_size <= result.requested_font_size
    assert result.font_size >= result.min_font_size


def test_disabling_auto_reduction_keeps_requested_size(app):
    profile = PresentationProfile(
        name="fixed", base_point_size=90, min_font_point_size=20,
        word_wrap=False, auto_font_reduction=False,
    )
    result = LayoutEngine(profile).calculate("A very long line " * 35, (800, 450))
    assert result.font_size == result.requested_font_size
    assert not result.fits


def test_middle_and_bottom_alignment_move_text_block(app):
    body = "Two short lines\nSecond line"
    common = dict(name="alignment", base_point_size=42,
                  margin_left=120, margin_right=120,
                  margin_top=100, margin_bottom=100,
                  auto_font_reduction=False)
    top = LayoutEngine(PresentationProfile(**common, vertical_alignment="top")).calculate(body)
    middle = LayoutEngine(PresentationProfile(**common, vertical_alignment="middle")).calculate(body)
    bottom = LayoutEngine(PresentationProfile(**common, vertical_alignment="bottom")).calculate(body)
    assert top.lines[0].baseline < middle.lines[0].baseline < bottom.lines[0].baseline


def test_body_region_can_be_positioned_as_lower_third(app):
    profile = PresentationProfile(
        name="lower", base_point_size=40,
        body_y_fraction=0.55, body_height_fraction=0.35,
        margin_top=20, margin_bottom=20,
    )
    result = LayoutEngine(profile).calculate("Lower-third text")
    assert result.body_rect.y() >= 1080 * 0.55
    assert result.content_rect.height() < 1080 * 0.35


def test_default_leading_is_normal(app):
    assert PresentationProfile(name="default").line_leading == 1.0


def test_unbreakable_token_overflow_is_reported_even_with_wrap_enabled(app):
    profile = PresentationProfile(
        name="unbreakable", base_point_size=40, word_wrap=True,
        break_long_words=False, auto_font_reduction=False,
        margin_left=100, margin_right=100,
    )
    result = LayoutEngine(profile).calculate("W" * 200, (800, 450))
    assert result.overflow_width
    assert not result.fits
