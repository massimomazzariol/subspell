"""Run one model over the bench cases on the GPU and append results to .cache/bench/out/<run>.jsonl.

usage: bench_asr.py <model> <mode> [auto|hint] [set,set,...]
mode: offline | offline:split=<ms> (each stretch between pauses of that length on its own) | stream |
stream:<option>=<int>,...  Options: right (Nemotron), left/chunk/ahead ms (Unified),
delay (Voxtral, 80 ms steps). Finished clips are skipped, so an interrupted run resumes.
"""
import ctypes
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench_fetch import SITE  # noqa: E402

sys.path.insert(0, str(SITE))
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

BENCH = Path(__file__).resolve().parents[1] / ".cache/bench"
NATIVE = BENCH / "runtime/native/transcribe-native-windows-x86_64-cpu-vulkan"
FEED = 640          # 40 ms, the block size of the live capture
VAD, PAD_MS = "silero-vad-v6.2-F32", 100  # audio kept around each stretch of speech
TAIL_S = 1.6        # silence after the clip before the stream is closed, as in a pause
KEEP_AWAKE = 0x80000001  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED, released when this process ends
MIB = 1 << 20

os.environ["TRANSCRIBE_LIBRARY"] = str(NATIVE / "transcribe.dll")
sys.path.insert(0, str(BENCH / "runtime/python"))
import transcribe_cpp as tc  # noqa: E402


def options(mode):
    values = dict(kv.split("=") for kv in mode.partition(":")[2].split(",") if kv)
    values = {k: int(v) for k, v in values.items()}
    if "right" in values:
        return tc.ParakeetStreamOptions(att_context_right=values["right"])
    if "chunk" in values:
        return tc.ParakeetBufferedStreamOptions(left_ms=values["left"], chunk_ms=values["chunk"], right_ms=values["ahead"])
    if "delay" in values:
        return tc.VoxtralRealtimeStreamOptions(num_delay_tokens=values["delay"])
    return None


def offline(session, pcm, language, stamps):
    r = session.run(pcm, language=language, timestamps="word" if stamps else "none")
    return dict(text=r.text, language=r.language, words=[(w.text, w.t0_ms, w.t1_ms) for w in r.words] if stamps else None)


def split(session, vad, pcm, language, pause_ms):
    parts = vad.run(pcm, min_silence_ms=pause_ms, speech_pad_ms=PAD_MS).segments
    done = [session.run(pcm[p.start_sample:p.end_sample], language=language) for p in parts]
    return dict(text=" ".join(r.text.strip() for r in done), parts=[(p.start_sample, p.end_sample, r.language) for p, r in zip(parts, done)])


def stream(session, pcm, language, family):
    pcm = np.concatenate([pcm, np.zeros(int(TAIL_S * 16000), "float32")])
    trace, feeds, shown = [], [], None
    with session.stream(language=language, family=family) as s:
        for i in range(0, len(pcm), FEED):
            t = time.perf_counter()
            update = s.feed(pcm[i:i + FEED])
            feeds.append(round(1000 * (time.perf_counter() - t), 2))
            if update.result_changed:
                text = s.text()
                if (text.committed, text.tentative) != shown:
                    shown = text.committed, text.tentative
                    trace.append((round((i + FEED) / 16), *shown))
        t = time.perf_counter()
        s.finalize()
        done = time.perf_counter() - t
        return dict(text=s.text().full, live="".join(shown or ("",)), trace=trace, feeds=feeds, finalize_ms=1000 * done)


def main():
    name, mode = sys.argv[1:3]
    hint = sys.argv[3] if len(sys.argv) > 3 else "auto"
    sets = sys.argv[4].split(",") if len(sys.argv) > 4 else None
    ctypes.windll.kernel32.SetThreadExecutionState(KEEP_AWAKE)
    cases = [json.loads(line) for line in (BENCH / "cases.jsonl").open(encoding="utf-8")]
    cases = [c for c in cases if not sets or c["set"] in sets]
    out = BENCH / "out" / f"{name}__{mode.replace(':', '-').replace('=', '')}__{hint}.jsonl"
    out.parent.mkdir(exist_ok=True)
    done = set()
    if out.exists():
        whole = out.read_bytes()
        whole = whole[:whole.rfind(b"\n") + 1]  # a stopped run can leave half a line
        out.write_bytes(whole)
        done = {json.loads(line).get("id") for line in whole.splitlines()}
    todo = [c for c in cases if c["id"] not in done]
    if not todo:
        return print(out.name, "complete")

    gpu = lambda: next(d for d in tc.backends() if d.kind == "vulkan").memory_free / MIB  # noqa: E731
    before = gpu()
    begin = time.perf_counter()
    model = tc.Model(BENCH / "models" / (name + ".gguf"), backend="vulkan")
    session = model.session()
    caps = model.capabilities
    load_s = time.perf_counter() - begin
    pause_ms = int(mode.partition("split=")[2] or 0)
    vad = tc.Model(BENCH / "models" / (VAD + ".gguf"), backend="cpu").vad_session() if pause_ms else None
    stamps = mode == "offline" and caps.max_timestamp_kind in ("word", "token")
    family = options(mode)
    known = {l.split("-")[0].lower() for l in caps.languages}

    def language(case):
        if hint == "auto" and caps.supports_language_detect:
            return None
        return next((l for l in caps.languages if l.split("-")[0].lower() == case["lang"]), None)

    def once(case, pcm):
        if vad:
            return split(session, vad, pcm, language(case), pause_ms)
        return stream(session, pcm, language(case), family) if mode.startswith("stream") else \
            offline(session, pcm, language(case), stamps)

    pcm, _ = sf.read(BENCH / todo[0]["wav"], dtype="float32")
    for _ in range(2):
        once(todo[0], pcm)  # first calls compile shaders
    low = gpu()
    with out.open("a", encoding="utf-8") as f:
        audio = spent = 0
        for case in todo:
            if case["lang"] not in known:
                continue
            pcm, _ = sf.read(BENCH / case["wav"], dtype="float32")
            t = time.perf_counter()
            try:
                row = once(case, pcm)
            except tc.TranscribeError as e:
                row = dict(text="", error=repr(e))
            ms = 1000 * (time.perf_counter() - t)
            low = min(low, gpu())
            audio += case["seconds"]
            spent += ms / 1000
            f.write(json.dumps(dict(id=case["id"], ms=round(ms, 1), **row), ensure_ascii=False) + "\n")
            f.flush()
        if not audio:
            return print(out.name, "complete: the rest is in languages this model does not know")
        f.write(json.dumps(dict(meta=dict(load_s=load_s, vram_mib=before - low, realtime=audio / max(spent, 1e-9),
                                          languages=len(known), detects=caps.supports_language_detect))) + "\n")
    print(out.name, f"{audio / 60:.0f} min at {audio / spent:.1f}x real time, {before - low:.0f} MiB, load {load_s:.1f} s", flush=True)


if __name__ == "__main__":
    main()
