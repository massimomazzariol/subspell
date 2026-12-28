"""Tray application: wires engine, caption builder and overlay together."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from . import APP_NAME, DISPLAY_NAME, __version__
from . import settings as settings_mod
from .hotkeys import HotkeyManager
from .overlay import CaptionOverlay
from .paths import LOG_DIR, ensure_dirs
from .renderer import text_width_fn
from .speaker_captions import SpeakerCaptionBuilder
from .tray import Tray, make_icon

logger = logging.getLogger(__name__)
INSTANCE_KEY = f"{APP_NAME}-{os.environ.get('USERNAME', 'user')}"
ERROR_ALREADY_EXISTS = 183
SAVE_AFTER_MS, RESTART_AFTER_MS, TICK_MS = 600, 900, 100
LOG_BYTES, LOG_COPIES = 2_000_000, 3
CLOSE_S = 3  # for the engine, when the app ends
PROBES, PROBE_MS, PROBE_WAIT_S = 20, 300, 0.25  # reaching a first copy of the app that is still starting
_instance_mutex = None


class LiveController(QObject):
    """Starts and stops the engine off the UI thread. Signals arrive on the UI thread."""

    words = Signal(int, object, object)
    state = Signal(str, str)              # off | loading | live | error, detail

    def __init__(self, settings: settings_mod.Settings):
        super().__init__()
        self.s = settings
        self.recognizer = None
        self.running = False
        self.engine_label = ""
        self._gen = 0
        self._lock = threading.Lock()

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self._gen += 1
        gen = self._gen
        self.state.emit("loading", "Starting…")
        threading.Thread(target=self._start, args=(gen,), daemon=True, name="live-start").start()

    def stop(self) -> None:
        self._gen += 1
        self.running = False
        self._teardown()
        self.state.emit("off", "")

    def restart(self) -> None:
        if self.running:
            self.stop()
            self.start()

    def _teardown(self) -> None:
        with self._lock:
            if self.recognizer:
                self.recognizer.stop()
                self.recognizer = None

    def _fail(self, message: str) -> None:
        self.running = False
        self._teardown()
        self.state.emit("error", message)


class App(QObject):
    """Wires the engine, the captions on screen, the tray and the settings."""

    controller_class = LiveController
    builder_class = SpeakerCaptionBuilder
    window_class = None

    def __init__(self, qapp: QApplication):
        super().__init__()
        self.qapp = qapp
        self.settings_path = settings_mod.SETTINGS_FILE
        self.s = settings_mod.load()
        self.live = self.controller_class(self.s)
        self.builder = self.builder_class()
        self.overlay = CaptionOverlay(self.s.appearance, self.s.layout)
        self.tray = Tray()
        self.hotkeys = HotkeyManager()
        qapp.installNativeEventFilter(self.hotkeys)
        self.settings_window = None
        self._live_status = ""

        self._save_timer = QTimer(self, singleShot=True, interval=SAVE_AFTER_MS, timeout=self._save)
        self._restart_timer = QTimer(self, singleShot=True, interval=RESTART_AFTER_MS, timeout=self.live.restart)
        self._tick = QTimer(self, interval=TICK_MS, timeout=self._on_tick)

        self.live.words.connect(self._on_words)
        self.live.state.connect(self._on_state)
        self.overlay.geometry_changed.connect(lambda *_: self._layout_changed_from_overlay())
        self.overlay.font_size_changed.connect(self._set_font_size)
        self.overlay.lock_requested.connect(self.set_locked)
        self.overlay.hide_requested.connect(lambda: self.set_visible(False))
        self.overlay.settings_requested.connect(self.show_settings)
        t = self.tray
        t.toggle_requested.connect(self.toggle_live)
        t.lock_toggled.connect(self.set_locked)
        t.visibility_toggled.connect(self.set_visible)
        t.settings_requested.connect(self.show_settings)
        t.logs_requested.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(LOG_DIR))))
        t.quit_requested.connect(self.quit)

    # -- lifecycle -------------------------------------------------------------------
    def run(self) -> None:
        self._configure_builder()
        self.tray.set_flags(self.s.layout.visible, self.s.layout.locked)
        self._live_status = f"Live subtitles are off  ·  {self.s.hotkeys.toggle} to start"
        self.overlay.set_status(self._live_status)
        self.tray.show()
        if self.s.layout.visible:
            self.overlay.show()
        self._register_hotkeys()
        self._tick.start()
        if not self.ready():
            return
        if self.s.engine.autostart:
            self.live.start()
        else:
            self.tray.notify(DISPLAY_NAME, f"Ready. Click the tray icon or press {self.s.hotkeys.toggle} to start.")

    def ready(self) -> bool:
        """Can it listen? Not before its model was downloaded."""
        return True

    def quit(self) -> None:
        recognizer = self.live.recognizer
        self.live.stop()
        if recognizer:
            recognizer.join(timeout=CLOSE_S)
            if recognizer.is_alive():
                logger.warning("Recognizer shutdown exceeded %s seconds", CLOSE_S)
        self.hotkeys.clear()
        self._save()
        self.tray.hide()
        self.qapp.quit()

    def _save(self) -> None:
        try:
            settings_mod.save(self.s, self.settings_path)
        except Exception:
            logger.exception("Could not save settings")

    def _queue_save(self) -> None:
        self._save_timer.start()

    # -- live captions ---------------------------------------------------------------
    def toggle_live(self) -> None:
        if self.live.running:
            self.live.stop()
        else:
            self.live.start()

    def _on_words(self, generation: int, committed: list, pending: list) -> None:
        # A queued Qt event can arrive after stop or an audio-device restart.
        if generation != self.live._gen or not self.live.running:
            return
        self.builder.add(committed, pending, time.monotonic())
        self._show_lines()

    def _on_tick(self) -> None:
        if self.builder.tick(time.monotonic(), self.s.layout.clear_after_s) or self.builder.has_speakers():
            self._show_lines()

    def _show_lines(self) -> None:
        self.overlay.set_min_lines(0)
        self.overlay.set_lines(self.builder.display_lines())

    def _wrap(self, lines: list[str]) -> list[str]:
        """Break lines that are too wide for the overlay."""
        fits = text_width_fn(self.s.appearance, self.overlay.width())
        if all(fits(line) for line in lines):
            return lines
        out, current = [], []
        for word in " ".join(lines).split():
            if current and not fits(" ".join(current + [word])):
                out.append(" ".join(current))
                current = []
            current.append(word)
        if current:
            out.append(" ".join(current))
        return out

    def _on_state(self, state: str, detail: str) -> None:
        self.tray.set_state(state, detail)
        self._live_status = {
            "off": f"Live subtitles are off  ·  {self.s.hotkeys.toggle} to start",
            "loading": detail or "Starting…",
            "live": detail or "Listening",
            "error": f"Stopped: {detail}"[:90],
        }.get(state, detail)
        self.overlay.set_status(self._live_status)
        if state == "error":
            self.tray.notify("Live subtitles stopped", detail, error=True)
        if state in ("off", "error"):
            self.builder.clear()
            self._show_lines()
        if self.settings_window:
            self._update_model_status(detail if state == "loading" else "")
        logger.info("State %s %s", state, detail)

    # -- settings --------------------------------------------------------------------
    def _configure_builder(self) -> None:
        lay, ap = self.s.layout, self.s.appearance
        self.builder.configure(max_lines=lay.max_lines, max_chars=lay.max_chars, mode=lay.mode,
                               speaker_rows=lay.speaker_rows, speaker_labels=lay.speaker_labels,
                               speaker_names=lay.speaker_names, clear_after_s=lay.clear_after_s,
                               sentence_breaks=lay.sentence_breaks, hide_fillers=lay.hide_fillers,
                               fits=text_width_fn(ap, lay.width))

    def _on_settings_changed(self, section: str) -> None:
        if section in ("appearance", "layout"):
            self.overlay.apply(self.s.appearance, self.s.layout)
            self._configure_builder()
            self._show_lines()
            self.overlay.setVisible(self.s.layout.visible)
            self.tray.set_flags(self.s.layout.visible, self.s.layout.locked)
        elif section == "engine":
            self._update_model_status()
            if self.live.running:
                self._restart_timer.start()
        elif section == "hotkeys":
            self._register_hotkeys()
        self._queue_save()

    def _layout_changed_from_overlay(self) -> None:
        self._configure_builder()
        self._show_lines()
        if self.settings_window:
            self.settings_window.refresh()
        self._queue_save()

    def _set_font_size(self, size: int) -> None:
        self.s.appearance.font_size = size
        self._on_settings_changed("appearance")
        if self.settings_window:
            self.settings_window.refresh()

    def set_locked(self, locked: bool) -> None:
        self.s.layout.locked = locked
        self._on_settings_changed("layout")
        if self.settings_window:
            self.settings_window.refresh()

    def set_visible(self, visible: bool) -> None:
        self.s.layout.visible = visible
        self._on_settings_changed("layout")
        if self.settings_window:
            self.settings_window.refresh()

    def show_settings(self, outputs) -> None:
        if self.settings_window is None:
            self.settings_window = self.window_class(self.s, outputs)
            self.settings_window.changed.connect(self._on_settings_changed)
            self.settings_window.set_hotkey_failures(self.hotkeys.failed)
            self._update_model_status()
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()


def _setup_logging() -> None:
    ensure_dirs()
    handlers: list[logging.Handler] = [
        RotatingFileHandler(LOG_DIR / f"{APP_NAME.lower()}.log", maxBytes=LOG_BYTES, backupCount=LOG_COPIES, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                        handlers=handlers)


def main(app_class, open_settings: bool = False) -> int:
    _setup_logging()
    qapp = QApplication(sys.argv)
    qapp.setApplicationName(APP_NAME)
    qapp.setApplicationDisplayName(DISPLAY_NAME)
    qapp.setWindowIcon(make_icon("live"))
    qapp.setQuitOnLastWindowClosed(False)

    # Single instance: a second launch just opens the first one's settings. A named mutex decides
    # who is first (Windows lets two processes listen on one pipe name, so the socket can't).
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    global _instance_mutex      # never closed: Windows releases it when this process exits
    _instance_mutex = kernel32.CreateMutexW(None, False, f"Local\\{INSTANCE_KEY}")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        probe = QLocalSocket()
        for _ in range(PROBES):
            probe.connectToServer(INSTANCE_KEY)
            if probe.waitForConnected(PROBE_MS):
                probe.write(b"settings")
                probe.waitForBytesWritten(PROBE_MS)
                break
            time.sleep(PROBE_WAIT_S)
        return 0
    server = QLocalServer()
    server.listen(INSTANCE_KEY)

    logger.info("%s %s starting", DISPLAY_NAME, __version__)
    app = app_class(qapp)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), app.show_settings()))
    app.run()
    if open_settings:
        app.show_settings()
    return qapp.exec()
