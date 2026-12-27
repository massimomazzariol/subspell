//! Bounded PCM transport, independent of the capture API.
use ls_core::BLOCK;
use std::{sync::mpsc::{SyncSender, TrySendError}, time::Instant};

/// 10 s of audio. A full queue ends the session, so a busy graphics card must not fill it.
pub const QUEUE_BLOCKS: usize = 250;
#[derive(Debug)]
pub struct Packet {
    pub pcm: [f32; BLOCK],
    pub len: usize,
    pub sample_end: u64,
    pub arrived: Instant,
}
#[derive(Debug, PartialEq, Eq)]
pub enum SendFailure { Full, Closed }

pub struct Packetizer {
    pcm: [f32; BLOCK],
    len: usize,
    samples: u64,
}
impl Packetizer {
    pub fn new() -> Self { Self { pcm: [0.; BLOCK], len: 0, samples: 0 } }
    pub fn samples(&self) -> u64 { self.samples }
    pub fn push(&mut self, value: f32, tx: &SyncSender<Packet>) -> Result<(), SendFailure> {
        self.pcm[self.len] = value;
        self.len += 1;
        self.samples += 1;
        if self.len == BLOCK { self.flush(tx)?; }
        Ok(())
    }
    pub fn flush(&mut self, tx: &SyncSender<Packet>) -> Result<(), SendFailure> {
        if self.len == 0 { return Ok(()); }
        let packet = Packet { pcm: self.pcm, len: self.len, sample_end: self.samples, arrived: Instant::now() };
        self.len = 0;
        tx.try_send(packet).map_err(|e| match e {
            TrySendError::Full(_) => SendFailure::Full,
            TrySendError::Disconnected(_) => SendFailure::Closed,
        })
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc::sync_channel;
    #[test]
    fn full_and_partial_order() {
        let (tx, rx) = sync_channel(2);
        let mut p = Packetizer::new();
        for i in 0..BLOCK+7 { p.push(i as f32, &tx).unwrap(); }
        p.flush(&tx).unwrap();
        let a = rx.recv().unwrap(); let b = rx.recv().unwrap();
        assert_eq!((a.len, a.sample_end), (BLOCK, BLOCK as u64));
        assert_eq!((b.len, b.sample_end), (7, (BLOCK+7) as u64));
        assert_eq!(a.pcm[BLOCK-1], (BLOCK-1) as f32);
        assert_eq!(b.pcm[0], BLOCK as f32);
    }
    #[test]
    fn overflow_is_explicit() {
        let (tx, _rx) = sync_channel(1);
        let mut p = Packetizer::new();
        for _ in 0..BLOCK { p.push(0., &tx).unwrap(); }
        for _ in 0..BLOCK-1 { p.push(0., &tx).unwrap(); }
        assert_eq!(p.push(0., &tx), Err(SendFailure::Full));
    }
    #[test]
    fn disconnected_is_explicit() {
        let (tx, rx) = sync_channel(1); drop(rx);
        let mut p = Packetizer::new();
        p.push(1., &tx).unwrap();
        assert_eq!(p.flush(&tx), Err(SendFailure::Closed));
    }
}
