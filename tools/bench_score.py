"""Scoring for bench_asr.py. Numbers are spelled out on both sides, so "1 p.m." equals "one PM"."""
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench_fetch import SITE  # noqa: E402

sys.path.insert(0, str(SITE))
import numpy as np  # noqa: E402
from num2words import num2words  # noqa: E402
from rapidfuzz.distance import Levenshtein  # noqa: E402

# Languages written without spaces, or with spaces that writers set differently, are scored per character.
BY_CHARACTER = {"ja", "zh", "ko"}
FILLERS = {"de": {"äh", "ähm", "öh", "öhm", "hm", "hmm", "mhm"}, "en": {"uh", "um", "uhm", "er", "erm", "hm", "hmm", "mhm"},
           "fr": {"euh", "hum"}, "it": {"eh", "ehm", "mh"}, "es": {"eh", "em"}}
PERCENT = {"de": "prozent", "en": "percent", "it": "per cento", "fr": "pour cent", "es": "por ciento",
           "pt": "por cento", "nl": "procent", "pl": "procent", "tr": "yüzde", "ru": "процентов"}
YEARS = range(1100, 2000)  # read as "nineteen eighty-four" and "neunzehnhundertvierundachtzig"
RESAMPLES = 1000


def spell(digits, lang):
    value = int(digits)
    try:
        return num2words(value, lang=lang, to="year" if value in YEARS and lang in ("de", "en") else "cardinal")
    except (NotImplementedError, OverflowError):
        return digits


def tokens(text, lang):
    text = unicodedata.normalize("NFKC", text).replace("İ", "i").lower()
    text = re.sub(r"<[^>]*>|\[[^\]]*\]", " ", text)
    text = re.sub(r"\b(?:\w\.){2,}", lambda m: m[0].replace(".", ""), text)       # p.m., z.b.
    text = re.sub(r"(?<=\d)[.,\u202f\u00a0 ](?=\d{3}\b)", "", text)               # 1.500 and 1,500
    text = text.replace("%", f" {PERCENT.get(lang, '%')} ").replace("’", "'")
    if lang not in BY_CHARACTER:
        text = re.sub(r"\d+", lambda m: f" {spell(m[0], lang)} ", text)
    # Marks belong to the letter before them, Hindi vowels for example.
    text = "".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else "" if c == "'" else " " for c in text)
    if lang in BY_CHARACTER:
        return list(text.replace(" ", ""))
    return [w for w in text.split() if w not in FILLERS.get(lang, ())]


def errors(ref, hyp):
    """(substitutions, deletions, insertions)"""
    kinds = [op.tag for op in Levenshtein.editops(ref, hyp)]
    return kinds.count("replace"), kinds.count("delete"), kinds.count("insert")


def score(pairs):
    """pairs: (reference, hypothesis, language). Pooled WER with a bootstrap 95% interval over clips, and the
    character error rate without spaces, which ignores how compounds are split."""
    rows, chars, wrong = [], 0, 0
    for ref, hyp, lang in pairs:
        r, h = tokens(ref, lang), tokens(hyp, lang)
        rows.append((*errors(r, h), len(r)))
        r, h = "".join(r), "".join(h)
        chars += len(r)
        wrong += Levenshtein.distance(r, h)
    table = np.array(rows)
    s, d, i, n = table.sum(axis=0).tolist()
    pick = np.random.default_rng(0).integers(0, len(rows), (RESAMPLES, len(rows)))
    boot = np.sort(100 * table[pick, :3].sum(axis=(1, 2)) / np.maximum(1, table[pick, 3].sum(axis=1)))
    return dict(wer=100 * (s + d + i) / max(1, n), lo=boot[int(RESAMPLES * .025)], hi=boot[int(RESAMPLES * .975)],
                cer=100 * wrong / max(1, chars), s=s, d=d, i=i, n=n, clips=len(rows))


if __name__ == "__main__":
    assert tokens("At 1 p.m. on Friday", "en") == tokens("at one PM on Friday", "en")
    assert tokens("21 Prozent", "de") == tokens("einundzwanzig %", "de")
    assert tokens("1.500 Euro", "de") == tokens("1500 Euro", "de")
    assert tokens("Äh, z.B. so", "de") == ["zb", "so"]
    assert tokens("東京、です。", "ja") == list("東京です")
    assert tokens("हिन्दी में।", "hi") == ["हिन्दी", "में"]
    assert errors("a b c d".split(), "a x c d e".split()) == (1, 0, 1)
    print("ok")
