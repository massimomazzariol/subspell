import logging
import json
import time
from queue import Empty, Queue
from threading import Thread

from PySide6.QtCore import QObject, Signal

from engine import ROOT, reason


def discover(root=ROOT / "models"):
    pairs = {}
    for metadata in sorted(root.glob("*/metadata.json")):
        path = metadata.parent
        try:
            data = json.loads(metadata.read_text(encoding="utf-8-sig"))
            source, target = data["from_code"], data["to_code"]
            if not all(isinstance(s, str) and s and s.replace("-", "").isalnum() for s in (source, target)):
                raise ValueError("invalid translation language")
            marian = data.get("format") == "marian"
            files = ("source.spm", "target.spm") if marian else ("sentencepiece.model",)
            if not all((path / f).is_file() for f in (*files, "model/model.bin")):
                continue
            pairs[f"{source}_{target}"] = (path, (data.get("from_name", source), data.get("to_name", target)), marian)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logging.warning("Ignoring %s: %s", metadata, exc)
    return pairs


PAIRS = discover()
LATIN_END, PUNCTUATION = 0x24F, ".,;:!?…\"'()[]«»„“”-"


# Common words that tell the language of a phrase. The languages without a translator are here so that they are
# recognized and left alone.
WORDS = {code: set(words.split()) for code, words in dict(
    de="der die das und ist nicht ich ein eine zu wir auf mit sie er es du den dem was wie war auch so aber von für im hat haben sind wenn noch nur mir mich dich ja nein",
    en="the and is of to you it that with for this are i he she we they was what how not have has be my your do don't it's i'm at on but no yes there",
    it="il lo gli che di è non per sono della una con mi ti si ma cosa come questo questa ho hai ha un al del nel più anche se no sì ci",
    fr="le les et est pas je une que des vous dans qui un il elle nous tu ce c'est ça pour avec sur mais du au ne oui non on j'ai",
    es="el los y es que por con las una del se lo un no yo tú está pero como para qué mi muy más sí en",
    pt="o os não que um uma do da com em se é eu você para mas isso está como por mais sim no na",
    pl="i w nie na się że to jest z do jak co o od po za czy ale tak ja ty mnie był była są już tylko",
    tr="bir ve bu da de için ne ben sen çok değil mi var ile daha gibi o ama evet hayır",
    nl="de het een en niet ik van dat voor op zijn maar je is we wat met ze er aan ook nee ja",
).items()}


def language_of(text, before=None):
    """Two-letter code of a phrase, or the language spoken `before` if its words do not tell."""
    letters = [c for c in text if c.isalpha()]
    if sum(ord(c) > LATIN_END and not 0x1E00 <= ord(c) <= 0x1EFF for c in letters) * 2 > len(letters):
        return "other"
    said = [w.strip(PUNCTUATION) for w in text.lower().replace("’", "'").split()]
    (best, code), (second, _) = sorted(((sum(w in words for w in said), code) for code, words in WORDS.items()), reverse=True)[:2]
    return code if best > second else before


def targets():
    """Languages to translate into, by code, each with its name and the names of the languages it can start from."""
    found = {}
    for code, (_, (source, target), _) in PAIRS.items():
        found.setdefault(code.partition("_")[2], (target, []))[1].append(source)
    return found


class Translation(QObject):
    ready = Signal(int, str)
    failed = Signal(int, str)

    def __init__(self, generation, target, spoken="auto"):
        super().__init__()
        self.generation = generation
        self.target = target
        self.spoken = None if spoken == "auto" else spoken.partition("-")[0]
        self.before = None
        self.loaded = {}
        self.timings = None
        self.jobs = Queue(maxsize=1)
        self.thread = Thread(target=self.run, name="translation", daemon=True)
        self.thread.start()

    def submit(self, text):
        # Only the newest committed phrase is useful if decoding falls behind.
        try:
            self.jobs.get_nowait()
        except Empty:
            pass
        self.jobs.put_nowait(text)

    def load(self, source):
        """Tokenizer, detokenizer and model from this language, or None if there is no translator for it."""
        pair = f"{source}_{self.target}"
        if pair not in PAIRS:
            return None
        if pair not in self.loaded:
            import ctranslate2
            import sentencepiece

            path, _, direct = PAIRS[pair]
            tokenizer = sentencepiece.SentencePieceProcessor(
                model_file=str(path / ("source.spm" if direct else "sentencepiece.model")))
            decoder = sentencepiece.SentencePieceProcessor(
                model_file=str(path / "target.spm")) if direct else tokenizer
            self.loaded[pair] = (tokenizer, decoder, ctranslate2.Translator(
                str(path / "model"), device="cpu", compute_type="int8", intra_threads=2), direct)
        return self.loaded[pair]

    def translate(self, text):
        """The translation, or nothing if the phrase already is in the chosen language or in one without translator."""
        source = self.spoken
        if not source:
            source = self.before = language_of(text, self.before)
        if not (found := self.load(source)):
            return ""
        tokenizer, decoder, model, direct = found
        tokens = tokenizer.encode(text, out_type=str)
        if direct:
            tokens.append("</s>")
        result = model.translate_batch([tokens], beam_size=3 if direct else 1, max_decoding_length=96)
        return decoder.decode(result[0].hypotheses[0])

    def run(self):
        try:
            while (text := self.jobs.get()) is not None:
                started = time.perf_counter()
                translated = self.translate(text)
                if self.timings is not None:
                    self.timings.append((time.perf_counter() - started) * 1000)
                self.ready.emit(self.generation, translated)
        except Exception as exc:
            logging.exception("Translation unavailable")
            self.failed.emit(self.generation, reason(exc))
