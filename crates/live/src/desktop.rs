use crate::{alphabet, audio::QUEUE_BLOCKS, capture, leveler::Leveler, load::{Load, Part}, second::{Second, Work}, tiny::Tiny};
use ls_core::{BLOCK, Result, SAMPLE_RATE, captions::Captions};
use ls_inference::{Model, diar::Diarizer, nemo::Nemo};
use serde_json::{Value, json};
use std::{
    io::{self, Read, Write},
    path::Path,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc::{RecvTimeoutError, sync_channel},
    },
    thread,
    time::{Duration, Instant},
};

/// Device name of the test source: `file:<speed>:<raw f32 file>`. No Windows device name holds a colon first.
const TEST_SOURCE: &str = "file:";
/// Voice model, beside the live model: DIAR in desktop/engine.py.
const DIARIZER: &str = "nemotron-3-diarization-q8_0.gguf";
/// Longest wait for sound: only recording, right after sound (devices may be a little late), in a pause, and when all is over.
const WAIT_PCM_MS: u64 = 200;
const WAIT_LATE_MS: u64 = 120;
const WAIT_PAUSE_MS: u64 = 40;
const WAIT_IDLE_MS: u64 = 500;
/// Silence the live model hears first: it prepares the graphics card, then it is timed.
const WARM_BLOCKS: usize = 10;
const TIMED_BLOCKS: usize = 50;
/// A live model that alone needs more than this share of the time is on a slow card: no drafts, and voices in longer steps.
const SLOW_SHARE: f64 = 0.25;
/// Steps of the voice model: PARAKEET_DIAR_LATENCY_ULTRA_LOW (0.32 s) and _LOW (1.04 s, a third of the work).
const VOICES_FAST: i32 = 3;
const VOICES_SLOW: i32 = 1;
const VOICES_SLOW_LATER_S: f64 = 1.04 - 0.32;
/// A pause of 1.6 s ends the text.
const PAUSE_SAMPLES: usize = SAMPLE_RATE * 8 / 5;

// Two little-endian lengths, UTF-8 event, optional f32le for speaker attribution.
/// The capture follows the Windows volume on some outputs: every model gets a leveled copy.
fn raised<'a>(leveler: &mut Leveler, copy: &'a mut [f32; BLOCK], pcm: &[f32]) -> &'a [f32] {
    let copy = &mut copy[..pcm.len()];
    copy.copy_from_slice(pcm);
    leveler.process(copy);
    copy
}

fn send(event: &Value, pcm: &[f32]) -> Result<()> {
    let json = serde_json::to_vec(event)?;
    let mut out = io::stdout().lock();
    out.write_all(&u32::try_from(json.len())?.to_le_bytes())?;
    out.write_all(&u32::try_from(pcm.len())?.to_le_bytes())?;
    out.write_all(&json)?;
    if !pcm.is_empty() {
        let mut bytes = [0; BLOCK * 4];
        for (dst, sample) in bytes.chunks_exact_mut(4).zip(pcm) {
            dst.copy_from_slice(&sample.to_le_bytes());
        }
        out.write_all(&bytes[..pcm.len() * 4])?;
    }
    out.flush()?;
    Ok(())
}

pub fn run() -> Result<()> {
    let args: Vec<_> = std::env::args().skip(2).collect();
    let [backend, dll, path, language, device, speakers] = args.as_slice() else {
        return Err("expected backend DLL model language device speakers".into());
    };
    let (dll, path) = (Path::new(dll), Path::new(path));
    let mut model = None;
    let mut nemo = None;
    let mut share = 0.;
    let test = device.strip_prefix(TEST_SOURCE).and_then(|n| n.split_once(':'));
    // SAFETY: the desktop verifies the local pinned DLL and model before launch.
    match backend.as_str() {
        "Vulkan" => {
            let mut m = unsafe { Model::open_trusted(dll, path)? };
            {
                let mut warm = m.start(language)?;
                for _ in 0..WARM_BLOCKS {
                    warm.feed(&[0.; BLOCK])?;
                }
                let begin = Instant::now();
                for _ in 0..TIMED_BLOCKS {
                    warm.feed(&[0.; BLOCK])?;
                }
                // A test at four times the speed has a quarter of the time.
                let speed: f64 = test.and_then(|t| t.0.parse().ok()).unwrap_or(1.);
                share = begin.elapsed().as_secs_f64() * speed * SAMPLE_RATE as f64 / (TIMED_BLOCKS * BLOCK) as f64;
                warm.finalize()?;
            }
            model = Some(m);
        }
        "NeMo" => nemo = Some(unsafe { Nemo::open(dll, path, language)? }),
        "PCM" => (),
        _ => return Err("unknown backend".into()),
    }
    let slow = share > SLOW_SHARE;
    let mut diar = if backend == "Vulkan" && speakers == "native" {
        let weights = path.with_file_name(DIARIZER);
        // SAFETY: the desktop verified both ASR and diarization assets.
        Some(unsafe { Diarizer::open(dll, &weights, if slow { VOICES_SLOW } else { VOICES_FAST })? })
    } else {
        None
    };
    // Optional: the captions work without it, so a missing or broken second model never stops them.
    let mut second = match ["LS_SECOND_DLL", "LS_SECOND_MODEL", "LS_SECOND_VOICE"].map(std::env::var) {
        [Ok(dll), Ok(asr), Ok(vad)] if backend == "Vulkan" => Second::open(&dll, &asr, &vad, language)
            .inspect_err(|e| ls_core::warn(format_args!("WARNING: second pass off: {e}"))).ok(),
        _ => None,
    };
    // Optional too, and on the processor.
    let mut tiny = match std::env::var("LS_TINY_MODELS") {
        Ok(folder) if backend == "Vulkan" => Tiny::open(&folder, language)
            .inspect_err(|e| ls_core::warn(format_args!("WARNING: TinyASR off: {e}"))).ok().flatten(),
        _ => None,
    };
    let mut parts = Vec::new();
    if second.is_some() { parts.push(Part::Drafts); }
    if diar.is_some() { parts.push(Part::Voices); }
    if second.is_some() { parts.push(Part::Correction); }
    let mut load = Load::new(parts, slow);
    let mut told = None;
    let stopping = Arc::new(AtomicBool::new(false));
    let stop = stopping.clone();
    thread::spawn(move || {
        let _ = io::stdin().read(&mut [0]);
        stop.store(true, Ordering::Release);
    });
    let (tx, rx) = sync_channel(QUEUE_BLOCKS);
    let name = device.clone();
    let worker = thread::spawn(move || {
        let stop = || stopping.load(Ordering::Acquire);
        let ready = |endpoint| send(&json!({"ready":endpoint}), &[]);
        match name.strip_prefix(TEST_SOURCE).and_then(|n| n.split_once(':')) {
            Some((speed, file)) => match speed.parse() {
                Ok(speed) => capture::replay(file, speed, tx, stop, ready),
                Err(e) => Err(format!("test source speed: {e}").into()),
            },
            None => capture::follow_device(&tx, &name, stop, ready),
        }
        .map_err(|e| e.to_string())
    });
    let mut captions = Captions::default();
    let mut letters = alphabet::Filter::default();
    let mut leveler = Leveler::default();
    let mut offset = 0.;
    let mut samples = 0usize;
    let mut idle = 0;
    let mut active = false;
    let mut previous = Value::Null;
    let mut batch = Vec::with_capacity(8);
    let mut synthetic = 0usize;
    let mut ipc = Duration::ZERO;
    'streams: loop {
        let mut stream = model.as_mut().map(|m| m.start(language)).transpose()?;
        loop {
            let now = samples as f64 / SAMPLE_RATE as f64;
            let mut written = tiny.as_mut().map(|t| t.updates(now)).unwrap_or_default();
            if !written.is_empty() {
                if let Some(s) = &mut second { written.iter_mut().for_each(|u| { s.rewritten(u); s.filter(u); }); }
                send(&json!({"updates":written,"samples":samples,"batch":[],"segments":null}), &[])?;
            }
            let again = second.as_mut().map(|s| s.updates(now)).unwrap_or_default();
            again.iter().for_each(|u| letters.learn(u));
            if !again.is_empty() {
                send(&json!({"updates":again,"samples":samples,"batch":[],"segments":null}), &[])?;
            }
            // Null once it stopped, false while it loads.
            let ready = second.as_ref().filter(|s| s.report["off"].is_null()).map(Second::ready);
            let news = (ready, load.given_up().len(), tiny.as_ref().map(|t| (t.working(), t.rests())));
            if told != Some(news) {
                told = Some(news);
                let given_up: Vec<_> = load.given_up().iter().map(|p| p.name()).collect();
                send(&json!({"status":{"correcting":ready,"pid":second.as_ref().map(Second::pid),"given_up":given_up,"tiny":news.2.map(|t| t.0),"tiny_rests":news.2.is_some_and(|t| t.1),
                    "off":second.as_ref().map(|s| &s.report["off"]),
                    "share":share,"voices_later_s":if slow { VOICES_SLOW_LATER_S } else { 0. }}}), &[])?;
            }
            let wait_ms = if backend == "PCM" {
                WAIT_PCM_MS
            } else if active && idle == 0 {
                // Allow device jitter before padding a genuinely stopped endpoint.
                WAIT_LATE_MS
            } else if active {
                WAIT_PAUSE_MS
            } else {
                WAIT_IDLE_MS
            };
            let packet = match rx.recv_timeout(Duration::from_millis(wait_ms)) {
                Ok(p) => Some(p),
                Err(RecvTimeoutError::Disconnected) => break 'streams,
                Err(RecvTimeoutError::Timeout) if backend == "PCM" => {
                    send(&json!({"queue_ms":0}), &[])?;
                    continue;
                }
                Err(RecvTimeoutError::Timeout) if !active => continue,
                Err(RecvTimeoutError::Timeout) => None,
            };
            let queue_ms = packet
                .as_ref()
                .map_or(0., |p| p.arrived.elapsed().as_secs_f64() * 1000.);
            // Loading the second model takes the card for a moment: that says nothing about later.
            if packet.is_some() && second.as_ref().is_none_or(|s| s.ready() || !s.report["off"].is_null()) && load.note(queue_ms, Instant::now()) && !load.has(Part::Voices) {
                diar = None;
            }
            let mut pcm = if let Some(p) = &packet {
                &p.pcm[..p.len]
            } else {
                synthetic += BLOCK;
                &[0.; BLOCK][..]
            };
            if backend == "PCM" {
                send(&json!({"queue_ms":queue_ms}), raised(&mut leveler, &mut [0.; BLOCK], pcm))?;
                continue;
            }
            // Some endpoints keep delivering exact zeroes after playback stops.
            // Never gate quiet speech. Both models advance on the same sample clock.
            if let Some(first) = pcm.iter().position(|&x| x != 0.) {
                if !active && backend == "Vulkan" {
                    pcm = &pcm[first..];
                }
                idle = 0;
            } else {
                if !active {
                    continue;
                }
                idle += pcm.len();
            }
            let started = Instant::now();
            let mut copy = [0.; BLOCK];
            let pcm = raised(&mut leveler, &mut copy, pcm);
            samples += pcm.len();
            active = true;
            let mut updates = Vec::new();
            let results = if let Some(s) = &mut stream {
                vec![s.feed(pcm)?]
            } else {
                nemo.as_mut().unwrap().feed(pcm)?
            };
            if let Some(s) = &mut second {
                s.audio(pcm, if load.has(Part::Drafts) { Work::All } else if load.has(Part::Correction) { Work::NoDrafts } else { Work::Nothing });
            }
            for result in results {
                if let Some(update) = captions.update(&result, offset, false) {
                    updates.push(update);
                }
            }
            if let Some(t) = &mut tiny { t.audio(pcm, samples); }
            if idle >= PAUSE_SAMPLES {
                let tail = if let Some(mut s) = stream.take() {
                    vec![s.finalize()?]
                } else {
                    nemo.as_mut().unwrap().feed(&[])?
                };
                for result in tail {
                    if let Some(update) = captions.update(&result, offset, true) {
                        updates.push(update);
                    }
                }
                if backend == "Vulkan" {
                    offset = samples as f64 / SAMPLE_RATE as f64;
                }
                active = false;
            }
            updates.iter_mut().for_each(|u| letters.apply(u));
            if let Some(t) = &mut tiny { t.live(&mut updates, !active, load.has(Part::Correction) && second.as_ref().is_some_and(Second::ready)); }
            if let Some(s) = &mut second {
                for update in &mut updates {
                    s.rewritten(update);
                    s.filter(update);
                }
            }
            let feed_ms = started.elapsed().as_secs_f64() * 1000.;
            let segments = diar.as_mut().map(|d| d.feed(pcm)).transpose()?;
            let total_ms = started.elapsed().as_secs_f64() * 1000.;
            batch.push([queue_ms, feed_ms, total_ms]);
            let changed = segments.as_ref().is_some_and(|s| {
                s[0].as_array().is_some_and(|v| !v.is_empty()) || s[1] != previous
            });
            // Never delay audio, speaker changes or words. Bound idle frontier updates.
            if changed || !updates.is_empty() || speakers == "1" || batch.len() == 8 || !active {
                let begin = Instant::now();
                if let Some(s) = &segments {
                    previous.clone_from(&s[1]);
                }
                send(
                    &json!({"updates":updates,"samples":samples,"batch":batch,"segments":segments}),
                    if speakers == "1" { pcm } else { &[] },
                )?;
                ipc += begin.elapsed();
                batch.clear();
            }
            if !active {
                continue 'streams;
            }
        }
    }
    let report = worker.join().map_err(|_| "capture panicked")??;
    send(&json!({"capture": report,"batch":batch,"synthetic":synthetic,"gain_db":leveler.gain_db(),
                 "second":second.as_ref().map(|s| &s.report),
                 "tiny_switches":tiny.as_ref().map(|t| t.switches),
                 "share":share,"given_up":load.given_up().iter().map(|p| p.name()).collect::<Vec<_>>(),"ipc_ms":ipc.as_secs_f64()*1000.}), &[])?;
    if let Some(error) = report["error"].as_str() {
        return Err(error.to_owned().into());
    }
    Ok(())
}
