"""Build the test clips used by bench_asr.py: .cache/bench/cases.jsonl and .cache/bench/clips.

Easy: read speech in 12 languages. Medium: spontaneous German conversation, real English recordings.
Hard: the same German clips under babble, film sound, reverb, speed, low level, phone band and whisper;
language switches; one to four word turns; and sound without speech, where any word is an error.

usage: bench_corpus.py [books]   "books" only adds the audiobooks to the existing clips.
"""
import csv
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench_fetch import SITE  # noqa: E402

sys.path.insert(0, str(SITE))
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
from scipy import signal  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / ".cache/bench"
CLIPS = BENCH / "clips"
# Own recordings and film scenes, not published. Without them only the public sets can be built.
PRIVATE = Path(os.environ.get("PRIVATE_CORPUS", BENCH / "private"))
LEGACY, REAL = PRIVATE / "benchmark-results", PRIVATE / "bench"
RATE = 16000
GERMAN_CLIPS, OTHER_CLIPS, HARD_CLIPS = 300, 60, 60
TALK_CLIPS, SHORT_CLIPS, REAL_CLIPS = 150, 60, 20
WINDOW_S = (8, 20)          # conversation is cut at transcript boundaries into clips of this length
SHORT_S, SHORT_GAP_S, SHORT_WORDS = (0.4, 2.0), 0.25, 4
QUIET_DB, SPEED, REVERB_S = -35, 1.35, 0.7
NOISE_SNR_DB = {"babble10": 10, "babble3": 3, "film5": 5}
BABBLE_VOICES = 6
# German, another language, German in one stream; the app only closes a stream after 1.6 s of silence.
SWITCH_GAPS_S, SWITCH_LANGS, SWITCH_CLIPS, EDGE = {"switch-03": 0.3, "switch-08": 0.8}, ("fr", "en"), 30, 0.02
cases = []


def load(path):
    x, rate = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    return signal.resample_poly(x, RATE, rate).astype("float32") if rate != RATE else x


def add(group, lang, name, x, ref, **extra):
    path = CLIPS / group / f"{name}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        sf.write(path, np.clip(x, -1, 1), RATE, subtype="PCM_16")
    cases.append(dict(id=f"{group}/{name}", set=group, lang=lang, wav=str(path.relative_to(BENCH)), ref=ref,
                      seconds=round(len(x) / RATE, 3), **extra))


def fleurs(code, count):
    with (BENCH / f"fleurs/{code}.tsv").open(encoding="utf-8", newline="") as f:
        rows = [r for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)]
    picked = rows[::max(1, len(rows) // count)][:count]
    for row in picked:
        yield row[1][:-4], load(BENCH / "fleurs" / code / "test" / row[1]), row[2]


def windows(segments, lo=WINDOW_S[0], hi=WINDOW_S[1]):
    """Consecutive transcript segments joined into clips."""
    group = []
    for s in segments:
        if group and s["end"] - group[0]["start"] > hi:
            group = []
        group.append(s)
        if group[-1]["end"] - group[0]["start"] >= lo and re.search(r"[.!?]$", s["text"].strip()):
            yield group[0]["start"], group[-1]["end"], " ".join(g["text"].strip() for g in group)
            group = []


def spread(items, count):
    items = list(items)
    return [items[round(i)] for i in np.linspace(0, len(items) - 1, min(count, len(items)))] if items else []


def power(x):
    return float(np.mean(x ** 2)) + 1e-12


def mix(x, noise, snr_db, seed):
    start = np.random.default_rng(seed).integers(0, max(1, len(noise) - len(x)))
    n = np.resize(noise[start:], len(x))
    y = x + n * np.sqrt(power(x) / power(n) / 10 ** (snr_db / 10))
    return y / max(1, np.abs(y).max() / 0.98)


def reverb(x, seed):
    n = int(REVERB_S * RATE)
    tail = np.random.default_rng(seed).standard_normal(n) * 10 ** (-3 * np.arange(n) / n)
    tail[0] = 8
    y = signal.fftconvolve(x, tail)[:len(x)]
    return y * np.sqrt(power(x) / power(y))


def whisper(x, seed, order=18, frame=400, hop=160):
    """Replace the voice source with noise and keep the vocal tract filter: no pitch, like a whisper."""
    rng = np.random.default_rng(seed)
    win = np.hanning(frame)
    y = np.zeros(len(x) + frame)
    norm = np.zeros(len(x) + frame)
    for i in range(0, len(x) - frame, hop):
        f = x[i:i + frame] * win
        r = np.correlate(f, f, "full")[frame - 1:frame + order]
        if r[0] > 1e-7:
            r[0] *= 1.0001
            from scipy.linalg import solve_toeplitz
            a = np.concatenate([[1], -solve_toeplitz(r[:-1], r[1:])])
            gain = np.sqrt(max(power(signal.lfilter(a, 1, f)), 0))
            y[i:i + frame] += signal.lfilter([1], a, rng.standard_normal(frame) * gain) * win
        norm[i:i + frame] += win ** 2
    y = y[:len(x)] / np.maximum(norm[:len(x)], 0.1)
    y = signal.lfilter([1, -0.6], 1, y)  # whispers carry little low frequency energy
    return y * np.sqrt(power(x) / power(y)) * 0.4


def hard(clips, others, film):
    noise = {"babble": sum(np.resize(x / np.sqrt(power(x)), RATE * 60) for x in others[:BABBLE_VOICES]), "film": film}
    for k, (name, x, ref) in enumerate(clips):
        for kind, snr in NOISE_SNR_DB.items():
            add("de-" + kind, "de", name, mix(x, noise["film" if kind.startswith("film") else "babble"], snr, k), ref)
        add("de-quiet", "de", name, x * 10 ** (QUIET_DB / 20) / np.sqrt(power(x)) * 0.1, ref)
        add("de-reverb", "de", name, reverb(x, k), ref)
        # Speeding up by resampling the overlap-add grid would change pitch, so stretch in the STFT domain.
        f, _, z = signal.stft(x, RATE, nperseg=512, noverlap=384)
        t = np.arange(0, z.shape[1] - 1, SPEED)
        i = t.astype(int)
        step = np.angle(z[:, i + 1]) - np.angle(z[:, i])
        phase = np.cumsum(np.concatenate([np.angle(z[:, :1]), step[:, :-1]], axis=1), axis=1)
        _, fast = signal.istft(np.abs(z[:, i]) * np.exp(1j * phase), RATE, nperseg=512, noverlap=384)
        add("de-fast", "de", name, fast.astype("float32"), ref)
        band = signal.butter(4, (300, 3400), "bandpass", fs=RATE, output="sos")
        add("de-phone", "de", name, signal.sosfilt(band, x), ref)
        add("de-whisper", "de", name, whisper(x, k), ref)


def trim(x):
    loud = np.flatnonzero(np.abs(x) > EDGE * np.abs(x).max())
    return x[loud[0]:loud[-1] + 1]


def switches(german, foreign):
    # Without digits: number normalization knows only one language per clip.
    plain = lambda clips: [c for c in clips if not re.search(r"\d", c[2])]  # noqa: E731
    german, foreign = plain(german), {k: plain(v) for k, v in foreign.items()}
    for group, gap_s in SWITCH_GAPS_S.items():
        gap = np.zeros(int(gap_s * RATE), "float32")
        for k in range(SWITCH_CLIPS):
            lang = SWITCH_LANGS[k % len(SWITCH_LANGS)]
            a, b = german[k], german[-1 - k]  # neighbours can be the same sentence
            m = foreign[lang][k % len(foreign[lang])]
            add(group, "de", f"{k:02}-{lang}", np.concatenate([trim(a[1]), gap, trim(m[1]), gap, trim(b[1])]),
                " ".join((a[2], m[2], b[2])))


def srt(path):
    for block in path.read_text(encoding="utf-8-sig").split("\n\n"):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+) --> (\d+):(\d+):(\d+)[,.](\d+)\n(.+)", block, re.S)
        if m:
            t = [int(v) for v in m.groups()[:8]]
            yield dict(start=t[0] * 3600 + t[1] * 60 + t[2] + t[3] / 1000, end=t[4] * 3600 + t[5] * 60 + t[6] + t[7] / 1000,
                       text=re.sub(r"<[^>]+>|\s+", " ", m[9]))


def books():
    for row in json.loads((BENCH / "books/metadata.json").read_text(encoding="utf-8")):
        add(f"{row['lang']}-book", row["lang"], Path(row["file"]).stem, load(BENCH / "books" / row["file"]), row["text"])


def main():
    if sys.argv[1:] == ["books"]:
        old = map(json.loads, (BENCH / "cases.jsonl").read_text(encoding="utf-8").splitlines())
        cases.extend(c for c in old if not c["set"].endswith("-book"))
        books()
        return finish()
    german = list(fleurs("de_de", GERMAN_CLIPS))
    for name, x, ref in german:
        add("de-read", "de", name, x, ref)
    others, foreign = [], {}
    for tsv in sorted((BENCH / "fleurs").glob("*.tsv")):
        code = tsv.stem
        if code != "de_de":
            lang = {"cmn_hans_cn": "zh"}.get(code, code[:2])
            for name, x, ref in fleurs(code, OTHER_CLIPS):
                add(f"{lang}-read", lang, name, x, ref)
                foreign.setdefault(lang, []).append((name, x, ref))
            others.append(x)

    for path in sorted((BENCH / "podcast").glob("*.json")):
        x = load(path.with_suffix(".wav"))
        segments = [dict(start=s["startTime"], end=s["endTime"], text=s["body"])
                    for s in json.loads(path.read_text(encoding="utf-8"))["segments"]]
        for k, (a, b, ref) in enumerate(spread(windows(segments), TALK_CLIPS)):
            add("de-talk", "de", f"{path.stem[:5]}-{k:03}", x[int(a * RATE):int(b * RATE)], ref)
        lone = [b for a, b, c in zip(segments, segments[1:], segments[2:])
                if SHORT_S[0] <= b["end"] - b["start"] <= SHORT_S[1] and len(b["text"].split()) <= SHORT_WORDS
                and b["start"] - a["end"] >= SHORT_GAP_S and c["start"] - b["end"] >= SHORT_GAP_S]
        for k, s in enumerate(spread(lone, SHORT_CLIPS)):
            a, b = (s["start"] - SHORT_GAP_S / 2) * RATE, (s["end"] + SHORT_GAP_S / 2) * RATE
            add("de-short", "de", f"{path.stem[:5]}-{k:03}", x[int(a):int(b)], s["text"])

    for path in sorted(REAL.glob("*.json")):
        x, data = load(path.with_suffix(".wav")), json.loads(path.read_text(encoding="utf-8"))
        for k, (a, b, ref) in enumerate(spread(windows(data["segments"]), REAL_CLIPS)):
            add("en-real", "en", f"{path.stem}-{k:02}", x[int(a * RATE):int(b * RATE)], ref)

    film, subs = load(REAL / "src/tos16k.wav"), list(srt(REAL / "src/TOS-en.srt"))
    for k, (a, b, ref) in enumerate(windows(subs)):
        add("en-film", "en", f"tos-{k:02}", film[int(a * RATE):int(b * RATE)], ref)
    gaps = [(a["end"] + 0.5, b["start"] - 0.5) for a, b in zip(subs, subs[1:]) if b["start"] - a["end"] >= 4]
    bed = [film[int(a * RATE):int(b * RATE)] for a, b in gaps]
    print("film sound without speech", round(sum(map(len, bed)) / RATE), "s")
    for k, x in enumerate(bed):
        add("no-speech", "de", f"film-{k:02}", x, "")
    rng = np.random.default_rng(0)
    add("no-speech", "de", "silence", np.zeros(RATE * 10, "float32"), "")
    white = np.cumsum(rng.standard_normal(RATE * 10))
    pink = signal.sosfilt(signal.butter(2, 60, "highpass", fs=RATE, output="sos"), white)
    add("no-speech", "de", "noise", pink / np.abs(pink).max() * 0.2, "")
    hard(german[::max(1, len(german) // HARD_CLIPS)][:HARD_CLIPS], others, np.concatenate(bed))
    switches(german, foreign)

    for row in map(json.loads, (BENCH / "mixed/metadata.jsonl").read_text(encoding="utf-8").splitlines()):
        wav = BENCH / "mixed" / row["file_name"]
        if wav.exists():
            lang = {"deu": "de", "ita": "it", "fra": "fr", "spa": "es"}[row["language"][:3]]
            add(f"{lang}-en-mixed", lang, row["id"], load(wav), row["text"])
    for row in json.loads((LEGACY / "extreme/audio/manifest.json").read_text(encoding="utf-8-sig")):
        if row.get("asr_score") and row["split"] == "holdout":
            add("de-voices", "de", row["id"], load(LEGACY / "extreme/audio" / row["wav"]), row["reference"])
    for row in json.loads((LEGACY / "acceptance/human/manifest.json").read_text(encoding="utf-8-sig")):
        if row["id"] == "whisper":
            add("en-whisper", "en", "human", load(LEGACY / "acceptance/human/whisper.wav"), " ".join(s["text"] for s in row["segments"]))

    if (BENCH / "books").exists():
        books()
    finish()


def finish():
    (BENCH / "cases.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
    totals = {}
    for c in cases:
        n, s = totals.get(c["set"], (0, 0))
        totals[c["set"]] = n + 1, s + c["seconds"]
    for name, (n, s) in totals.items():
        print(f"{name:14} {n:4} clips {s / 60:6.1f} min")
    print("total", len(cases), round(sum(c["seconds"] for c in cases) / 3600, 2), "h")


if __name__ == "__main__":
    main()
