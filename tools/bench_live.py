"""Measure the real engine, live model and second pass together, on test audio. Nothing is played.

usage: bench_live.py <set>[:clips] ... | podcast[:minutes] | scene[:dB]   Environment: LS_LIVE (engine), SPEED (default 4), SPEAKERS=1,
ONLY=1 or 2 (one or two models). "Right after" says how long after it was spoken a word is on screen for good, use SPEED=1 for it.
Clips of a set are joined with a pause into one stream, as in real use. "scene" imitates a film: German conversation and
switches to French and English over film sound that never stops and is that many dB below the voices.
"""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

from bench_score import score  # also finds the packages below

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from engine import ASR, DLL, LIVE, SECOND_ENV  # noqa: E402

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / ".cache/bench"
ENGINE = os.environ.get("LS_LIVE", str(LIVE))
SPEED = os.environ.get("SPEED", "4")
RATE, GAP_S = 16000, 1.0
LOAD_S = 4  # silence first, so the second model is ready
PODCAST, PODCAST_START_S = "fg100-stellarator", 1200
SAME_WORD_S = 1.0  # the same word this close in time is the same one
SCENE_SETS, SCENE_CLIPS, SCENE_GAP_S, SCENE_DB = ("de-talk", "switch-03"), 5, 3.0, 10


def podcast(minutes):
    a, b = PODCAST_START_S, PODCAST_START_S + 60 * minutes
    x, _ = sf.read(BENCH / f"podcast/{PODCAST}.wav", dtype="float32", start=a * RATE, stop=b * RATE)
    segments = json.loads((BENCH / f"podcast/{PODCAST}.json").read_text(encoding="utf-8"))["segments"]
    return x, [(" ".join(s["body"] for s in segments if a <= s["startTime"] and s["endTime"] <= b), "de")]


def joined(name, count):
    cases = [c for c in map(json.loads, (BENCH / "cases.jsonl").open(encoding="utf-8")) if c["set"] == name]
    cases = cases[::max(1, len(cases) // count)][:count]
    audio = []
    for c in cases:
        audio += [sf.read(BENCH / c["wav"], dtype="float32")[0], np.zeros(int(GAP_S * RATE), "float32")]
    return np.concatenate(audio), [(" ".join(c["ref"] for c in cases), cases[0]["lang"])]


def scene(snr_db):
    every = list(map(json.loads, (BENCH / "cases.jsonl").open(encoding="utf-8")))
    sets = [[c for c in every if c["set"] == name] for name in SCENE_SETS]
    cases = [c for group in zip(*(s[::len(s) // SCENE_CLIPS][:SCENE_CLIPS] for s in sets)) for c in group]
    voices = [sf.read(BENCH / c["wav"], dtype="float32")[0] for c in cases]
    gap = np.zeros(int(SCENE_GAP_S * RATE), "float32")
    speech = np.concatenate([part for x in voices for part in (gap, x)] + [gap])
    film = np.concatenate([sf.read(p, dtype="float32")[0] for p in sorted((BENCH / "clips/no-speech").glob("film-*.wav"))])
    level = np.mean(np.concatenate(voices) ** 2) / np.mean(film ** 2) / 10 ** (snr_db / 10)
    x = speech + np.resize(film, len(speech)) * np.sqrt(level)
    return (x / max(1, np.abs(x).max())).astype("float32"), [(" ".join(c["ref"] for c in cases), "de")]


def revise(words, revision):
    a, b = revision["span"]
    kept = [w for w in words if w[1] is None or not a <= (w[1] + w[2]) / 2 < b]
    at = next((i for i, w in enumerate(kept) if w[1] is not None and w[1] >= a), len(kept))
    kept[at:at] = revision["words"]
    return kept


def bare(word):
    return "".join(c for c in word.lower() if c.isalnum())


class Screen:
    """When each word appeared, to find out how long the final text took to stand there for good."""
    def __init__(self):
        self.shown, self.vanished = [], 0

    def show(self, words, now):
        old, self.shown = self.shown, []
        for w in words:
            if w[1] is None:
                continue
            key, middle = bare(w[0]), (w[1] + w[2]) / 2
            same = min((o for o in old if o[0] == key and abs(o[1] - middle) < SAME_WORD_S), key=lambda o: abs(o[1] - middle), default=None)
            if same:
                old.remove(same)
            self.shown.append((key, middle, w[2], same[3] if same else now))
        self.vanished += len(old)

    def lags(self):
        return [since - end for _, _, end, since in self.shown]


def run(audio, second):
    path = BENCH / "live.f32"
    np.concatenate([np.zeros(int(LOAD_S * float(SPEED) * RATE), "float32"), audio]).astype("<f4").tofile(path)
    env = dict(os.environ, PARAKEET_DEVICE="Vulkan0", **({k: str(v) for k, v in SECOND_ENV.items()} if second else {}))
    speakers = "native" if os.environ.get("SPEAKERS") == "1" else "0"
    p = subprocess.Popen([ENGINE, "--desktop", "Vulkan", DLL, ASR, "auto", f"file:{SPEED}:{path}", speakers],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    words, report, queue, screen = [], {}, [], Screen()
    while header := p.stdout.read(8):
        size, samples = struct.unpack("<II", header)
        event = json.loads(p.stdout.read(size))
        p.stdout.read(samples * 4)
        queue += [b[0] for b in event.get("batch", [])]
        report = event if "capture" in event else report
        for u in event.get("updates", []):
            if "revision" in u:
                words = revise(words, u["revision"])
            words += u["committed"]
            screen.show(words + u["pending"], event["samples"] / RATE)
    p.stdin.close()
    assert p.wait() == 0, "the engine failed"
    return " ".join(w[0] for w in words), report.get("second"), float(np.percentile(queue, 99)), max(queue), screen


if __name__ == "__main__":
    assert revise([["a", 0, 1], ["b", 2, 3], ["c", 4, 5]], dict(span=[1.5, 3.5], words=[["x", 2, 2.5], ["y", 2.5, 3]])) == \
        [["a", 0, 1], ["x", 2, 2.5], ["y", 2.5, 3], ["c", 4, 5]]
    for arg in sys.argv[1:]:
        name, _, n = arg.partition(":")
        audio, refs = podcast(int(n or 5)) if name == "podcast" else scene(int(n or SCENE_DB)) if name == "scene" else joined(name, int(n or 10))
        for second in {"1": (False,), "2": (True,)}.get(os.environ.get("ONLY"), (False, True)):
            text, report, p99, worst, screen = run(audio, second)
            lags = screen.lags() or [0]
            s = score([(ref, text, lang) for ref, lang in refs])
            line = f"{name:12} {len(audio) / RATE / 60:4.1f} min  {'two models' if second else 'live only ':10}  WER {s['wer']:5.1f}  " \
                   f"sub {s['s']} del {s['d']} ins {s['i']} of {s['n']}  queue p99 {p99:.0f} max {worst:.0f} ms  " \
                   f"right after median {np.median(lags):.2f} s, mean {np.mean(lags):.2f}, p90 {np.percentile(lags, 90):.2f}, words taken back {screen.vanished}"
            if second:
                d = report.pop("delay_s") or [0]
                line += f"  after the voice: median {np.median(d):.2f} s, p90 {np.percentile(d, 90):.2f}  {json.dumps(report)}"
            print(line, flush=True)
            (BENCH / f"live-{name}-{'two' if second else 'one'}.txt").write_text(f"{text}\n\nREF\n{refs[0][0]}\n", encoding="utf-8")
