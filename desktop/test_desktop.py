import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QLineEdit

import main
from translation import language_of


def discard(window):
    # The app keeps one settings window. A second one left to the garbage collector can crash Qt on exit.
    from PySide6.QtCore import QEvent
    window.close()
    window.deleteLater()
    main.app.QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class DesktopTests(unittest.TestCase):
    def test_settings(self):
        qt = main.app.QApplication.instance() or main.app.QApplication([])
        settings = main.app.settings_mod.Settings()
        settings.engine.language = "auto"
        from types import SimpleNamespace
        import translation
        pairs = {"ja_fr": (Path("none"), ("Japanese", "French"), False), "de_fr": (Path("none"), ("German", "French"), False),
                 "fr_ja": (Path("none"), ("French", "Japanese"), False)}
        saved = SimpleNamespace(value=lambda key, default=None, type=None: "de_fr" if key == "pair" else default)
        with patch.dict(translation.PAIRS, pairs, clear=True), patch.object(main, "OPTIONS", saved):
            window = main.Settings(settings, lambda: [])
            from PySide6.QtWidgets import QComboBox
            target = next(c for c in window.findChildren(QComboBox) if c.findData("ja") >= 0)
            self.assertEqual([target.itemText(i) for i in range(target.count())], ["Off", "French", "Japanese"])
            self.assertEqual(target.currentData(), "fr", "the direction saved before still counts")
            discard(window)

    def test_settings_pages(self):
        from live_subtitles.settings import PRESETS, appearance_overrides, preset_appearance
        import settings_view
        from settings_view import PAGES
        qt = main.app.QApplication.instance() or main.app.QApplication([])
        settings = main.app.settings_mod.Settings()
        window = main.Settings(settings, lambda: [])
        emitted, asked = [], []
        window.changed.connect(emitted.append)
        for i, page in enumerate(PAGES):
            window.show_page(page[0])
            self.assertEqual(window.stack.currentIndex(), i)

        size, style = window.widgets["size"], window.preset_combo
        size.setValue(61)
        self.assertEqual((settings.appearance.font_size, size.value_label.text()), (61, "61"))
        self.assertIsNone(style.currentData())
        settings.appearance.font_size = 60
        window.refresh()
        self.assertEqual((size.value(), size.value_label.text()), (60, "60"))
        name = list(PRESETS)[1]
        style.setCurrentIndex(style.findData(name))
        self.assertEqual(settings.appearance, preset_appearance(name))
        self.assertEqual((style.currentData(), size.value()), (name, settings.appearance.font_size))
        settings.custom_presets["Mine"] = {**appearance_overrides(settings.appearance), "font_size": 70}
        window.refresh()
        style.setCurrentIndex(style.findData("Mine"))
        self.assertEqual(settings.appearance.font_size, 70, "a look saved by an earlier version still works")
        self.assertEqual(set(emitted), {"appearance"})

        style.setCurrentIndex(style.findData(name))
        window.place_requested.connect(asked.append)
        next(b for b in window.sides.buttons() if b.text() == "Left").click()
        self.assertEqual(asked, ["left"])
        asked.clear()
        settings.appearance.align = "left"
        window.refresh()
        self.assertEqual((style.currentData(), window.sides.checkedButton().text()), (name, "Left"))
        style.setCurrentIndex(0)
        self.assertEqual((settings.appearance.align, style.currentIndex()), ("left", 0), "a style keeps the side")
        chosen = lambda: [b.text() for b in window.styles.buttons() if b.isChecked()]  # noqa: E731
        tile = next(b for b in window.styles.buttons() if b.text() == name)
        for _ in range(2):  # the second click changes nothing
            tile.click()
            self.assertEqual((style.currentData(), chosen()), (name, [name]))
        size.setValue(settings.appearance.font_size + 1)
        self.assertEqual(chosen(), [], "no tile once something was changed")

        window.sample_requested.connect(lambda: asked.append("sample"))
        window.listen_requested.connect(lambda: asked.append("listen"))
        window.sample.click()
        window.listen.click()
        self.assertEqual(asked, ["sample", "listen"])
        window.set_state("live", "Listening to LG \u00b7 Rust \u00b7 Vulkan")
        self.assertEqual((window.listen.isChecked(), window.state_label.text()), (True, "Listening to LG"))
        window.set_state("off", "")
        self.assertEqual((window.listen.isChecked(), window.state_label.text(), len(asked)), (False, settings_view.OFF_TEXT, 2))

        edit = window.key_edits["toggle"]
        self.assertFalse(edit.keySequence().isEmpty())
        edit.findChild(QLineEdit).clear()
        self.assertEqual((settings.hotkeys.toggle, emitted[-1]), ("", "hotkeys"))
        discard(window)

    def test_place(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from PySide6.QtCore import QRect
        box = QRect(100, 0, 1000, 500)
        for side, x in (("left", 130), ("center", 399), ("right", 670)):
            overlay = Mock(**{"screen.return_value.availableGeometry.return_value": box, "width.return_value": 400, "height.return_value": 50})
            app = SimpleNamespace(s=SimpleNamespace(appearance=SimpleNamespace(align="")), overlay=overlay,
                                  settings_window=None, _on_settings_changed=Mock())
            main.Desktop.place(app, side)
            overlay.move.assert_called_with(x, 419)
            overlay._emit_geometry.assert_called_once()
            self.assertEqual(app.s.appearance.align, side)

    def test_sample(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        qt = main.app.QApplication.instance() or main.app.QApplication([])
        timer = main.QTimer(singleShot=True)
        app = SimpleNamespace(ready=lambda: True, state="off", sample_waiting=False, sample_end=timer, sample_tick=Mock(), settings_window=Mock(), tray=Mock(),
                              live=Mock(running=False), s=SimpleNamespace(layout=SimpleNamespace(visible=False), engine=SimpleNamespace(device="")))
        for name in ("toggle_sample", "play_sample", "stop_sample", "count_sample"):
            setattr(app, name, getattr(main.Desktop, name).__get__(app))
        with patch.object(main.winsound, "PlaySound") as sound, patch.object(main, "output_volume", return_value=0.5) as volume:
            app.toggle_sample()  # nothing is running: show subtitles, start listening, wait
            app.tray.visible_action.trigger.assert_called_once()
            app.tray.toggle_action.trigger.assert_called_once()
            sound.assert_not_called()
            app.play_sample()
            self.assertTrue(20000 < timer.interval() < 40000)
            app.settings_window.set_sample.assert_called_with(True, 26)
            for level, told in ((0.5, None), (None, None), (0.04, "The Windows volume is only 4%"), (0.0, "The Windows sound is off")):
                app.tray.notify.reset_mock()
                volume.return_value = level
                app.play_sample()
                self.assertEqual(app.tray.notify.call_args and app.tray.notify.call_args.args[0], told)
            app.tray.notify.reset_mock()
            app.toggle_sample()  # the second click stops it
            sound.assert_called_with(None, 0)
            self.assertFalse(timer.isActive() or app.sample_waiting)
            sound.side_effect = RuntimeError("no device")
            app.state = "live"
            app.toggle_sample()
            app.tray.notify.assert_called_once()
            self.assertFalse(timer.isActive() or app.sample_waiting)

    def test_paint_takes_the_place_of_the_original(self):
        # The overlay paints its status text ("Starting...") without the scroll arguments.
        import inspect
        import render
        from live_subtitles.renderer import paint_captions
        defaults = lambda f: [p.default for p in inspect.signature(f).parameters.values()]  # noqa: E731
        self.assertEqual(defaults(render.paint), defaults(paint_captions))

    def test_engine_survives_when_nobody_reads_its_warnings(self):
        # Without a console the error output was a closed pipe, and the first warning ended the engine (exit 101).
        import os, subprocess
        from engine import LIVE
        if not LIVE.is_file():
            self.skipTest("engine not built")
        read, write = os.pipe()
        os.close(read)
        try:
            run = subprocess.run([LIVE, "--desktop", "bad"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=write)
        finally:
            os.close(write)
        self.assertEqual(run.returncode, 1)

    def test_translation_source(self):
        self.assertEqual(language_of("Was machst du denn hier?"), "de")
        self.assertEqual(language_of("You're a wizard, aren't you?"), "en")
        self.assertEqual(language_of("Je n'en peux plus, on s'en va."), "fr")
        self.assertEqual(language_of("Hogwarts!", "de"), "de", "a name says nothing: the language stays")
        self.assertEqual(language_of("今日はとても暑い", "de"), "other")
        self.assertIsNone(language_of("Expecto Patronum!"))

    def test_translation_is_empty_when_not_needed(self):
        from translation import Translation
        t = Translation.__new__(Translation)
        t.target, t.spoken, t.before, t.loaded = "it", None, None, {}
        self.assertEqual(t.translate("Non lo so, ma questa è la casa."), "")
        self.assertEqual(t.translate("Je ne sais pas, mais c'est une maison."), "")

    def test_verify_rehashes_changed_file(self):
        import hashlib, tempfile
        from pathlib import Path
        from engine import verify
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "asset.bin"
            path.write_bytes(b"model")
            good = hashlib.sha256(b"model").hexdigest()
            verify(path, good)
            verify(path, good)
            path.write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                verify(path, good)

    def test_verify_remembers_models_between_runs(self):
        import hashlib, tempfile
        from pathlib import Path
        import engine
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine, "CHECKED", Path(tmp) / "a/checked.json"):
            path = Path(tmp) / "model.gguf"
            path.write_bytes(b"model")
            good = hashlib.sha256(b"model").hexdigest()
            engine.verify(path, good)
            engine._VERIFIED.clear()  # a new run
            with patch.object(engine.hashlib, "file_digest", side_effect=AssertionError("hashed again")):
                engine.verify(path, good)
            engine._VERIFIED.clear()
            path.write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                engine.verify(path, good)
            engine.CHECKED.write_text("broken")
            path.write_bytes(b"model")
            engine.verify(path, good)


class ListenToTests(unittest.TestCase):
    def test_programs_are_listed_and_a_closed_one_stays_chosen(self):
        qt = main.app.QApplication.instance() or main.app.QApplication([])
        settings = main.app.settings_mod.Settings()
        settings.engine.device = "app:vlc.exe"
        changed = []
        with patch.object(main, "playing", return_value=[("Firefox", "app:firefox.exe")]) as playing:
            window = main.Settings(settings, lambda: ["TV"])
            window.changed.connect(changed.append)
            window._fill_devices()
            window._fill_devices()
            combo = window.device_combo
            shown = lambda: [combo.itemText(i) for i in range(combo.count()) if combo.itemText(i)]  # noqa: E731
            self.assertEqual(shown()[1:], ["TV", "Only Firefox", "Only Vlc (not open)"])
            self.assertEqual((combo.currentData(), changed), ("app:vlc.exe", []), "filling the list changes nothing")
            playing.return_value = [("VLC media player", "app:vlc.exe")]
            window._fill_devices()
            self.assertEqual((shown()[2:], combo.currentData()), (["Only VLC media player"], "app:vlc.exe"))
            combo.setCurrentIndex(0)
            self.assertEqual((settings.engine.device, changed), ("", ["engine"]))
            keep = window.widgets["clear_after"]
            self.assertEqual(keep.value(), 4)
            keep.setValue(9)
            self.assertEqual((settings.layout.clear_after_s, changed[-1]), (9, "layout"))
            discard(window)


class ModelsPageTests(unittest.TestCase):
    STATUS = dict(correcting=False, pid=7, given_up=[], off=None, voices_later_s=0., tiny=True, tiny_rests=False)

    def test_switches_states_and_usage(self):
        import store, tempfile
        from types import SimpleNamespace
        from native import Session
        qt = main.app.QApplication.instance() or main.app.QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        options = main.QSettings(str(Path(tmp.name) / "o.ini"), main.QSettings.IniFormat)
        installed = patch.object(store.Model, "installed", True)
        installed.start()
        self.addCleanup(installed.stop)
        with patch.object(main, "OPTIONS", options):
            window = main.Settings(main.app.settings_mod.Settings(), lambda: [])
            changed, asked = [], []
            window.changed.connect(changed.append)
            window.listen_requested.connect(lambda: asked.append(True))
            controller = SimpleNamespace(backend="Vulkan", speakers=True, second=True, tiny=True, muted=False, _gen=1,
                                         s=main.app.settings_mod.Settings(), engine_label="", state=SimpleNamespace(emit=lambda *a: None))
            session = Session(controller, 1)
            desktop = SimpleNamespace(translation=SimpleNamespace(loaded={"de_it": object()}), live=SimpleNamespace(recognizer=None))
            window.parts = lambda: main.Desktop.parts(desktop)
            text = lambda key: window.model_labels[key].text()  # noqa: E731
            window.show_page("models")
            self.assertTrue(window.listen.isHidden(), "the main switch is on the first page only")
            self.assertIn("Ready", text("second"))
            self.assertEqual((window.flow.working, window.flow.waiting), (set(), {"second", "voices", "tiny"}))

            window.model_switches["live"].click()
            self.assertEqual(asked, [True])
            desktop.live.recognizer = session
            window.set_state("loading", "")
            self.assertTrue(window.model_switches["live"].isChecked())
            self.assertIn("Checking", text("live"))
            session.parts = dict.fromkeys(session.parts, "loading")
            window.show_models()
            self.assertIn("Loading into memory", text("second"))
            self.assertEqual(window.flow.working, set())

            session.parts.update(live="working", voices="working")
            session.status(self.STATUS)
            window.show_models()
            self.assertEqual(window.flow.working, {"sound", "live", "tiny", "voices", "translation", "subtitles"})
            self.assertEqual(window.flow.waiting, {"second"})
            session.status(self.STATUS | dict(correcting=True))
            window.show_models()
            self.assertIn("In use", text("second"))
            session.status(self.STATUS | dict(correcting=True, given_up=["drafts", "voices"]))
            window.show_models()
            self.assertIn("less often", text("second"))
            place = lambda key, part: window.part_rows[key, part][1].text()  # noqa: E731
            self.assertIn("Working", place("card", "second"))
            self.assertIn("Paused", place("card", "voices"))
            self.assertIn("Working", place("processor", "tiny"))
            self.assertIn("too slow", text("voices"))
            session.status(self.STATUS | dict(tiny=False))
            window.show_models()
            self.assertIn("processor is too slow", text("tiny"))
            session.status(self.STATUS | dict(tiny_rests=True))
            self.assertEqual(session.parts["tiny"], "rests")
            session.status(self.STATUS | dict(tiny=None))
            self.assertEqual(session.parts["tiny"], "unneeded")
            session.status(self.STATUS | dict(correcting=None, off="gone"))
            self.assertEqual(session.parts["second"], "failed")

            from memory import Share
            window.isVisible = lambda: True
            use = Share(18, 24, 100), Share(2.4 * 2 ** 30, 4 * 2 ** 30, 8 * 2 ** 30)
            window.meter = SimpleNamespace(read=lambda _: dict(card=use, processor=use))
            window.usage = lambda: ([1], .25, "card")
            window.show_usage()
            self.assertEqual((window.meters["card", "Memory"][0].text(), window.late.text()), ("2,4 of 8 GB", "0,2 s"))

            # Off at once, although the engine starts again a moment later.
            session.parts["second"] = "working"
            window.model_switches["second"].click()
            self.assertEqual((changed, main.chosen("second"), text("second").count("In use")), (["engine"], False, 0))
            self.assertNotIn("second", window.flow.working | window.flow.waiting)
            del session.parts["second"]
            window.model_switches["second"].click()
            self.assertIn("Starting", text("second"))
            self.assertIn("second", window.flow.waiting)
            session.backend = "CPU"
            window.show_models()
            self.assertIn("Needs the graphics card", text("second"))
            self.assertIn("Not used", place("card", "second"))
            self.assertEqual(main.Desktop.usage(SimpleNamespace(live=SimpleNamespace(recognizer=session)))[2], "processor")
            discard(window)

    def test_the_meter_sees_this_process(self):
        import os
        from memory import Meter, memory
        meter = Meter()
        meter.read([os.getpid()])
        end = time.monotonic() + .3
        while time.monotonic() < end:
            pass
        found = meter.read([os.getpid()])
        work, used = found["processor"]
        self.assertTrue(0 < work.own <= 100 and 0 < work.all <= 100, work)
        self.assertTrue(1 << 20 < used.own < used.all < used.total, used)
        for share in found["card"]:
            self.assertGreaterEqual(share.total, share.own)
        self.assertEqual(memory(0), 0)
        meter.close()


class SpacelessTests(unittest.TestCase):
    def test_japanese_breaks_anywhere_and_has_no_spaces(self):
        from live_subtitles.captions import CaptionBuilder
        from live_subtitles.diarization_live import ColoredLine
        builder = CaptionBuilder(max_lines=3, max_chars=8)
        builder.add(list("今日はとても暑い") + ["で", "す。"], list("明日も"), 0.)
        self.assertEqual(builder.display_lines(), ["今日はとても暑い", "です。", "明日も"])
        line = ColoredLine([("今", 0), ("日", 0), ("は", 1), ("iPhone", 1), ("is", 1), ("good", 0)])
        self.assertEqual((str(line), line.runs), ("今日はiPhone is good", (("今日", 0), ("はiPhone is", 1), ("good", 0))))


class ReplacedModelTests(unittest.TestCase):
    def test_an_old_model_goes_only_when_the_new_one_is_here(self):
        import store, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            new, old = Path(tmp) / "new.gguf", Path(tmp) / "old.gguf"
            old.write_bytes(b"old")
            with patch.object(store, "REPLACED", {new: old.name}):
                store.tidy()
                self.assertTrue(old.exists())
                new.write_bytes(b"new")
                store.tidy()
                self.assertFalse(old.exists())
                store.tidy()


class DownloadTests(unittest.TestCase):
    """Against a small server on this PC that breaks off in the middle, as a bad connection does."""
    DATA = bytes(range(256)) * 20000

    def setUp(self):
        import hashlib, tempfile
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        import engine, store
        test, self.asked = self, []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                start = int(self.headers["Range"].removeprefix("bytes=").rstrip("-"))
                test.asked.append(start)
                data = test.DATA[start:]
                self.send_response(206 if test.ranges else 200)
                self.send_header("Content-Length", len(data if test.ranges else test.DATA))
                self.end_headers()
                self.wfile.write((data if test.ranges else test.DATA)[:test.limit])

            def log_message(self, *args):
                pass

        self.ranges, self.limit = True, None
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "models/a.gguf"
        self.store = store
        self.model = store.Model("live", "A", "", path, len(self.DATA), hashlib.sha256(self.DATA).hexdigest(),
                                 f"http://127.0.0.1:{self.server.server_port}/a")
        self.patches = [patch.object(engine, "CHECKED", Path(self.tmp.name) / "checked.json"), patch.object(store, "WAIT_S", 0)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def test_goes_on_after_a_break(self):
        self.limit = 2_000_000
        told = []
        self.assertTrue(self.store.fetch(self.model, told.append))
        self.assertEqual(self.model.path.read_bytes(), self.DATA)
        self.assertGreater(len(self.asked), 2)
        self.assertTrue(self.model.installed and told and not self.model.part.exists())

    def test_a_packed_model_is_unpacked(self):
        import gzip, hashlib
        from dataclasses import replace
        whole, self.DATA = self.DATA, gzip.compress(self.DATA)
        model = replace(self.model, size=len(self.DATA), sha=hashlib.sha256(self.DATA).hexdigest(),
                        unpacked=len(whole), unpacked_sha=hashlib.sha256(whole).hexdigest())
        self.assertTrue(self.store.fetch(model))
        self.assertEqual(model.path.read_bytes(), whole)
        self.assertTrue(model.installed)
        self.assertEqual([p.name for p in model.path.parent.iterdir()], [model.path.name])
        both = self.store.Bundle("tiny", "T", "", (model, replace(model, path=model.path.with_name("b.gguf"))))
        self.assertTrue(both.begun and not both.installed)
        told = []
        self.assertTrue(self.store.fetch(both, told.append) and both.installed)
        self.assertTrue(all(done > model.size for done in told), "the first file counts as done")

    def test_stop_keeps_what_is_there(self):
        self.assertFalse(self.store.fetch(self.model, stopped=lambda: len(self.asked) > 0))
        self.assertFalse(self.model.installed)
        self.model.part.write_bytes(self.DATA[:1000])
        self.assertTrue(self.store.fetch(self.model))
        self.assertEqual(self.asked[-1], 1000)

    def test_a_server_without_ranges_starts_again(self):
        self.model.path.parent.mkdir()
        self.model.part.write_bytes(self.DATA[:1000])
        self.ranges = False
        self.assertTrue(self.store.fetch(self.model))
        self.assertEqual(self.model.path.read_bytes(), self.DATA)

    def test_a_damaged_file_is_not_used(self):
        self.model.path.parent.mkdir()
        self.model.part.write_bytes(b"x" * 1000)
        with self.assertRaises(ValueError):
            self.store.fetch(self.model)
        self.assertFalse(self.model.installed or self.model.part.exists())


class ReasonTests(unittest.TestCase):
    def test_the_window_shows_no_folders(self):
        from engine import reason
        with self.assertRaises(OSError) as missing:
            open(Path(__file__).with_name("missing.gguf"))
        self.assertEqual(reason(missing.exception), "missing.gguf: No such file or directory")
        self.assertEqual(reason(OSError("Not enough free disk space")), "Not enough free disk space")


class RevisionTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        from revision import Builder
        self.timeline = SimpleNamespace(frontier=0, revision=0, resolve=lambda a, b, t: 1 if a >= 2 else 0)
        self.builder = Builder(max_chars=200)
        self.builder.add(self.words(("gruß", 0.0, 0.4), ("man", 0.5, 0.7), ("Gast,", 0.8, 1.5), ("und", 2.0, 2.2)),
                         self.words(("die", 2.3, 2.5)), 1.0)

    def words(self, *items, timeline=None):
        from live_subtitles.diarization_live import TimedWord
        return [TimedWord(t, a, b, timeline or self.timeline) for t, a, b in items]

    def test_replaces_an_utterance(self):
        from revision import apply
        new = self.words(("Begrüßt", 0.0, 0.5), ("Gäste.", 0.6, 1.5))
        self.assertTrue(apply(self.builder, [-0.2, 1.7], new, 2.0))
        self.assertEqual(self.builder.shown, ["Begrüßt", "Gäste.", "und"])
        self.assertEqual([w.resolve() for w in self.builder.meta], [0, 0, 1])
        self.assertEqual((len(self.builder.line_of), len(self.builder.arrivals)), (3, 3))
        self.assertEqual(self.builder.pending, "die")

    def test_adds_a_missed_sentence_where_it_was_spoken(self):
        from revision import apply
        self.assertTrue(apply(self.builder, [1.6, 1.9], self.words(("Oui.", 1.65, 1.85)), 2.0))
        self.assertEqual(self.builder.shown, ["gruß", "man", "Gast,", "Oui.", "und"])
        self.builder.clear()
        self.assertTrue(apply(self.builder, [5, 6], self.words(("Non.", 5, 6)), 7.0))
        self.assertEqual(self.builder.display_lines(), ["Non."])

    def test_rolled_off_words_do_not_come_back(self):
        from revision import apply
        self.builder.arrivals[0] = None
        self.assertFalse(apply(self.builder, [-0.2, 1.7], self.words(("x", 0, 0.5)), 2.0))
        self.assertTrue(apply(self.builder, [-0.2, 1.7], self.words(("Grüß", 0, 0.4), ("Gott", 0.5, 1.5)), 2.0))
        self.assertEqual(self.builder.shown, ["gruß", "Gott", "und"])
        self.assertFalse(apply(self.builder, [2, 3], [], 2.0))

    def test_without_speakers_lines_stay_plain(self):
        from revision import Builder, PlainTimeline, apply
        plain = PlainTimeline()
        builder = Builder(max_chars=200)
        builder.speaker_rows = True
        builder.add(self.words(("gruß", 0, 1), timeline=plain), [], 1.0)
        self.assertTrue(apply(builder, [0, 1.2], self.words(("Gruß.", 0, 1), timeline=plain), 1.5))
        self.assertFalse(builder.has_speakers())
        self.assertEqual(builder.display_lines(), ["Gruß."])


if __name__ == "__main__":
    unittest.main()
