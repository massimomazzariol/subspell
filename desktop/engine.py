"""Where the engine and its models are, and the check that they are the tested ones."""
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

from live_subtitles.paths import DATA_DIR, MODELS_DIR

ROOT = Path(__file__).resolve().parents[1]
PACKAGED = getattr(sys, "frozen", False)
RUNTIME = (Path(sys.executable).parent if PACKAGED else ROOT) / "runtime"
LIVE = (RUNTIME if PACKAGED else Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")) / "release") / "ls-live.exe"
DLL = RUNTIME / "parakeet.dll"
# The second pass: Cohere Transcribe 2.0 on transcribe.cpp 0.6.0.
SECOND = RUNTIME / "second"
VOICE = SECOND / "silero-vad-v6.2-F32.gguf"
ASR = MODELS_DIR / "nemotron-3.5-asr-streaming-0.6b-q8_0.gguf"
DIAR = MODELS_DIR / "nemotron-3-diarization-q8_0.gguf"  # the engine looks for it beside ASR
COHERE = MODELS_DIR / "cohere-transcribe-2.0-Q4_K_M.gguf"
TINY = MODELS_DIR / "tinyasr"
# Each file knows several languages. Which of them are used: LANGUAGES in crates/live/src/tiny.rs.
TINY_HASHES = {TINY / f"{name}.tzf": sha for name, sha in {
    "fr-de": "18d414e8063fc51930fde88790432d1072043f8a23962c494371471d3cdbb4dc",
    "pl-cs-sk": "85fe86f3c4dd21c290d8e564def1b3c0b45c92590a39f17baf3205d16189ca84",
    "en-ru-uk": "78ab8bfdf294829dcc804ec9403283bb9ce4e69483ea59812c49ea5934b7ee69",
    "tr-az": "7026d94521e77c9a85daa14a24a5b255cb27fce9455de2bb4d1c92a3ff2cd3e6",
}.items()}
HASHES = {
    DLL: "52074a1df336b448ecbb400426eb6f4b7b907faf9c3a51a9e7467f8fe7317c27",
    ASR: "ba2f13eccd4a5245be728f77e6149bd6a4fdcdd133ff2e08ac6005bcef7a99f1",
    DIAR: "76c5bb1fb20d82706142ad32769b7ab496d2458489473a000fd7074c52ceec22",
}
SECOND_HASHES = {
    COHERE: "27ce7f9d9a69bf00353e8d69a17a4a79f070fad993a3e836ab76514589da8890",
    VOICE: "0d871a800c420fdd5d1b17a3aea4296d1c39608f0ff4a9295eb76457eb1c88e6",
    **{SECOND / name: sha for name, sha in {
        "ggml-base.dll": "1b654f23ed4e0a931966564eae842cbc592baa99ff186abf3c1f79faa472ba9c",
        "ggml-cpu-alderlake.dll": "7f403f19221aec401ac729d56b92a2e81ed349dc5cd85e155dd07b1fe5f7f269",
        "ggml-cpu-cannonlake.dll": "9213efa90456d00d7b638a19809ced43f1a0b3e2de76170a7483336e925e18d5",
        "ggml-cpu-cascadelake.dll": "fe92aafc4d3070afcb7e3880fafa746e8e2bbd309daddf27ae35e379b3feefc1",
        "ggml-cpu-haswell.dll": "45b56ae5547a86bb27ac4298fae6cb1a9444be6975fe99198192636b0ecd201e",
        "ggml-cpu-icelake.dll": "1c085e030e136b525521b595f98219a2704f9e93526b67de673016e2d40ae3ba",
        "ggml-cpu-sandybridge.dll": "5e9f9f9245db70a63aaf5fdfa7459ea66d46f7bb23083b871484e2fcdbe15858",
        "ggml-cpu-skylakex.dll": "f3742dd33d3546df7d54bf19202190dbf38d8269646bc0e840d7b655f5781cf8",
        "ggml-cpu-sse42.dll": "db4ff45b3fd9fa8b8f371760cdb98aed53a3141c77e7b53b1938239979061a81",
        "ggml-cpu-x64.dll": "c636957d6b10291e8af897e33328534d5ae39fef4abbf5629da22143aa8de3eb",
        "ggml-vulkan.dll": "fa8b8b13655cca70476c1792ad749aee3e2a60d2b376dea1c9979b2beeeefca2",
        "ggml.dll": "c2e0953c4ec01f71a0dfb991382d8c2d240a63ade24ec390d36dfb3319fe495a",
        "transcribe.dll": "5b6e946a852b995b1e2454c105bc418a5af30628e203d83e57ab4e6a55b852e7",
    }.items()},
}
SECOND_ENV = dict(LS_SECOND_DLL=SECOND / "transcribe.dll", LS_SECOND_MODEL=COHERE, LS_SECOND_VOICE=VOICE)
CHECKED = DATA_DIR / "checked-models.json"
_VERIFIED = set()
MODEL_FILES = (".gguf", ".tzf")


def reason(exc):
    """What went wrong, for the window: the file name only, not the whole path that Windows errors carry."""
    if isinstance(exc, OSError) and exc.filename:
        return f"{Path(exc.filename).name}: {exc.strerror}"
    return str(exc)


def checked():
    try:
        saved = json.loads(CHECKED.read_text(encoding="utf-8"))
        return saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        return {}


def file_state(path, expected):
    st = path.stat()
    return [expected, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def remember(path, expected):
    """A model that was hashed once is not hashed again until the file changes."""
    try:
        CHECKED.parent.mkdir(parents=True, exist_ok=True)
        CHECKED.write_text(json.dumps(checked() | {str(path.resolve()): file_state(path, expected)}), encoding="utf-8")
    except OSError as exc:
        logging.warning("Model check not saved: %s", exc)


def verify(path, expected):
    # Hashing the ~1.7 GB of models took 6 s and froze the window. Rehash a model only if the file changed.
    # Libraries are code: they are hashed once in every run.
    name, state = str(path.resolve()), file_state(path, expected)
    key = (name, *state)
    model = path.suffix in MODEL_FILES
    if key in _VERIFIED or model and checked().get(name) == state:
        return
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"{path.name} is damaged or was changed")
    _VERIFIED.add(key)
    if model:
        remember(path, expected)


def tiny_installed():
    return all(path.is_file() for path in TINY_HASHES)


def tiny_env():
    """Environment that switches TinyASR on, or nothing if a file is missing or damaged."""
    try:
        for path, expected in TINY_HASHES.items():
            verify(path, expected)
    except (OSError, ValueError) as exc:
        logging.warning("TinyASR off: %s", exc)
        return {}
    return dict(LS_TINY_MODELS=str(TINY))


def second_installed():
    return all(path.is_file() for path in SECOND_HASHES)


def second_env():
    """Environment that switches the second pass on, or nothing if a file is missing or damaged."""
    try:
        for path, expected in SECOND_HASHES.items():
            verify(path, expected)
    except (OSError, ValueError) as exc:
        logging.warning("Second pass off: %s", exc)
        return {}
    return {key: str(path) for key, path in SECOND_ENV.items()}
