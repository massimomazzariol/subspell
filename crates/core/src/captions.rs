use serde_json::{Value, json};

/// Longest text sent to the translator at once.
pub const PHRASE_WORDS: usize = 24;
/// An unfinished sentence is sent again after this many new words.
pub const PREVIEW_WORDS: usize = 5;

/// Japanese and Chinese have no spaces. There each character counts as a word, so that it has its own time, can be
/// corrected alone and a line can end after it. The same letters in the window: SPACELESS in captions.py.
fn spaceless(c: char) -> bool { matches!(u32::from(c), 0x3000..=0x30ff | 0x3400..=0x9fff | 0xf900..=0xfaff | 0xff00..=0xffef) }
/// These never stand first in a line or last.
const WITH_BEFORE: &str = "ーゝゞヽヾ々ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ";
const WITH_NEXT: &str = "「『（【〈《〔［｛";
/// The newest characters of an open word wait, as the newest word does elsewhere.
const OPEN: usize = 3;
/// Nobody speaks slower than this for one character: what is longer was a pause.
const CHARACTER_S: f64 = 0.4;

pub fn split(text: &str) -> Vec<&str> {
    let mut out = Vec::new();
    for word in text.split_whitespace() {
        let (mut from, mut before) = (0, None::<char>);
        for (i, c) in word.char_indices() {
            if let Some(b) = before {
                let cut = c.is_alphanumeric() && !WITH_BEFORE.contains(c) || WITH_NEXT.contains(c);
                if cut && (spaceless(b) || spaceless(c)) && !WITH_NEXT.contains(b) {
                    out.push(&word[from..i]);
                    from = i;
                }
            }
            before = Some(c);
        }
        out.push(&word[from..]);
    }
    out
}

/// Puts words together, with spaces only where the language has them.
pub fn join<'a>(words: impl IntoIterator<Item = &'a str>) -> String {
    let mut out = String::new();
    for w in words {
        if !out.is_empty() && !out.ends_with(spaceless) && !w.starts_with(spaceless) { out.push(' '); }
        out.push_str(w);
    }
    out
}

// Adapted from parakeet-rs 0.5.0 src/timestamps.rs format_sentence and
// sentences_from_text (MIT, see ../../live/PARAKEET-RS-LICENSE). Append incrementally.
fn append(sentence: &mut String, word: &str) -> bool {
    let standalone = word.len() == 1
        && word
            .chars()
            .all(|c| matches!(c, '.' | ',' | '!' | '?' | ';' | ':' | ')'));
    if !sentence.is_empty() && !standalone && !sentence.ends_with(spaceless) && !word.starts_with(spaceless) {
        sentence.push(' ');
    }
    sentence.push_str(word);
    sentence
        .trim_end_matches(['"', '\'', ')', '”', '’', '」', '』', '）'])
        .ends_with(['.', '?', '!', '。', '？', '！'])
}

#[derive(Default)]
pub struct Captions {
    emitted: Option<(f64, String)>,
    pending: Vec<Value>,
    phrase: String,
    count: usize,
    open: Open,
}

/// A word without spaces that still grows: a whole sentence in Japanese.
#[derive(Default)]
struct Open {
    start: Option<f64>,
    /// How many characters it had, and when they ended.
    grown: Vec<(usize, f64)>,
    committed: usize,
}

impl Open {
    fn see(&mut self, start: Option<f64>, count: usize, end: f64) {
        if self.start != start { *self = Self { start, ..Self::default() }; }
        if self.grown.last().is_none_or(|g| g.0 < count) { self.grown.push((count, end)); }
    }

    /// When the character was spoken.
    fn time(&self, i: usize) -> (f64, f64) {
        let at = self.grown.iter().position(|g| g.0 > i).unwrap_or(self.grown.len() - 1);
        let (count, end) = self.grown[at];
        let (before, from) = if at > 0 { self.grown[at - 1] } else { (0, self.start.unwrap_or(end)) };
        let new = (count - before) as f64;
        let from = from.max(end - CHARACTER_S * new).min(end);
        let one = (end - from) / new;
        let begin = from + one * (i - before) as f64;
        (begin, begin + one)
    }
}

fn key(start: f64, text: &str) -> (f64, String) {
    let stem = text.trim_end_matches(['.', ',', '!', '?', '…', ';', ':']);
    (start, if stem.is_empty() { text } else { stem }.to_owned())
}

impl Captions {
    pub fn update(&mut self, result: &Value, offset: f64, finalizing: bool) -> Option<Value> {
        let mut committed = Vec::new();
        let mut pending = Vec::new();
        let eou = result["events"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|e| e["type"] == "eou")
            .filter_map(|e| e["t"].as_f64())
            .fold(-1., f64::max);
        for w in result["words"].as_array().into_iter().flatten() {
            let text = w["w"].as_str().unwrap_or_default();
            let start = w["start"].as_f64().unwrap_or_default();
            // The first drain after EOU can repeat the last open word with punctuation.
            if self.emitted.take().is_some_and(|k| k == key(start, text)) {
                continue;
            }
            push(&mut committed, None, text, w, offset, &mut self.open);
        }
        for (i, p) in result["pending"]
            .as_array()
            .into_iter()
            .flatten()
            .enumerate()
        {
            let w = &result["pending_meta"]["words"][i];
            let text = p.as_str().unwrap_or_default();
            if let Some(start) = w["start"].as_f64() {
                if self
                    .emitted
                    .as_ref()
                    .is_some_and(|k| *k == key(start, text))
                {
                    continue;
                }
                if w["end"].as_f64().is_some_and(|end| end <= eou) {
                    self.emitted = Some(key(start, text));
                    push(&mut committed, None, text, w, offset, &mut self.open);
                    continue;
                }
            }
            push(&mut committed, Some(&mut pending), text, w, offset, &mut self.open);
        }
        let mut finished = Vec::new();
        let mut preview = false;
        for word in &committed {
            self.count += 1;
            if append(&mut self.phrase, word[0].as_str().unwrap()) || self.count >= PHRASE_WORDS {
                finished.push(std::mem::take(&mut self.phrase));
                self.count = 0;
                preview = false;
            } else if self.count.is_multiple_of(PREVIEW_WORDS) {
                preview = true;
            }
        }
        if finalizing || result["eou"].as_i64().unwrap_or_default() > 0 {
            if !self.phrase.is_empty() {
                finished.push(std::mem::take(&mut self.phrase));
                self.count = 0;
            }
            if finalizing {
                self.emitted = None;
                self.open = Open::default();
            }
        }
        // NeMo can finalize several sentences in a single result.
        let translation = if finished.is_empty() {
            preview.then(|| self.phrase.clone())
        } else {
            Some(finished.join(" "))
        };
        if committed.is_empty() && self.pending == pending && translation.is_none() {
            return None;
        }
        self.pending = pending;
        Some(json!({"committed": committed, "pending": self.pending, "translation":translation}))
    }
}

/// Adds a word to the committed ones, or to `pending` while it is open.
fn push(out: &mut Vec<Value>, pending: Option<&mut Vec<Value>>, text: &str, w: &Value, offset: f64, open: &mut Open) {
    let start = w["start"].as_f64().map(|t| t + offset);
    let end = w["end"].as_f64().map(|t| t + offset);
    let mut tag = false;
    let clean: String = text
        .chars()
        .filter(|c| match c {
            '<' => {
                tag = true;
                false
            }
            '>' if tag => {
                tag = false;
                false
            }
            _ => !tag,
        })
        .collect();
    let words = split(&clean);
    let (Some(_), Some(until), true) = (start, w["end"].as_f64(), clean.contains(spaceless)) else {
        return pending.unwrap_or(out).extend(words.iter().map(|t| json!([t, start, end])));
    };
    open.see(w["start"].as_f64(), words.len(), until);
    let all: Vec<Value> = words.iter().enumerate().map(|(i, t)| {
        let (a, b) = open.time(i);
        json!([t, a + offset, b + offset])
    }).collect();
    let sure = if pending.is_some() { all.len().saturating_sub(OPEN) } else { all.len() }.max(open.committed);
    out.extend(all.iter().take(sure).skip(open.committed).cloned());
    open.committed = sure;
    if let Some(pending) = pending { pending.extend(all.into_iter().skip(sure)); }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn distinct_punctuation_tokens_do_not_collapse() {
        assert_ne!(key(0., "?"), key(0., "!"));
    }

    #[test]
    fn commits_once_across_drain() {
        let mut c = Captions::default();
        let open = json!({"pending":["Hallo"],"pending_meta":{"words":[{"start":0.1,"end":0.3}]}});
        assert!(c.update(&open, 1., false).is_some());
        assert!(c.update(&open, 1., false).is_none());
        let mut eou = open;
        eou["events"] = json!([{"type":"eou","t":0.4}]);
        let v = c.update(&eou, 1., false).unwrap();
        assert_eq!(v["committed"][0], json!(["Hallo", 1.1, 1.3]));
        let drain = json!({"words":[{"w":"Hallo.","start":0.1,"end":0.3}]});
        let v = c.update(&drain, 1., true).unwrap();
        assert_eq!(v["committed"], json!([]));
        assert_eq!(v["translation"], "Hallo");
    }

    #[test]
    fn languages_without_spaces_come_by_character() {
        assert_eq!(split("Das ist gut."), ["Das", "ist", "gut."]);
        assert_eq!(split("「東京」はiPhone、3台。"), ["「東", "京」", "は", "iPhone、", "3", "台。"]);
        assert_eq!(split("コーヒーとちょっと"), ["コー", "ヒー", "と", "ちょっ", "と"]);
        assert_eq!(split("한국어 좋아요"), ["한국어", "좋아요"]);
        assert_eq!(join(split("「東京」はiPhone、3台。 Das ist")), "「東京」はiPhone、3台。Das ist");
        let mut c = Captions::default();
        let open = |text: &str, end: f64| json!({"pending":[text],"pending_meta":{"words":[{"start":1.,"end":end}]}});
        assert_eq!(c.update(&open("今日", 1.4), 0., false).unwrap()["committed"], json!([]));
        let v = c.update(&open("今日はとても", 2.), 0., false).unwrap();
        assert_eq!(v["committed"].as_array().unwrap().iter().map(|w| w[0].as_str().unwrap()).collect::<String>(), "今日は");
        assert_eq!(v["pending"].as_array().unwrap().len(), 3);
        let v = c.update(&open("今日はとても暑", 9.), 0., false).unwrap();
        assert_eq!(v["pending"][2], json!(["暑", 8.6, 9.]), "the pause before it is not part of the character");
        let v = c.update(&json!({"words":[{"w":"今日はとても暑い。<ja-JP>","start":1.,"end":9.2}]}), 0., true).unwrap();
        assert_eq!(v["committed"].as_array().unwrap().iter().map(|w| w[0].as_str().unwrap()).collect::<String>(), "ても暑い。", "nothing twice");
    }

    #[test]
    fn keeps_all_sentences_in_final_result() {
        let mut c = Captions::default();
        let result = json!({"words":[{"w":"Heute."},{"w":"Morgen"}],"eou":1});
        let v = c.update(&result, 0., false).unwrap();
        assert_eq!(v["translation"], "Heute. Morgen");
    }

    #[test]
    fn formats_decimal_and_closing_quote() {
        let mut text = String::new();
        for word in ["Preis", ":", "3.5"] {
            assert!(!append(&mut text, word));
        }
        assert!(append(&mut text, "Euro.”"));
        assert_eq!(text, "Preis: 3.5 Euro.”");
    }
}
