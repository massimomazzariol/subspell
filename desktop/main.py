"""The Windows app: engine, captions, settings and tray together."""
import logging
import math
import os
import sys
import time
import wave
import winsound
from pathlib import Path

from PySide6.QtCore import QEvent, QSettings, QTimer, Signal

import render
from engine import ASR, DIAR, reason, second_installed, tiny_installed
from live_subtitles import app, overlay, paths
from live_subtitles.languages import LANGUAGES
from native import Session, outputs
from programs import PROGRAM, playing, stem
from revision import Builder, apply as revision_apply
from settings_view import HOTKEYS, Rows, SettingsView, Switch
from store import Downloads
from translation import PAIRS, Translation, targets
from volume import output_volume

SAMPLE = Path(__file__).with_name("sample.wav")
QUIET_VOLUME = 0.1  # of the Windows volume: below this the sample is hard to hear
OPTIONS = QSettings(str(paths.CONFIG_DIR / "desktop.ini"), QSettings.IniFormat)
DELAYS = 25  # the newest sound blocks, one second: the slowest of them is shown
SIDE_MARGIN, BOTTOM_MARGIN = 0.03, 0.06  # of the screen
# An engine that ran this long and then failed is started again. One that fails sooner gives way to the next.
STEADY_S = 60
OPTION_KEYS = dict(second="second", voices="speakers", tiny="tiny")
# Shown on the models page.
ENGINES = dict(Vulkan="The speech models run on the graphics card through Vulkan, a standard that AMD, NVIDIA and Intel cards support. TinyASR needs only the processor.",
               CPU="The graphics card could not run the main model, so it runs on the processor, without correction and voice colors.")
overlay.paint_captions = render.paint


def double_click(self, event):
    if not self._button_at(event.position()):
        self.snap_to_default()


overlay.CaptionOverlay.mouseDoubleClickEvent = double_click


def selected_target():
    # Earlier versions saved a direction, for example "de_it".
    target = OPTIONS.value("target", OPTIONS.value("pair", "").partition("_")[2])
    return target if target in targets() else ""


def chosen(key):
    """Whether a model that is not always needed is switched on, by its key in store.py."""
    return OPTIONS.value(OPTION_KEYS[key], True, type=bool)


def muted_too():
    return OPTIONS.value("muted", False, type=bool)


class Controller(app.LiveController):
    phrase = Signal(int, str)
    revised = Signal(int, object, object)
    backend = ""

    def start(self):
        if not self.running:
            self.backends = ["Vulkan", "CPU"]
            self.next_backend()

    def next_backend(self):
        self.backend = self.backends.pop(0)
        gpu = self.backend == "Vulkan"
        self.muted = muted_too()
        self.second = gpu and second_installed() and chosen("second")
        self.tiny = gpu and tiny_installed() and chosen("tiny")
        self.speakers = gpu and DIAR.is_file() and chosen("voices")
        super().start()

    def _start(self, gen):
        with self._lock:
            if self._gen == gen:
                self.recognizer = Session(self, gen)
                self.recognizer.start()


class Settings(SettingsView):
    def _option(self, key, default=False, enabled=True):
        box = Switch()
        box.setChecked(enabled and OPTIONS.value(key, default, type=bool))
        box.setEnabled(enabled)

        def save(on):
            OPTIONS.setValue(key, on)
            self.changed.emit("engine")

        box.toggled.connect(save)
        return box

    def is_on(self, key):
        return self.listen.isChecked() if key == "live" else chosen(key)

    def turn(self, key, on):
        if key == "live":
            return self.listen_requested.emit()
        OPTIONS.setValue(OPTION_KEYS[key], on)
        self.rebuild("captions")  # it has the same switch
        self.changed.emit("engine")

    def showEvent(self, event):
        super().showEvent(event)
        self._fill_devices()  # a device may have been plugged in since

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self._fill_devices()  # someone may have started the film in between

    def _fill_devices(self):
        super()._fill_devices()
        combo, saved = self.device_combo, self.s.engine.device
        loading, self._loading = self._loading, True
        combo.blockSignals(True)
        if saved.startswith(PROGRAM):
            combo.removeItem(combo.findData(saved))  # the original takes it for an output that is gone
        programs = playing()
        if saved.startswith(PROGRAM) and saved not in (value for _, value in programs):
            programs.append((f"{stem(saved.removeprefix(PROGRAM))} (not open)", saved))
        if programs:
            combo.insertSeparator(combo.count())
        for name, value in programs:
            combo.addItem(f"Only {name}", value)
        combo.setCurrentIndex(max(0, combo.findData(saved)))
        combo.blockSignals(False)
        self._loading = loading

    def _listening_page(self):
        page = Rows()
        page.card("Sound")
        language = self._bind("language", self._combo(
            [(label, code) for code, label in LANGUAGES.items()]), "engine", "language")
        page.row("Spoken language", language, "Automatic also follows when the language changes.")
        self.device_combo = self._bind("device", self._combo([]), "engine", "device")
        page.row("Listen to", self.device_combo, "An output with everything it plays, or only one program, even when muted.")
        muted = self._option("muted")
        muted.toggled.connect(self.device_combo.setDisabled)
        self.device_combo.setDisabled(muted.isChecked())
        page.row("Captions while muted", muted,
                 "Hears every program, whatever the volume and the output.")
        page.row("Listen right away", self._switch("autostart", "engine", "autostart"),
                 "Turns on as soon as you open the app.")
        page.card("Try it")
        page.row("Play a sample", self.sample, "Four sentences in four languages, to see the subtitles at work.")
        return page

    def _captions_page(self):
        page = Rows()
        page.card("Text")
        page.row("Correct each sentence", self._option("second", True, second_installed()),
                 "Rewrites the words while people speak, with far fewer mistakes. Needs 1,4 GB of graphics memory."
                 if second_installed() else "Needs Cohere Transcribe 2.0, see Models.")
        page.row("A color for each voice", self._option("speakers", True, DIAR.is_file()),
                 "Shows who is speaking when several people talk." if DIAR.is_file() else "Needs Nemotron 3 diarization, see Models.")
        found = targets()
        if not found:
            return page
        target = self._combo([("Off", ""), *((name, code) for code, (name, _) in found.items())])
        target.setCurrentIndex(max(0, target.findData(selected_target())))

        def save_target():
            OPTIONS.setValue("target", target.currentData())
            self.changed.emit("translation")

        target.currentIndexChanged.connect(save_target)
        page.card("Translation", "Unfinished: few languages, and more mistakes than the captions.")
        page.row("Translate into", target, " ".join(["Appears below the original.", *(
            f"{name} from {' and '.join(sources)}." for name, sources in found.values())]))
        return page


class Desktop(app.App):
    controller_class = Controller
    builder_class = Builder
    window_class = Settings

    def __init__(self, qapp):
        super().__init__(qapp)
        if self.s.engine.language not in LANGUAGES:
            self.s.engine.language = "auto"
        self.s.engine.device = self.s.engine.device.removesuffix(" [Loopback]")  # how earlier versions saved it
        self.live.phrase.connect(self.native_translation)
        self.live.revised.connect(self.on_revision)
        self.translation = None
        self.translated = ""

        self.state, self.detail = "off", ""
        self.live_since = None
        self.sample_waiting = False
        self.sample_end = QTimer(self, singleShot=True, timeout=self.stop_sample)
        self.sample_tick = QTimer(self, interval=1000, timeout=self.count_sample)

        self.overlay.snap_to_default = lambda: self.place("center")
        self.downloads = Downloads()
        self.downloads.finished.connect(self.model_arrived)

    def ready(self):
        return ASR.is_file()

    def toggle_live(self):
        if not self.live.running and not self.ready():
            self.show_settings()
            return self.settings_window.show_page("models")
        super().toggle_live()

    def model_arrived(self, key):
        """The new model is used at once: the page with its switch is built again and listening starts anew."""
        if self.settings_window:
            self.settings_window.rebuild("captions")
        if key == "live" and self.s.engine.autostart or self.live.running:
            self.live.stop()
            self.live.start()

    def show_settings(self):
        first = self.settings_window is None
        super().show_settings(outputs)
        if first:
            self.settings_window.set_downloads(self.downloads)
            if not self.ready():
                self.settings_window.show_page("models")
            self.settings_window.logs_requested.connect(self.tray.logs_requested)
            self.settings_window.sample_requested.connect(self.toggle_sample)
            self.settings_window.listen_requested.connect(self.toggle_live)
            self.settings_window.place_requested.connect(self.place)
            self.settings_window.parts = self.parts
            self.settings_window.usage = self.usage
            self.settings_window.set_state(self.state, self.detail)

    def parts(self):
        """What the models do now, by their keys in store.py. A translator counts once it was needed."""
        session = self.live.recognizer
        if not session:
            return {}
        parts = session.parts.copy()
        if session.backend == "CPU":
            parts = dict(second="card", voices="card", tiny="card") | parts
        pairs = [pair for pair, loaded in self.translation.loaded.copy().items() if loaded] if self.translation else []
        return parts | dict.fromkeys(pairs, "working")

    def usage(self):
        """The processes of this app, how many seconds late the words are (None: nothing to tell), and where they are written."""
        session = self.live.recognizer
        processes, late = [os.getpid()], None
        if session and session.proc:
            processes += [pid for pid in (session.proc.pid, session.helper) if pid]
            late = max((queue + total for queue, _, total in list(session.stats)[-DELAYS:]), default=0) / 1000
        return processes, late, "processor" if session and session.backend == "CPU" else "card"

    def place(self, side):
        """Bottom of the screen at the left, center or right, with the text starting from that side."""
        self.s.appearance.align = side
        self._on_settings_changed("appearance")
        o = self.overlay
        box = (o.screen() or self.qapp.primaryScreen()).availableGeometry()
        margin = int(box.width() * SIDE_MARGIN)
        x = dict(left=box.left() + margin, center=box.center().x() - o.width() // 2,
                 right=box.right() + 1 - margin - o.width())[side]
        o.move(x, box.bottom() - o.height() - int(box.height() * BOTTOM_MARGIN))
        o._emit_geometry()
        if self.settings_window:
            self.settings_window.show_side()

    def toggle_sample(self):
        """Play the bundled voices so the real captions can be seen at work. Listening stays on afterwards."""
        if self.sample_waiting or self.sample_end.isActive():
            return self.stop_sample()
        if not self.ready():
            return self.settings_window.show_page("models")
        self.sample_waiting = True
        self.settings_window.set_sample(True)
        if not self.s.layout.visible:
            self.tray.visible_action.trigger()
        if self.state == "live":
            self.play_sample()
        elif not self.live.running:
            self.tray.toggle_action.trigger()

    def play_sample(self):
        # shortcut: Windows default output only, use QtMultimedia if people listen to another device.
        if self.s.engine.device and not muted_too():
            self.tray.notify("The sample plays on the Windows default output",
                             "To see its captions, choose the default output under Listen to.")
        self.sample_waiting = False
        try:
            with wave.open(str(SAMPLE)) as f:
                length = f.getnframes() / f.getframerate()
            winsound.PlaySound(str(SAMPLE), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except (OSError, EOFError, wave.Error, RuntimeError) as exc:
            self.stop_sample()
            self.tray.notify("The sample could not be played", reason(exc), error=True)
            return
        self.sample_end.start(int(length * 1000))
        self.sample_tick.start()
        self.count_sample()
        volume = output_volume()
        if volume is not None and volume < QUIET_VOLUME:
            self.tray.notify("The Windows sound is off" if volume == 0 else f"The Windows volume is only {volume:.0%}",
                             "Turn it up to hear the sample." if muted_too() else
                             "Turn it up, or switch on Captions while muted.")

    def count_sample(self):
        """The seconds left on the button, so a sample nobody hears does not look stuck."""
        if self.sample_end.isActive() and self.settings_window:
            self.settings_window.set_sample(True, math.ceil(self.sample_end.remainingTime() / 1000))

    def stop_sample(self):
        if self.sample_end.isActive():
            winsound.PlaySound(None, 0)
        self.sample_end.stop()
        self.sample_tick.stop()
        self.sample_waiting = False
        if self.settings_window:
            self.settings_window.set_sample(False)

    def _register_hotkeys(self):
        # Only the keys that do something here, so the others stay free for other programs.
        actions = dict(toggle=self.toggle_live, lock=lambda: self.set_locked(not self.s.layout.locked),
                       visibility=lambda: self.set_visible(not self.s.layout.visible))
        failed = self.hotkeys.set({key: (getattr(self.s.hotkeys, key), actions[key]) for key, _ in HOTKEYS})
        if self.settings_window:
            self.settings_window.set_hotkey_failures(failed)
        elif failed:
            self.tray.notify("A shortcut is taken", "Another program uses it. Choose a different one in Settings.", True)

    def switch_translation(self, target):
        self.translated = ""
        if self.translation:
            self.translation.submit(None)
            self.translation = None
        if target:
            self.translation = Translation(self.live._gen, target, self.s.engine.language)
            self.translation.ready.connect(self.on_translation)
            self.translation.failed.connect(self.translation_error)

    def _on_settings_changed(self, section):
        if section == "translation":
            if self.live.running and self.live.engine_label:
                self.switch_translation(selected_target())
                self._show_lines()
            return
        super()._on_settings_changed(section)

    def _on_state(self, state, detail):
        self.state, self.detail = state, detail
        if self.settings_window:
            self.settings_window.set_state(state, detail)
        if state in ("off", "error"):
            self.switch_translation("")
        steady = self.live_since is not None and time.monotonic() - self.live_since >= STEADY_S
        if state == "error" and (steady or self.live.backends and "audio" not in detail.lower()):
            super()._on_state("off", "")
            logging.warning("%s failed: %s", self.live.backend, detail)
            if steady:
                self.live.backends.insert(0, self.live.backend)
            self.live_since = None
            self.live.next_backend()
            return
        if state == "live":
            self.live_since = time.monotonic()
            self.switch_translation(selected_target())
            if self.sample_waiting:
                self.play_sample()
        elif state in ("off", "error"):
            self.live_since = None
            self.stop_sample()
        super()._on_state(state, detail)

    def native_translation(self, generation, text):
        if generation == self.live._gen and self.translation:
            self.translation.submit(text)

    def on_revision(self, generation, span, words):
        if generation != self.live._gen or not self.live.running:
            return
        # The words signal that follows takes the replaced pending words away and paints.
        revision_apply(self.builder, span, words, time.monotonic())

    def on_translation(self, generation, text):
        if self.translation and self.sender() == self.translation and generation == self.live._gen and self.live.running:
            self.translated = text
            self._show_lines()

    def translation_error(self, generation, error):
        if self.translation and self.sender() == self.translation and generation == self.live._gen:
            self.translation = None
            self.tray.notify("Translation stopped", error, error=True)

    def _show_lines(self):
        if not self.translation:
            return super()._show_lines()
        lines = self.builder.display_lines()
        if not lines:
            self.translated = ""
        extra = self._wrap([self.translated]) if self.translated else []
        self.overlay.set_min_lines(self.s.layout.max_lines + len(extra))
        self.overlay.set_lines(lines + extra)

    def _update_model_status(self, detail=""):
        if self.settings_window:
            self.settings_window.set_model_status(detail or ENGINES.get(self.live.backend, ""))


if __name__ == "__main__":
    sys.exit(app.main(Desktop, open_settings=True))
