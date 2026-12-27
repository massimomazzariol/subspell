"""One-time OPUS-MT conversion, isolated from the desktop runtime."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess

OPUS, REVISION = "https://huggingface.co/Helsinki-NLP/opus-mt-de-it/resolve/", "9038fd00f2ee9f1671c14f5be664477f78222c39"
WEIGHTS_SHA = "6befb07d1ef59667525f49a7c0f49916b9817626a1d2eb687fbf83b2cdd9046f"
root = Path(__file__).resolve().parents[1]
src = root / ".cache/opus-de-it"
out = root / "models/de_it"
src.mkdir(parents=True, exist_ok=True)
for name in ("config.json", "source.spm", "target.spm", "tokenizer_config.json", "vocab.json", "pytorch_model.bin"):
    if not (src / name).exists():
        subprocess.run(["curl.exe", "-fsSL", "--retry", "2", "--remove-on-error",
                        f"{OPUS}{REVISION}/{name}",
                        "-o", str(src / name)], check=True)
with (src / "pytorch_model.bin").open("rb") as f:
    if hashlib.file_digest(f, "sha256").hexdigest() != WEIGHTS_SHA:
        raise ValueError("OPUS weights checksum mismatch")
from ctranslate2.converters import TransformersConverter

out.mkdir(parents=True, exist_ok=True)
for name in ("source.spm", "target.spm"):
    if not (out / name).exists():
        shutil.copyfile(src / name, out / name)
if not (out / "model/model.bin").exists():
    TransformersConverter(str(src)).convert(str(out / "model"), quantization="int8")
if not (out / "metadata.json").exists():
    (out / "metadata.json").write_text(json.dumps({
        "from_code": "de", "from_name": "German", "to_code": "it", "to_name": "Italian",
        "revision": revision, "format": "marian",
    }), encoding="utf-8")
