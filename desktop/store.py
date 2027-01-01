"""The speech models: what they are, whether they are here, and their download."""
import gzip
import hashlib
import logging
import shutil
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread

import truststore
from PySide6.QtCore import QObject, Signal

from engine import ASR, COHERE, DIAR, HASHES, SECOND_HASHES, TINY, TINY_HASHES, reason, remember
from live_subtitles import APP_NAME

HUB = "https://huggingface.co/"
# Fixed revisions: a file that changes there later cannot reach the app.
NVIDIA = HUB + "mudler/parakeet-cpp-gguf/resolve/07a08a3a405d20c5434b9a1442f6e6cf571f57ad/"
COHERE_AT = HUB + "handy-computer/cohere-transcribe-2.0-gguf/resolve/c5ee570b152bafdede71a08da15a10526d889209/"
TINYASR = HUB + "TelegramMessenger/TinyASR/resolve/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models/"
CHUNK, TIMEOUT_S = 1 << 20, 30
TRIES, WAIT_S = 5, 3  # in a row without a single new byte
TELL_S = 0.25  # between two progress reports
SPARE = 500_000_000  # free space that stays on the disk
AGENT = {"User-Agent": APP_NAME.lower()}
# Windows checks the certificate: Python alone does not know those a new PC has not needed yet.
TRUST = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


@dataclass(frozen=True)
class Model:
    key: str
    name: str
    what: str
    path: Path
    size: int
    sha: str
    url: str
    needed: bool = False
    unpacked: int = 0  # size and hash after unpacking, if it comes as .gz
    unpacked_sha: str = ""

    @property
    def installed(self):
        try:
            return self.path.stat().st_size == (self.unpacked or self.size)
        except OSError:
            return False

    @property
    def part(self):
        return self.path.with_name(self.path.name + ".part")

    @property
    def begun(self):
        return self.part.exists()


@dataclass(frozen=True)
class Bundle:
    """Several files that are one model for the user."""
    key: str
    name: str
    what: str
    files: tuple

    @property
    def size(self):
        return sum(f.size for f in self.files)

    @property
    def installed(self):
        return all(f.installed for f in self.files)

    @property
    def begun(self):
        return any(f.installed or f.begun for f in self.files)


# Name, size and hash of the download, size when unpacked.
TINY_PACKS = (
    ("fr-de", 32_274_593, "bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226", 37_013_290),
    ("pl-cs-sk", 31_813_763, "66ecf9a7b787e9dc77e8b1eb56357e38f309101ea8c531825b34961f8da891fd", 39_697_123),
    ("en-ru-uk", 33_400_935, "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53", 38_257_705),
    ("tr-az", 31_313_496, "8c24de3262e4615cb0734a32be7ebf9e48eaddf60d9a9bfd4f95d16bb0691a78", 37_020_527),
)


MODELS = (
    Model("live", "Nemotron 3.5", "Writes each word at once, in 32 languages. By NVIDIA. Needed.", ASR, 983_696_512, HASHES[ASR],
          NVIDIA + ASR.name, needed=True),
    Model("second", "Cohere Transcribe 2.0", "Corrects the words, with far fewer mistakes, in 14 languages. By Cohere.", COHERE,
          1_404_711_296, SECOND_HASHES[COHERE], COHERE_AT + COHERE.name),
    Bundle("tiny", "TinyASR", "Writes German, French, Polish, Russian and Turkish better where nobody corrects. By Telegram.",
           tuple(Model("tiny", "TinyASR", "", TINY / f"{name}.tzf", size, sha, f"{TINYASR}{name}.tzf.gz", unpacked=unpacked,
                       unpacked_sha=TINY_HASHES[TINY / f"{name}.tzf"]) for name, size, sha, unpacked in TINY_PACKS)),
    Model("voices", "Nemotron 3 diarization", "Tells the voices apart, for the colors. By NVIDIA.", DIAR, 108_674_624, HASHES[DIAR],
          NVIDIA + DIAR.name),
)

# The larger files of version 0.1.0. They make as many mistakes, so they go as soon as the smaller ones are here.
REPLACED = {ASR: "nemotron-3.5-asr-streaming-0.6b-f16.gguf", DIAR: "nemotron-3-diarization-f16.gguf",
            COHERE: "cohere-transcribe-2.0-Q8_0.gguf"}


def tidy():
    for path, old in REPLACED.items():
        try:
            if path.is_file():
                path.with_name(old).unlink(missing_ok=True)
        except OSError as exc:
            logging.warning("An old model stays: %s", exc)


def fetch(model, tell=lambda done: None, stopped=lambda: False):
    """Download one model, going on where an earlier try stopped. False if it was stopped."""
    if isinstance(model, Bundle):
        before = 0
        for file in model.files:
            if not file.installed and not fetch(file, lambda done, before=before: tell(before + done), stopped):
                return False
            before += file.size
        return True
    model.path.parent.mkdir(parents=True, exist_ok=True)
    part, digest = model.part, hashlib.sha256()
    if part.exists() and part.stat().st_size > model.size:
        part.unlink()
    done = 0
    with part.open("ab+") as out:
        out.seek(0)
        while chunk := out.read(CHUNK):
            digest.update(chunk)
            done += len(chunk)
        if shutil.disk_usage(part.parent).free < model.size - done + SPARE:
            raise OSError("Not enough free disk space")
        failed, told = 0, 0.0
        while done < model.size:
            before = done
            try:
                request = urllib.request.Request(model.url, headers=AGENT | {"Range": f"bytes={done}-"})
                with urllib.request.urlopen(request, timeout=TIMEOUT_S, context=TRUST) as src:
                    if src.status != 206 and done:  # the server starts from the beginning
                        out.truncate(0)
                        digest, done, before = hashlib.sha256(), 0, 0
                    while chunk := src.read(CHUNK):
                        if stopped():
                            return False
                        out.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        if time.monotonic() - told > TELL_S:
                            told = time.monotonic()
                            tell(done)
                        if done > model.size:
                            break
                if done > model.size:
                    break
                if done == before:
                    raise OSError("The server sent nothing")
            except (OSError, urllib.error.URLError) as exc:
                failed = 1 if done > before else failed + 1
                if failed >= TRIES:
                    raise
                logging.warning("Download of %s interrupted, going on: %s", model.name, exc)
                if stopped():
                    return False
                time.sleep(WAIT_S)
    if digest.hexdigest() != model.sha:
        part.unlink()
        raise ValueError("The download was damaged. Try again.")
    if model.unpacked:
        whole = part.with_suffix(".unpacked")
        with gzip.open(part) as src, whole.open("wb") as out:
            shutil.copyfileobj(src, out, CHUNK)
        whole.replace(model.path)
        part.unlink()
    else:
        part.replace(model.path)
    remember(model.path, model.unpacked_sha or model.sha)
    tidy()
    return True


class Downloads(QObject):
    """Fetches models one after the other, so each has the whole line."""
    changed = Signal()
    finished = Signal(str)  # key of a model that is now installed

    def __init__(self):
        super().__init__()
        self.waiting, self.done, self.errors = [], {}, {}
        self.current, self.stop = None, Event()

    def add(self, models):
        for model in models:
            if not model.installed and model is not self.current and model not in self.waiting:
                self.errors.pop(model.key, None)
                self.waiting.append(model)
        if self.current is None and self.waiting:
            self.stop.clear()
            self.current = self.waiting.pop(0)
            Thread(target=self._run, name="download", daemon=True).start()
        self.changed.emit()

    def cancel(self):
        self.waiting.clear()
        self.stop.set()
        self.changed.emit()

    def _run(self):
        while self.current:
            model = self.current

            def tell(done):
                self.done[model.key] = done
                self.changed.emit()

            try:
                if fetch(model, tell, self.stop.is_set):
                    self.finished.emit(model.key)
            except (OSError, ValueError) as exc:
                logging.warning("Download of %s failed: %s", model.name, exc)
                self.errors[model.key] = "No connection" if isinstance(exc, urllib.error.URLError) else reason(exc)
            self.current = self.waiting.pop(0) if self.waiting and not self.stop.is_set() else None
            self.changed.emit()
