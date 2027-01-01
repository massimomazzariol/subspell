"""Qt bridge to the Rust engine, which owns the sound and the models."""
import json
import logging
import os
import struct
import subprocess
from collections import deque
from threading import Event, Thread
from time import perf_counter

from engine import ASR, DIAR, DLL, HASHES, LIVE, reason, second_env, tiny_env, verify
from live_subtitles import paths
from live_subtitles.diarization_live import TimedWord, Timeline
from revision import PlainTimeline

ENGINE_LOG = "engine.log"
EVERYTHING = "all:"  # the engine's name for all programs, before volume and mute (capture.rs)
DEVICES = dict(Vulkan="Vulkan0", CPU="CPU")
TIMEOUT_S, CLOSE_S = 3, 2
SAMPLE_RATE, BLOCK = 16_000, 640  # as in crates/core/src/lib.rs
MESSAGE_BYTES = 1 << 20  # the engine never sends more at once
WORD_DELAY_S = .24  # Nemotron writes words about three 80 ms frames late
TIMINGS_KEPT = 3000


def ask(question):
    """What the engine knows about this PC: `--outputs` or `--programs`. Empty if Windows does not tell."""
    try:
        return json.loads(subprocess.run([LIVE, question], capture_output=True, timeout=TIMEOUT_S, check=True,
                                         creationflags=subprocess.CREATE_NO_WINDOW).stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        logging.warning("The engine did not answer %s: %s", question, exc)
        return []


def outputs():
    return ask("--outputs")


# What the engine tells of TinyASR: at work, given up, not used for the chosen language.
TINY_STATES = {True: "working", False: "busy", None: "unneeded"}


class Session(Thread):
    def __init__(self, controller, gen):
        super().__init__(name="native-events", daemon=True)
        self.owner = controller
        self.gen = gen
        self.backend = controller.backend
        self.stopping = Event()
        self.timeline = None
        self.stats = deque(maxlen=TIMINGS_KEPT)
        self.profile = dict(messages=0, bytes=0, decode_ms=0)
        self.capture_report = None
        self.speakers, self.second, self.tiny = controller.speakers, controller.second, controller.tiny
        # What each model does now, by its key in store.py. The names of the states: STATES in settings_view.py.
        self.parts = dict.fromkeys(["live", *(["second"] if self.second else []), *(["voices"] if self.speakers else []),
                                    *(["tiny"] if self.tiny else [])], "checking")
        self.helper = None  # process id of the correction
        self.voices_later = 0.  # on a slow graphics card the voices are told apart in longer steps
        self.device = EVERYTHING if controller.muted else controller.s.engine.device
        self.language = controller.s.engine.language
        self.proc = None

    def stop(self):
        self.stopping.set()
        if self.proc:
            self.proc.stdin.close()

    def run(self):
        try:
            self.listen()
        except Exception as exc:
            if not self.stopping.is_set() and self.gen == self.owner._gen:
                logging.exception("Native session stopped")
                self.owner._fail(reason(exc))
        finally:
            self.stop()
            if self.proc:
                try:
                    self.proc.wait(timeout=CLOSE_S)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
                self.proc.stdout.close()

    def listen(self):
        begin = perf_counter()
        for path in (DLL, ASR, *([DIAR] if self.speakers else [])):
            verify(path, HASHES[path])
        second = second_env() if self.second else {}
        tiny = tiny_env() if self.tiny else {}
        self.profile["verify_s"] = perf_counter() - begin
        if self.stopping.is_set():
            return
        self.parts = dict.fromkeys(self.parts, "loading")
        if self.second and not second:
            self.parts["second"] = "failed"
        self.timeline = Timeline(asr_delay=WORD_DELAY_S) if self.speakers else PlainTimeline() if second or tiny else None
        paths.LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(paths.LOG_DIR / ENGINE_LOG, "wb") as log:  # the last run only, the process keeps its own handle
            self.proc = subprocess.Popen(
                [LIVE, "--desktop", "Vulkan", DLL, ASR, self.language, self.device, "native" if self.speakers else "0"],
                env=dict(os.environ, PARAKEET_DEVICE=DEVICES[self.backend], **second, **tiny), creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
        if self.stopping.is_set():
            return
        pipe = self.proc.stdout
        while True:
            header = pipe.read(8)
            if not header:
                if self.stopping.is_set():
                    return
                logging.error("The engine ended with code %s", self.proc.wait())
                raise RuntimeError("The engine stopped unexpectedly")
            size, samples = struct.unpack("<II", header)
            if size > MESSAGE_BYTES or samples > BLOCK:
                raise ValueError("Invalid native event frame")
            payload = pipe.read(size)
            begin = perf_counter()
            event = json.loads(payload)
            self.profile["decode_ms"] += (perf_counter()-begin)*1000
            self.profile["messages"] += 1
            self.profile["bytes"] += 8 + size + samples*4
            pipe.read(samples * 4)
            if "batch" in event:
                self.stats.extend(event["batch"])
            if "capture" in event:
                self.profile.update(ipc_ms=event.get("ipc_ms"), synthetic=event.get("synthetic"),
                                    gain_db=event.get("gain_db"), second=event.get("second"))
                # Without the sentences it added: what people said does not belong in the log.
                logging.info("Second pass %s", {k: v for k, v in (event.get("second") or {}).items() if k != "added"})
                self.capture_report = event["capture"]
                logging.info("WASAPI %s", self.capture_report)
                if self.capture_report["error"]:
                    raise RuntimeError("Windows stopped giving its sound")  # the log has the details
                continue
            if self.stopping.is_set() or self.owner._gen != self.gen:
                continue
            if "status" in event:
                self.status(event["status"])
                continue
            if "ready" in event:
                self.parts.update({key: "working" for key in self.parts if key not in ("second", "tiny")})
                label = f"Nemotron 3.5 on {self.backend}"
                self.owner.engine_label = label
                self.owner.state.emit("live", f"Listening to {event['ready']} · {label}")
                continue
            if "queue_ms" in event:
                self.stats.append((event["queue_ms"], event.get("feed_ms", 0), event.get("total_ms", 0)))
            if event.get("segments") is not None:
                self.timeline.ingest(event["samples"] / SAMPLE_RATE - self.voices_later, *event["segments"])
            for update in event["updates"]:
                self.display(update, event["samples"] / SAMPLE_RATE)

    def status(self, status):
        """The engine gives parts up when the graphics card cannot keep up, see crates/live/src/load.rs."""
        given_up, correcting = status["given_up"], status["correcting"]
        self.helper, self.voices_later = status["pid"], status["voices_later_s"]
        if self.parts.get("second", "failed") != "failed":
            self.parts["second"] = ("failed" if correcting is None else "slow" if "correction" in given_up
                                    else "loading" if not correcting else "light" if "drafts" in given_up else "working")
        if "tiny" in self.parts:
            self.parts["tiny"] = "rests" if status["tiny"] and status["tiny_rests"] else TINY_STATES[status["tiny"]]
        if "voices" in given_up:
            self.parts["voices"] = "slow"
        logging.info("Engine %s", status)

    def display(self, update, now):
        def timed(items):
            return [TimedWord(text, a, b, self.timeline)
                    if self.timeline and self.timeline.enabled and a is not None and b is not None else text
                    for text, a, b in items]

        if "revision" in update:
            self.owner.revised.emit(self.gen, update["revision"]["span"], timed(update["revision"]["words"]))
        self.owner.words.emit(self.gen, timed(update["committed"]), timed(update["pending"]))
        if update["translation"]:
            self.owner.phrase.emit(self.gen, update["translation"])
