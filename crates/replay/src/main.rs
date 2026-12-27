use ls_core::{BLOCK, SAMPLE_RATE, Result, read_pcm, percentile};
use ls_inference::Model;
use serde_json::{Value, json};
use std::{path::Path, time::Instant};
fn ms(t: Instant) -> f64 { t.elapsed().as_secs_f64()*1000. }
fn run() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    // `--captions <report.json>`: committed/pending caption updates of a saved report, as the desktop builds them.
    if args.len() == 2 && args[0] == "--captions" {
        let report: Value = serde_json::from_slice(&std::fs::read(&args[1])?)?;
        let mut captions = ls_core::captions::Captions::default();
        let rows = report["trace"].as_array().ok_or("report has no trace")?;
        let mut updates: Vec<_> = rows.iter().map(|r| captions.update(&r["result"], 0., false)).collect();
        updates.push(captions.update(&report["finalize"], 0., true));
        serde_json::to_writer(std::io::stdout().lock(), &updates)?;
        return Ok(());
    }
    if args.len()!=5 { return Err("usage: ls-replay <absolute DLL> <absolute model> <PCM f32le> <language> <output JSON>".into()); }
    if std::env::var("PARAKEET_DEVICE").ok().as_deref()!=Some("Vulkan0") { return Err("set PARAKEET_DEVICE=Vulkan0 before starting".into()); }
    let language=args[3].to_str().ok_or("invalid language")?;
    let diagnostic = args[2] == "-";
    let pcm = if diagnostic {
        use std::io::Read;
        let mut bytes = Vec::new();
        std::io::stdin().take((ls_core::SAMPLE_RATE * 4 * STDIN_S + 1) as u64).read_to_end(&mut bytes)?;
        ls_core::pcm_from_bytes(&bytes)?
    } else { read_pcm(Path::new(&args[2]))? };
    let start=Instant::now();
    // The launcher verifies exact DLL/model SHA-256 before running this executable.
    let mut model=unsafe { Model::open_trusted(Path::new(&args[0]), Path::new(&args[1]))? };
    let load_ms=ms(start);
    let mut stream=model.start(language)?;
    let info=stream.info()?;
    if info["kind"].as_str()!=Some(ls_core::STREAM_KIND) || info["frame_sec"].as_f64()!=Some(ls_core::FRAME_S) { return Err(format!("unexpected stream info: {info}").into()); }
    let mut feed_ms=Vec::with_capacity(pcm.len().div_ceil(BLOCK));
    let mut trace:Vec<Value>=Vec::with_capacity(feed_ms.capacity());
    // Diagnostics: LS_POWER=eco|high sets Windows power throttling, LS_PACE_MS paces feeds like WASAPI.
    #[cfg(windows)]
    match std::env::var("LS_POWER").as_deref() { Ok("eco") => ls_core::set_power_throttling(true)?, Ok("high") => ls_core::set_power_throttling(false)?, _ => () }
    let pace: u64 = std::env::var("LS_PACE_MS").ok().map(|s| s.parse()).transpose()?.unwrap_or(0);
    let start=Instant::now();
    let mut count=0;
    for (i, packet) in pcm.chunks(BLOCK).enumerate() {
        if pace > 0 { let due = start + std::time::Duration::from_millis(pace * i as u64); std::thread::sleep(due.saturating_duration_since(Instant::now())); }
        let t=Instant::now(); let value=stream.feed(packet)?; feed_ms.push(ms(t));
        count+=packet.len(); trace.push(json!({"sample_end":count,"result":value}));
    }
    let t=Instant::now(); let final_result=stream.finalize()?; let finalize_ms=ms(t);
    let processing_ms=ms(start);
    drop(stream); drop(model);
    let mut report=json!({"implementation":"rust", "abi":ls_core::ABI, "device_requested":"Vulkan0", "language":language,
      "sample_rate":SAMPLE_RATE,"samples":pcm.len(),"block_samples":BLOCK,"stream_info":info,
      "load_ms":load_ms,"feed_ms":feed_ms,"feed_p95_ms":percentile(&feed_ms,0.95),
      "finalize_ms":finalize_ms,"processing_ms":processing_ms,"trace":trace,"finalize":final_result});
    if diagnostic && args[4] == "-" {
        let mut captions = ls_core::captions::Captions::default();
        let mut updates: Vec<_> = trace.iter().map(|r| captions.update(&r["result"], 0., false)).collect();
        updates.push(captions.update(&final_result, 0., true));
        report["updates"] = json!(updates);
        serde_json::to_writer(std::io::stdout().lock(), &report)?;
        return Ok(());
    }
    std::fs::write(Path::new(&args[4]), serde_json::to_vec_pretty(&report)?)?;
    println!("Rust replay: {} samples, {} feeds, P95 {:.3} ms, processing {:.3} ms", pcm.len(), trace.len(), percentile(&feed_ms,0.95), processing_ms);
    Ok(())
}
/// Longest sound taken from the standard input.
const STDIN_S: usize = 120;
fn main() { if let Err(e)=run() { eprintln!("ERROR: {e}"); std::process::exit(1); } }
