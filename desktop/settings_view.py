"""Look and structure of the settings window. Storage and signals are in SettingsWindow.
What belongs here and what does not: docs/STYLE-GUIDE.md."""
from dataclasses import replace

from math import pi, sin

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetricsF, QGuiApplication, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFontComboBox, QFrame, QGridLayout, QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from live_subtitles import DISPLAY_NAME, PUBLISHER, REPOSITORY, __version__ as VERSION, paths
from live_subtitles.captions import CaptionBuilder
from live_subtitles.renderer import block_height, paint_captions, text_width_fn
from live_subtitles.settings import PRESETS, matching_preset, preset_appearance
from live_subtitles.settings_window import ColorButton, SettingsWindow, _guard_wheel
from memory import Meter
from store import MODELS
from translation import PAIRS

WINDOW = QSize(960, 780)
MINIMUM = QSize(800, 420)
SCREEN_MARGIN = 80
MARGIN, ROW_PAD, TEXT_GAP = 28, 12, 24
CONTROL_W, VALUE_W = 230, 34
CARD_PAD, CARD_GAP, HEADING_GAP = 18, 20, 8
PREVIEW_H, WAVE_H, WAVE_STEP, WAVE_W = 150, 90, 12, 5
STYLE_COLUMNS, STYLE_H, STYLE_TEXT, STYLE_NAME_H = 4, 68, 22, 24
PILL, KNOB_INSET, WORD_W = QSize(40, 22), 4, 34
RADIUS, CARD_RADIUS = 8, 12
MENU_W, MENU_PAD, TILE, GLYPH = 200, 12, 30, 16
# No tint: the color comes from the page that is open.
DARK = dict(window="#1F1F1F", menu="#171717", hover="#2B2B2B", card="#2B2B2B", text="#FFFFFF", hint="#B8B8B8",
            line="#3B3B3B", off="#9C9C9C")
LIGHT = dict(window="#F3F3F3", menu="#E8E8E8", hover="#DADADA", card="#FFFFFF", text="#1A1A1A", hint="#5A5A5A",
             line="#E2E2E2", off="#6E6E6E")
# The preview shows both, because subtitles lie on dark and on bright scenes.
SCENE_DARK, SCENE_BRIGHT = "#0D0D0D", "#F7F7F7"
TILE_SCENE, TILE_TEXT = "#575757", "#FFFFFF"  # gray, so that black boxes and shadows show
WAVE = ("#FF6B4A", "#3DB2FF", "#FFC931", "#FF85B8")
WAVE_GAP = 40  # free space on each side of the sample text
SAMPLE = "Easy to read?"
OFF_TEXT = "Turn it on to read what this PC plays."
# Key, title, icon (Windows icon font), its color on dark and on light: loudspeaker, captions, palette, keyboard, chip, information.
PAGES = (("listening", "Listening", "\ue767", "#FF6B4A", "#C93A1B"), ("captions", "Captions", "\ue7f0", "#3DB2FF", "#0A66C2"),
         ("look", "Appearance", "\ue790", "#FFC931", "#8F6000"), ("more", "Shortcuts", "\ue765", "#FF85B8", "#B8216B"),
         ("models", "Models", "\ue950", "#B79CFF", "#6A45C7"), ("about", "About", "\ue946", "#C8C8C8", "#5A5A5A"))
# What it is, what it does here, license, where the license is stated. All checked on 25 December 2026.
LICENSES = (
    (DISPLAY_NAME, f"This app. Copyright 2026 {PUBLISHER}.", "GPL 3", f"{REPOSITORY}/blob/main/NOTICE.md"),
    ("Live Subtitles by Nymbo", "The app this one grew from.", "MIT", "https://github.com/Nymbo/Live-Subtitles"),
    ("Nemotron 3.5 and Nemotron 3 diarization", "Speech models by NVIDIA.", "OpenMDW 1.1", "https://openmdw.ai/license/1-1/"),
    ("Cohere Transcribe 2.0", "Speech model by Cohere.", "Apache 2.0", "https://huggingface.co/CohereLabs/cohere-transcribe-2.0"),
    ("TinyASR", "Writes some languages at once. By Telegram.", "Apache 2.0", "https://github.com/dkaraush/tinyasr"),
    ("Silero VAD", "Finds where someone speaks.", "MIT", "https://github.com/snakers4/silero-vad"),
    ("parakeet.cpp", "Runs the NVIDIA models.", "MIT", "https://github.com/mudler/parakeet.cpp"),
    ("transcribe.cpp", "Runs the Cohere model.", "MIT", "https://github.com/handy-computer/transcribe.cpp"),
    ("parakeet-rs", "Part of the caption code.", "MIT", "https://github.com/altunenes/parakeet-rs"),
    ("Qt for Python", "Draws the windows.", "LGPL 3", "https://doc.qt.io/qtforpython-6/licenses.html"),
    ("FLEURS", "The voices of the sample, shortened. Conneau et al.", "CC BY 4.0", "https://huggingface.co/datasets/google/fleurs"),
)
if PAIRS:  # translation is unfinished, and the packaged app has none
    LICENSES += (
        ("OPUS-MT", "Translates German to Italian. University of Helsinki.", "Apache 2.0", "https://huggingface.co/Helsinki-NLP/opus-mt-de-it"),
        ("Argos Translate packages", "The other translations.", "Not settled", "https://github.com/argosopentech/argospm-index"),
        ("CTranslate2 and SentencePiece", "Run the translations.", "MIT, Apache 2.0", "https://github.com/OpenNMT/CTranslate2"),
    )
# Where the sound goes: part, title, column and row of its box. The arrows name the parts they join.
FLOW = (("sound", "Sound of this PC", 0, 1.5), ("live", "Words at once", 1, 0), ("tiny", "Some languages at once", 1, 1),
        ("second", "Correction", 1, 2), ("voices", "Voice colors", 1, 3), ("subtitles", "Subtitles", 2, 1.5), ("translation", "Translation", 2, 2.5))
ARROWS = (("sound", "live"), ("sound", "tiny"), ("tiny", "subtitles"), ("sound", "second"),
          ("sound", "voices"), ("live", "subtitles"), ("second", "subtitles"),
          ("voices", "subtitles"), ("subtitles", "translation"))
if not PAIRS:
    FLOW, ARROWS = FLOW[:-1], ARROWS[:-1]
FLOW_ROWS, FLOW_BOX_H, FLOW_ROW_GAP, FLOW_COLUMN_GAP, FLOW_PAD, ARROW = 4, 52, 14, 40, 4, 5
FLOW_WIDTHS = (0.28, 0.44, 0.28)  # the longest names are in the middle
FAINT = 0.5
MODELS_REFRESH_MS = 1000
# What a model does now. Lit ones work, waiting ones will soon.
STATES = dict(checking="Checking the file…", loading="Loading into memory…", working="● In use", light="● In use, less often",
              slow="Paused, the graphics card is too slow", failed="Stopped", card="Needs the graphics card",
              busy="Paused, the processor is too slow", unneeded="Not needed for this language",
              rests="Resting while the correction works")
LIT, WAITING = ("working", "light"), ("checking", "loading")
READY, STARTING = "Ready", "Starting…"
# Where the parts run. The words move to the processor without a suitable graphics card.
PLACES = (("card", "Graphics card", ("live", "second", "voices")), ("processor", "Processor", ("live", "tiny", "window")))
WINDOW_PART = "Window and subtitles"
# The states above in one word.
SHORT = dict(checking="Loading", loading="Loading", working="Working", light="Working", slow="Paused", busy="Paused", failed="Stopped",
             card="Not used", unneeded="Not used", rests="Resting")
PLACE_GAP, METER_GAP, BAR_H, BAR_LEAST = 36, 6, 8, 3
GB, MB = 1e9, 1e6
GIB = 1 << 30  # Windows calls this a GB of memory
ICON_FONTS = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]  # Windows 11, Windows 10
TITLE_FONTS = "'Segoe UI Variable Display', 'Segoe UI'"
SIDES = (("left", "Left"), ("center", "Center"), ("right", "Right"))
HOTKEYS = (("toggle", "Turn listening on or off"), ("visibility", "Show or hide the subtitles"),
           ("lock", "Lock or unlock their position"))
RUNNING = ("loading", "live")


def colors():
    dark = QGuiApplication.styleHints().colorScheme() != Qt.ColorScheme.Light
    return DARK if dark else LIGHT


def shade(page):
    return QColor(page[3] if colors() is DARK else page[4])


# Without this a style sheet stops the window's accent from reaching switches and sliders.
QGuiApplication.setAttribute(Qt.ApplicationAttribute.AA_UseStyleSheetPropagationInWidgetStyles)


def ink(accent):
    return "#000000" if accent.lightness() > 140 else "#FFFFFF"


def tile(glyph, color, ratio):
    pix = QPixmap(QSize(TILE, TILE) * ratio)
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(0, 0, TILE, TILE), RADIUS, RADIUS)
        font = QFont(ICON_FONTS)
        font.setPixelSize(GLYPH)
        p.setFont(font)
        p.setPen(QColor(ink(color)))
        p.drawText(QRectF(0, 0, TILE, TILE), Qt.AlignmentFlag.AlignCenter, glyph)
    icon = QIcon(pix)
    icon.addPixmap(pix, QIcon.Mode.Selected)  # Qt would tint it
    return icon


def style(c, accent):
    return f"""
        #settings, #body {{ background: {c['window']}; }}
        #settings QLabel {{ color: {c['text']}; background: transparent; font-size: 14px; }}
        #settings QLabel#hint {{ color: {c['hint']}; font-size: 12px; }}
        #settings QLabel#title {{ font-family: {TITLE_FONTS}; font-size: 30px; font-weight: 600; }}
        #settings QLabel#heading {{ font-size: 15px; font-weight: 600; }}
        #settings QLabel#app {{ font-family: {TITLE_FONTS}; font-size: 18px; padding: 8px; font-weight: 600; }}
        QFrame#card {{ background: {c['card']}; border: none; border-radius: {CARD_RADIUS}px; }}
        QFrame#rule {{ background: {c['line']}; border: none; }}
        #menu {{ background: {c['menu']}; }}
        #menu QListWidget {{ background: transparent; border: none; outline: none; color: {c['text']}; font-size: 14px; }}
        #menu QListWidget::item {{ padding: 6px 8px; border: 1px solid transparent; border-radius: {RADIUS}px; }}
        #menu QListWidget::item:hover {{ background: {c['hover']}; }}
        #menu QListWidget::item:selected {{ background: {accent.name()}; color: {ink(accent)}; }}
        #menu QListWidget::item:focus {{ border-color: {c['text']}; }}
        QPushButton#side:checked {{ background: {accent.name()}; color: {ink(accent)}; border: 1px solid {accent.name()};
                                    border-radius: {RADIUS - 2}px; padding: 5px 12px; }}
    """


class Preview(QWidget):
    """The chosen look, painted by the overlay's own renderer."""

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.setFixedHeight(PREVIEW_H)
        self.setAccessibleName("Subtitle preview")

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(SCENE_DARK))
        p.fillRect(QRectF(w / 2, 0, w / 2, h), QColor(SCENE_BRIGHT))
        look, lay = self.settings.appearance, self.settings.layout
        height = block_height(look, 1)
        width = text_width_fn(look, lay.width)
        scale = min(1.0, h / height)
        font = QFont(look.font_family)
        font.setPixelSize(max(1, round(look.font_size * scale)))
        free = QFontMetricsF(font).horizontalAdvance(SAMPLE) / 2 + WAVE_GAP
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for i, x in enumerate(range(0, w, WAVE_STEP)):  # a calm voice, one color for each speaker
            if abs(x - w / 2) < free:
                continue
            size = WAVE_W + (WAVE_H - WAVE_W) * abs(sin(i * 0.9)) * sin(i * 0.23) ** 2
            p.setBrush(QColor(WAVE[int(i * 0.23 / pi) % len(WAVE)]))
            p.drawRoundedRect(QRectF(x, (h - size) / 2, WAVE_W, size), WAVE_W / 2, WAVE_W / 2)
        p.restore()
        builder = CaptionBuilder(1, len(SAMPLE), lay.mode, False, fits=width)
        builder.add(SAMPLE.split(), "", 0)
        p.scale(scale, scale)
        paint_captions(p, QRectF(0, (h / scale - height) / 2, w / scale, height), builder.display_lines(), look)


class StyleTile(QPushButton):
    """A ready-made look, shown as it is."""

    def __init__(self, name, look):
        super().__init__(name, checkable=True)
        self.look = look
        self.setFixedHeight(STYLE_H)
        self.setToolTip(name)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent, on = self.palette().accent().color(), self.isChecked() or self.hasFocus()
        p.setPen(QPen(accent if on else QColor(colors()["line"]), 2 if on else 1))
        p.setBrush(QColor(TILE_SCENE))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), RADIUS, RADIUS)
        scale, height = STYLE_TEXT / self.look.font_size, block_height(self.look, 1)
        room = self.height() - STYLE_NAME_H
        p.save()
        p.scale(scale, scale)
        paint_captions(p, QRectF(0, (room / scale - height) / 2 + 2 / scale, self.width() / scale, height), ["Subtitle"], self.look)
        p.restore()
        p.setPen(QColor(TILE_TEXT))
        p.drawText(QRectF(0, room - 2, self.width(), STYLE_NAME_H), Qt.AlignmentFlag.AlignCenter, self.text())


class Switch(QCheckBox):
    """A checkbox drawn as a switch with the word beside it, so every binding of QCheckBox still applies."""

    def sizeHint(self):
        return QSize(WORD_W + PILL.width(), PILL.height() + 2)

    minimumSizeHint = sizeHint

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, accent, on = colors(), self.palette().accent().color(), self.isChecked()
        if not self.isEnabled():
            p.setOpacity(0.4)
        p.setPen(QColor(c["text"] if on else c["hint"]))
        p.drawText(QRectF(0, 0, WORD_W - 8, self.height()), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   "On" if on else "Off")
        r = QRectF(self.width() - PILL.width(), (self.height() - PILL.height()) / 2, PILL.width(), PILL.height())
        r.adjust(1, 1, -1, -1)
        p.setPen(QPen(QColor(c["text"]) if self.hasFocus() else accent if on else QColor(c["off"]),
                      2 if self.hasFocus() else 1))
        p.setBrush(accent if on else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 2 * KNOB_INSET
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ink(accent)) if on else QColor(c["off"]))
        p.drawEllipse(QRectF(r.right() - KNOB_INSET - d if on else r.left() + KNOB_INSET, r.top() + KNOB_INSET, d, d))


class Slider(QSlider):
    """A whole number with its value beside it."""

    def __init__(self, lo, hi, step=1):
        super().__init__(Qt.Orientation.Horizontal)
        self.setRange(lo, hi)
        self.setSingleStep(step)
        self.value_label = QLabel(alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.value_label.setFixedWidth(VALUE_W)
        _guard_wheel(self)


class Swatch(ColorButton):
    """Shows the color itself. The code is for people who look for it."""

    def set_value(self, value):
        super().set_value(value)
        self.setToolTip(self.text())
        self.setText("Change")
        self.setFixedWidth(PILL.width() * 2)


class Flow(QWidget):
    """Which part gets the sound from where. Colored: at work. Dashed: switched on, but not at work yet. Faint: off."""

    def __init__(self, names):
        super().__init__()
        self.names, self.working, self.waiting = names, set(), set()
        self.setFixedHeight(FLOW_ROWS * FLOW_BOX_H + (FLOW_ROWS - 1) * FLOW_ROW_GAP + 2 * ROW_PAD)
        self.setAccessibleName("How it works")
        self.setAccessibleDescription("The sound goes to the models at once: one writes the words, one writes them in some languages, one corrects them, "
                                      "one tells the voices apart. Together they make the subtitles.")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, accent = colors(), self.palette().accent().color()
        room = self.width() - 2 - (len(FLOW_WIDTHS) - 1) * FLOW_COLUMN_GAP
        boxes = {key: QRectF(1 + col * FLOW_COLUMN_GAP + sum(FLOW_WIDTHS[:col]) * room, ROW_PAD + row * (FLOW_BOX_H + FLOW_ROW_GAP),
                             FLOW_WIDTHS[col] * room, FLOW_BOX_H)
                 for key, _, col, row in FLOW}
        for a, b in ARROWS:
            lit = {a, b} <= self.working
            p.setOpacity(1 if lit else FAINT)
            p.setPen(QPen(accent if lit else QColor(c["off"]), 1.5))
            one, two = boxes[a], boxes[b]
            if one.left() == two.left():
                start, end = QPointF(one.center().x(), one.bottom()), QPointF(two.center().x(), two.top())
                p.drawLine(start, end)
                p.drawLine(end, end + QPointF(-ARROW, -ARROW))
                p.drawLine(end, end + QPointF(ARROW, -ARROW))
                continue
            start, end = QPointF(one.right(), one.center().y()), QPointF(two.left(), two.center().y())
            bend = (start.x() + end.x()) / 2
            p.drawPolyline([start, QPointF(bend, start.y()), QPointF(bend, end.y()), end])
            p.drawPolyline([end + QPointF(-ARROW, -ARROW), end, end + QPointF(-ARROW, ARROW)])
        for key, title, *_ in FLOW:
            box, on, soon = boxes[key], key in self.working, key in self.waiting
            p.setOpacity(1 if on or soon else FAINT)
            p.setPen(QPen(accent if on or soon else QColor(c["off"]), 2 if on else 1,
                          Qt.PenStyle.DashLine if soon and not on else Qt.PenStyle.SolidLine))
            p.setBrush(QColor(c["window"]))
            p.drawRoundedRect(box, RADIUS, RADIUS)
            name = self.names.get(key, "")
            font = QFont(self.font())
            font.setPixelSize(14)
            p.setFont(font)
            p.setPen(QColor(c["text"]))
            line = box.adjusted(FLOW_PAD, 7 if name else 0, -FLOW_PAD, 0 if not name else -box.height() / 2 + 4)
            p.drawText(line, Qt.AlignmentFlag.AlignCenter, title)
            if name:
                font.setPixelSize(12)
                p.setFont(font)
                p.setPen(QColor(c["hint"]))
                p.drawText(box.adjusted(FLOW_PAD, box.height() / 2 - 2, -FLOW_PAD, -5), Qt.AlignmentFlag.AlignCenter, name)


class Bar(QWidget):
    """How full something is. Colored: this app. Gray: other programs."""

    def __init__(self):
        super().__init__()
        self.own = self.all = 0.
        self.setFixedHeight(BAR_H)

    def show_share(self, share):
        total = share.total or 1
        self.own = min(1., share.own / total)
        self.all = min(1., max(self.own, share.all / total))
        self.setAccessibleDescription(f"This app {self.own:.0%}, all programs {self.all:.0%}")
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        c = colors()
        for part, color in ((1., c["line"]), (self.all, c["off"]), (self.own, self.palette().accent().color())):
            if part:
                p.setBrush(QColor(color))
                p.drawRoundedRect(QRectF(0, 0, max(BAR_LEAST, part * self.width()), BAR_H), BAR_H / 2, BAR_H / 2)


def number(value):
    """One decimal, with a comma as in all texts of the app."""
    return f"{value:.1f}".replace(".", ",")


def size_text(size):
    return f"{number(size / GB)} GB" if size >= GB else f"{max(1, round(size / MB))} MB"


def hint(text):
    return QLabel(text, objectName="hint", wordWrap=True)


class Rows(QWidget):
    """One page: a heading, and below it a card with settings divided by thin lines."""

    def __init__(self):
        super().__init__(objectName="body")
        self.page = QVBoxLayout(self)
        self.page.setContentsMargins(MARGIN, 0, MARGIN, MARGIN)
        self.page.setSpacing(CARD_GAP)

    def card(self, heading, note=""):
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(QLabel(heading, objectName="heading"))
        if note:
            text.addWidget(hint(note))
        group = QVBoxLayout()
        group.setSpacing(HEADING_GAP)
        group.addLayout(text)
        self.page.addLayout(group)
        frame = QFrame(objectName="card")
        self.col = QVBoxLayout(frame)
        self.col.setContentsMargins(CARD_PAD, 4, CARD_PAD, 4)
        self.col.setSpacing(0)
        group.addWidget(frame)

    def row(self, title, control, note=""):
        """Returns the whole row with its dividing line, so that it can be hidden."""
        whole = QWidget()
        stack = QVBoxLayout(whole)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(0)
        if self.col.count():
            stack.addWidget(QFrame(objectName="rule", fixedHeight=1))
        line = QHBoxLayout()
        line.setContentsMargins(0, ROW_PAD, 0, ROW_PAD)
        line.setSpacing(TEXT_GAP)
        stack.addLayout(line)
        self.col.addWidget(whole)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(QLabel(title))
        if note:
            text.addWidget(hint(note))
        line.addLayout(text, 1)
        control.setAccessibleName(title)
        control.setAccessibleDescription(note)
        if isinstance(control, Slider):
            control.setFixedWidth(CONTROL_W - VALUE_W - 6)
            pair = QHBoxLayout()
            pair.setSpacing(6)
            pair.addWidget(control)
            pair.addWidget(control.value_label)
            line.addLayout(pair)
            return whole
        if isinstance(control, (QComboBox, QKeySequenceEdit)):
            control.setFixedWidth(CONTROL_W)
        line.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        return whole


class SettingsView(SettingsWindow):
    logs_requested = Signal()
    sample_requested = Signal()
    listen_requested = Signal()
    place_requested = Signal(str)

    def __init__(self, settings, devices_fn, downloads=None):
        # A Dialog, because for a plain Window Qt asks Direct3D 9 for the graphics card, which took 5 s with AMD's driver.
        super().__init__(None, Qt.WindowType.Dialog | Qt.WindowType.WindowMinMaxButtonsHint
                         | Qt.WindowType.WindowCloseButtonHint)
        self.setObjectName("settings")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(DISPLAY_NAME)
        self.setMinimumSize(MINIMUM)
        self.resize(WINDOW.boundedTo(self.screen().availableSize() - QSize(SCREEN_MARGIN, SCREEN_MARGIN)))
        self.s = settings
        self.devices_fn = devices_fn
        self.downloads = downloads
        self._loading = False
        self.widgets, self.key_edits = {}, {}

        self.listen = Switch()
        self.listen.setAccessibleName("Live subtitles")
        self.listen.clicked.connect(self.listen_requested)
        self.state_label = hint("")
        self.sample = QPushButton(clicked=lambda: self.sample_requested.emit())
        self.try_out = QPushButton(clicked=lambda: self.sample_requested.emit())  # the same, on the pages it helps to set
        self.set_sample(False)
        self.preview = Preview(settings)
        self.model_status = hint("")
        # Who owns the engine replaces these: what the models do now, and the processes behind them with the delay.
        self.parts = dict
        self.usage = lambda: ([], None, "card")
        self.meter = None
        self.models_timer = QTimer(self, interval=MODELS_REFRESH_MS, timeout=self.show_now)

        self.title = QLabel(objectName="title")
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.title)
        text.addWidget(self.state_label)
        head = QHBoxLayout()
        head.setContentsMargins(MARGIN, 22, MARGIN, 26)
        head.addLayout(text, 1)
        head.addWidget(self.try_out, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.listen, 0, Qt.AlignmentFlag.AlignVCenter)

        self.pages = QListWidget(iconSize=QSize(TILE, TILE), horizontalScrollBarPolicy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages.setAccessibleName("Settings pages")
        self.stack = QStackedWidget()
        for key, title, *_ in PAGES:
            self.pages.addItem(QListWidgetItem(title))
            area = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.stack.addWidget(area)
            self.rebuild(key)
        menu = QWidget(objectName="menu")
        menu.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        menu.setFixedWidth(MENU_W)
        side = QVBoxLayout(menu)
        side.setContentsMargins(MENU_PAD, MENU_PAD, MENU_PAD, MENU_PAD)
        side.addWidget(QLabel(DISPLAY_NAME, objectName="app"))
        side.addSpacing(MENU_PAD)
        side.addWidget(self.pages, 1)

        content = QVBoxLayout()
        content.setSpacing(0)
        content.addWidget(self.preview)
        content.addLayout(head)
        content.addWidget(self.stack, 1)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(menu)
        root.addLayout(content, 1)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._theme)
        self.pages.currentRowChanged.connect(self._page_changed)
        self.pages.setCurrentRow(0)
        self.set_state("off", "")
        self.refresh()

    def _page_changed(self, row):
        self.stack.setCurrentIndex(row)
        self.title.setText(PAGES[row][1])
        self.preview.setVisible(PAGES[row][0] == "look")
        for widget in (self.listen, self.state_label):
            widget.setVisible(PAGES[row][0] == "listening")
        self.try_out.setVisible(PAGES[row][0] in ("captions", "look"))
        on = PAGES[row][0] == "models"
        self.models_timer.start() if on else self.models_timer.stop()
        self._theme()
        if on:
            self.show_usage()

    def _theme(self):
        accent = shade(PAGES[self.pages.currentRow()])
        # The main switch keeps one color on every page.
        for widget, color in ((self, accent), (self.listen, QColor(colors()["text"]))):
            palette = widget.palette()
            palette.setColor(QPalette.ColorRole.Accent, color)
            palette.setColor(QPalette.ColorRole.Highlight, color)
            widget.setPalette(palette)
        self.setStyleSheet(style(colors(), accent))
        for i, page in enumerate(PAGES):
            self.pages.item(i).setIcon(tile(page[2], shade(page), self.devicePixelRatioF()))
        self.show_models()
        for label, (_, _, terms, link) in zip(self.license_labels, LICENSES):  # a style sheet cannot color links
            label.setText(f'<a href="{link}" style="color:{colors()["text"]}">{terms}</a>')

    def rebuild(self, key):
        page = getattr(self, f"_{key}_page")()
        page.page.addStretch()
        self.stack.widget([page[0] for page in PAGES].index(key)).setWidget(page)

    def set_downloads(self, downloads):
        self.downloads = downloads
        downloads.changed.connect(self.show_models)

    def show_page(self, key):
        self.pages.setCurrentRow([page[0] for page in PAGES].index(key))

    def set_state(self, state, detail):
        self.listen.setChecked(state in RUNNING)
        # The first part says what is heard, the rest names engines: that is on the models page.
        self.state_label.setText(OFF_TEXT if state == "off" else detail.split("·")[0].strip() or STARTING)
        self.show_models()

    def set_sample(self, on, left=None):
        stop = f"Stop ({left} s)" if left else "Stop"
        self.sample.setText(stop if on else "Play")
        self.try_out.setText(stop if on else "Play a sample")

    def set_model_status(self, text):
        super().set_model_status(text)
        self.model_status.setVisible(bool(text))

    def set_hotkey_failures(self, failed):
        super().set_hotkey_failures(failed)
        self.hotkey_status.setVisible(bool(failed))

    # -- controls
    def _switch(self, key, section, attr):
        return self._bind(key, Switch(), section, attr)

    def _slider(self, key, section, attr, lo, hi):
        slider = self._bind(key, Slider(lo, hi), section, attr)

        def store(value):
            slider.value_label.setText(str(value))
            if not self._loading:
                setattr(getattr(self.s, section), attr, value)
                self._sync_preset_combo()
                self.preview.update()
                self.changed.emit(section)

        slider.valueChanged.connect(store)
        return slider

    def refresh(self):
        super().refresh()
        self._loading = True
        for w in self.widgets.values():
            if isinstance(w, Slider):
                section, attr = w.property("binding")
                w.setValue(round(getattr(getattr(self.s, section), attr)))
                w.value_label.setText(str(w.value()))
        self.show_side()
        self._loading = False

    def show_side(self):
        for button in self.sides.buttons():
            button.setChecked(button.property("side") == self.s.appearance.align)

    # -- pages
    def _look_page(self):
        page = Rows()
        # The list keeps the choice, the tiles show it.
        self.preset_combo = self._combo([])
        self.preset_combo.setParent(self)
        self.preset_combo.hide()
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        self.styles = QButtonGroup(self)
        self.styles.setExclusive(False)  # none is chosen once something was changed
        page.card("Style")
        grid = QGridLayout()
        grid.setSpacing(10)
        grid.setContentsMargins(0, CARD_PAD - 4, 0, CARD_PAD - 4)
        own = {name: replace(type(self.s.appearance)(), **look) for name, look in self.s.custom_presets.items()}
        for i, (name, look) in enumerate(({name: preset_appearance(name) for name in PRESETS} | own).items()):
            button = StyleTile(name, look)
            button.clicked.connect(lambda _, n=name: self._choose_style(n))
            self.styles.addButton(button)
            grid.addWidget(button, i // STYLE_COLUMNS, i % STYLE_COLUMNS)
        page.col.addLayout(grid)
        page.card("Text")
        look = "appearance"
        page.row("Size", self._slider("size", look, "font_size", 12, 160))
        page.row("Font", self._bind("font", QFontComboBox(), look, "font_family"))
        _guard_wheel(self.widgets["font"])
        page.row("Color", self._bind("text_color", Swatch("#FFFFFFFF"), look, "text_color"))
        page.row("Background", self._bind("bg", self._combo(
            [("None", "none"), ("Behind each line", "line"), ("One box", "block")]), look, "background"))
        page.row("Lines on screen", self._slider("max_lines", "layout", "max_lines", 1, 4))
        page.row("Keep for", self._slider("clear_after", "layout", "clear_after_s", 2, 20),
                 "Seconds the text stays after the voices stop.")
        page.card("Position")
        page.row("Lock position", self._switch("locked", "layout", "locked"),
                 "While off, drag the subtitles to move them or pull a side to change the width.")
        self.sides = QButtonGroup(self)
        trio = QWidget()
        line = QHBoxLayout(trio)
        line.setContentsMargins(0, 0, 0, 0)
        for key, label in SIDES:
            button = QPushButton(label, objectName="side", checkable=True)
            button.setProperty("side", key)
            button.setAccessibleDescription("Position of the subtitles")
            button.clicked.connect(lambda _, k=key: self.place_requested.emit(k))
            self.sides.addButton(button)
            line.addWidget(button)
        page.row("Side", trio, "At the bottom of the screen, or drag them.")
        return page

    def _more_page(self):
        page = Rows()
        page.card("Keys", "To change one, click it and press the new keys. They work in every program.")
        for attr, label in HOTKEYS:
            edit = QKeySequenceEdit()
            edit.setMaximumSequenceLength(1)
            edit.setClearButtonEnabled(True)
            edit.editingFinished.connect(lambda a=attr: self._store_hotkey(a))
            edit.findChild(QLineEdit).textChanged.connect(  # the clear button does not end an edit
                lambda text, a=attr: None if text or self._loading else self._store_hotkey(a))
            page.row(label, edit)
            self.key_edits[attr] = edit
        self.hotkey_status = hint("")
        self.hotkey_status.hide()
        page.col.addWidget(self.hotkey_status)
        return page

    def _about_page(self):
        page = Rows()
        page.card("This app")
        page.row("Version", QLabel(VERSION))
        page.row("Privacy", QLabel("On this PC"), "Speech is recognized here. Nothing you hear goes over the internet.")
        page.row("Something not working?", QPushButton("Open log folder", clicked=self.logs_requested.emit),
                 "The log says what the app did.")
        page.card("Licenses", "What this app is built from. Click a license to read it.")
        self.license_labels = []
        for name, what, _, link in LICENSES:
            label = QLabel(openExternalLinks=True)
            self.license_labels.append(label)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            label.setToolTip(link)
            page.row(name, label, what)
        return page

    def _models_page(self):
        page = Rows()
        self.get_all = QPushButton(clicked=lambda: self.downloads.add(MODELS))
        page.card("Models", "They do the listening. Downloaded once from Hugging Face, then used only on this PC.")
        self.model_labels, self.model_buttons, self.model_switches = {}, {}, {}
        for model in MODELS:
            box = QWidget()
            line = QHBoxLayout(box)
            line.setContentsMargins(0, 0, 0, 0)
            label, button, switch = QLabel(), QPushButton(), Switch()
            button.clicked.connect(lambda _, m=model: self._model_clicked(m))
            switch.setAccessibleName(model.name)
            switch.clicked.connect(lambda on, m=model: self._model_turned(m, on))
            for widget in (label, button, switch):
                line.addWidget(widget)
            self.model_labels[model.key], self.model_buttons[model.key], self.model_switches[model.key] = label, button, switch
            page.row(f"{model.name}, {size_text(model.size)}", box, model.what)
        self.missing = page.row("Get everything", self.get_all, "The first one alone is enough to start.")
        page.row("Folder", QPushButton("Open", clicked=self._open_models), "Where the downloaded models are.")
        page.card("How it works", "Colored: at work. Dashed: on, but not at work yet. Faint: off.")
        self.flow = Flow({model.key: model.name for model in MODELS})
        page.col.addWidget(self.flow)
        page.col.addWidget(self.model_status)
        self.model_status.setContentsMargins(0, 0, 0, ROW_PAD)
        self.model_status.hide()
        page.card("In use now", "Where each part runs, and how busy the PC is. Colored: this app. Gray: other programs.")
        places = QHBoxLayout(spacing=PLACE_GAP)
        places.setContentsMargins(0, ROW_PAD, 0, ROW_PAD)
        page.col.addLayout(places)
        self.meters, self.part_rows = {}, {}
        titles = {key: title for key, title, *_ in FLOW} | dict(window=WINDOW_PART)
        for place, title, parts in PLACES:
            column = QVBoxLayout(spacing=METER_GAP)
            places.addLayout(column, 1)
            column.addWidget(QLabel(title, objectName="heading"))
            for what in ("Work", "Memory"):
                line, value, bar = QHBoxLayout(), QLabel(), Bar()
                line.addWidget(hint(what))
                line.addWidget(value, 0, Qt.AlignmentFlag.AlignRight)
                bar.setAccessibleName(f"{title}, {what}")
                column.addLayout(line)
                column.addWidget(bar)
                self.meters[place, what] = value, bar
            column.addSpacing(METER_GAP)
            for part in parts:
                whole = QWidget()
                line, state = QHBoxLayout(whole), QLabel()
                line.setContentsMargins(0, 0, 0, 0)
                line.addWidget(QLabel(titles[part]), 1)
                line.addWidget(state)
                column.addWidget(whole)
                self.part_rows[place, part] = whole, state
            column.addStretch()
        self.late = QLabel()
        page.row("Delay of the words", self.late, "How long the newest sound waited for its words.")
        return page

    def _open_models(self):
        paths.MODELS_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.MODELS_DIR)))

    def _model_clicked(self, model):
        d = self.downloads
        d.cancel() if model is d.current or model in d.waiting else d.add([model])

    def _model_turned(self, model, on):
        self.turn(model.key, on)
        self.show_models()

    def is_on(self, key):
        return False

    def turn(self, key, on):
        pass

    def show_now(self):
        self.show_models()
        self.show_usage()

    def show_usage(self):
        if not self.isVisible():
            return
        self.meter = self.meter or Meter()
        processes, late, words_at = self.usage()
        for place, (work, memory) in self.meter.read(processes).items():
            texts = "under 1 %" if 0 < work.own < 1 else f"{min(work.own, work.total):.0f} %", f"{number(memory.own / GIB)} of {memory.total / GIB:.0f} GB"
            for what, share, text in zip(("Work", "Memory"), (work, memory), texts):
                value, bar = self.meters[place, what]
                value.setText(text)
                bar.show_share(share)
            self.part_rows[place, "live"][0].setVisible(place == words_at)
        self.late.setText("Off" if late is None else f"{number(late)} s")

    def show_models(self):
        parts, d = self.parts(), self.downloads
        on = {model.key for model in MODELS if model.installed and self.is_on(model.key)}
        parts = {key: state for key, state in parts.items() if key in on or key not in self.model_labels}
        working = {key for key, state in parts.items() if state in LIT}
        self.flow.working = ({key for key in working if key in self.model_labels} | {"sound", "subtitles"}
                             | ({"translation"} if any("_" in key for key in working) else set())) if "live" in working else set()
        self.flow.waiting = {key for key in on if parts.get(key, "loading") in WAITING}
        self.flow.update()
        accent = shade(next(page for page in PAGES if page[0] == "models")).name()
        for model in MODELS:
            button, switch, state = self.model_buttons[model.key], self.model_switches[model.key], parts.get(model.key)
            loading = d and model is d.current
            queued = d and model in d.waiting
            if state:
                text, color = STATES[state], accent if state in LIT + WAITING else colors()["hint"]
            elif loading:
                text, color = f"{d.done.get(model.key, 0) / model.size:.0%}", accent
            elif model.installed:
                # Without a state the engine is off, or it starts again in a moment.
                text = "" if model.key not in on else STARTING if "live" in on else READY
                color = colors()["hint"]
            else:
                text, color = "Waiting" if queued else (d.errors.get(model.key, "") if d else ""), colors()["hint"]
            self.model_labels[model.key].setText(f'<span style="color:{color}">{text}</span>')
            button.setText("Stop" if loading or queued else "Go on" if model.begun else "Download")
            button.setAccessibleName(f"{button.text()} {model.name}")
            button.setVisible(not model.installed)
            switch.setVisible(model.installed)
            switch.setChecked(model.key in on)
        for (_, part), (_, label) in self.part_rows.items():
            state = "working" if part == "window" else parts.get(part)
            text = SHORT[state] if state else READY if part in on else "Off"
            label.setText(f'<span style="color:{accent if state in LIT + WAITING else colors()["hint"]}">{"● " if state in LIT else ""}{text}</span>')
        left = [m for m in MODELS if not m.installed]
        self.missing.setVisible(len(left) > 1 and not (d and d.current))
        self.get_all.setText(f"Download all, {size_text(sum(m.size for m in left))}")

    # -- presets
    # The side is a position, so a style neither changes it nor stops matching because of it.
    def _apply_preset(self, *args):
        side = self.s.appearance.align
        super()._apply_preset(*args)
        if self.s.appearance.align != side:
            self.s.appearance.align = side
            self._sync_preset_combo()
            self.preview.update()
            self.changed.emit("appearance")

    def _sync_preset_combo(self):
        look = self.s.appearance
        name = (matching_preset(look, self.s.custom_presets)
                or matching_preset(replace(look, align=type(look)().align), self.s.custom_presets))
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        for n in [*PRESETS, *self.s.custom_presets]:
            self.preset_combo.addItem(n, n)
        if name is None:
            self.preset_combo.addItem("Your own", None)
        self.preset_combo.setCurrentIndex(self.preset_combo.findData(name) if name else self.preset_combo.count() - 1)
        self.preset_combo.blockSignals(False)
        for button in self.styles.buttons():
            button.setChecked(button.text() == name)

    def _choose_style(self, name):
        self.preset_combo.setCurrentIndex(self.preset_combo.findData(name))
        self._sync_preset_combo()  # a second click must not switch the tile off
