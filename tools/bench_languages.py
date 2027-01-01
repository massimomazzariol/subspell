"""The same test for every language: read sentences through the real engine, language on automatic. Nothing is played.

usage: bench_languages.py fetch | run [language ...] | table   LOCALAPPDATA decides which models are used.
"app" is everything switched on, "alone" is without the correction. Results: .cache/bench/languages.json, what is there is not measured again.
"""
import json
import os
import sys
import tarfile
import urllib.request

os.environ.setdefault("SPEED", "2")  # faster than this TinyASR takes the processor for too slow

from bench_fetch import BENCH, HF, fetch  # noqa: E402
from bench_score import score  # noqa: E402
import bench_live  # noqa: E402  also finds engine.py
import engine  # noqa: E402
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

CLIPS, GAP_S = 20, 1.
RESULTS = BENCH / "languages.json"
NAMES = dict(de_de="German", en_us="English", fr_fr="French", it_it="Italian", es_419="Spanish", pt_br="Portuguese", nl_nl="Dutch",
             pl_pl="Polish", el_gr="Greek", ar_eg="Arabic", cmn_hans_cn="Chinese", ja_jp="Japanese", ko_kr="Korean", vi_vn="Vietnamese",
             ru_ru="Russian", tr_tr="Turkish", uk_ua="Ukrainian", hi_in="Hindi", sv_se="Swedish", cs_cz="Czech", nb_no="Norwegian",
             da_dk="Danish", bg_bg="Bulgarian", fi_fi="Finnish", hr_hr="Croatian", sk_sk="Slovak", hu_hu="Hungarian", ro_ro="Romanian",
             et_ee="Estonian")
CORRECTED = tuple(NAMES)[:14]
CODES = dict(cmn_hans_cn="zh", nb_no="no")


def folder(lang):
    return BENCH / "languages" / lang


def get(lang):
    """The first different sentences of the FLEURS test set. The archive is read only as far as needed."""
    base = f"{HF}datasets/google/fleurs/resolve/main/data/{lang}/"
    table = fetch(base + "test.tsv", folder(lang) / "test.tsv")
    texts = {row[1]: (row[0], row[2]) for row in (line.split("\t") for line in table.read_text(encoding="utf-8").splitlines())}
    index = folder(lang) / "clips.json"
    if index.exists():
        return
    clips, seen = [], set()
    request = urllib.request.Request(base + "audio/test.tar.gz", headers={"User-Agent": "bench-fetch"})
    with urllib.request.urlopen(request, timeout=60) as source, tarfile.open(fileobj=source, mode="r|gz") as archive:
        for item in archive:
            name = item.name.rsplit("/", 1)[-1]
            number, text = texts.get(name, (None, ""))
            if not item.isfile() or not number or number in seen:
                continue
            seen.add(number)
            (folder(lang) / f"{len(clips)}.wav").write_bytes(archive.extractfile(item).read())
            clips.append(text)
            if len(clips) == CLIPS:
                break
    index.write_text(json.dumps(clips, ensure_ascii=False), encoding="utf-8")
    print(lang, len(clips), flush=True)


def measure(lang, mode):
    texts = json.loads((folder(lang) / "clips.json").read_text(encoding="utf-8"))
    audio = []
    for i in range(len(texts)):
        x, rate = sf.read(folder(lang) / f"{i}.wav", dtype="float32")
        assert rate == bench_live.RATE
        audio += [x, np.zeros(int(GAP_S * rate), "float32")]
    audio = np.concatenate(audio)
    text, report, p99, _, _ = bench_live.run(audio, mode == "app")
    s = score([(" ".join(texts), text, CODES.get(lang, lang[:2]))])
    (folder(lang) / f"{mode}.txt").write_text(text, encoding="utf-8")
    return dict(wrong=round(s["wer"], 1), letters=round(s["cer"], 1), n=s["n"], s=s["s"], d=s["d"], i=s["i"], seconds=round(len(audio) / bench_live.RATE), late_ms=round(p99))


if __name__ == "__main__":
    what, *chosen = sys.argv[1:]
    found = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    if what == "fetch":
        for lang in NAMES:
            get(lang)
    elif what == "run":
        tiny = engine.tiny_env()
        assert tiny, "TinyASR is missing"
        os.environ.update(tiny)
        for mode in ("app", "alone"):
            for lang in chosen or NAMES:
                if mode in found.get(lang, {}) or mode == "alone" and lang not in CORRECTED:
                    continue
                found.setdefault(lang, {})[mode] = measure(lang, mode)
                RESULTS.write_text(json.dumps(found, indent=1), encoding="utf-8")
                print(lang, mode, found[lang][mode], flush=True)
    for lang, modes in sorted(found.items(), key=lambda item: item[1]["app"]["wrong"]) if what == "table" else ():
        print(f"| {NAMES[lang]} | {modes['app']['wrong']} | {modes.get('alone', modes['app'])['wrong']} | {modes['app']['letters']} | {modes['app']['n']} |")
