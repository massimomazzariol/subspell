"""Score every run in .cache/bench/out and print the tables as Markdown. usage: bench_report.py [run name part]"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from bench_score import score  # also finds the packages below

import numpy as np
from rapidfuzz.distance import Levenshtein

BENCH = Path(__file__).resolve().parents[1] / ".cache/bench"
CLOCK = "parakeet-tdt-0.6b-v3-Q8_0__offline__auto"  # its word times are the common clock for the streaming delay
HARD = {"de-babble10", "de-babble3", "de-film5", "de-quiet", "de-reverb", "de-fast", "de-phone", "de-whisper"}
SUMMARY = ("de-read", "de-read-no-numbers", "de-talk", "de-short", "de-hard", "de-en-mixed", "en-real", "en-film", "other-read", "other-mixed")


def words(text):
    return re.findall(r"[\w']+", text.lower())


def table(head, rows):
    print("| " + " | ".join(head) + " |\n|" + "---|" * len(head))
    for row in rows:
        print("| " + " | ".join(f"{v:.1f}" if isinstance(v, float) else str(v) for v in row) + " |")
    print()


def groups(name, ref):
    yield name
    if name == "de-read" and not re.search(r"\d", ref):
        yield "de-read-no-numbers"  # recognition only, whatever way a model writes numbers
    if name in HARD:
        yield "de-hard"
    if name.endswith("-read") and name != "de-read":
        yield "other-read"
    if name.endswith("-mixed") and name != "de-en-mixed":
        yield "other-mixed"


def delays(row, clock):
    """(ms from the end of each word to its first correct appearance, words changed after they were shown)"""
    final, seen, changed, before = words(row["text"]), {}, 0, []
    for at, committed, tentative in row["trace"]:
        now = words(committed + tentative)
        same = len(before) - len(Levenshtein.editops(before, now[:len(before)])) if before else 0
        changed += len(before) - max(0, same)
        for k, w in enumerate(now[:len(final)]):
            if w == final[k]:
                seen.setdefault(k, at)
        before = now
    timed = [(w, end) for text, _, end in clock for w in words(text)]
    found = []
    for op in Levenshtein.opcodes([w for w, _ in timed], final):
        if op.tag == "equal":
            found += [seen[b] - timed[a][1] for a, b in zip(range(op.src_start, op.src_end), range(op.dest_start, op.dest_end)) if b in seen]
    return found, changed


def main():
    cases = {c["id"]: c for c in map(json.loads, (BENCH / "cases.jsonl").open(encoding="utf-8"))}
    runs = {}
    for path in sorted((BENCH / "out").glob("*.jsonl")):
        rows = [json.loads(line) for line in path.open(encoding="utf-8")]
        runs[path.stem] = [r for r in rows if r.get("id") in cases], [r["meta"] for r in rows if "meta" in r]
    clock = {r["id"]: r["words"] for r in runs.get(CLOCK, ([], []))[0] if r.get("words")}
    want = sys.argv[1] if len(sys.argv) > 1 else ""
    detail, summary, live, silent = defaultdict(dict), [], [], []
    for name, (rows, meta) in runs.items():
        if want not in name:
            continue
        pairs, fail = defaultdict(list), sum("error" in r for r in rows)
        for r in rows:
            c = cases[r["id"]]
            if c["ref"]:
                for g in groups(c["set"], c["ref"]):
                    pairs[g].append((c["ref"], r["text"], c["lang"]))
        for g, p in pairs.items():
            detail[g][name] = score(p)
        cell = lambda g: f"{detail[g][name]['wer']:.1f}" if name in detail[g] else "-"  # noqa: E731
        last = max(meta, key=lambda m: m["realtime"], default={})  # a resumed run has several
        summary.append([name, *map(cell, SUMMARY), fail, round(last.get("vram_mib", 0)), round(last.get("realtime", 0), 1)])
        quiet = [r for r in rows if not cases[r["id"]]["ref"]]
        if quiet:
            minutes = sum(cases[r["id"]]["seconds"] for r in quiet) / 60
            invented = [words(r["text"]) for r in quiet]
            silent.append([name, sum(map(len, invented)), sum(map(len, invented)) / minutes, sum(map(bool, invented)), len(quiet)])
        streamed = [r for r in rows if "feeds" in r]
        if streamed:
            feeds = np.concatenate([r["feeds"] for r in streamed])
            found, changed, total = [], 0, 0
            for r in streamed:
                if r["id"] in clock:
                    d, n = delays(r, clock[r["id"]])
                    found += d
                    changed += n
                    total += len(words(r["text"]))
            p = np.percentile(found, (50, 90, 99)) if found else [np.nan] * 3
            live.append([name, *map(float, p), 100 * changed / max(1, total), *map(float, np.percentile(feeds, (50, 95, 99))),
                         float(feeds.max()), len(found)])
    summary.sort(key=lambda r: float(r[1]) if r[1] != "-" else 999)
    print("## Word error rate, percent\n")
    table(["Run", *SUMMARY, "Failed", "VRAM MiB", "x real time"], summary)
    print("## Streaming\n")
    table(["Run", "Delay p50 ms", "p90", "p99", "Changed words %", "Feed p50 ms", "p95", "p99", "Max", "Words"], live)
    print("## Words invented where nobody speaks\n")
    table(["Run", "Words", "Per minute", "Clips with words", "Clips"], silent)
    print("## Every set\n")
    for g in sorted(detail):
        print(f"### {g}\n")
        table(["Run", "WER", "95% interval", "CER", "Sub", "Del", "Ins", "Ref words", "Clips"],
              [[n, s["wer"], f"{s['lo']:.1f} to {s['hi']:.1f}", s["cer"], s["s"], s["d"], s["i"], s["n"], s["clips"]]
               for n, s in sorted(detail[g].items(), key=lambda kv: kv[1]["wer"])])


if __name__ == "__main__":
    # "a" shown at 500 ms for a word ending at 300; "x" is later corrected to "b".
    probe = dict(text="a b", trace=[(500, "", "a x"), (900, "a b", "")])
    assert delays(probe, [("a", 0, 300), ("b", 300, 600)]) == ([200, 300], 1)
    main()
