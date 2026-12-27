use serde_json::{Value, json};

/// Longest text sent to the translator at once.
pub const PHRASE_WORDS: usize = 24;
/// An unfinished sentence is sent again after this many new words.
pub const PREVIEW_WORDS: usize = 5;

// Adapted from parakeet-rs 0.5.0 src/timestamps.rs format_sentence and
// sentences_from_text (MIT, see ../../live/PARAKEET-RS-LICENSE). Append incrementally.
fn append(sentence: &mut String, word: &str) -> bool {
    let standalone = word.len() == 1
        && word
            .chars()
            .all(|c| matches!(c, '.' | ',' | '!' | '?' | ';' | ':' | ')'));
    if !sentence.is_empty() && !standalone {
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
            push(&mut committed, text, w, offset);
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
                    push(&mut committed, text, w, offset);
                    continue;
                }
            }
            push(&mut pending, text, w, offset);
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

fn push(out: &mut Vec<Value>, text: &str, w: &Value, offset: f64) {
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
    out.extend(clean.split_whitespace().map(|t| json!([t, start, end])));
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
