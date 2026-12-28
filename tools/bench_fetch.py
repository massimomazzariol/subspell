"""Fetch the runtime, models and speech used by bench_asr.py into .cache/bench. Existing files are kept.

usage: python tools/bench_fetch.py packages | runtime | corpus | mixed | models | second
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / ".cache/bench"
SITE = BENCH / "site{}{}".format(*sys.version_info)  # packages of the test tools, for this Python
VERSION = "0.6.0"  # of transcribe.cpp
NATIVE = BENCH / "runtime/native/transcribe-native-windows-x86_64-cpu-vulkan"
PACKAGES = ("numpy", "scipy", "soundfile", "num2words", "rapidfuzz", "psutil")
RELEASE = f"https://github.com/handy-computer/transcribe.cpp/releases/download/v{VERSION}/"
RUNTIME = {
    "catalog.db": "b358236ef3a5d44a1a8eed747c0f25d05272a17755ca7d460e26f9c9d22b933e",
    f"transcribe-native-{VERSION}-windows-x86_64-cpu-vulkan.tar.gz":
        "d30604227513b5b6545544940806379b5d4e2349efd47265d4db6611cdab453f",
    f"transcribe_cpp-{VERSION}-py3-none-any.whl": "ff3d52a1ae704163a5340ff19c92842b8a9906ca44e1d87e4c5c2178b596d85f",
}
HF = "https://huggingface.co/"
# FLEURS test split (CC-BY-4.0), read speech. German first; the rest covers the other target languages.
FLEURS = ("de_de", "it_it", "en_us", "fr_fr", "es_419", "pt_br", "nl_nl", "pl_pl", "ru_ru", "tr_tr", "ja_jp", "cmn_hans_cn")
# Forschergeist, CC-BY-SA 4.0: spontaneous German conversation with published transcripts.
PODCASTS = {"fg100-stellarator": 2472, "fg099-biodiversitaet-von-mikroorganismen": 2455}
RATE = "16000"
# Read speech that switches between a language and English. CC-BY-NC 4.0: evaluation only, never shipped.
MIXED = HF + "datasets/byan/cs-fleurs/resolve/main/read/test/"
MIXED_LANGS, MIXED_CLIPS = ("deu", "ita", "fra", "spa"), 100
# Audiobooks read from a known text, CC-BY 4.0: every word of the reference was said.
BOOKS = "https://datasets-server.huggingface.co/rows?dataset=facebook%2Fmultilingual_librispeech&split=test"
BOOK_WAIT_S = 12
BOOK_CLIPS, BOOK_PAGE = {"german": 100, "italian": 50, "french": 50}, 5  # clips in groups, spread over the readers
# German-capable models of the catalog, 8-bit unless noted, in the order they are tested.
MODELS = (
    "nemotron-3.5-asr-streaming-0.6b-Q8_0", "nemotron-labs-unified-asr-0.6b-Q8_0", "cohere-transcribe-2.0-nano-Q8_0",
    "gigaam-multilingual-v2-e2e-rnnt-Q8_0", "parakeet-ultra-Q8_0", "parakeet-tdt-0.6b-v3-Q8_0", "parakeet-primeline-Q8_0",
    "cohere-transcribe-2.0-Q8_0", "cohere-transcribe-2.0-Q4_K_M", "Voxtral-Mini-4B-Realtime-2602-Q4_K_M", "canary-1b-v2-Q8_0", "Qwen3-ASR-1.7B-Q8_0",
    "Qwen3-ASR-0.6B-Q8_0", "whisper-large-v3-turbo-Q8_0", "whisper-large-v3-Q8_0", "Voxtral-Mini-4B-Realtime-2602-Q8_0",
    "silero-vad-v6.2-F32",  # finds the pauses for the split mode
)


def fetch(url, path, sha=None):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        request = urllib.request.Request(url, headers={"User-Agent": "bench-fetch"})
        with urllib.request.urlopen(request, timeout=60) as src, part.open("wb") as out:
            expected = src.headers.get("Content-Length")
            while chunk := src.read(1 << 20):
                out.write(chunk)
        if expected and part.stat().st_size != int(expected):
            raise ValueError(f"Short download: {url}")
        part.replace(path)
    if sha:
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != sha:
                raise ValueError(f"Checksum mismatch: {path}")
    print(path.relative_to(BENCH), path.stat().st_size >> 20, "MiB", flush=True)
    return path


def packages():
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", SITE, *PACKAGES], check=True)


def runtime():
    for name, sha in RUNTIME.items():
        path = fetch(RELEASE + name, BENCH / "runtime" / name, sha)
        if name.endswith(".tar.gz"):
            with tarfile.open(path) as t:
                t.extractall(BENCH / "runtime/native", filter="data")
        if name.endswith(".whl"):
            with zipfile.ZipFile(path) as z:
                z.extractall(BENCH / "runtime/python")


def corpus():
    for lang in FLEURS:
        base = HF + f"datasets/google/fleurs/resolve/main/data/{lang}/"
        fetch(base + "test.tsv", BENCH / f"fleurs/{lang}.tsv")
        folder = BENCH / "fleurs" / lang
        if not folder.exists():
            archive = fetch(base + "audio/test.tar.gz", BENCH / f"fleurs/{lang}.tar.gz")
            with tarfile.open(archive) as t:
                t.extractall(folder, filter="data")
            archive.unlink()  # our own download, now unpacked
    for name, file_id in PODCASTS.items():
        page = f"https://forschergeist.de/podcast/{name}/"
        fetch(page + "?podlove_transcript=json_podcastindex", BENCH / f"podcast/{name}.json")
        mp3 = fetch(f"https://forschergeist.de/podlove/file/{file_id}/s/feed/c/mp3/{name}.mp3", BENCH / f"podcast/{name}.mp3")
        wav = mp3.with_suffix(".wav")
        if not wav.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-i", mp3, "-ar", RATE, "-ac", "1", "-c:a", "pcm_s16le", wav], check=True)
        print(name, len(json.loads(mp3.with_suffix(".json").read_text(encoding="utf-8"))["segments"]), "segments")


def mixed():
    meta = fetch(MIXED + "metadata.jsonl", BENCH / "mixed/metadata.jsonl")
    rows = [json.loads(line) for line in meta.read_text(encoding="utf-8").splitlines()]
    for lang in MIXED_LANGS:
        for row in [r for r in rows if r["language"].startswith(lang)][:MIXED_CLIPS]:
            fetch(MIXED + row["file_name"], BENCH / "mixed" / row["file_name"])


def books():
    def page(lang, offset, length):
        # Kept on disk: the service limits requests, a second run goes on where the first was refused.
        path = BENCH / f"books/pages/{lang}-{offset}-{length}.json"
        if not path.exists():
            time.sleep(BOOK_WAIT_S)
            fetch(f"{BOOKS}&config={lang}&offset={offset}&length={length}", path)
        return json.loads(path.read_text(encoding="utf-8"))

    rows = []
    for lang, count in BOOK_CLIPS.items():
        total, pages = page(lang, 0, 1)["num_rows_total"], count // BOOK_PAGE
        for k in range(pages):
            for item in page(lang, k * total // pages, BOOK_PAGE)["rows"]:
                row = item["row"]
                file = f"{lang}-{item['row_idx']}.opus"
                fetch(row["audio"][0]["src"], BENCH / "books" / file)
                rows.append(dict(file=file, lang="de" if lang == "german" else lang[:2], text=row["transcript"], speaker=row["speaker_id"]))
    (BENCH / "books/metadata.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(len(rows), "clips,", len({r["speaker"] for r in rows}), "readers")


def models(names=MODELS):
    for name in names:
        repo = "handy-computer/" + name.rsplit("-", 1)[0] + "-gguf"
        with urllib.request.urlopen(f"{HF}api/models/{repo}/tree/main", timeout=60) as r:
            entry = next(f for f in json.load(r) if f["path"] == name + ".gguf")
        fetch(f"{HF}{repo}/resolve/main/{name}.gguf", BENCH / "models" / (name + ".gguf"), entry["lfs"]["oid"])


def second():
    """Put the libraries of the second pass where the app looks for them. The models come from its Models page."""
    sys.path.insert(0, str(ROOT / "desktop"))
    import engine
    runtime()
    models([engine.VOICE.stem])
    engine.SECOND.mkdir(parents=True, exist_ok=True)
    for target, expected in engine.SECOND_HASHES.items():
        if target.parent == engine.SECOND:
            source = (BENCH / "models" if target.suffix == ".gguf" else NATIVE) / target.name
            if not (target.exists() and target.samefile(source)):
                shutil.copy2(source, target)
            engine.verify(target, expected)


if __name__ == "__main__":
    {"packages": packages, "runtime": runtime, "corpus": corpus, "mixed": mixed, "models": models, "books": books, "second": second}[sys.argv[1]]()
