"""Run the whole comparison in order, one model at a time so the timings stay valid. Waits for downloads; resumes."""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / ".cache/bench/models"
LOG = ROOT / ".cache/bench/queue.log"
KEEP_AWAKE = 0x80000001  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED, released when this process ends
POLL_S, GIVE_UP_S = 20, 4 * 3600
GERMAN = "de-read,de-talk,de-short,de-babble10,de-babble3,de-film5,de-quiet,de-reverb,de-fast,de-phone,de-whisper," \
         "de-en-mixed,de-voices,no-speech"
# Enough to rank the settings of one streaming model.
SWEEP = "de-read,de-talk,de-babble10,de-film5,de-en-mixed"
OFFLINE = ("parakeet-tdt-0.6b-v3", "cohere-transcribe-2.0-nano", "nemotron-labs-unified-asr-0.6b",
           "gigaam-multilingual-v2-e2e-rnnt", "parakeet-ultra", "parakeet-primeline", "cohere-transcribe-2.0",
           "canary-1b-v2", "Qwen3-ASR-1.7B", "Qwen3-ASR-0.6B", "whisper-large-v3-turbo", "whisper-large-v3",
           "nemotron-3.5-asr-streaming-0.6b")
NEMOTRON, UNIFIED, VOXTRAL = "nemotron-3.5-asr-streaming-0.6b", "nemotron-labs-unified-asr-0.6b", "Voxtral-Mini-4B-Realtime-2602"
# Second pass at pauses: does decoding each stretch alone save the sentences lost at a language switch?
SPLIT = GERMAN + ",switch-03,switch-08,en-real,fr-read,it-read"
# model, mode, language, sets (None: all)
PLAN = [(m + "-Q8_0", "offline", "auto", None) for m in OFFLINE]
PLAN += [(m + "-Q8_0", f"offline:split={ms}", "auto", SPLIT)
         for m in ("parakeet-ultra", "cohere-transcribe-2.0-nano", "cohere-transcribe-2.0") for ms in (200, 500)]
PLAN += [(NEMOTRON + "-Q8_0", "stream:right=3", "auto", None), (UNIFIED + "-Q8_0", "stream", "auto", None)]
PLAN += [(NEMOTRON + "-Q8_0", f"stream:right={r}", "auto", SWEEP) for r in (0, 6, 13)]
PLAN += [(UNIFIED + "-Q8_0", f"stream:left=5600,chunk={c},ahead={a}", "auto", SWEEP)
         for c, a in ((160, 160), (320, 320), (560, 560), (1040, 1040))]
PLAN += [(NEMOTRON + "-Q8_0", "stream:right=3", "hint", SWEEP)]
PLAN += [(m + "-Q8_0", "offline", "hint", GERMAN) for m in OFFLINE]
PLAN += [(VOXTRAL + "-Q4_K_M", "stream", "auto", GERMAN)]
PLAN += [(VOXTRAL + "-Q4_K_M", f"stream:delay={d}", "auto", "de-read") for d in (3, 12)]
PLAN += [(VOXTRAL + "-Q8_0", "stream", "auto", "de-read")]


def main():
    ctypes.windll.kernel32.SetThreadExecutionState(KEEP_AWAKE)
    for model, mode, hint, sets in PLAN:
        waited = 0
        while not (MODELS / (model + ".gguf")).exists() and waited < GIVE_UP_S:
            time.sleep(POLL_S)
            waited += POLL_S
        begin = time.perf_counter()
        command = [sys.executable, "-X", "utf8", str(ROOT / "tools/bench_asr.py"), model, mode, hint]
        r = subprocess.run(command + ([sets] if sets else []), capture_output=True, text=True, encoding="utf-8", errors="replace")
        # One failing run must not stop the night.
        line = r.stdout.strip().splitlines()[-1:] or r.stderr.strip().splitlines()[-1:]
        with LOG.open("a", encoding="utf-8") as log:
            print(f"exit {r.returncode} {time.perf_counter() - begin:6.0f} s {model} {mode} {hint}: {' '.join(line)}", file=log)


if __name__ == "__main__":
    main()
