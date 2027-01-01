//! The live model sometimes writes what it hears in the wrong letters: "and if you look" came out in Hindi ones.
//! Words in another alphabet than the speech before wait until they last too long to be a mistake.
//! See docs/EXPERIMENTS.md.
use serde_json::{Value, json};

/// Another alphabet is believed after this much speech in it. Without a second model this is the only check.
const BELIEVED_S: f64 = 2.5;
/// Words further apart than this are separate mistakes, not one stretch of speech.
const GAP_S: f64 = 2.;
/// Names are written in Latin letters everywhere: only this many Latin words in a row end speech in another alphabet.
const LATIN_WORDS: usize = 3;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Alphabet { Latin, Greek, Arabic, Chinese, Korean, Other(u32) }

impl Alphabet {
    pub const CYRILLIC: Self = Self::Other(0x400);
    /// The second model writes these languages, so it can tell them from others. Japanese counts as Chinese.
    pub fn second_knows(self) -> bool { !matches!(self, Self::Other(_)) }
}

/// The first alphabet that is not Latin, else Latin, or nothing without letters.
pub fn alphabet(text: &str) -> Option<Alphabet> {
    let mut found = None;
    for c in text.chars().filter(|c| c.is_alphabetic()) {
        match u32::from(c) {
            0..=0x24f | 0x1e00..=0x1eff => found = Some(Alphabet::Latin),
            0x370..=0x3ff | 0x1f00..=0x1fff => return Some(Alphabet::Greek),
            0x600..=0x77f | 0xfb50..=0xfdff | 0xfe70..=0xfeff => return Some(Alphabet::Arabic),
            0x3000..=0x30ff | 0x3400..=0x9fff | 0xf900..=0xfaff => return Some(Alphabet::Chinese),
            0x1100..=0x11ff | 0xac00..=0xd7af => return Some(Alphabet::Korean),
            0x400..=0x52f => return Some(Alphabet::CYRILLIC),
            other => return Some(Alphabet::Other(other & !0x7f)), // the Indian alphabets have 128 places each
        }
    }
    found
}

pub fn other_alphabet(text: &str) -> bool { alphabet(text).is_some_and(|a| a != Alphabet::Latin) }

#[derive(Default)]
pub struct Filter { current: Option<Alphabet>, held: Vec<Value>, latin: usize }

impl Filter {
    /// Takes doubtful words out of a caption update and lists them under "held" for the second model.
    pub fn apply(&mut self, update: &mut Value) {
        let mut shown = Vec::new();
        for w in update["committed"].as_array().into_iter().flatten() {
            let Some(end) = w[2].as_f64() else { shown.push(w.clone()); continue };
            match alphabet(w[0].as_str().unwrap_or_default()) {
                None if !self.held.is_empty() => self.held.push(w.clone()),
                None => shown.push(w.clone()),
                Some(Alphabet::Latin) => {
                    self.held.clear();
                    self.latin += 1;
                    if self.current.is_none() || self.latin >= LATIN_WORDS { self.current = Some(Alphabet::Latin); }
                    shown.push(w.clone());
                }
                kind if kind == self.current => {
                    self.held.clear();
                    self.latin = 0;
                    shown.push(w.clone());
                }
                kind => {
                    let apart = |h: &Value| w[1].as_f64().unwrap_or(end) - h[2].as_f64().unwrap_or(end) > GAP_S;
                    if self.held.last().is_some_and(apart) || self.held.first().is_some_and(|h| alphabet(h[0].as_str().unwrap_or_default()) != kind) {
                        self.held.clear();
                    }
                    self.held.push(w.clone());
                    if end - self.held[0][1].as_f64().unwrap_or(end) >= BELIEVED_S {
                        (self.current, self.latin) = (kind, 0);
                        shown.append(&mut self.held);
                    }
                }
            }
        }
        update["committed"] = json!(shown);
        let doubtful = |v: &Value| v[2].is_number() && v[0].as_str().is_some_and(|t| other_alphabet(t) && alphabet(t) != self.current);
        let mut held = self.held.clone();
        if let Some(words) = update["pending"].as_array_mut() {
            held.extend(words.iter().filter(|w| doubtful(w)).cloned());
            words.retain(|w| !doubtful(w));
        }
        update["held"] = json!(held);
        if update["translation"].as_str().is_some_and(|t| other_alphabet(t) && alphabet(t) != self.current) { update["translation"] = Value::Null; }
    }

    /// The second model corrected something: what it wrote is the alphabet of the speech.
    pub fn learn(&mut self, update: &Value) {
        let words = update["revision"]["words"].as_array().into_iter().flatten().filter_map(|w| alphabet(w[0].as_str()?));
        // Latin only if nothing else is there: names stand in Latin letters in every language.
        let Some(kind) = words.reduce(|a, b| if a == Alphabet::Latin { b } else { a }) else { return };
        (self.current, self.latin) = (Some(kind), 0);
        self.held.clear();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn say(f: &mut Filter, words: &[(&str, f64)]) -> String {
        let words: Vec<_> = words.iter().map(|(t, a)| json!([t, a, a + 0.4])).collect();
        let mut u = json!({"committed":words,"pending":[],"translation":null});
        f.apply(&mut u);
        u["committed"].as_array().unwrap().iter().map(|w| w[0].as_str().unwrap()).collect::<Vec<_>>().join(" ")
    }

    #[test]
    fn single_words_in_other_letters_are_hidden() {
        let mut f = Filter::default();
        assert_eq!(say(&mut f, &[("Ich", 0.), ("नहीं", 0.5), ("komme", 1.)]), "Ich komme");
        assert_eq!(say(&mut f, &[("नहीं", 10.), ("हाँ", 20.)]), "", "two mistakes are not a sentence");
        let mut u = json!({"committed":[],"pending":[["नहीं", 30., 30.3], ["ja", 30.4, 30.6]],"translation":null});
        f.apply(&mut u);
        assert_eq!((&u["pending"], u["held"][1][0].as_str()), (&json!([["ja", 30.4, 30.6]]), Some("नहीं")));
    }

    #[test]
    fn a_real_change_of_language_comes_through_whole() {
        let mut f = Filter::default();
        say(&mut f, &[("Also", 0.), ("gut", 0.5)]);
        assert_eq!(say(&mut f, &[("Помимо", 2.), ("этого", 3.)]), "");
        assert_eq!(say(&mut f, &[("в", 4.), ("среду", 4.3)]), "Помимо этого в среду");
        assert_eq!(say(&mut f, &[("да", 9.), ("iPhone", 9.5), ("нет", 10.)]), "да iPhone нет");
        assert_eq!(say(&mut f, &[("Und", 12.), ("jetzt", 12.5), ("wieder", 13.), ("да", 13.5)]), "Und jetzt wieder");
    }

    #[test]
    fn the_second_model_decides() {
        let mut f = Filter::default();
        say(&mut f, &[("Помимо", 0.), ("этого", 1.), ("в", 2.3)]);
        f.learn(&json!({"revision":{"words":[["Eine", 0., 1.], ["Bombe", 1., 2.]]}}));
        assert_eq!(say(&mut f, &[("да", 3.)]), "");
        f.learn(&json!({"revision":{"words":[["iPhone", 0., 1.], ["とても", 1., 2.]]}}));
        assert_eq!(say(&mut f, &[("はい", 4.)]), "はい");
    }

    #[test]
    fn alphabets() {
        assert!(!other_alphabet("Größe déjà vu tiếng Việt 5 µm"));
        assert_eq!((alphabet("42?"), alphabet("уdėl")), (None, alphabet("да")));
        assert_ne!(alphabet("नहीं"), alphabet("да"));
    }
}
