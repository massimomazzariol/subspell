"""Does context help the second pass, and how good is the podcast transcript itself?

usage: bench_context.py run <podcast> | report
"run" cuts a whole episode at pauses, as the app does, and writes each utterance with Cohere 2.0 (automatic and told
the language) and with Parakeet Ultra. "report" compares them with the published transcript.
"""
import difflib
import json
import sys
from collections import Counter

import bench_asr as asr  # also finds the packages below
import soundfile as sf

from bench_score import score, tokens

SECOND, JUDGE, LANG = "cohere-transcribe-2.0-Q8_0", "parakeet-ultra-Q8_0", "de"
RATE, FRAME = 16000, 512
# The rules of crates/live/src/second.rs.
VOICE, STILL_VOICE, PAUSE_S, LONG_S, LONG_PAUSE_S, LONGEST_S, PAD_S = 0.3, 0.15, 0.5, 10, 0.2, 20, 0.1
SHORT_S = (1, 2, 4)  # report utterances up to these lengths
TERM_LETTERS, TERM_TIMES = 7, 4  # a topic word: long, and in one episode this often but never in the other
OUT = asr.BENCH / "context"


def cut(probs):
    """First and last sample of each utterance."""
    first = last = None
    for i, p in enumerate(probs):
        if first is None:
            if p >= VOICE:
                first = last = i
        elif p >= VOICE or (p >= STILL_VOICE and last + 1 == i):
            last = i
        if first is None:
            continue
        pause = LONG_PAUSE_S if (i - first) * FRAME >= LONG_S * RATE else PAUSE_S
        if (i - last) * FRAME >= int(pause * RATE) or (i - first) * FRAME >= LONGEST_S * RATE:
            if last > first:
                yield first * FRAME, (last + 1) * FRAME
            first = None


def run(name):
    pcm, _ = sf.read(asr.BENCH / f"podcast/{name}.wav", dtype="float32")
    load = lambda m, backend: asr.tc.Model(asr.BENCH / f"models/{m}.gguf", backend=backend)  # noqa: E731
    vad = load(asr.VAD, "cpu").vad_session()
    second, judge = load(SECOND, "vulkan").session(), load(JUDGE, "vulkan").session()
    OUT.mkdir(exist_ok=True)
    with (OUT / f"{name}.jsonl").open("w", encoding="utf-8") as f:
        for a, b in cut(vad.run(pcm).probs):
            x = pcm[max(0, a - int(PAD_S * RATE)):b + int(PAD_S * RATE)]
            row = dict(start=a / RATE, end=b / RATE, auto=second.run(x).text.strip(),
                       hint=second.run(x, language=LANG).text.strip(), judge=judge.run(x).text.strip())
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()


def foreign(text):
    return any(c.isalpha() and ord(c) > 0x24F for c in text)


def report():
    whole = {p.stem: [json.loads(line) for line in p.open(encoding="utf-8")] for p in sorted(OUT.glob("*.jsonl"))}
    refs = {}
    for name, rows in whole.items():
        segments = json.loads((asr.BENCH / f"podcast/{name}.json").read_text(encoding="utf-8"))["segments"]
        refs[name] = " ".join(s["body"] for s in segments if s["startTime"] < rows[-1]["end"])
    for name, rows in whole.items():
        texts = {k: " ".join(r[k] for r in rows) for k in ("auto", "hint", "judge")}
        print(f"\n{name}: {len(rows)} utterances, {rows[-1]['end'] / 60:.0f} min")
        for k, text in texts.items():
            s = score([(refs[name], text, LANG)])
            print(f"  {k:5} WER {s['wer']:5.1f}  sub {s['s']} del {s['d']} ins {s['i']} of {s['n']}")
        for k in ("auto", "hint"):
            bad = [r for r in rows if foreign(r[k])]
            print(f"  {k:5} foreign letters in {len(bad)} utterances, lengths {[round(r['end'] - r['start'], 1) for r in bad][:20]}")
        low = 0
        for high in SHORT_S:
            part = [r for r in rows if low < r["end"] - r["start"] <= high]
            differ = [r for r in part if tokens(r["auto"], LANG) != tokens(r["hint"], LANG)]
            agree = lambda k: sum(tokens(r[k], LANG) == tokens(r["judge"], LANG) for r in differ)  # noqa: E731
            print(f"  {low} to {high} s: {len(part)}, automatic and told differ in {len(differ)}; Ultra agrees with automatic {agree('auto')}, told {agree('hint')}")
            low = high
        # Where app and transcript differ, whom does a third model support?
        ref, app, judge = (tokens(t, LANG) for t in (refs[name], texts["auto"], texts["judge"]))
        blocks = difflib.SequenceMatcher(None, app, judge, autojunk=False).get_matching_blocks()
        backed = {b.a + i for b in blocks for i in range(b.size)}
        votes = Counter()
        for op, a, b, c, d in difflib.SequenceMatcher(None, ref, app, autojunk=False).get_opcodes():
            if op in ("insert", "replace"):
                for i in range(c, d):
                    votes[op, i in backed] += 1
        print("  words of the app that are not in the transcript, and heard the same by Ultra:",
              {op: f"{votes[op, True]} of {votes[op, True] + votes[op, False]}" for op in ("insert", "replace")})
        # Topic words the model missed although it wrote them correctly elsewhere: the most a vocabulary could repair.
        other = {t for n, text in refs.items() if n != name for t in tokens(text, LANG)}
        have, want = Counter(app), Counter(ref)
        terms = {t: n for t, n in want.items() if len(t) >= TERM_LETTERS and n >= TERM_TIMES and t not in other}
        missed = {t: n - have[t] for t, n in terms.items() if have[t] < n}
        print(f"  topic words {len(terms)}, said {sum(terms.values())} times, missing {sum(missed.values())}:",
              dict(Counter(missed).most_common(15)))


if __name__ == "__main__":
    assert list(cut([0] * 10 + [0.9] * 30 + [0] * 20)) == [(10 * FRAME, 40 * FRAME)]
    assert foreign("うん also") and not foreign("Größe déjà")
    run(sys.argv[2]) if sys.argv[1] == "run" else report()
