"""Authoritative text measurement, wrapping, fitting and positioning.

The builder decides what content belongs on a slide. This engine decides how
that content occupies the slide's body region. The renderer only paints this
calculated result; it must not run a second fitting algorithm.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QRectF
from PySide6.QtGui import QFont, QFontMetricsF

from content.models import PresentationProfile, SourceBlock
from .typography import TypographyContext

REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080


@dataclass(frozen=True)
class LayoutLine:
    text: str
    x: float
    baseline: float
    width: float
    block_index: int


@dataclass(frozen=True)
class LayoutResult:
    font: QFont
    font_size: float
    requested_font_size: float
    min_font_size: float
    body_rect: QRectF
    content_rect: QRectF
    lines: tuple[LayoutLine, ...]
    content_height: float
    line_height: float
    fits: bool
    overflow_width: bool
    overflow_height: bool
    wrapped_line_count: int
    warning: Optional[str] = None


@dataclass(frozen=True)
class _MeasuredLine:
    text: str
    width: float
    block_index: int


class LayoutEngine:
    def __init__(self, profile: PresentationProfile):
        self.profile = profile
        self.typography = TypographyContext(profile)

    @staticmethod
    def _normalise_body(body: str) -> str:
        return (body or "").replace("\r\n", "\n").replace("\r", "\n")

    def _body_rect(self, target_size: tuple[int, int]) -> tuple[QRectF, QRectF, float, float]:
        width, height = target_size
        sx, sy = width / REFERENCE_WIDTH, height / REFERENCE_HEIGHT
        minscale = min(sx, sy)
        x = max(0.0, min(1.0, self.profile.body_x_fraction)) * width
        y = max(0.0, min(1.0, self.profile.body_y_fraction)) * height
        wfrac = max(0.05, min(1.0, self.profile.body_width_fraction))
        hfrac = max(0.05, min(1.0, self.profile.body_height_fraction))
        body_w = min(width - x, wfrac * width)
        body_h = min(height - y, hfrac * height)
        body = QRectF(x, y, max(1.0, body_w), max(1.0, body_h))
        # Clamp margins to the body region so pathological settings cannot
        # move the content rectangle outside its parent area.
        left = min(max(0.0, self.profile.margin_left * sx), max(0.0, body.width() - 1.0))
        right = min(max(0.0, self.profile.margin_right * sx), max(0.0, body.width() - left - 1.0))
        top = min(max(0.0, self.profile.margin_top * sy), max(0.0, body.height() - 1.0))
        bottom = min(max(0.0, self.profile.margin_bottom * sy), max(0.0, body.height() - top - 1.0))
        content = QRectF(body.x() + left, body.y() + top,
                         max(1.0, body.width() - left - right),
                         max(1.0, body.height() - top - bottom))
        return body, content, sx, sy

    @staticmethod
    def _block_kinds(source_blocks: tuple[SourceBlock, ...], count: int) -> list[str]:
        kinds = [getattr(block, "kind", "paragraph") for block in source_blocks]
        return (kinds + ["paragraph"] * count)[:count]

    @staticmethod
    def _split_blocks(body: str) -> list[str]:
        # A blank line is a source-block/stanza separator; single newlines are
        # deliberate lyric lines and must remain line boundaries.
        return [part for part in body.split("\n\n") if part.strip()]

    def _wrap_line(self, text: str, metrics: QFontMetricsF, width: float) -> list[str]:
        if not self.profile.word_wrap or not text:
            return [text]
        # Split on ordinary spaces only. A non-breaking space remains inside
        # a token and therefore keeps the adjacent words together.
        words = [word for word in text.split(" ") if word]
        if not words:
            return [""]
        result: list[str] = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if not current or metrics.horizontalAdvance(candidate) <= width:
                current = candidate
                continue
            result.append(current)
            current = word
            if metrics.horizontalAdvance(current) > width and self.profile.break_long_words:
                pieces: list[str] = []
                piece = ""
                for char in current:
                    test = piece + char
                    if piece and metrics.horizontalAdvance(test) > width:
                        pieces.append(piece)
                        piece = char
                    else:
                        piece = test
                if piece:
                    pieces.append(piece)
                result.extend(pieces[:-1])
                current = pieces[-1] if pieces else word
        if current:
            result.append(current)
        return result or [""]

    def _measure_at_size(self, body: str, point_size: float, content_rect: QRectF,
                         scale_y: float, source_blocks: tuple[SourceBlock, ...]):
        font = self.typography.font(point_size)
        metrics = QFontMetricsF(font)
        leading = max(0.8, min(2.5, float(self.profile.line_leading)))
        line_height = max(1.0, metrics.lineSpacing() * leading)
        paragraph_gap = max(0.0, self.profile.paragraph_spacing * scale_y)
        stanza_gap = max(0.0, self.profile.stanza_spacing * scale_y)
        blocks = self._split_blocks(body)
        kinds = self._block_kinds(source_blocks, len(blocks))
        measured: list[_MeasuredLine] = []
        cursor_y = 0.0
        max_width = 0.0
        for block_idx, block in enumerate(blocks):
            source_lines = block.split("\n")
            for source_line in source_lines:
                wrapped = self._wrap_line(source_line, metrics, content_rect.width())
                for line in wrapped:
                    line_width = metrics.horizontalAdvance(line)
                    measured.append(_MeasuredLine(line, line_width, block_idx))
                    max_width = max(max_width, line_width)
                    cursor_y += line_height
            if block_idx < len(blocks) - 1:
                kind = kinds[block_idx]
                cursor_y += stanza_gap if kind == "stanza" else paragraph_gap
        return font, metrics, measured, line_height, cursor_y, max_width

    def calculate(self, body: str, target_size: tuple[int, int] = (1920, 1080),
                  source_blocks: tuple[SourceBlock, ...] = ()) -> LayoutResult:
        body_rect, content_rect, sx, sy = self._body_rect(target_size)
        if not (body or "").strip():
            font_size = max(1.0, self.profile.base_point_size * min(sx, sy))
            font = self.typography.font(font_size)
            return LayoutResult(font, font_size, font_size, font_size,
                                body_rect, content_rect, (), 0, 0, True,
                                False, False, 0, None)

        scale = min(sx, sy)
        requested = max(1.0, float(self.profile.base_point_size) * scale)
        minimum = min(requested, max(1.0, float(self.profile.min_font_point_size) * scale))

        def evaluate(size):
            return self._measure_at_size(body, size, content_rect, sy, source_blocks)

        measured = evaluate(requested)

        def fits(data):
            _font, _metrics, _lines, _line_h, height, max_width = data
            # Even with wrapping enabled, an unbreakable token (for example
            # a URL or a non-breaking-space phrase) may still exceed the box.
            return height <= content_rect.height() and max_width <= content_rect.width()

        chosen_size = requested
        chosen = measured
        if not fits(measured) and self.profile.auto_font_reduction and minimum < requested:
            lo = minimum
            hi = requested
            best = None
            # Search to 0.5 pt precision. The selected/requested size remains
            # untouched in the profile; only the effective render size changes.
            for _ in range(24):
                mid = (lo + hi) / 2.0
                trial = evaluate(mid)
                if fits(trial):
                    best = (mid, trial)
                    lo = mid
                else:
                    hi = mid
                if hi - lo < 0.5:
                    break
            if best is not None:
                chosen_size, chosen = best
            else:
                chosen_size = minimum
                chosen = evaluate(minimum)

        font, metrics, raw_lines, line_height, content_height, max_width = chosen
        overflow_width = max_width > content_rect.width() + 0.5
        overflow_height = content_height > content_rect.height() + 0.5
        # Wrapping handles ordinary long lines. An unbreakable token can
        # still exceed the width, so width overflow always makes the result
        # unfit regardless of the wrapping setting.
        is_fit = not overflow_height and not overflow_width

        valign = (self.profile.vertical_alignment or "middle").lower()
        if not is_fit or valign == "top":
            y = content_rect.y()
        elif valign == "bottom":
            y = content_rect.y() + content_rect.height() - content_height
        else:
            y = content_rect.y() + (content_rect.height() - content_height) / 2.0
        y = max(content_rect.y(), y)

        print("ALIGN:", repr(self.profile.alignment), "VALIGN:", repr(self.profile.vertical_alignment))
        laid: list[LayoutLine] = []
        line_y = y
        for item in raw_lines:
            if self.profile.alignment == "left":
                x = content_rect.x()
            elif self.profile.alignment == "right":
                x = content_rect.x() + content_rect.width() - item.width
            else:
                x = content_rect.x() + (content_rect.width() - item.width) / 2.0
            baseline = line_y + (line_height - metrics.height()) / 2.0 + metrics.ascent()
            laid.append(LayoutLine(item.text, x, baseline, item.width, item.block_index))
            line_y += line_height
            # Add block gap after the last source line of each block.
            next_idx = len(laid)
            if next_idx < len(raw_lines) and raw_lines[next_idx].block_index != item.block_index:
                kinds = self._block_kinds(source_blocks, len(self._split_blocks(body)))
                gap = (self.profile.stanza_spacing if kinds[item.block_index] == "stanza"
                       else self.profile.paragraph_spacing) * sy
                line_y += max(0.0, gap)

        warning = None if is_fit else (
            "Text exceeds the available body area at the configured minimum font size. "
            "Increase the body area, reduce content, or lower the minimum font size."
        )
        return LayoutResult(
            font=font, font_size=chosen_size, requested_font_size=requested,
            min_font_size=minimum, body_rect=body_rect, content_rect=content_rect,
            lines=tuple(laid), content_height=content_height, line_height=line_height,
            fits=is_fit, overflow_width=overflow_width, overflow_height=overflow_height,
            wrapped_line_count=len(laid), warning=warning,
        )
