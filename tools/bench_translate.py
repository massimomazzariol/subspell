"""Compare translators on sentences that exist in every language (FLEURS, the same id in each file).

usage: bench_translate.py <llama-server.exe> <model.gguf> | old   [sentences]
"old" measures the CTranslate2 packages in models/. Needs the folder .cache/bench/fleurs (bench_fetch.py).
Prints chrF (0 to 100, higher is better) and milliseconds for each sentence. chrF compares letters with one human
translation, so it ranks translators but does not say how good a sentence is.
"""
import json
import socket
import statistics
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLEURS = ROOT / ".cache/bench/fleurs"
FILES = dict(de="de_de", en="en_us", it="it_it", fr="fr_fr", es="es_419", ja="ja_jp", ru="ru_ru", pl="pl_pl", tr="tr_tr")
NAMES = dict(de="German", en="English", it="Italian")
PAIRS = [("de", "it"), ("en", "it"), ("de", "en"), ("fr", "it"), ("es", "it"), ("ja", "it"), ("ru", "it"), ("en", "de")]
PROMPT = ("Translate the following text into {}. Note that you should only output the translated result without any "
          "additional explanation:\n\n{}")
START_S = 60
# Spoken lines without a reference, to be read by a person.
FILM = ["Mr. Harry Potter, the Cupboard under the Stairs.", "You're a wizard, aren't you?", "Expecto Patronum!",
        "Das darf doch nicht wahr sein!", "Was machst du denn hier? Hau ab!", "Ich glaub, ich spinne.",
        "Je n'en peux plus, on s'en va.", "Get out of here, now!", "Okay, super!", "Ja."]


def sentences(lang):
    rows = (line.split("\t") for line in (FLEURS / f"{FILES[lang]}.tsv").read_text(encoding="utf-8").splitlines())
    return {row[0]: row[2] for row in rows}


def chrf(outputs, references, longest=6, beta=2):
    """Letter n-gram F score of the whole set (Popovic 2015), spaces left out."""
    scores = []
    for n in range(1, longest + 1):
        hit = made = wanted = 0
        for pair in zip(outputs, references, strict=True):
            a, b = (Counter(t[i:i + n] for i in range(len(t) - n + 1)) for t in ("".join(p.split()) for p in pair))
            hit, made, wanted = hit + (a & b).total(), made + a.total(), wanted + b.total()
        precision, recall = hit / max(made, 1), hit / max(wanted, 1)
        scores.append((1 + beta**2) * precision * recall / max(beta**2 * precision + recall, 1e-9))
    return 100 * statistics.mean(scores)


def llama(server, model):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([server, "-m", model, "--port", str(port), "-ngl", "99", "-c", "2048", "-np", "1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    end = time.time() + START_S
    while True:
        try:
            urllib.request.urlopen(url + "/health", timeout=1).read()
            break
        except OSError:
            if time.time() > end or proc.poll() is not None:
                proc.kill()
                raise SystemExit("the server did not start")
            time.sleep(0.2)

    def translate(text, source, target):
        body = dict(messages=[dict(role="user", content=PROMPT.format(NAMES[target], text))], temperature=0, max_tokens=256)
        request = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(request, timeout=60))["choices"][0]["message"]["content"].strip()

    return translate, proc


def old():
    import ctranslate2
    import sentencepiece
    loaded = {}

    def translate(text, source, target):
        path = ROOT / f"models/{source}_{target}"
        if not path.is_dir():
            return None
        if path not in loaded:
            marian = (path / "source.spm").is_file()
            spm = [sentencepiece.SentencePieceProcessor(model_file=str(path / n))
                   for n in (("source.spm", "target.spm") if marian else ("sentencepiece.model",) * 2)]
            loaded[path] = (*spm, ctranslate2.Translator(str(path / "model"), device="cpu", compute_type="int8", intra_threads=2), marian)
        encode, decode, model, marian = loaded[path]
        tokens = encode.encode(text, out_type=str) + (["</s>"] if marian else [])
        return decode.decode(model.translate_batch([tokens], beam_size=3 if marian else 1, max_decoding_length=96)[0].hypotheses[0])

    return translate, None


def main():
    args = sys.argv[1:]
    count = int(args.pop()) if args[-1].isdigit() else 60
    translate, proc = old() if args == ["old"] else llama(*args)
    try:
        for source, target in PAIRS:
            a, b = sentences(source), sentences(target)
            ids = sorted(a.keys() & b.keys(), key=int)[:count]
            if translate("Test.", source, target) is None:
                continue
            out, ms = [], []
            for i in ids:
                start = time.perf_counter()
                out.append(translate(a[i], source, target))
                ms.append((time.perf_counter() - start) * 1000)
            score = chrf(out, [b[i] for i in ids])
            print(f"{source} to {target}: chrF {score:.1f}, median {statistics.median(ms):.0f} ms, worst {max(ms):.0f} ms, {len(ids)} sentences", flush=True)
        if proc:
            for text in FILM:
                start = time.perf_counter()
                print(f"{text} => {translate(text, '', 'it')} ({(time.perf_counter() - start) * 1000:.0f} ms)")
    finally:
        if proc:
            proc.kill()


if __name__ == "__main__":
    main()
