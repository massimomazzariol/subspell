"""Keep a bounded set of Qt-rendered caption rows across roll-up frames."""
from collections import OrderedDict
from dataclasses import astuple
from math import ceil

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPixmap, QPainter
from live_subtitles import renderer

_rows = OrderedDict()


def paint(p, rect, lines, ap, opacity=1.0, scroll=0.0, outgoing=None):
    # Background unions and overlapping glyphs require the original whole-block pass.
    ratio = p.device().devicePixelRatioF()
    height = renderer.block_height(ap, 1)
    step = renderer.line_height(ap)
    width = ceil(rect.width() * ratio)
    pixels = width * ceil(height * ratio)
    if (ap.background != "none" or ap.line_spacing < 1 or ap.shadow_offset < 0
            or pixels > 1_000_000 or pixels <= 0):
        return renderer.paint_captions(p, rect, lines, ap, opacity, scroll, outgoing)
    style = (astuple(ap), rect.width(), ratio)

    def row(line, shift, alpha):
        if not line:
            return
        key = (style, str(line), tuple(getattr(line, "runs", ()) or ()))
        pix = _rows.get(key)
        if pix is None:
            pix = QPixmap(width, ceil(height * ratio))
            pix.setDevicePixelRatio(ratio)
            pix.fill(Qt.transparent)
            with QPainter(pix) as target:
                renderer.paint_captions(target, QRectF(0, 0, rect.width(), height), [line], ap)
            _rows[key] = pix
            if len(_rows) > 8:
                _rows.popitem(last=False)
        else:
            _rows.move_to_end(key)
        p.setOpacity(alpha)
        p.drawPixmap(QPointF(rect.left(), rect.bottom() - height + shift * step), pix)

    p.save()
    try:
        if outgoing and scroll > 0:
            row(outgoing, scroll - len(lines), opacity * scroll * scroll)
        for i, line in enumerate(lines):
            row(line, scroll - len(lines) + 1 + i, opacity)
    finally:
        p.restore()
