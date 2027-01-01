//! Second pass: a more accurate offline model writes each utterance again, while someone speaks and at the pause.
//! It runs in a child process, so a crash, a slow load or a second Vulkan library cannot touch the live
//! captions. Utterances come from a voice detector and not from the first model's words, because a
//! sentence the first model missed must be found too. See docs/EXPERIMENTS.md.
use crate::{alphabet::{Alphabet, alphabet, other_alphabet}, language::{BACK, LONG_WINDOW, bare, corrected}};
use ls_core::{BLOCK, Result, SAMPLE_RATE, captions::{PHRASE_WORDS, PREVIEW_WORDS, join, split}};
use ls_inference::offline::{FRAME, Offline};
use serde_json::{Value, json};
use std::{
    io::{Read, Write},
    os::windows::process::CommandExt,
    path::Path,
    process::{Child, Command, Stdio},
    sync::mpsc::{Receiver, SyncSender, channel, sync_channel},
    thread,
};

const VOICE: f32 = 0.3; // 0.5 missed whispers
const STILL_VOICE: f32 = 0.15; // once speech runs, a slightly lower probability continues it
const PAUSE_S: f64 = 0.5;
// Someone who talks without pauses is cut at a shorter one, and at worst anywhere.
const LONG_S: f64 = 10.;
const LONG_PAUSE_S: f64 = 0.2;
const LONGEST_S: f64 = 20.;
const SHORTEST: usize = 2; // frames of voice
/// Drafts: from this length on an utterance is written again while it goes on, this often.
const DRAFT_S: f64 = 1.5;
const STEP_S: f64 = 1.;
/// A short breath already gives a draft of everything said. If it becomes a pause, the draft is the final text.
const BREATH_S: f64 = 0.2;
/// Drafts wait this many times their own duration for the next one, so a slow graphics card keeps up.
const DRAFT_REST: f64 = 3.;
/// Share of common letters a draft needs: half a sentence is easily taken for another language.
const DRAFT_AGREE: f64 = 0.6;
/// The live model wrote nothing for this long while someone speaks: drafts are shown without waiting for its words.
const SILENT_S: f64 = 2.;
const PAD_S: f64 = 0.1;
/// Words this close to the voice belong to the utterance: half of the shortest pause.
const EDGE_S: f64 = 0.25;
/// A result that comes later than this after the voice ended is dropped, the captions have moved on.
const STALE_S: f64 = 4.;
/// Audio waiting for the child, 20 s. Loading takes about 2 s.
const QUEUE_BLOCKS: usize = 20 * SAMPLE_RATE / BLOCK;
/// Live words can arrive after their utterance was replaced: this many utterances are remembered.
const REMEMBERED: usize = 8;
/// Below this share of common letters the two models did not hear the same language.
const AGREE: f64 = 0.3;
/// A shorter sound the first model heard nothing in is not added: it came out as invented words.
const ADDED_S: f64 = 0.6;
/// Russian comes out of the second model as something close to Polish. Only after Polish speech it is believed.
const SLAVIC: &str = "pl";
/// Only the second model heard it, in another alphabet than the speech before: believed from this length on.
const ALPHABET_S: f64 = 2.;
/// Up to this length the second model can mistake the language, so it writes the utterance twice: freely and in
/// the language spoken before. The live words decide, because films do change language for one short sentence.
const UNSURE_S: f64 = 2.5;
/// Small words that tell the languages of the second model with Latin letters apart.
const SMALL_WORDS: [(&str, &str); 9] = [
    ("de", "der die das und ist nicht ich ein zu wir auf mit"), ("en", "the and is of to you it that with for this are"),
    ("fr", "le les et est pas je une que des vous dans qui"), ("it", "il che di è non per sono della una con gli mi"),
    ("es", "el los y es que por con las una del se lo"), ("pt", "o os não que um uma do da com em se é"),
    ("nl", "de het een en niet ik van dat voor op zijn maar"), ("pl", "i w nie na się że to jest z do jak co"),
    ("vi", "là và của không có một người cho được này tôi trong"),
];
/// Small words needed before the language counts as known.
const SURE_WORDS: usize = 3;
/// From this many newer live words on, their translation is on screen and the corrected sentence comes too late for it.
const MOVED_ON: usize = PREVIEW_WORDS;
/// Fewer words than this say little alone: the sentence before is translated with them.
const FRAGMENT: usize = 3;
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

const fn samples(seconds: f64) -> usize { (seconds * SAMPLE_RATE as f64) as usize }

/// Turns voice probabilities into utterances, in samples.
#[derive(Default)]
struct Cutter { frame: usize, open: Option<(usize, usize)>, voice: f32 }

impl Cutter {
    /// First sample, last sample and mean probability of an utterance that just ended.
    fn push(&mut self, p: f32) -> Option<(usize, usize, f32)> {
        let i = self.frame;
        self.frame += 1;
        self.voice = if self.open.is_some() { self.voice + p } else { p };
        match &mut self.open {
            None if p >= VOICE => self.open = Some((i, i)),
            Some((_, last)) if p >= VOICE || (p >= STILL_VOICE && *last + 1 == i) => *last = i,
            _ => {}
        }
        let (first, last) = self.open?;
        let pause = if (i - first) * FRAME >= samples(LONG_S) { LONG_PAUSE_S } else { PAUSE_S };
        if (i - last) * FRAME < samples(pause) && (i - first) * FRAME < samples(LONGEST_S) {
            return None;
        }
        self.open = None;
        (last + 1 - first >= SHORTEST).then_some((first * FRAME, (last + 1) * FRAME, self.voice / (last + 1 - first) as f32))
    }

    /// First and last sample of the utterance that goes on, and the present one.
    fn so_far(&self) -> Option<(usize, usize, usize)> {
        self.open.filter(|(a, b)| b + 1 - a >= SHORTEST).map(|(a, b)| (a * FRAME, (b + 1) * FRAME, self.frame * FRAME))
    }

    /// The oldest sample that can still be needed.
    fn keep(&self) -> usize { (self.open.map_or(self.frame, |o| o.0) * FRAME).saturating_sub(samples(PAD_S)) }
}

/// The language of a text, if its small words leave no doubt.
fn language_of(text: &str) -> Option<&'static str> {
    let text = text.to_lowercase();
    let words: Vec<&str> = text.split(|c: char| !c.is_alphanumeric()).collect();
    let mut found = SMALL_WORDS.map(|(l, small)| (words.iter().filter(|w| small.split(' ').any(|s| s == **w)).count(), l));
    found.sort_unstable_by(|a, b| b.cmp(a));
    (found[0].0 >= SURE_WORDS && found[0].0 >= 2 * found[1].0).then_some(found[0].1)
}

/// How much the second model does. It travels with every block of sound, in the two highest bits of the length.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Work { All = 0, NoDrafts = 1, Nothing = 2 }
const WORK_BITS: u32 = 30;

fn read_floats(input: &mut impl Read, pcm: &mut Vec<f32>) -> std::io::Result<u32> {
    let mut size = [0; 4];
    input.read_exact(&mut size)?;
    let head = u32::from_le_bytes(size);
    let mut bytes = vec![0; (head & ((1 << WORK_BITS) - 1)) as usize * 4];
    input.read_exact(&mut bytes)?;
    pcm.clear();
    pcm.extend(bytes.chunks_exact(4).map(|b| f32::from_le_bytes(b.try_into().unwrap())));
    Ok(head >> WORK_BITS)
}

fn say(value: &Value) -> Result<()> {
    let mut out = std::io::stdout().lock();
    writeln!(out, "{value}")?;
    Ok(out.flush()?)
}

/// The child: `ls-live --second <DLL> <recognizer> <voice detector> <language>`. Blocks in, JSON lines out.
pub fn child(args: &[String]) -> Result<()> {
    let [dll, asr, vad, language] = args else { return Err("expected DLL recognizer detector language".into()) };
    // SAFETY: the desktop verified the files before the launch.
    let mut model = unsafe { Offline::open(Path::new(dll), Path::new(asr), Path::new(vad))? };
    let short = language.split('-').next().unwrap_or_default().to_lowercase();
    let language = match short.as_str() {
        "auto" => None,
        l if model.languages.iter().any(|x| x == l) => Some(l),
        l => return say(&json!({"off": format!("the second model does not know {l}")})),
    };
    model.transcribe(&[0.; SAMPLE_RATE], language)?; // the first call compiles shaders
    say(&json!({"ready": model.languages}))?;
    let mut input = std::io::stdin().lock();
    let mut spoken = None; // the language of the last utterance long enough to tell
    let mut breath: Option<(usize, String, Option<String>)> = None; // the text up to the last breath
    let mut next = 0; // sample of the next draft
    let (mut cutter, mut kept, mut base, mut block) = (Cutter::default(), Vec::<f32>::new(), 0usize, Vec::new());
    while let Ok(work) = read_floats(&mut input, &mut block) {
        kept.extend(&block);
        for p in model.voice(&block)? {
            let (a, b, voice, draft) = match (cutter.push(p), cutter.so_far()) {
                (Some((a, b, voice)), _) => (a, b, voice, None),
                (None, Some((a, b, now))) if now - b >= samples(BREATH_S) => {
                    if breath.as_ref().is_some_and(|x| x.0 == b) { continue; }
                    (a, b, 0., Some("breath"))
                }
                (None, Some((a, _, now))) if now - a >= samples(DRAFT_S) && now >= next => (a, now, 0., Some("speaking")),
                _ => continue,
            };
            if work >= if draft.is_some() { Work::NoDrafts } else { Work::Nothing } as u32 { continue; }
            let pcm = &kept[a.saturating_sub(samples(PAD_S)).max(base) - base..(b + samples(PAD_S)).min(base + kept.len()) - base];
            let began = std::time::Instant::now();
            let known = breath.take_if(|x| draft.is_none() && x.0 == b);
            let result = known.map_or_else(|| model.transcribe(pcm, language).map(|(text, _)| {
                let told = if draft != Some("speaking") && language.is_none() && b - a <= samples(UNSURE_S)
                    && spoken.is_some() && language_of(&text) != spoken {
                    model.transcribe(pcm, spoken).ok().map(|t| t.0)
                } else { None };
                (text, told)
            }), |(_, text, told)| Ok((text, told)));
            if draft.is_some() { next = cutter.frame * FRAME + samples((began.elapsed().as_secs_f64() * DRAFT_REST).max(STEP_S)); }
            let line = match result {
                Ok((text, told)) => {
                    let heard = language_of(&text);
                    if draft.is_none() && b - a > samples(UNSURE_S) && heard.is_some() { spoken = heard; }
                    let line = json!({"span":[a, b], "voice":voice, "text":text, "told":told, "draft":draft, "took_s":began.elapsed().as_secs_f64()});
                    if draft == Some("breath") { breath = Some((b, text, told)); }
                    line
                }
                Err(e) => json!({"span":[a, b], "error":e.to_string()}),
            };
            say(&line)?;
        }
        let excess = cutter.keep().saturating_sub(base).min(kept.len());
        kept.drain(..excess);
        base += excess;
    }
    Ok(())
}

fn letters(words: &[&str]) -> Vec<char> {
    words.iter().flat_map(|w| w.chars()).filter(|c| c.is_alphanumeric()).flat_map(char::to_lowercase).collect()
}

/// Share of common letters in order, 0 to 1 (longest common subsequence).
fn agreement(a: &[char], b: &[char]) -> f64 {
    if a.is_empty() || b.is_empty() { return 0.; }
    let mut row = vec![0usize; b.len() + 1];
    for x in a {
        let mut diagonal = 0;
        for (j, y) in b.iter().enumerate() {
            let up = row[j + 1];
            row[j + 1] = if x == y { diagonal + 1 } else { up.max(row[j]) };
            diagonal = up;
        }
    }
    2. * row[b.len()] as f64 / (a.len() + b.len()) as f64
}

fn ends_sentence(word: &str) -> bool { word.ends_with(['.', '?', '!', '。', '？', '！']) }

/// The last sentence, which is what the translation line shows.
fn last_phrase(text: &str) -> String {
    let words = split(text);
    let first = words[..words.len().saturating_sub(FRAGMENT)].iter().rposition(|w| ends_sentence(w)).map_or(0, |i| i + 1);
    join(words[first.max(words.len().saturating_sub(PHRASE_WORDS))..].iter().copied())
}

type Word = (String, f64, f64);

/// Words both models wrote keep their time. The others share the time between them by their length.
fn timed(text: &str, old: &[Word], start: f64, end: f64) -> Vec<Word> {
    let new = split(text);
    let key = |w: &str| letters(&[w]);
    let (a, b): (Vec<_>, Vec<_>) = (old.iter().map(|w| key(&w.0)).collect(), new.iter().map(|w| key(w)).collect());
    // Longest common subsequence, from the end so it can be read forwards.
    let mut best = vec![vec![0usize; b.len() + 1]; a.len() + 1];
    for i in (0..a.len()).rev() {
        for j in (0..b.len()).rev() {
            best[i][j] = if a[i] == b[j] { best[i + 1][j + 1] + 1 } else { best[i + 1][j].max(best[i][j + 1]) };
        }
    }
    let (mut out, mut waiting, mut from, mut i) = (Vec::<Word>::new(), Vec::new(), start, 0);
    let share = |out: &mut Vec<Word>, waiting: &mut Vec<&str>, from: f64, to: f64| {
        let total = waiting.iter().map(|w| w.chars().count() + 1).sum::<usize>() as f64;
        let (mut done, span) = (0., (to - from).max(0.));
        for w in waiting.drain(..) {
            let first = from + span * done / total;
            done += (w.chars().count() + 1) as f64;
            out.push((w.to_owned(), first, from + span * done / total));
        }
    };
    for (j, word) in new.iter().enumerate() {
        while i < a.len() && a[i] != b[j] && best[i + 1][j] >= best[i][j + 1] { i += 1; }
        if i < a.len() && a[i] == b[j] {
            let (first, last) = (old[i].1.max(from), old[i].2.max(from));
            share(&mut out, &mut waiting, from, first);
            out.push(((*word).to_owned(), first, last));
            from = last;
            i += 1;
        } else {
            waiting.push(word);
        }
    }
    share(&mut out, &mut waiting, from, end);
    out
}

fn words(list: &Value) -> Vec<Word> {
    list.as_array().into_iter().flatten().filter_map(|w| Some((w[0].as_str()?.to_owned(), w[1].as_f64()?, w[2].as_f64()?))).collect()
}

fn middle(w: &Word) -> f64 { (w.1 + w.2) / 2. }

/// How many words at the start are on screen already, so that only what changes is painted again.
fn same_start(new: &[Word], shown: &[Word]) -> usize {
    let same = new.iter().zip(shown).take_while(|(n, s)| n.0 == s.0).count().min(new.len().saturating_sub(1));
    (1..=same).rev().find(|&n| shown[..n].iter().all(|w| middle(w) < new[n - 1].2) && shown[n..].iter().all(|w| middle(w) >= new[n - 1].2))
        .unwrap_or(0)
}

/// What is already corrected of an utterance that goes on.
struct Draft { id: f64, from: f64, until: f64, words: Vec<Word>, heard: Vec<Vec<char>> }

/// The live side: feeds the child and turns its answers into caption updates.
pub struct Second {
    child: Child,
    tx: Option<SyncSender<(Work, Vec<f32>)>>,
    rx: Receiver<Value>,
    recent: Vec<Word>,
    pending: Value,
    /// Live words that are hidden because of their alphabet, see alphabet.rs.
    held: Vec<Word>,
    /// Utterances already written again, in seconds, oldest first.
    done: Vec<(f64, f64)>,
    draft: Option<Draft>,
    /// The newest final live words, and whether this model knows their language. None until they tell it.
    newest: Vec<String>,
    knows: Option<bool>,
    /// The user chose the language: it is not guessed.
    always: bool,
    /// End of the newest live word.
    live_end: f64,
    /// The last corrected text: the context for the next one.
    context: String,
    pub report: Value,
}

impl Second {
    pub fn open(dll: &str, asr: &str, vad: &str, language: &str) -> Result<Self> {
        let mut child = Command::new(std::env::current_exe()?).args(["--second", dll, asr, vad, language])
            .stdin(Stdio::piped()).stdout(Stdio::piped()).creation_flags(CREATE_NO_WINDOW).spawn()?;
        let (mut input, output) = (child.stdin.take().ok_or("no pipe")?, child.stdout.take().ok_or("no pipe")?);
        let (tx, blocks) = sync_channel::<(Work, Vec<f32>)>(QUEUE_BLOCKS);
        thread::spawn(move || {
            for (work, pcm) in blocks {
                let mut bytes = (u32::try_from(pcm.len()).unwrap_or(0) | (work as u32) << WORK_BITS).to_le_bytes().to_vec();
                bytes.extend(pcm.iter().flat_map(|s| s.to_le_bytes()));
                if input.write_all(&bytes).is_err() { break; }
            }
        });
        let (answers, rx) = channel();
        thread::spawn(move || {
            for line in std::io::BufRead::lines(std::io::BufReader::new(output)).map_while(std::io::Result::ok) {
                let Ok(value) = serde_json::from_str(&line) else { continue };
                if answers.send(value).is_err() { break; }
            }
        });
        let mut this = Self::new(child, tx, rx);
        this.always = language != "auto";
        Ok(this)
    }

    fn new(child: Child, tx: SyncSender<(Work, Vec<f32>)>, rx: Receiver<Value>) -> Self {
        Self { child, tx: Some(tx), rx, recent: Vec::new(), pending: json!([]), held: Vec::new(), done: Vec::new(), draft: None, newest: Vec::new(), knows: None, always: false, live_end: 0., context: String::new(),
               report: json!({"ready":false,"applied":0,"drafts":0,"late":0,"kept":0,"unknown":0,"short":0,"alphabet":0,"letters":0,"language":0,"errors":0,"added":[],"delay_s":[],"busy_s":0.,"runs":0,"off":null}) }
    }

    pub fn pid(&self) -> u32 { self.child.id() }
    pub fn ready(&self) -> bool { self.report["ready"] == true && self.report["off"].is_null() }

    /// Never waits: if the child falls 20 s behind it is given up and the live captions go on alone.
    pub fn audio(&mut self, pcm: &[f32], work: Work) {
        if let Some(tx) = &self.tx && tx.try_send((work, pcm.to_vec())).is_err() {
            self.tx = None;
            if self.report["off"].is_null() { self.report["off"] = json!("stopped or too slow"); }
        }
    }

    /// Hides words of utterances that were already written again, and remembers the others.
    pub fn filter(&mut self, update: &mut Value) {
        let newest = ["committed", "pending", "held"].iter().flat_map(|k| update[k].as_array().into_iter().flatten()).filter_map(|w| w[2].as_f64());
        self.live_end = newest.fold(self.live_end, f64::max);
        self.listen(update);
        let late = |w: &Value| matches!((w[1].as_f64(), w[2].as_f64()), (Some(a), Some(b))
            if self.done.iter().copied().chain(self.draft.iter().map(|d| (d.from, d.until))).any(|d| (d.0..d.1).contains(&((a + b) / 2.))));
        for key in ["committed", "pending"] {
            if let Some(words) = update[key].as_array_mut() { words.retain(|w| !late(w)); }
        }
        self.pending = update["pending"].clone();
        // A corrected sentence comes through here again, without this list.
        if update["held"].is_array() { self.held = words(&update["held"]); }
        for w in update["committed"].as_array().into_iter().flatten() {
            if let (Some(t), Some(a), Some(b)) = (w[0].as_str(), w[1].as_f64(), w[2].as_f64()) {
                self.recent.push((t.to_owned(), a, b));
            }
        }
        let last = self.recent.last().map_or(0., |w| w.2);
        self.recent.retain(|w| w.2 > last - 2. * LONGEST_S);
        // The live phrase still holds words that were corrected since: only the newer ones are translated.
        if !update["translation"].is_null() {
            let newer: Vec<&str> = self.draft.iter().flat_map(|d| &d.words).chain(&self.recent).map(|w| w.0.as_str()).collect();
            let enough = newer.len() >= FRAGMENT || newer.last().is_some_and(|w| ends_sentence(w));
            update["translation"] = if enough { json!(last_phrase(&join(newer))) } else { Value::Null };
        }
    }

    /// What language the live words are in.
    fn listen(&mut self, update: &Value) {
        let texts = |key: &str| update[key].as_array().into_iter().flatten().filter_map(|w| Some(bare(w[0].as_str()?))).collect::<Vec<_>>();
        self.newest.extend(texts("committed"));
        self.newest.drain(..self.newest.len().saturating_sub(LONG_WINDOW));
        let mut words = self.newest.clone();
        words.extend(texts("pending"));
        self.knows = corrected(&words, self.knows);
    }

    /// The live words from here on were written by another live model. What is corrected already stays.
    pub fn rewritten(&mut self, update: &mut Value) {
        let Some(revision) = update.get_mut("revision") else { return };
        let (Some(a), Some(b)) = (revision["span"][0].as_f64(), revision["span"][1].as_f64()) else { return };
        let a = self.done.last().map_or(a, |d| a.max(d.1)).max(self.draft.as_ref().map_or(a, |d| d.until)).min(b);
        let kept: Vec<Word> = words(&revision["words"]).into_iter().filter(|w| middle(w) >= a).collect();
        *revision = json!({"span":[a, b],"words":kept});
        self.recent.retain(|w| !(a..b).contains(&middle(w)));
        let at = self.recent.iter().position(|w| middle(w) >= b).unwrap_or(self.recent.len());
        self.recent.splice(at..at, kept);
    }

    /// Caption updates for the utterances finished since the last call. `now` is the audio time in seconds.
    pub fn updates(&mut self, now: f64) -> Vec<Value> {
        let mut out = Vec::new();
        while let Ok(answer) = self.rx.try_recv() {
            if !answer["ready"].is_null() { self.report["ready"] = json!(true); }
            if !answer["off"].is_null() { self.report["off"] = answer["off"].clone(); }
            if !answer["error"].is_null() { self.count("errors"); }
            if let Some(took) = answer["took_s"].as_f64() {
                self.count("runs");
                self.report["busy_s"] = json!(self.report["busy_s"].as_f64().unwrap_or(0.) + took);
            }
            out.extend(self.answer(&answer, now));
        }
        out
    }

    fn count(&mut self, key: &str) { self.report[key] = json!(self.report[key].as_u64().unwrap_or(0) + 1); }

    fn finish(&mut self, from: f64, until: f64) {
        self.done.push((from, until));
        if self.done.len() > REMEMBERED { self.done.remove(0); }
    }

    fn answer(&mut self, answer: &Value, now: f64) -> Option<Value> {
        let mut text = answer["text"].as_str().filter(|t| !t.is_empty())?.to_owned();
        let second = |i: usize| answer["span"][i].as_f64().map(|s| s / SAMPLE_RATE as f64);
        let (start, end) = (second(0)?, second(1)?);
        let draft = answer["draft"].as_str();
        if now - end > STALE_S { if draft.is_none() { self.count("late"); } return None; }
        // The final text of the utterance before was not taken: what its drafts corrected stays.
        if let Some(d) = self.draft.take_if(|d| d.id != start) && d.until > d.from { self.finish(d.from, d.until); }
        // After a breath the next word may follow at once: it must not be hidden.
        let edge = if draft == Some("breath") { PAD_S } else { EDGE_S };
        let (a, b) = ((start - EDGE_S).max(self.done.last().map_or(0., |d| d.1)), end + edge);
        let inside = |w: &Word| (a..b).contains(&middle(w));
        let waiting = words(&self.pending);
        let shown: Vec<Word> = self.draft.iter().flat_map(|d| &d.words).chain(self.recent.iter().filter(|w| inside(w))).cloned().collect();
        let mut old: Vec<Word> = shown.iter().chain(waiting.iter().filter(|w| inside(w))).cloned().collect();
        let held: Vec<String> = self.held.iter().filter(|w| inside(w)).map(|w| w.0.clone()).collect();
        let foreign = held.iter().map(String::as_str).chain(old.iter().map(|w| w.0.as_str())).find(|w| other_alphabet(w)).and_then(alphabet);
        // The live model wrote the sentence in other letters. For Russian or Hindi speech the second model, which knows
        // neither, writes something without meaning: then the live words stay.
        let heard = language_of(&text);
        let wrong_letters = foreign.is_some_and(|f| !other_alphabet(&text)
            && (f.second_knows() || heard.is_some_and(|l| l != SLAVIC || language_of(&self.context) == heard) || heard.is_none() && old.iter().all(|w| !other_alphabet(&w.0)) && alphabet(&self.context) == Some(Alphabet::Latin)));
        if wrong_letters { old.retain(|w| !other_alphabet(&w.0)); }
        let both = foreign.is_some() && foreign == alphabet(&text);
        if old.is_empty() && !held.is_empty() && !wrong_letters && !both { if draft.is_none() { self.count("kept"); } return None; }
        // The language must be known. Until then only a short "Okay" is corrected, and only at the pause.
        if !self.always && !self.knows.unwrap_or(draft.is_none() && old.len() < BACK) { if draft.is_none() { self.count("unknown"); } return None; }
        let live: Vec<&str> = old.iter().map(|w| w.0.as_str()).collect();
        if let Some(told) = answer["told"].as_str().filter(|t| !t.is_empty() && *t != text) {
            let heard = letters(&live);
            if agreement(&heard, &letters(&[told])) > agreement(&heard, &letters(&[&text])) {
                if draft.is_none() { self.count("language"); }
                text = told.to_owned();
            }
        }
        if let Some(kind) = draft {
            return self.draft(kind == "breath", &text, (start, a, b), shown, &old, (wrong_letters, both));
        }
        // A hum in German speech came out as a Japanese word: what was said around it decides.
        let around = if old.is_empty() { self.context.clone() } else { live.concat() };
        // Before the first words nothing is known yet: a hum over the opening music is no reason to believe it either.
        if !both && !other_alphabet(&around) && (!old.is_empty() || end - start < ALPHABET_S) && other_alphabet(&text) {
            self.count("alphabet");
            text = join(split(&text).into_iter().filter(|w| !other_alphabet(w)));
            if text.is_empty() { return None; }
        }
        // A language the second model does not know comes out as something else entirely.
        if !wrong_letters && !old.is_empty() && agreement(&letters(&live), &letters(&[&text])) < AGREE { self.count("kept"); return None; }
        if old.is_empty() && held.is_empty() && end - start < ADDED_S { self.count("short"); return None; }
        self.count("applied");
        if wrong_letters { self.count("letters"); }
        if old.is_empty() && let Some(added) = self.report["added"].as_array_mut() {
            added.push(json!([start, end - start, answer["voice"], &text]));
        }
        if let Some(delays) = self.report["delay_s"].as_array_mut() { delays.push(json!(((now - end) * 1000.).round() / 1000.)); }
        self.finish(a, b);
        self.draft = None;
        let mut update = self.replace(timed(&text, &old, start, end), &shown, a, b);
        self.filter(&mut update);
        if self.recent.len() < MOVED_ON { update["translation"] = json!(last_phrase(&text)); }
        self.context = text;
        Some(update)
    }

    /// The update that puts `words` in the place of everything between `a` and `b`.
    fn replace(&mut self, words: Vec<Word>, shown: &[Word], a: f64, b: f64) -> Value {
        self.recent.retain(|w| middle(w) >= b);
        let same = same_start(&words, shown);
        let from = if same > 0 { words[same - 1].2 } else { a };
        let words: Vec<Value> = words[same..].iter().map(|w| json!([w.0, w.1, w.2])).collect();
        json!({"revision":{"span":[from, b], "words":words}, "committed":[], "pending":self.pending, "translation":null})
    }

    /// Corrects an utterance that may go on. Someone still speaking: only words that two drafts in a row wrote alike,
    /// up to one that both models heard, because only the live model knows when a word was said.
    fn draft(&mut self, breath: bool, text: &str, (id, a, end): (f64, f64, f64), shown: Vec<Word>, old: &[Word], (wrong_letters, both): (bool, bool)) -> Option<Value> {
        let heard: Vec<Vec<char>> = split(text).into_iter().map(|w| letters(&[w])).collect();
        let d = self.draft.get_or_insert(Draft { id, from: a, until: a, words: Vec::new(), heard: Vec::new() });
        let agreed = if breath { heard.len() } else { heard.iter().zip(&d.heard).take_while(|(x, y)| x == y).count() };
        d.heard = heard;
        let live: Vec<&str> = old.iter().map(|w| w.0.as_str()).collect();
        let silent = wrong_letters || both && live.is_empty() || self.live_end.max(id) + SILENT_S < end;
        let (live_letters, new_letters) = (letters(&live), letters(&[text]));
        let mut common = agreement(&live_letters, &new_letters);
        // It missed much of the sentence: what it did hear must be there.
        if silent { common = if live.is_empty() { 1. } else { common * (live_letters.len() + new_letters.len()) as f64 / (2 * live_letters.len()) as f64 }; }
        let around = if live.is_empty() { self.context.clone() } else { live.concat() };
        if common < DRAFT_AGREE || !both && other_alphabet(text) && !other_alphabet(&around) { return None; }
        let mut words = timed(text, old, id, end);
        let mut until = end;
        if !breath {
            let last = words[..agreed.min(words.len())].iter().rposition(|w| silent || shown.iter().any(|s| s.2 == w.2 && letters(&[&s.0]) == letters(&[&w.0])))?;
            words.truncate(last + 1);
            until = words[last].2;
        }
        let replaced: Vec<Word> = shown.into_iter().filter(|w| middle(w) < until).collect();
        // An earlier draft may reach further, those words must not disappear.
        if until < d.until { return None; }
        let unchanged = words.iter().map(|w| &w.0).eq(replaced.iter().map(|w| &w.0));
        (d.until, d.words) = (until, words.clone());
        let mut update = self.replace(words, &replaced, a, until);
        self.count("drafts");
        self.filter(&mut update);
        (!unchanged || breath).then_some(update)
    }
}

impl Drop for Second {
    fn drop(&mut self) {
        self.tx = None;
        // It only holds a graphics context: nothing to save.
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cut(probs: impl IntoIterator<Item = (usize, f32)>) -> Vec<(usize, usize)> {
        let mut c = Cutter::default();
        probs.into_iter().flat_map(|(n, p)| std::iter::repeat_n(p, n)).filter_map(|p| c.push(p)).map(|c| (c.0, c.1)).collect()
    }

    fn second() -> Second {
        let child = Command::new("cmd").args(["/c", "exit"]).creation_flags(CREATE_NO_WINDOW).spawn().unwrap();
        let mut s = Second::new(child, sync_channel(1).0, channel().1);
        s.always = true;
        s
    }

    fn live(s: &mut Second, committed: Value, pending: Value) -> Value {
        let mut u = json!({"committed":committed,"pending":pending,"translation":null});
        s.filter(&mut u);
        u
    }

    fn heard(text: &str, a: f64, b: f64) -> Value { json!({"span":[a * 16000., b * 16000.],"text":text}) }

    #[test]
    fn a_language_it_does_not_know_stays_as_it_was_heard() {
        let mut s = second();
        s.always = false;
        live(&mut s, json!([["Många", 0., 0.4], ["bakverk", 0.5, 0.9], ["har", 1., 1.4], ["också", 1.5, 1.9], ["och", 2., 2.4], ["är", 2.5, 2.9]]), json!([]));
        assert!(s.answer(&heard("Mange bakwerk har ook zo en er", 0., 3.), 3.5).is_none());
        live(&mut s, json!([["Das", 10., 10.2], ["ist", 10.3, 10.5], ["nicht", 10.6, 10.8], ["der", 10.9, 11.], ["Weg", 11.1, 11.3], ["und", 11.4, 11.6], ["ich", 11.7, 11.9]]), json!([]));
        assert!(s.answer(&heard("Das ist nicht der Weg, und ich", 10., 12.), 12.5).is_some());
    }

    #[test]
    fn pauses_end_utterances() {
        assert_eq!(cut([(10, 0.), (30, 0.9), (20, 0.)]), [(10 * FRAME, 40 * FRAME)]);
        assert_eq!(cut([(30, 0.9), (10, 0.), (30, 0.9), (20, 0.)]), [(0, 70 * FRAME)], "a short gap does not cut");
        assert!(cut([(1, 0.9), (40, 0.)]).is_empty(), "a click is not speech");
        assert!(cut([(100, 0.2)]).is_empty(), "the lower limit only continues speech");
    }

    #[test]
    fn endless_speech_is_cut() {
        let long = LONG_S as usize * SAMPLE_RATE / FRAME + 10;
        assert_eq!(cut([(long, 0.9), (8, 0.), (30, 0.9), (20, 0.)]).len(), 2, "a shorter pause is enough after a while");
        assert_eq!(cut([(2 * LONGEST_S as usize * SAMPLE_RATE / FRAME + 10, 0.9)]).len(), 2);
    }

    #[test]
    fn an_utterance_is_replaced_and_its_late_words_are_hidden() {
        let mut s = second();
        live(&mut s, json!([["alt", 0.2, 0.5], ["gruß", 2., 2.4], ["man", 2.5, 2.8]]), json!([["Gast", 2.9, 3.2], ["und", 4., 4.2]]));
        let u = s.answer(&heard("Begrüßt man Gäste", 2., 3.2), 3.9).unwrap();
        assert_eq!(u["revision"]["span"], json!([1.75, 3.45]));
        assert_eq!(u["revision"]["words"].as_array().unwrap().len(), 3);
        assert_eq!(u["pending"], json!([["und", 4., 4.2]]), "the replaced word no longer waits");
        let u = live(&mut s, json!([["Gast.", 2.9, 3.2], ["und", 4., 4.2]]), json!([]));
        assert_eq!(u["committed"], json!([["und", 4., 4.2]]));
    }

    #[test]
    fn the_corrected_sentence_is_translated() {
        let mut s = second();
        live(&mut s, json!([["Ja.", 1., 1.2], ["Gast", 1.5, 1.9]]), json!([]));
        assert_eq!(s.answer(&heard("Ja. Gäste kommen", 1., 2.), 2.7).unwrap()["translation"], "Ja. Gäste kommen");
        let mut late = json!({"committed":[["Gast", 1.5, 1.9]],"pending":[],"translation":"Gast"});
        s.filter(&mut late);
        assert!(late["translation"].is_null(), "the first version does not come back");
        let mut next = json!({"committed":[["Und", 4., 4.2]],"pending":[],"translation":"Und"});
        s.filter(&mut next);
        assert!(next["translation"].is_null(), "one new word does not push the sentence away");
        let mut long = json!({"committed":[["dann", 4.3, 4.5], ["geht", 4.6, 4.8]],"pending":[],"translation":"Gast Und dann geht"});
        s.filter(&mut long);
        assert_eq!(long["translation"], "Und dann geht", "a corrected word does not come back in a longer phrase");
        assert_eq!(last_phrase("Das ist alles. Und jetzt gehen wir"), "Und jetzt gehen wir");
        assert_eq!(last_phrase("Das ist alles. Und jetzt"), "Das ist alles. Und jetzt");
        assert!(s.answer(&heard("Oh.", 6., 6.3), 7.).is_none(), "a short sound only the second model heard");
    }

    #[test]
    fn a_long_sentence_is_corrected_while_it_goes_on() {
        let mut s = second();
        let draft = |text: &str, end: f64, kind: &str| json!({"span":[16000., end * 16000.],"text":text,"draft":kind});
        live(&mut s, json!([["der", 1., 1.2], ["gruse", 1.3, 1.6], ["Mann", 1.7, 2.], ["get", 2.1, 2.3]]), json!([["heu", 2.4, 2.6]]));
        assert!(s.answer(&draft("Der große Mann geht", 2.5, "speaking"), 2.6).is_none(), "one draft alone is not believed");
        let u = s.answer(&draft("Der große Mann geht heute", 3., "speaking"), 3.1).unwrap();
        assert_eq!(u["revision"]["span"], json!([0.75, 2.]), "up to the last word both models heard");
        assert_eq!(u["revision"]["words"].as_array().unwrap().iter().map(|w| w[0].as_str().unwrap()).collect::<Vec<_>>(), ["Der", "große", "Mann"]);
        assert_eq!(u["pending"], json!([["heu", 2.4, 2.6]]));
        live(&mut s, json!([["heute", 2.4, 2.8]]), json!([]));
        let u = s.answer(&draft("Der große Mann geht heute.", 2.9, "breath"), 3.2).unwrap();
        assert_eq!(u["revision"]["words"].as_array().unwrap().iter().map(|w| w[0].as_str().unwrap()).collect::<Vec<_>>(), ["geht", "heute."], "only what changes");
        assert_eq!(live(&mut s, json!([["wieder", 3.1, 3.4]]), json!([]))["committed"][0][0], "wieder", "a word after the breath is not hidden");
        let u = s.answer(&json!({"span":[16000., 56000.],"text":"Der große Mann geht heute wieder."}), 4.1).unwrap();
        assert_eq!(u["revision"]["words"].as_array().unwrap().len(), 2, "heute loses its full stop");
        assert_eq!(live(&mut s, json!([["wider", 3.2, 3.4]]), json!([]))["committed"], json!([]));
        assert_eq!((&s.report["applied"], s.draft.is_none()), (&json!(1), true));
    }

    #[test]
    fn a_sentence_the_live_model_misses_appears_while_it_goes_on() {
        let mut s = second();
        let draft = |text: &str, end: f64| json!({"span":[16000., end * 16000.],"text":text,"draft":"speaking"});
        assert!(s.answer(&draft("Il est", 2.5), 2.6).is_none());
        assert!(s.answer(&draft("Il est déjà", 3.5), 3.6).is_some());
        let u = s.answer(&draft("Il est déjà tard", 4.5), 4.6).unwrap();
        assert_eq!(u["revision"]["words"][0][0], "déjà");
        assert!(s.answer(&draft("It was", 5.5), 5.6).is_none(), "something else entirely");
        assert!(s.answer(&heard("Il est déjà tard.", 1., 5.), 5.6).is_some());
        assert!(s.draft.is_none());
    }

    #[test]
    fn a_missed_sentence_is_added_and_nonsense_is_not() {
        let mut s = second();
        assert!(s.answer(&heard("Il est tard.", 1., 2.), 2.7).is_some());
        live(&mut s, json!([["Привет", 5., 5.4], ["мир", 5.5, 5.8]]), json!([]));
        assert!(s.answer(&heard("Preview mir", 5., 5.8), 6.5).is_none(), "another script: the live words stay");
        assert!(s.answer(&heard("zu spät", 7., 8.), 13.).is_none());
        assert!(s.answer(&heard("", 7., 8.), 8.5).is_none());
        assert_eq!((&s.report["applied"], &s.report["kept"], &s.report["late"]), (&json!(1), &json!(1), &json!(1)));
    }

    #[test]
    fn another_live_model_leaves_corrected_words_alone() {
        let mut s = second();
        s.finish(0., 2.);
        let mut u = json!({"revision":{"span":[1., 4.],"words":[["alt", 1., 1.4], ["neu", 2.5, 2.9]]},"committed":[],"pending":[]});
        s.rewritten(&mut u);
        assert_eq!(u["revision"], json!({"span":[2., 4.],"words":[["neu", 2.5, 2.9]]}));
        assert_eq!(s.recent.len(), 1);
    }

    #[test]
    fn the_language_spoken_before_helps_with_short_sentences() {
        assert_eq!(language_of("Das ist nicht der Weg, und ich weiß es."), Some("de"));
        assert_eq!(language_of("Je ne sais pas, les autres et vous non plus."), Some("fr"));
        assert_eq!(language_of("Okay, super!"), None);
        let mut s = second();
        let answer = |a: f64, text: &str, told: &str| json!({"span":[a * 16000., (a + 2.) * 16000.],"text":text,"told":told});
        live(&mut s, json!([["etwa", 1.1, 1.4], ["zweitausend", 1.5, 2.], ["Meilen", 2.1, 2.4], ["zurück", 2.5, 2.9]]), json!([]));
        let u = s.answer(&answer(1., "It was 2000 miles in Suruk.", "Etwa 2000 Meilen zurück."), 3.5).unwrap();
        assert_eq!(u["revision"]["words"][0][0], "Etwa");
        live(&mut s, json!([["Thank", 5.1, 5.4], ["you", 5.5, 5.8]]), json!([]));
        let u = s.answer(&answer(5., "Thank you.", "Danke."), 7.5).unwrap();
        assert_eq!(u["revision"]["words"], json!([["you.", 5.5, 5.8]]), "a real change of language stays, only the full stop is new");
        assert_eq!(s.report["language"], 1);
    }

    #[test]
    fn the_alphabet_of_the_speech_around_decides() {
        let mut s = second();
        assert!(s.answer(&heard("うん。", 0., 0.7), 1.).is_none(), "nothing was said yet");
        live(&mut s, json!([["also", 1.5, 1.9], ["gut", 2., 2.4]]), json!([]));
        let u = s.answer(&heard("うん also gut", 1., 2.5), 3.).unwrap();
        assert_eq!(u["revision"]["words"], json!([["gut", 2., 2.4]]), "the hum is gone");
        assert!(s.answer(&heard("うん?", 4., 5.), 5.5).is_none(), "nobody else heard it");
        assert!(s.answer(&heard("今日はとても暑いですね", 6., 9.), 9.5).is_some(), "a whole sentence in Japanese is believed");
        live(&mut s, json!([["と", 11., 11.1], ["て", 11.1, 11.3], ["も", 11.3, 11.5]]), json!([]));
        assert_eq!(s.answer(&heard("とても iPhone", 11., 12.), 12.5).unwrap()["revision"]["words"][0][0], "iPhone");
    }

    #[test]
    fn a_language_without_spaces_is_corrected_by_character() {
        let mut s = second();
        live(&mut s, json!([["今", 1., 1.2], ["日", 1.2, 1.4], ["わ", 1.4, 1.6]]), json!([["暑", 1.7, 1.9], ["い", 1.9, 2.1]]));
        let u = s.answer(&heard("今日は暑い。", 1., 2.1), 2.8).unwrap();
        assert_eq!(u["revision"]["words"][0], json!(["は", 1.4, 1.7]), "only what changes");
        assert_eq!(live(&mut s, json!([["暑", 1.7, 1.9], ["い", 1.9, 2.1]]), json!([]))["committed"], json!([]), "it does not come twice");
    }

    #[test]
    fn a_sentence_in_the_wrong_letters_is_replaced() {
        let mut s = second();
        live(&mut s, json!([["Айна", 1., 1.4], ["автобомби", 1.5, 2.], ["детонира", 2.1, 2.9]]), json!([]));
        assert!(s.answer(&heard("Pomimo sorevnovanij", 1., 3.), 3.5).is_none(), "real Russian: the live words stay");
        assert!(s.answer(&heard("Pomimo seremowań w sredu i na czempionatach w dwóch", 1., 3.), 3.5).is_none(), "nor is this Polish");
        let u = s.answer(&heard("Eine Bombe ist vor der Tür, nicht hier.", 1., 3.), 3.5).unwrap();
        assert_eq!(u["revision"]["words"].as_array().unwrap().len(), 8);
        let hidden = |s: &mut Second, a: f64| s.filter(&mut json!({"committed":[],"pending":[],"held":[["हाँ", a, a + 0.3]],"translation":null}));
        hidden(&mut s, 5.);
        assert!(s.answer(&heard("Komm!", 5., 5.4), 6.).is_some(), "a hidden word was a sound: the short answer is real");
        hidden(&mut s, 8.);
        let draft = |text: &str, end: f64| json!({"span":[8. * 16000., end * 16000.],"text":text,"draft":"speaking"});
        assert!(s.answer(&draft("Wir gehen", 9.5), 9.6).is_none());
        assert!(s.answer(&draft("Wir gehen jetzt", 10.5), 10.6).is_some(), "it does not wait for the live model");
    }

    #[test]
    fn new_words_get_times_around_the_known_ones() {
        let w = timed("ab abcde", &[], 1., 2.8);
        assert_eq!((w[0].1, w[1].2), (1., 2.8));
        assert!((w[0].2 - 1.6).abs() < 1e-9);
        let old = [("gruß".to_owned(), 1., 1.4), ("man".to_owned(), 1.5, 1.8), ("und".to_owned(), 3., 3.2)];
        let w = timed("Begrüßt man Gäste und", &old, 1., 3.4);
        assert_eq!(w.iter().map(|w| w.0.as_str()).collect::<Vec<_>>(), ["Begrüßt", "man", "Gäste", "und"]);
        assert_eq!(((w[0].1, w[0].2), (w[1].1, w[1].2), (w[2].1, w[2].2), (w[3].1, w[3].2)), ((1., 1.5), (1.5, 1.8), (1.8, 3.), (3., 3.2)));
    }
}
