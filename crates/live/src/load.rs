//! Keeps the live words in time on a slow graphics card. All models share it, so when the words come late, what
//! helps the reader least is given up first, and comes back when there is room again.
use std::time::{Duration, Instant};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Part { Drafts, Voices, Correction }

impl Part {
    pub fn name(self) -> &'static str {
        match self { Part::Drafts => "drafts", Part::Voices => "voices", Part::Correction => "correction" }
    }
}

/// Sound that waited this long is late.
const LATE_MS: f64 = 600.;
/// Late for this long before anything is given up: one short stall is no reason.
const PATIENCE: Duration = Duration::from_secs(1);
/// After this time a step that did not catch up was not enough.
const SETTLE: Duration = Duration::from_secs(8);
/// In time for this long before the last part is tried again. Doubled each time it did not work.
const CALM: Duration = Duration::from_secs(60);

pub struct Load {
    parts: Vec<Part>,
    given_up: usize,
    /// Given up from the start, because the card is known to be slow: not tried again.
    floor: usize,
    late: Option<Instant>,
    changed: Option<(Instant, f64)>,
    calm: Duration,
}

impl Load {
    /// `parts` are the ones in use, in the order they can be given up.
    pub fn new(parts: Vec<Part>, slow: bool) -> Self {
        let floor = usize::from(slow && parts.first() == Some(&Part::Drafts));
        Self { parts, given_up: floor, floor, late: None, changed: None, calm: CALM }
    }

    pub fn given_up(&self) -> &[Part] { &self.parts[..self.given_up] }
    pub fn has(&self, part: Part) -> bool { self.parts[self.given_up..].contains(&part) }

    /// How long the newest sound waited. True if a part was given up or taken back.
    pub fn note(&mut self, waited_ms: f64, now: Instant) -> bool {
        if waited_ms < LATE_MS {
            self.late = None;
            let since = self.changed.get_or_insert((now, 0.)).0;
            // The voices lost their place in the sound, they come back with the next start.
            if self.given_up > self.floor && self.parts[self.given_up - 1] != Part::Voices && now - since >= self.calm {
                self.given_up -= 1;
                self.calm *= 2;
                self.changed = Some((now, 0.));
                return true;
            }
            return false;
        }
        let late = *self.late.get_or_insert(now);
        let (since, was) = self.changed.unwrap_or((late, 0.));
        let helps = waited_ms < was && now - since < SETTLE;
        if self.given_up == self.parts.len() || now - late < PATIENCE || now - since < PATIENCE || helps { return false; }
        self.given_up += 1;
        self.changed = Some((now, waited_ms));
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const ALL: [Part; 3] = [Part::Drafts, Part::Voices, Part::Correction];

    #[test]
    fn gives_up_one_part_after_the_other_only_while_it_gets_worse() {
        let (start, mut load) = (Instant::now(), Load::new(ALL.to_vec(), false));
        let at = |ms| start + Duration::from_millis(ms);
        assert!(!load.note(900., at(0)) && !load.note(20., at(500)) && !load.note(900., at(600)), "a short stall");
        assert!(load.note(1500., at(1700)));
        assert_eq!(load.given_up(), [Part::Drafts]);
        assert!(!load.note(1400., at(3000)) && !load.note(900., at(5000)), "it catches up");
        assert!(load.note(1600., at(6000)), "worse again");
        assert!(!load.has(Part::Voices) && load.has(Part::Correction));
        assert!(load.note(1500., at(15000)), "too slowly");
        assert!(!load.note(9000., at(30000)), "nothing left");
    }

    #[test]
    fn takes_back_what_there_is_room_for() {
        let (start, mut load) = (Instant::now(), Load::new(vec![Part::Drafts, Part::Correction], false));
        let at = |s| start + Duration::from_secs(s);
        load.note(900., at(0));
        assert!(load.note(900., at(2)));
        assert!(!load.note(10., at(30)) && load.note(10., at(63)) && load.given_up().is_empty());
        load.note(900., at(70));
        assert!(load.note(900., at(72)));
        assert!(!load.note(10., at(140)) && load.note(10., at(200)), "the second try comes later");
        let mut slow = Load::new(ALL.to_vec(), true);
        assert!(!slow.note(10., at(0)) && !slow.note(10., at(900)));
        assert_eq!(slow.given_up(), [Part::Drafts]);
    }
}
