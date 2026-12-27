//! Raises quiet audio before recognition, so a low Windows volume does not cost words. Only the
//! captured copy changes, never what is heard. Good levels pass untouched and digital silence stays silent.
//! Values chosen with tools/bench_level.py ("limit"), see docs/EXPERIMENTS.md.
const FRAME: usize = 320; // 20 ms
const FRAME_S: f64 = 0.02;
const TARGET_DB: f64 = -35.0;
const FLOOR_DB: f64 = -90.0;
const MAX_GAIN_DB: f64 = 60.0;
const ATTACK_S: f64 = 0.3;
const RELEASE_S: f64 = 3.0; // 10 s lost words of quiet dialogue after loud music
const GLIDE: f64 = 0.25;
const CEILING: f64 = 0.5; // raised audio never peaks above this, so a sudden voice cannot clip

#[derive(Default)]
pub struct Leveler { level_db: Option<f64>, gain_db: f64 }
impl Leveler {
    pub fn gain_db(&self) -> f64 { self.gain_db }
    pub fn process(&mut self, pcm: &mut [f32]) {
        for frame in pcm.chunks_mut(FRAME) {
            // A final short frame gets the current gain without updating the estimate.
            if frame.len() == FRAME {
                let mean = frame.iter().map(|&s| (s*s) as f64).sum::<f64>() / FRAME as f64;
                let db = 10.0 * (mean + 1e-12).log10();
                if db > FLOOR_DB {
                    let want = |level: f64| (TARGET_DB-level).clamp(0.0, MAX_GAIN_DB);
                    // The first sound sets the level at once, so the first words are not lost.
                    let before = self.level_db.unwrap_or_else(|| { self.gain_db = want(db); db });
                    let tau = if db > before { ATTACK_S } else { RELEASE_S };
                    let level = before + (db-before)*(1.0-(-FRAME_S/tau).exp());
                    self.level_db = Some(level);
                    self.gain_db += (want(level)-self.gain_db)*GLIDE;
                }
            }
            let peak = frame.iter().fold(0.0_f32, |m, s| m.max(s.abs())) as f64;
            self.gain_db = self.gain_db.min((20.0*(CEILING/(peak+1e-9)).log10()).max(0.0));
            if self.gain_db > 0.0 {
                let g = 10.0_f64.powf(self.gain_db/20.0) as f32;
                for s in frame { *s *= g; }
            }
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn db(x: &[f32]) -> f64 { 10.0*(x.iter().map(|&s| (s*s) as f64).sum::<f64>()/x.len() as f64).log10() }
    #[test] fn silence_stays_silent() {
        let mut l=Leveler::default(); let mut x=[0.0;640]; l.process(&mut x);
        assert_eq!(l.gain_db(),0.0); assert_eq!(x,[0.0;640]);
    }
    #[test] fn first_quiet_block_is_raised_and_silence_holds_the_gain() {
        let mut l=Leveler::default(); let mut x=[0.0003;640]; l.process(&mut x);
        assert!((db(&x)-TARGET_DB).abs()<1.0);
        let g=l.gain_db(); let mut x=[0.0;640]; l.process(&mut x);
        assert_eq!(l.gain_db(),g); assert_eq!(x,[0.0;640]);
    }
    #[test] fn good_level_is_untouched() {
        let mut l=Leveler::default(); let mut x=[0.05;657]; l.process(&mut x);
        assert_eq!(x,[0.05;657]);
    }
    #[test] fn volume_changes_are_followed_without_clipping() {
        let mut l=Leveler::default();
        for _ in 0..50 { l.process(&mut [0.0003;640]); }
        let mut x=[0.2;657]; l.process(&mut x);
        assert!(x.iter().all(|s| s.abs()<=0.501), "a sudden voice stays below the ceiling");
        let mut x=[0.9;640]; l.process(&mut x);
        assert_eq!(x,[0.9;640], "loud audio is not raised");
        for _ in 0..50 { l.process(&mut [0.5;640]); }
        assert!(l.gain_db()<0.1);
        for _ in 0..1000 { l.process(&mut [0.0003;640]); }
        let mut x=[0.0003;640]; l.process(&mut x);
        assert!((db(&x)-TARGET_DB).abs()<2.0);
    }
    #[test] fn block_grouping_independent() {
        let mut a=Leveler::default(); let mut b=Leveler::default();
        let mut x=[0.0015;640]; let mut y=x;
        a.process(&mut x); b.process(&mut y[..320]); b.process(&mut y[320..]);
        assert_eq!(x,y); assert_eq!(a.gain_db(),b.gain_db());
    }
}
