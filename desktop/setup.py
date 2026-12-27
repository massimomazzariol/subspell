"""Unfinished translation, only from source: its packages into this Python, its models into models/."""
from pathlib import Path
import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ARGOS = "https://argos-net.com/v1/"
root = Path(__file__).resolve().parents[1]
cache = root / ".cache"
cache.mkdir(exist_ok=True)
subprocess.run(["uv", "pip", "install", "--python", sys.executable, "ctranslate2==4.9.3", "sentencepiece==0.2.3"], check=True)
for pair, version, prefix, digest in [
    ("de_en", "1_3", "translate-de_en-1_3", "becc2b0011f8249fcb89be9ecb75ba0d876b1fab93c28ee6ff0420936897d637"),
    ("en_it", "1_0", "en_it", "dde2180001a47904ecbbd688a41e35db8a040e4fd5b52e4f29b4bb499516ab32"),
]:
    archive = cache / (pair + ".zip")
    if not archive.exists():
        urllib.request.urlretrieve(f"{ARGOS}translate-{pair}-{version}.argosmodel", archive)
    with archive.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"Unexpected model checksum: {archive}")
    with zipfile.ZipFile(archive) as z:
        for entry in z.namelist():
            name = entry.removeprefix(prefix + "/")
            if name in ("sentencepiece.model", "metadata.json", "README.md") or (
                    name.startswith("model/") and Path(name).suffix in (".bin", ".txt", ".json")):
                dest = root / "models" / pair / name
                if dest.exists():
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(entry) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out)
