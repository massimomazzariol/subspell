"""What every settings control needs: each change applies and is stored immediately."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence
from PySide6.QtWidgets import (
    QAbstractScrollArea, QApplication, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFontComboBox, QLineEdit, QPushButton,
    QSpinBox, QWidget,
)

from .settings import preset_appearance


class _WheelGuard(QObject):
    """Scrolling a page must not change the spin box or list the pointer passes over (it
    once moved the extension port by four). The wheel only acts on a focused field."""

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Wheel and not obj.hasFocus():
            # Hand it to the page's scroll bar instead, so the page still scrolls.
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QAbstractScrollArea):
                area = area.parentWidget()
            if area is not None:
                QApplication.sendEvent(area.verticalScrollBar(), event)
            return True
        return False


_WHEEL_GUARD = _WheelGuard()


def _guard_wheel(w: QWidget) -> None:
    w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    w.installEventFilter(_WHEEL_GUARD)


class ColorButton(QPushButton):
    changed = Signal(str)

    def __init__(self, value: str):
        super().__init__()
        self.setFixedWidth(150)
        self.clicked.connect(self._pick)
        self.set_value(value)

    def set_value(self, value: str) -> None:
        self.value = value
        c = QColor(value)
        fg = "#000" if c.lightness() > 140 and c.alpha() > 100 else "#fff"
        self.setText(f"{c.name(QColor.NameFormat.HexRgb).upper()}  {round(c.alphaF() * 100)}%")
        self.setStyleSheet(f"QPushButton {{ background: rgba({c.red()},{c.green()},{c.blue()},{c.alpha()});"
                           f" color: {fg}; border: 1px solid #888; border-radius: 4px; padding: 4px; }}")

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self.value), self, "Pick a colour",
                                  QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if c.isValid():
            self.set_value(c.name(QColor.NameFormat.HexArgb).upper())
            self.changed.emit(self.value)


class SettingsWindow(QWidget):
    changed = Signal(str)               # appearance | layout | engine | hotkeys | translation

    # -- helpers ---------------------------------------------------------------------
    def _bind(self, key: str, widget: QWidget, section: str, attr: str) -> QWidget:
        """Wire a control to settings.<section>.<attr>."""
        self.widgets[key] = widget
        target = lambda: getattr(self.s, section)  # noqa: E731

        def store(value):
            if self._loading:
                return
            setattr(target(), attr, value)
            if section == "appearance":
                self._sync_preset_combo()
            self.preview.update()
            self.changed.emit(section)

        if isinstance(widget, QCheckBox):
            widget.toggled.connect(store)
        elif isinstance(widget, QLineEdit):
            widget.textEdited.connect(store)
        elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            widget.valueChanged.connect(store)
        elif isinstance(widget, QFontComboBox):
            widget.currentFontChanged.connect(lambda f: store(f.family()))
        elif isinstance(widget, QComboBox):
            widget.currentIndexChanged.connect(lambda _i: store(widget.currentData()))
        elif isinstance(widget, ColorButton):
            widget.changed.connect(store)
        widget.setProperty("binding", (section, attr))
        return widget

    @staticmethod
    def _combo(items: list[tuple[str, object]]) -> QComboBox:
        w = QComboBox()
        for label, data in items:
            w.addItem(label, data)
        _guard_wheel(w)
        return w

    def _apply_preset(self, _index: int) -> None:
        name = self.preset_combo.currentData()
        if name is None:
            return
        self.s.appearance = preset_appearance(name, self.s.custom_presets)
        self.refresh()
        self.changed.emit("appearance")

    def _store_hotkey(self, attr: str) -> None:
        text = self.key_edits[attr].keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        setattr(self.s.hotkeys, attr, text)
        self.changed.emit("hotkeys")

    def _fill_devices(self) -> None:
        current = self.s.engine.device
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        self.device_combo.addItem("Windows default output", "")
        try:
            names = self.devices_fn()
        except Exception:
            names = []
        for name in names:
            self.device_combo.addItem(name, name)
        if current and self.device_combo.findData(current) < 0:
            self.device_combo.addItem(f"{current} (not connected)", current)
        self.device_combo.setCurrentIndex(max(0, self.device_combo.findData(current)))
        self.device_combo.blockSignals(False)

    # -- refresh from settings -------------------------------------------------------
    def set_hotkey_failures(self, failed: list[str]) -> None:
        names = {"toggle": "start/stop", "lock": "lock", "visibility": "show/hide"}
        self.hotkey_status.setText("" if not failed else
                                   "Could not register: " + ", ".join(names.get(f, f) for f in failed)
                                   + ". Another program may already use that combination.")

    def set_model_status(self, text: str) -> None:
        self.model_status.setText(text)

    def refresh(self) -> None:
        """Load every control from the settings object (e.g. after a preset or overlay drag)."""
        self._loading = True
        try:
            for w in self.widgets.values():
                section, attr = w.property("binding")
                value = getattr(getattr(self.s, section), attr)
                w.blockSignals(True)
                if isinstance(w, QCheckBox):
                    w.setChecked(bool(value))
                elif isinstance(w, QLineEdit):
                    w.setText(value if isinstance(value, str) else "")
                elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                    w.setValue(value)
                elif isinstance(w, QFontComboBox):
                    w.setCurrentFont(QFont(value))
                elif isinstance(w, QComboBox) and w is not self.device_combo:
                    w.setCurrentIndex(max(0, w.findData(value)))
                elif isinstance(w, ColorButton):
                    w.set_value(value)
                w.blockSignals(False)
            self._fill_devices()
            for attr, edit in self.key_edits.items():
                edit.setKeySequence(QKeySequence(getattr(self.s.hotkeys, attr)))
            self._sync_preset_combo()
        finally:
            self._loading = False
        self.preview.update()
