//! A second live model for some languages: TinyASR on the processor. In those it makes about a third fewer mistakes than
//! the live model, but it must be told the language. So the live model listens all the time, its small words tell what is
//! spoken, and TinyASR writes only where it was measured to be better. Everything else stays with the live model.
//! It also rests while the second model corrects: the text ends about as good without it, and changes less.
use ls_core::{Result, SAMPLE_RATE, captions::Captions};
use serde_json::{Value, json};
use std::{
    collections::HashMap,
    path::{Path, PathBuf},
    sync::{
        Arc,
        atomic::{AtomicUsize, Ordering},
        mpsc::{Receiver, Sender, channel},
    },
    thread,
    time::{Duration, Instant},
};
use tinyasr::{Event, Files, Models, Options, Session};

/// Silero VAD (MIT): TinyASR needs it to find the pauses.
const VOICE: &[u8] = include_bytes!("../../../vendor/tinyasr/silero_vad.onnx");
/// Newest words of the live model that tell the language.
const WINDOW: usize = 10;
/// A small word counts 1, shared by the languages that have it. So much decides, and so many times the next language.
const SURE: f64 = 2.;
const CLEAR: f64 = 2.;
/// What a letter counts that only one of the languages has.
const LETTER: f64 = 0.5;

/// `pack`: file of TinyASR, where it was better than the live model. Without one the live model writes.
struct Language { code: &'static str, pack: &'static str, letters: &'static str, words: &'static str }
/// Any language in other letters than Latin and Russian.
const OTHER: &str = "other";
const LANGUAGES: &[Language] = &[
    Language { code: "de", pack: "fr-de", letters: "ßü",
               words: "der die das und ist nicht ich ein zu wir auf mit auch sie den von es sich dem für hat sind aber wie noch dass eine einen einer du wenn oder haben wird werden bei nach aus nur wer mir mich dir dich ihr uns kann schon hier ja nein war im am so man was als" },
    Language { code: "en", pack: "", letters: "",
               words: "the and is of to you it that with for this are was were be have has not but they we he she his her at from by an or if what which there their can will would i do don't it's my your me so all one about just when who how out up no yes in on as" },
    Language { code: "fr", pack: "fr-de", letters: "œê",
               words: "le les et est pas je une que des vous dans qui il elle nous sur pour ce cette avec sont mais plus par au aux du ne se son sa ses leur été être on tu c'est ont fait tout comme ou si la de un en à y" },
    Language { code: "it", pack: "", letters: "ò",
               words: "il che di è non per sono della una con gli mi del dei delle nel nella alla al da più anche come ma se questo questa si lo ha hanno suo sua loro stato essere ci io tu perché quando i le la un e a in ho dal dalla nei" },
    Language { code: "es", pack: "", letters: "ñ",
               words: "el los y es que por con las una del se lo para como más pero su sus al este esta son fue ha han muy yo tú está ser también cuando sin sobre entre hay porque la de en un no a le les me" },
    Language { code: "pt", pack: "", letters: "ãõ",
               words: "o os não que um uma do da com em se é dos das no na nos nas por para mais mas como seu sua ao foi são ser está também eu você muito quando isso ele ela pelo pela de e a as" },
    Language { code: "nl", pack: "", letters: "",
               words: "de het een en niet ik van dat voor op zijn maar met is te die er aan ook als bij naar om wat dit deze worden werd wordt je hij ze we was heeft hebben kan uit nog geen in of over" },
    Language { code: "pl", pack: "pl-cs-sk", letters: "łąęśżź",
               words: "i w nie na się że to jest z do jak co po jego dla ale przez od był była są tym tego która który które ich być jako może tylko o za a czy tak już ja ty my przy" },
    Language { code: "tr", pack: "tr-az", letters: "ığş",
               words: "bir ve bu için ile de da çok ne var daha gibi olarak olan ama en ben sen o kadar sonra değil her mi mı onun ise iki ya" },
    Language { code: "sv", pack: "", letters: "",
               words: "och att det är en som på för med av den inte har till ett om var han hon de jag vi men från så kan i" },
    Language { code: "ru", pack: "en-ru-uk", letters: "", words: "" },
    Language { code: OTHER, pack: "", letters: "", words: "" },
];
/// Last letter of the Latin alphabet with its accents.
const LAST_LATIN: char = '\u{24f}';
const CYRILLIC: std::ops::RangeInclusive<char> = '\u{400}'..='\u{52f}';
/// Letters that Russian does not have, but Ukrainian and others.
const NOT_RUSSIAN: &str = "іїєґўјљњћђџ";
/// A word this old is final. Before, it changes with the rest of the sentence. A shorter time costs exactness.
const FINAL_S: f64 = 2.;
/// The same word moves by less than this when the sentence is written again.
const MOVES_S: f64 = 0.6;
/// So many of the newest final words are looked for in the sentence that was written again.
const LOOK_BACK: usize = 3;
/// Two languages are cut apart at the quietest moment between their nearest small words, this long.
const QUIET: usize = SAMPLE_RATE / 10;
const QUIET_STEP: usize = SAMPLE_RATE / 50;
/// A processor that falls this far behind is too slow: the live model goes on alone, and TinyASR tries again after a while,
/// each time twice as long.
const TOO_LATE: usize = 3 * SAMPLE_RATE;
const TRY_AGAIN: Duration = Duration::from_secs(60);
/// Who starts while someone speaks hears at most this much again, and writes once it is this close.
const CATCH_UP: usize = 10 * SAMPLE_RATE;
const CLOSE: usize = SAMPLE_RATE;
/// Sound and words are kept this long, to write them again. Cut back to it when twice as much is there: a film may have no pause.
const KEEP: usize = 30 * SAMPLE_RATE;
/// At a pause the last words are waited for at most this long.
const LAST_WORDS: Duration = Duration::from_millis(500);
/// Languages of `LANGUAGES` that the second model does not know: nobody corrects them.
const UNCORRECTED: &[&str] = &["ru", "tr"];

type Word = (String, f64, f64);

enum Ask { Start(u32, usize, Vec<f32>), Audio(Vec<f32>), Finish }

/// All words of a session so far, in seconds since its start, and whether they are the last.
struct Answer { id: u32, words: Vec<Word>, over: bool }

fn work(folder: &Path, asks: &Receiver<Ask>, tell: &Sender<Answer>, behind: &AtomicUsize) -> std::result::Result<(), String> {
    // A pack is loaded when its language is heard first, 0.1 GB of memory each. It stays until the app stops listening.
    let mut packs: HashMap<&str, &Models> = HashMap::new();
    let mut running: Option<(u32, Session, Vec<Word>)> = None;
    let clock = Instant::now();
    for ask in asks {
        let (mut events, mut over) = (Vec::new(), false);
        match ask {
            Ask::Start(id, language, pcm) => {
                let Language { code, pack, .. } = LANGUAGES[language];
                if !packs.contains_key(pack) {
                    let asr = std::fs::read(folder.join(pack).with_extension("tzf")).map_err(|e| format!("{pack}: {e}"))?;
                    packs.insert(pack, Box::leak(Box::new(Models::load(Files { asr: &asr, vad: VOICE })?)));
                }
                let options = Options { clock: Some(Box::new(move || clock.elapsed().as_secs_f64())), ..Options::default() };
                let (_, session, _) = running.insert((id, Session::new(packs[pack], code, options)?, Vec::new()));
                events = session.push(&pcm);
            }
            Ask::Audio(pcm) => {
                if let Some((_, session, _)) = &mut running { events = session.push(&pcm); }
                behind.fetch_sub(pcm.len(), Ordering::Relaxed);
            }
            Ask::Finish => if let Some((_, session, _)) = &mut running { (events, over) = (session.finish(), true) },
        }
        let Some((id, _, sure)) = &mut running else { continue };
        let timed = |w: tinyasr::Word| (w.text, f64::from(w.start), f64::from(w.end));
        let (mut newest, mut changed) = (Vec::new(), over);
        for event in events {
            match event {
                Event::Commit(words) => { sure.extend(words.into_iter().map(timed)); newest.clear(); }
                Event::Partial { open, tail } => newest = open.into_iter().chain(tail).map(timed).collect(),
                _ => continue,
            }
            changed = true;
        }
        if changed && tell.send(Answer { id: *id, words: sure.iter().cloned().chain(newest).collect(), over }).is_err() { break; }
        if over { running = None; }
    }
    Ok(())
}

fn bare(word: &str) -> String { word.to_lowercase().chars().filter(|c| c.is_alphanumeric()).collect() }
/// For which languages this word speaks, and how much.
fn votes(word: &str) -> Vec<(usize, f64)> {
    if let Some(c) = word.chars().find(|c| *c > LAST_LATIN) {
        let code = if CYRILLIC.contains(&c) && !word.contains(|c| NOT_RUSSIAN.contains(c)) { "ru" } else { OTHER };
        return LANGUAGES.iter().position(|l| l.code == code).map(|l| (l, 1.)).into_iter().collect();
    }
    let known: Vec<usize> = (0..LANGUAGES.len()).filter(|&l| LANGUAGES[l].words.split(' ').any(|w| w == word)).collect();
    let share = 1. / known.len() as f64;
    known.into_iter().map(|l| (l, share))
        .chain((0..LANGUAGES.len()).filter(|&l| word.contains(|c| LANGUAGES[l].letters.contains(c))).map(|l| (l, LETTER))).collect()
}

/// The language of these words. None if they do not tell.
fn language_of(words: &[String]) -> Option<usize> {
    let mut sums = vec![0.; LANGUAGES.len()];
    for (l, n) in words.iter().flat_map(|w| votes(w)) { sums[l] += n; }
    let best = (0..sums.len()).max_by(|&a, &b| sums[a].total_cmp(&sums[b]))?;
    let next = (0..sums.len()).filter(|&l| l != best).map(|l| sums[l]).fold(0., f64::max);
    (sums[best] >= SURE && sums[best] >= CLEAR * next).then_some(best)
}

/// Whether this word speaks for one language and not for the other.
fn tells(word: &str, yes: usize, no: Option<usize>) -> bool {
    let votes = votes(word);
    let has = |l| votes.iter().any(|v| v.0 == l);
    has(yes) && !no.is_some_and(has)
}

fn writes(language: Option<usize>) -> bool { language.is_some_and(|l| !LANGUAGES[l].pack.is_empty()) }

fn list(words: &Value) -> Vec<Word> {
    words.as_array().into_iter().flatten().filter_map(|w| Some((w[0].as_str()?.to_owned(), w[1].as_f64()?, w[2].as_f64()?))).collect()
}

fn middle(w: &Word) -> f64 { (w.1 + w.2) / 2. }

/// The model ends each unfinished sentence with a full stop. If it goes on in small letters, that was no end.
fn open_sentences(words: &mut [Word]) {
    for i in 1..words.len() {
        if words[i].0.starts_with(char::is_lowercase) && words[i - 1].0.ends_with('.') { words[i - 1].0.pop(); }
    }
}

/// How many of `words` are final already.
fn known(words: &[Word], fixed: &[Word]) -> usize {
    let same = |a: &Word, b: &Word| bare(&a.0) == bare(&b.0) && (a.1 - b.1).abs() < MOVES_S;
    let again = fixed.iter().rev().take(LOOK_BACK).enumerate()
        .find_map(|(back, f)| words.iter().rposition(|w| same(w, f)).map(|at| (at + 1 + back).min(words.len())));
    let until = fixed.last().map_or(f64::MIN, |w| w.2);
    again.unwrap_or_else(|| words.iter().position(|w| middle(w) > until).unwrap_or(words.len()))
}

pub struct Tiny {
    /// None once it failed.
    asks: Option<Sender<Ask>>,
    answers: Receiver<Answer>,
    /// Answers that came while the last words were waited for.
    last: Vec<Answer>,
    behind: Arc<AtomicUsize>,
    /// Since when it pauses because the processor is too slow, and for how long.
    paused: Option<Instant>,
    pause: Duration,
    /// The user chose the language: it is not guessed.
    always: bool,
    /// The second model corrects.
    corrected: bool,
    /// What is spoken. Stays over a pause.
    spoken: Option<usize>,
    id: u32,
    /// The live model writes until the first words of this session are here.
    waiting: bool,
    /// Sound of the utterance, and its first sample.
    pcm: Vec<f32>,
    begin: usize,
    /// Start of the session in seconds.
    from: f64,
    fixed: Vec<Word>,
    /// Words of the session that are not final yet.
    newest: Vec<Word>,
    /// Final words of the live model in this utterance, and those not final yet.
    heard: Vec<Word>,
    open: Vec<Word>,
    /// The first word since the language changed, and where it changed in seconds.
    since: usize,
    since_s: f64,
    captions: Captions,
    pub switches: usize,
}

impl Tiny {
    /// None if the user chose a language that TinyASR does not write.
    pub fn open(folder: &str, language: &str) -> Result<Option<Self>> {
        let code = language.split('-').next().unwrap_or_default();
        let spoken = LANGUAGES.iter().position(|l| l.code == code);
        if language != "auto" && !writes(spoken) { return Ok(None); }
        let folder = PathBuf::from(folder);
        let (asks, todo) = channel();
        let (tell, answers) = channel();
        let this = Self::new(asks, answers, spoken);
        let behind = this.behind.clone();
        thread::spawn(move || if let Err(e) = work(&folder, &todo, &tell, &behind) {
            ls_core::warn(format_args!("WARNING: TinyASR off: {e}"));
        });
        Ok(Some(this))
    }

    fn new(asks: Sender<Ask>, answers: Receiver<Answer>, spoken: Option<usize>) -> Self {
        Self { asks: Some(asks), answers, last: Vec::new(), behind: Arc::default(), paused: None, pause: TRY_AGAIN, always: spoken.is_some(), corrected: false, spoken, id: 0, waiting: false, pcm: Vec::new(), begin: 0,
               from: 0., fixed: Vec::new(), newest: Vec::new(), heard: Vec::new(), open: Vec::new(), since: 0, since_s: 0., captions: Captions::default(),
               switches: 0 }
    }

    fn on(&self) -> bool { self.working() && writes(self.spoken) && !self.rests() }

    /// Whether the live model writes because the second model corrects this language.
    pub fn rests(&self) -> bool { self.corrected && !self.spoken.is_some_and(|l| UNCORRECTED.contains(&LANGUAGES[l].code)) }

    pub fn working(&self) -> bool { self.asks.is_some() && self.paused.is_none() }

    fn late(&self) -> usize { self.behind.load(Ordering::Relaxed) }

    fn ask(&mut self, ask: Ask) {
        // What was heard before the start does not count: it is no delay.
        if let Ask::Audio(pcm) = &ask { self.behind.fetch_add(pcm.len(), Ordering::Relaxed); }
        if self.asks.as_ref().is_some_and(|a| a.send(ask).is_err()) { self.asks = None; }
    }

    fn start(&mut self, from: usize) {
        let end = self.begin + self.pcm.len();
        let from = if end - from.clamp(self.begin, end) > CATCH_UP {
            let earliest = (end - CATCH_UP) as f64 / SAMPLE_RATE as f64;
            (self.quietest(earliest, earliest + 1.) * SAMPLE_RATE as f64) as usize
        } else { from.max(self.begin) };
        self.id += 1;
        self.from = from as f64 / SAMPLE_RATE as f64;
        self.fixed.clear();
        self.newest.clear();
        let pcm = self.pcm[from.saturating_sub(self.begin).min(self.pcm.len())..].to_vec();
        if let Some(language) = self.spoken { self.ask(Ask::Start(self.id, language, pcm)); }
    }

    /// The newest sound; `end` is the number of samples up to its end.
    pub fn audio(&mut self, pcm: &[f32], end: usize) {
        if !self.working() { return; }
        let first = self.pcm.is_empty();
        if first {
            self.begin = end - pcm.len();
            self.since_s = self.begin as f64 / SAMPLE_RATE as f64;
        }
        self.pcm.extend_from_slice(pcm);
        if self.pcm.len() > 2 * KEEP {
            let old = self.pcm.len() - KEEP;
            self.pcm.drain(..old);
            self.begin += old;
            let from = self.begin as f64 / SAMPLE_RATE as f64;
            let gone = self.heard.partition_point(|w| w.2 <= from);
            self.heard.drain(..gone);
            self.since = self.since.saturating_sub(gone);
            self.since_s = self.since_s.max(from);
        }
        if self.on() && first { self.start(self.begin); } else if self.on() { self.ask(Ask::Audio(pcm.to_vec())); }
    }

    /// What the live model wrote goes on to the screen unless TinyASR writes. `over`: nobody speaks any more. `corrected`: the second model works.
    pub fn live(&mut self, updates: &mut Vec<Value>, over: bool, corrected: bool) {
        let wrote = self.on() && !self.waiting;
        for update in updates.iter() {
            self.heard.extend(list(&update["committed"]));
            self.open = list(&update["pending"]);
        }
        if self.working() && self.late() > TOO_LATE + if self.waiting { CATCH_UP } else { 0 } {
            ls_core::warn(format_args!("WARNING: TinyASR pauses: the processor is too slow"));
            self.paused = Some(Instant::now());
        } else if self.paused.is_some_and(|p| p.elapsed() > self.pause) && self.late() == 0 {
            self.paused = None;
            self.pause *= 2;
            self.forget();
            self.waiting = self.on();
            return;
        }
        if !self.working() {
            self.waiting = false;
            if wrote { *updates = vec![self.hand_over()]; }
            self.forget();
        } else if self.corrected != corrected {
            let was = self.on();
            self.corrected = corrected;
            if was && !self.on() {
                self.waiting = false;
                if wrote { *updates = vec![self.hand_over()]; }
            } else if !was && self.on() && !over {
                self.waiting = true;
                self.start(self.heard.last().map_or(0, |w| (w.2 * SAMPLE_RATE as f64) as usize));
            } else if wrote {
                updates.clear();
            }
        } else {
            let turned = if updates.is_empty() || self.always { None } else { self.decide() };
            if turned.is_some() || self.on() && !self.waiting { updates.clear(); }
            updates.extend(turned);
        }
        if over {
            if self.on() {
                self.ask(Ask::Finish);
                if !self.wait() {
                    // Too late for this sentence: it stays as the live model heard it.
                    if !self.waiting { updates.push(self.hand_over()); }
                    self.waiting = false;
                    self.id += 1;
                }
            }
            self.forget();
        }
    }

    fn forget(&mut self) {
        self.pcm.clear();
        self.heard.clear();
        self.open.clear();
        self.since = 0;
    }

    /// The next sentence starts a new session: the words of this one must be here before.
    fn wait(&mut self) -> bool {
        let until = Instant::now() + LAST_WORDS;
        while let Ok(answer) = self.answers.recv_timeout(until.saturating_duration_since(Instant::now())) {
            let over = answer.over && answer.id == self.id;
            self.last.push(answer);
            if over { return true; }
        }
        false
    }

    /// Changes the writer if the newest words are in another language. The update that brings the live words back.
    fn decide(&mut self) -> Option<Value> {
        let mut words: Vec<Word> = self.heard.iter().chain(&self.open).cloned().collect();
        words.pop(); // may be half a word
        let since = self.since.min(words.len());
        let bares: Vec<String> = words[since..].iter().map(|w| bare(&w.0)).collect();
        let is = language_of(&bares[bares.len().saturating_sub(WINDOW)..])?;
        if self.spoken == Some(is) { return None; }
        // After the last small word of the language before, up to the first one of the new language.
        let was = self.spoken;
        let old = |w: &String| match was { Some(was) => tells(w, was, Some(is)), None => votes(w).iter().any(|v| v.0 != is) && !tells(w, is, None) };
        let first = since + bares.iter().rposition(old).map_or(0, |k| k + 1);
        let next = (first..words.len()).find(|&i| tells(&bares[i - since], is, was)).unwrap_or(words.len() - 1);
        let from = if first == since { self.since_s } else { self.quietest(words[first - 1].2, words[next].1) };
        let back = (self.on() && !self.waiting).then(|| self.back(from));
        (self.since, self.since_s) = (first, from);
        self.switches += 1;
        self.spoken = Some(is);
        self.waiting = self.on();
        if self.on() { self.start((from * SAMPLE_RATE as f64) as usize); }
        back
    }

    /// The live model writes again, after the last final word of TinyASR.
    fn hand_over(&mut self) -> Value {
        self.newest.clear();
        self.back(self.fixed.last().map_or(self.from, |w| w.2))
    }

    /// The live model writes again, from this second on. What TinyASR wrote before it stays.
    fn back(&mut self, from: f64) -> Value {
        self.captions = Captions::default();
        let end = (self.begin + self.pcm.len()) as f64 / SAMPLE_RATE as f64;
        let after = |list: &[Word]| list.iter().filter(|w| middle(w) >= from).cloned().collect::<Vec<_>>();
        let mut words: Vec<Word> = std::mem::take(&mut self.newest).into_iter().filter(|w| middle(w) < from).collect();
        let start = if words.is_empty() { from } else { self.fixed.last().map_or(self.from, |w| w.2).min(from) };
        words.extend(after(&self.heard));
        json!({"revision":{"span":[start, end],"words":words},"committed":[],"pending":after(&self.open),"translation":null})
    }

    fn quietest(&self, after: f64, before: f64) -> f64 {
        let at = |s: f64| ((s * SAMPLE_RATE as f64) as usize).saturating_sub(self.begin).min(self.pcm.len());
        let loud = |i: &usize| self.pcm[*i..(*i + QUIET).min(self.pcm.len())].iter().map(|v| v * v).sum::<f32>();
        let earliest = at(after.max(self.since_s));
        let best = (earliest..at(before)).step_by(QUIET_STEP).min_by(|a, b| loud(a).total_cmp(&loud(b))).unwrap_or(earliest);
        (self.begin + best + QUIET / 2) as f64 / SAMPLE_RATE as f64
    }

    /// What TinyASR wrote since the last call. `now` is the audio time in seconds.
    pub fn updates(&mut self, now: f64) -> Vec<Value> {
        let mut out = Vec::new();
        let answers: Vec<Answer> = std::mem::take(&mut self.last).into_iter().chain(self.answers.try_iter()).collect();
        for Answer { id, words, over } in answers {
            if id != self.id || !self.on() || self.waiting && (words.is_empty() || !over && self.late() > CLOSE) { continue; }
            let mut words: Vec<Word> = words.into_iter().map(|w| (w.0, w.1 + self.from, w.2 + self.from)).collect();
            open_sentences(&mut words);
            let start = known(&words, &self.fixed);
            let end = start + words[start..].iter().take_while(|w| over || w.2 <= now - FINAL_S).count();
            self.fixed.extend_from_slice(&words[start..end]);
            self.newest = words[end..].to_vec();
            let named = |list: &[Word]| list.iter().map(|w| json!({"w":w.0,"start":w.1,"end":w.2})).collect::<Vec<_>>();
            let open: Vec<&str> = words[end..].iter().map(|w| w.0.as_str()).collect();
            let result = json!({"words":named(&words[start..end]),"pending":open,"pending_meta":{"words":named(&words[end..])}});
            let Some(mut update) = self.captions.update(&result, 0., over) else { continue };
            if std::mem::take(&mut self.waiting) {
                // The live model wrote the start of this sentence: these words take its place.
                update["revision"] = json!({"span":[self.from, now],"words":update["committed"]});
                update["committed"] = json!([]);
            }
            update["held"] = json!([]);
            out.push(update);
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn said(text: &str) -> Vec<String> { text.split(' ').map(bare).collect() }

    fn model() -> (Tiny, Receiver<Ask>, Sender<Answer>) {
        let (asks, todo) = channel();
        let (tell, answers) = channel();
        (Tiny::new(asks, answers, None), todo, tell)
    }

    fn timed(text: &str, from: f64) -> Vec<Word> {
        text.split(' ').enumerate().map(|(i, w)| (w.to_owned(), from + i as f64 / 2., from + i as f64 / 2. + 0.4)).collect()
    }

    fn live(text: &str, from: f64) -> Vec<Value> { vec![json!({"committed":timed(text, from),"pending":[],"translation":null})] }

    #[test]
    fn small_words_tell_the_language() {
        let code = |t: &str| language_of(&said(t)).map(|l| LANGUAGES[l].code);
        assert_eq!(code("Das ist nicht der Weg und"), Some("de"));
        assert_eq!(code("that is the way they do it"), Some("en"));
        assert_eq!(code("Je ne sais pas, les autres et vous non plus."), Some("fr"));
        assert_eq!(code("no lo sé, pero está muy bien"), Some("es"));
        assert_eq!(code("Okay, super, Meeting!"), None);
        assert_eq!((code("да нет"), code("це її місто")), (Some("ru"), Some(OTHER)));
        assert_eq!(code("नहीं हाँ"), Some(OTHER));
    }

    #[test]
    fn final_words_are_found_again() {
        let w = |t: &str, a: f64| (t.to_owned(), a, a + 0.3);
        let fixed = [w("ich", 0.), w("komme", 0.5)];
        assert_eq!(known(&[w("Ich", 0.1), w("komme,", 0.8), w("wenn", 1.2)], &fixed), 2);
        assert_eq!(known(&[w("ich", 0.), w("käme", 0.5), w("wenn", 1.2)], &fixed), 2);
        assert_eq!(known(&[w("ich", 0.)], &[]), 0);
    }

    #[test]
    fn a_full_stop_inside_a_sentence_goes() {
        let mut words = timed("Tiere. die gehen. Dann", 0.);
        open_sentences(&mut words);
        assert_eq!(words.into_iter().map(|w| w.0).collect::<Vec<_>>(), ["Tiere", "die", "gehen.", "Dann"]);
    }

    #[test]
    fn takes_over_in_german_and_gives_back() {
        let (mut g, todo, tell) = model();
        let mut sound = vec![0.1; 6 * SAMPLE_RATE];
        sound[SAMPLE_RATE * 5 / 2..SAMPLE_RATE * 29 / 10].fill(0.);
        g.audio(&sound, sound.len());
        let mut updates = live("Das ist nicht der Wek", 0.);
        g.live(&mut updates, false, false);
        assert_eq!(updates.len(), 1, "until the German model has written something, the live words stay");
        assert!(matches!(todo.try_recv(), Ok(Ask::Start(1, 0, pcm)) if pcm.len() == 6 * SAMPLE_RATE));
        tell.send(Answer { id: 1, words: timed("Das ist nicht der Weg", 0.), over: false }).unwrap();
        let u = &g.updates(3.)[0];
        assert_eq!((u["revision"]["words"].as_array().unwrap().len(), &u["pending"][0][0]), (2, &json!("nicht")));

        let mut updates = live("and that is the way to do it for you", 3.);
        g.live(&mut updates, false, false);
        assert_eq!(updates.len(), 1);
        let r = &updates[0]["revision"];
        assert_eq!(list(&r["words"]).into_iter().map(|w| w.0).collect::<Vec<_>>(), ["nicht", "der", "Weg", "and", "that", "is", "the", "way", "to", "do", "it", "for", "you"], "words not final yet stay");
        assert!(!g.on() && r["span"][0].as_f64().unwrap() < 1.);
    }

    #[test]
    fn stays_over_a_pause_and_ends_if_too_slow() {
        let (mut g, todo, _tell) = model();
        g.spoken = Some(0);
        g.audio(&[0.1; 640], 640);
        g.live(&mut Vec::new(), true, false);
        g.audio(&[0.1; 640], 1280);
        let kinds: Vec<_> = todo.try_iter().map(|a| match a { Ask::Start(id, ..) => id, Ask::Audio(_) => 90, Ask::Finish => 99 }).collect();
        assert_eq!(kinds, [1, 99, 3]);
        g.behind.store(TOO_LATE + 1, Ordering::Relaxed);
        let mut updates = live("Das ist", 0.1);
        g.live(&mut updates, false, false);
        assert!(!g.working() && updates[0]["revision"]["words"][0][0] == "Das");
        let mut updates = live("nicht", 1.);
        g.live(&mut updates, false, false);
        assert_eq!(updates[0]["committed"][0][0], "nicht");
        g.pause = Duration::ZERO;
        g.behind.store(0, Ordering::Relaxed);
        thread::sleep(Duration::from_millis(1));
        g.live(&mut Vec::new(), false, false);
        g.audio(&[0.1; 640], 1920);
        assert!(g.working() && g.on(), "it tries again");
    }

    #[test]
    fn a_late_start_is_not_a_slow_processor() {
        let (mut g, todo, tell) = model();
        g.audio(&vec![0.1; 40 * SAMPLE_RATE], 40 * SAMPLE_RATE);
        g.live(&mut live("Das ist nicht der Weg und", 37.), false, false);
        assert!(matches!(todo.try_recv(), Ok(Ask::Start(1, 0, pcm)) if pcm.len() <= CATCH_UP));
        g.behind.store(5 * SAMPLE_RATE, Ordering::Relaxed);
        tell.send(Answer { id: 1, words: timed("Das", 7.), over: false }).unwrap();
        assert!(g.updates(41.).is_empty(), "the live words stay until it is close");
        let mut updates = live("wir", 41.);
        g.live(&mut updates, false, false);
        assert!(g.working() && updates.len() == 1);
        g.behind.store(0, Ordering::Relaxed);
        tell.send(Answer { id: 1, words: timed("Das", 7.), over: false }).unwrap();
        assert_eq!(g.updates(41.).len(), 1);
    }

    #[test]
    fn rests_while_the_second_model_corrects() {
        let (mut g, todo, tell) = model();
        g.spoken = Some(0);
        g.audio(&[0.1; SAMPLE_RATE], SAMPLE_RATE);
        tell.send(Answer { id: 1, words: timed("Das", 0.), over: true }).unwrap();
        g.live(&mut Vec::new(), true, false);
        assert_eq!(g.updates(1.)[0]["committed"][0][0], "Das", "the last words before the pause are not lost");
        // It changes while someone speaks: in a film with music there may be no pause at all.
        g.audio(&[0.1; 4 * SAMPLE_RATE], 5 * SAMPLE_RATE);
        tell.send(Answer { id: 2, words: timed("Das ist nicht der", 0.), over: false }).unwrap();
        g.updates(3.5);
        let mut updates = live("Das ist nicht der Weg", 1.);
        g.live(&mut updates, false, true);
        let words = |u: &Value| list(&u["revision"]["words"]).into_iter().map(|w| w.0).collect::<Vec<_>>();
        assert_eq!((words(&updates[0]), g.on()), (vec!["ist".to_owned(), "nicht".into(), "der".into(), "Weg".into()], false));
        let mut updates = live("und", 4.);
        g.live(&mut updates, false, true);
        assert_eq!(updates[0]["committed"][0][0], "und");
        todo.try_iter().count();
        g.live(&mut Vec::new(), false, false);
        assert!(g.on() && matches!(todo.try_recv(), Ok(Ask::Start(3, 0, pcm)) if pcm.len() < SAMPLE_RATE));
        g.live(&mut live("да нет это", 5.), false, true);
        g.live(&mut live("да нет это да нет это да", 6.), false, true);
        assert!(g.on(), "Russian is not corrected");
    }

    #[test]
    fn a_film_without_a_pause_does_not_fill_the_memory() {
        let (mut g, _todo, _tell) = model();
        for s in 1..200 {
            g.audio(&[0.1; SAMPLE_RATE], s * SAMPLE_RATE);
            g.live(&mut live("ja", s as f64 - 0.5), false, false);
        }
        assert!(g.pcm.len() <= 2 * KEEP && g.heard.len() <= 61 && g.begin + g.pcm.len() == 199 * SAMPLE_RATE);
        assert!(g.heard[0].2 > g.begin as f64 / SAMPLE_RATE as f64);
    }
}
