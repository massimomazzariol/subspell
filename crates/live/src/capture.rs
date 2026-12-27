//! Windows WASAPI loopback, one COM apartment on the capture thread.
use crate::{audio::{Packet, Packetizer}, programs};
use ls_core::{Result, SAMPLE_RATE};
use serde_json::{Value, json};
use std::{sync::mpsc::SyncSender, time::{Duration, Instant}};
use wasapi::{AudioClient, DeviceEnumerator, Direction, SampleType, StreamMode, WaveFormat, WasapiError};

/// Long enough to end the last utterance and to receive its second version.
const REPLAY_TAIL_S: usize = 4;
/// How often the Windows default output is compared with the one being captured.
const DEFAULT_CHECK: Duration = Duration::from_secs(1);
/// Longest wait for the next piece of sound before looking whether to stop.
const EVENT_WAIT_MS: u32 = 50;
/// Wait before opening an output again that Windows took away, for example with a screen that went to sleep.
const REOPEN_WAIT: Duration = Duration::from_millis(500);

/// Device name for the sound of all programs on all outputs, taken before the Windows volume and mute.
/// Needs Windows 10 2004. No Windows device name holds a colon last.
const EVERYTHING: &str = "all:";
/// Device name for one program: `app:<file name>`, also before the volume. If it is not open, the capture waits for it.
const PROGRAM: &str = "app:";

struct Com;
impl Drop for Com { fn drop(&mut self) { unsafe { wasapi::deinitialize(); } } }

/// Test source: raw f32 mono 16 kHz audio from a file at real time or faster, then silence. Nothing is played.
pub fn replay(file: &str, speed: f64, tx: SyncSender<Packet>, stopping: impl Fn() -> bool,
    ready: impl FnOnce(String) -> Result<()>) -> Result<Value> {
    let mut pcm = ls_core::read_pcm(std::path::Path::new(file))?;
    pcm.resize(pcm.len() + REPLAY_TAIL_S * SAMPLE_RATE, 0.);
    ready("a test file".into())?;
    let (start, mut sent) = (Instant::now(), 0u64);
    for block in pcm.chunks(ls_core::BLOCK) {
        if stopping() { break; }
        let mut packet = Packet { pcm: [0.; ls_core::BLOCK], len: block.len(), sample_end: 0, arrived: Instant::now() };
        packet.pcm[..block.len()].copy_from_slice(block);
        sent += block.len() as u64;
        let due = Duration::from_secs_f64(sent as f64 / SAMPLE_RATE as f64 / speed);
        std::thread::sleep(due.saturating_sub(start.elapsed()));
        packet.sample_end = sent;
        packet.arrived = Instant::now();
        if tx.send(packet).is_err() { break; }
    }
    Ok(json!({"device_frames_received":sent,"capture_wall_s":start.elapsed().as_secs_f64(),"error":null}))
}

/// Keeps capturing when the default output changes or the output disappears: `open` runs until either happens.
/// An output that never opened, and audio that could not be delivered, still end with an error.
pub fn follow(mut open: impl FnMut() -> Result<Value>, stopping: impl Fn() -> bool, wait: Duration) -> Result<Value> {
    let mut last = None;
    loop {
        match open() {
            Ok(report) if report["moved"] == true => last = Some(report),
            Ok(report) if report["lost"] == true => {
                ls_core::warn(format_args!("WARNING: audio output lost, opening it again: {}", report["error"]));
                last = Some(report);
                std::thread::sleep(wait);
            }
            Err(_) if last.is_some() => std::thread::sleep(wait), // not back yet
            end => return end,
        }
        if stopping() && let Some(mut report) = last {
            report["error"] = Value::Null; // stopped while waiting: a normal end
            return Ok(report);
        }
    }
}

pub fn follow_device(tx: &SyncSender<Packet>, name: &str, stopping: impl Fn() -> bool + Copy,
    ready: impl Fn(String) -> Result<()> + Copy) -> Result<Value> {
    follow(|| capture_device(u64::MAX, tx.clone(), name, stopping, ready), stopping, REOPEN_WAIT)
}

pub fn capture(seconds: u64, tx: SyncSender<Packet>) -> Result<Value> {
    capture_device(seconds, tx, "", || false, |_| Ok(()))
}

pub fn capture_device(seconds: u64, tx: SyncSender<Packet>, name: &str,
    stopping: impl Fn() -> bool, ready: impl Fn(String) -> Result<()>) -> Result<Value> {
    wasapi::initialize_mta().ok()?;
    let _com = Com;
    let enumerator = DeviceEnumerator::new()?;
    let program = name.strip_prefix(PROGRAM);
    let mut process = None;
    if let Some(program) = program {
        process = programs::find(program)?;
        if process.is_none() { ready(format!("{program}, not open yet"))?; }
        while process.is_none() {
            if stopping() { return Ok(json!({"device_frames_received":0,"capture_wall_s":0.,"error":null})); }
            std::thread::sleep(REOPEN_WAIT);
            process = programs::find(program)?;
        }
    }
    let (mut client, device_id, label, mix, period) = if let Some(process) = process {
        (AudioClient::new_application_loopback_client(process, true)?, name.into(), program.unwrap_or_default().into(), None, 0)
    } else if name == EVERYTHING {
        // Every process except this one, which plays nothing. This client has no mix format and no period.
        (AudioClient::new_application_loopback_client(std::process::id(), false)?, name.into(), "all programs".into(), None, 0)
    } else {
        let device = if name.is_empty() {
            enumerator.get_default_device(Direction::Render)?
        } else {
            enumerator.get_device_collection(Direction::Render)?.get_device_with_name(name)?
        };
        let client = device.get_iaudioclient()?;
        let (mix, (period, _)) = (client.get_mixformat()?, client.get_device_period()?);
        (client, device.get_id()?, device.get_friendlyname()?, Some(mix), period)
    };
    // Let Windows convert rate and channel count for this initial diagnostic.
    let format = WaveFormat::new(32, 32, SampleType::Float, SAMPLE_RATE, 1, None);
    client.initialize_client(&format, Direction::Capture, StreamMode::EventsShared {
        autoconvert: true, buffer_duration_hns: period,
    }, None)?;
    let event = client.set_get_eventhandle()?;
    let reader = client.get_audiocaptureclient()?;
    let mut bytes = Vec::new(); // grows to the largest packet
    let mut packetizer = Packetizer::new();
    let (mut packets, mut silent_frames, mut nonzero, mut discontinuities, mut timestamp_errors, mut timeouts) = (0u64, 0u64, 0u64, 0u64, 0u64, 0u64);
    let (mut peak, mut sum_sq) = (0f32, 0f64);
    let mut first_discontinuity = false;
    let (mut previous, mut gaps) = (None::<(u64, u64, u64)>, Vec::new());
    let mut error: Option<String> = None;
    let mut received = 0u64;
    client.start_stream()?;
    ready(label)?;
    let start = Instant::now();
    let limit = Duration::from_secs(seconds);
    let (mut checked, mut moved) = (Instant::now(), false);
    // Capture thread never waits for ASR. Overflow aborts the experiment, never hides loss.
    let capture_result: Result<()> = (|| {
        'capture: while start.elapsed() < limit && !stopping() {
            while let Some(n) = reader.get_next_packet_size()? {
                if n == 0 { break; }
                let size = n as usize * 4;
                if bytes.len() < size { bytes.resize(size, 0); }
                let (frames, info) = reader.read_from_device(&mut bytes)?;
                if frames == 0 { break; }
                received += frames as u64;
                if info.flags.data_discontinuity {
                    if packets == 0 { first_discontinuity = true; } else {
                        discontinuities += 1;
                        // Diagnose the flag: device-position jump and stream-time gap since the previous packet.
                        if let Some((index, stamp, len)) = previous && gaps.len() < 64 {
                            gaps.push(json!({"at_s":start.elapsed().as_secs_f64(),"position_gap":info.index as i64 - (index + len) as i64,
                                "gap_ms":(info.timestamp as f64 - stamp as f64) / 1e4 - len as f64 * 1000. / SAMPLE_RATE as f64,
                                "silent":info.flags.silent}));
                        }
                    }
                }
                previous = Some((info.index, info.timestamp, u64::from(frames)));
                packets += 1;
                timestamp_errors += u64::from(info.flags.timestamp_error);
                if info.flags.silent { silent_frames += frames as u64; }
                for b in bytes[..frames as usize * 4].chunks_exact(4) {
                    let x = if info.flags.silent { 0. } else { f32::from_le_bytes(b.try_into().unwrap()) };
                    if !x.is_finite() { error = Some("nonfinite audio".into()); break 'capture; }
                    if x != 0. { nonzero += 1; }
                    peak = peak.max(x.abs()); sum_sq += f64::from(x) * f64::from(x);
                    if let Err(e) = packetizer.push(x, &tx) {
                        error = Some(format!("audio transport aborted: {e:?}")); break 'capture;
                    }
                }
                if start.elapsed() >= limit { break 'capture; }
            }
            // Someone who picks another output in Windows expects the captions to follow the sound.
            if (name.is_empty() || process.is_some()) && checked.elapsed() >= DEFAULT_CHECK {
                checked = Instant::now();
                if let (Some(process), Some(program)) = (process, program) {
                    if programs::alive(process, program) { continue; }
                    moved = true; // closed: wait until it is open again
                    break;
                }
                let id = enumerator.get_default_device(Direction::Render).and_then(|d| d.get_id());
                if id.is_ok_and(|id| id != device_id) { moved = true; break; }
            }
            match event.wait_for_event(EVENT_WAIT_MS) {
                Ok(()) => {},
                Err(WasapiError::EventTimeout) => { timeouts += 1; },
                Err(e) => return Err(e.into()),
            }
        }
        Ok(())
    })();
    let elapsed = start.elapsed().as_secs_f64();
    let stop = client.stop_stream();
    let lost = capture_result.is_err(); // only Windows errors come this way
    if let Err(e) = capture_result { error = Some(format!("capture failed: {e}")); }
    if let Err(e) = stop { error = Some(format!("stop failed: {e}")); }
    // Finish the last partial block after the client stops. No artificial silence.
    if error.is_none() {
        if let Err(e) = packetizer.flush(&tx) { error = Some(format!("tail transport aborted: {e:?}")); }
    }
    Ok(json!({"endpoint_id":device_id,"requested_seconds":seconds,"capture_wall_s":elapsed,
        "mix_rate":mix.as_ref().map(|m| m.get_samplespersec()),"mix_channels":mix.as_ref().map(|m| m.get_nchannels()),"format":format!("f32 mono {SAMPLE_RATE}, Windows autoconvert"),
        "device_packets":packets,"device_frames_received":received,"packetizer_samples":packetizer.samples(),
        "silent_flag_frames":silent_frames,"nonzero_samples":nonzero,"peak":peak,
        "rms": if received == 0 {0.} else {(sum_sq/received as f64).sqrt()},
        "first_packet_discontinuity":first_discontinuity,"later_discontinuities":discontinuities,"discontinuity_detail":gaps,
        "timestamp_errors":timestamp_errors,"event_timeouts":timeouts,"moved":moved,"lost":lost,"error":error}))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn follows_the_output_until_a_real_end() {
        let run = |steps: Vec<Result<Value>>, stop_after: usize| {
            let (mut steps, calls) = (steps.into_iter(), std::cell::Cell::new(0));
            let end = follow(|| { calls.set(calls.get() + 1); steps.next().unwrap() }, || calls.get() >= stop_after, Duration::ZERO);
            (end, calls.get())
        };
        let lost = || Ok(json!({"lost": true, "error": "gone"}));
        // Lost, not back yet, back, another default output, then a normal end.
        let (end, calls) = run(vec![lost(), Err("no device".into()), lost(), Ok(json!({"moved": true})), Ok(json!({"n": 5}))], 9);
        assert_eq!((end.unwrap()["n"].as_u64(), calls), (Some(5), 5));
        // Never opened: the app must hear about it. So must it if audio was dropped.
        assert_eq!(run(vec![Err("no device".into())], 9).1, 1);
        assert_eq!(run(vec![Ok(json!({"lost": false, "error": "audio transport aborted"}))], 9).0.unwrap()["error"], "audio transport aborted");
        // Turned off while waiting.
        assert!(run(vec![lost(), Err("no device".into())], 2).0.unwrap()["error"].is_null());
    }
}
