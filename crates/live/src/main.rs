mod alphabet;
mod audio;
#[cfg(windows)] mod desktop;
mod language;
mod leveler;
mod load;
#[cfg(windows)] mod capture;
#[cfg(windows)] mod programs;
#[cfg(windows)] mod second;
mod tiny;

#[cfg(windows)]
fn run() -> ls_core::Result<()> {
    use ls_core::{BLOCK, SAMPLE_RATE, percentile};
    use ls_inference::Model;
    use serde_json::{Value, json};
    use std::{path::Path, sync::mpsc::sync_channel, time::Instant};
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    // The windowless worker is EcoQoS-throttled by default: paced holdout_de feed p95 42-48 ms vs 27-28 ms.
    if let Err(e) = ls_core::set_power_throttling(false) { ls_core::warn(format_args!("WARNING: power throttling opt-out failed: {e}")); }
    if args.first().is_some_and(|s| s == "--desktop") {
        return desktop::run();
    }
    if args.first().is_some_and(|s| s == "--programs") {
        println!("{}", programs::list()?);
        return Ok(());
    }
    if args.first().is_some_and(|s| s == "--outputs") {
        println!("{}", programs::outputs()?);
        return Ok(());
    }
    if args.first().is_some_and(|s| s == "--second") {
        let args: Vec<String> = std::env::args().skip(2).collect();
        return second::child(&args);
    }
    if args.len()!=6 { return Err("usage: ls-live <DLL> <model> <language> <seconds> <output JSON> <live|capture-only>".into()); }
    let lang = args[2].to_str().ok_or("invalid language")?;
    let seconds: u64 = args[3].to_str().ok_or("invalid duration")?.parse()?;
    if !(5..=600).contains(&seconds) { return Err("duration must be 5..600 seconds".into()); }
    let mode = args[5].to_str().ok_or("invalid mode")?;
    if mode!="live" && mode!="capture-only" { return Err("invalid mode".into()); }
    if mode=="live" && std::env::var("PARAKEET_DEVICE").ok().as_deref()!=Some("Vulkan0") { return Err("set PARAKEET_DEVICE=Vulkan0".into()); }
    let begin = Instant::now();
    // The launcher verifies pinned hashes before loading the trusted DLL.
    let mut model = if mode=="live" { Some(unsafe {Model::open_trusted(Path::new(&args[0]),Path::new(&args[1]))?}) } else {None};
    let load_ms = begin.elapsed().as_secs_f64()*1000.;
    let mut stream = model.as_mut().map(|m| m.start(lang)).transpose()?;
    let info = stream.as_ref().map(|s| s.info()).transpose()?;
    if let Some(ref i) = info { if i["kind"].as_str()!=Some(ls_core::STREAM_KIND) || i["frame_sec"].as_f64()!=Some(ls_core::FRAME_S) { return Err(format!("unexpected stream info: {i}").into()); } }
    let (tx, rx) = sync_channel::<audio::Packet>(audio::QUEUE_BLOCKS);
    println!("CAPTURE STARTING: default playback endpoint; play continuous dialogue now ({seconds}s). Mode={mode}");
    let begin = Instant::now();
    // COM and all audio interfaces are created and released on their owning thread.
    let worker = std::thread::spawn(move || capture::capture(seconds,tx).map_err(|e| e.to_string()));
    let use_leveler = match std::env::var("LS_LEVELER").as_deref() {
        Ok("1") => true,
        Ok("0") | Err(std::env::VarError::NotPresent) => false,
        _ => return Err("LS_LEVELER must be 0 or 1".into()),
    } && mode=="live";
    let mut gain = leveler::Leveler::default();
    let mut dsp_ms = Vec::new();
    let mut consumed = 0u64;
    let mut queue_ms = Vec::new(); let mut feed_ms = Vec::new(); let mut completion_ms = Vec::new();
    let mut trace:Vec<Value> = Vec::new();
    let mut errors:Vec<String> = Vec::new();
    for mut packet in &rx {
        if packet.sample_end != consumed + packet.len as u64 { errors.push("sample sequence discontinuity".into()); break; }
        consumed += packet.len as u64;
        queue_ms.push(packet.arrived.elapsed().as_secs_f64()*1000.);
        if let Some(s) = &mut stream {
            if use_leveler {
                let dsp_start = Instant::now();
                gain.process(&mut packet.pcm[..packet.len]);
                dsp_ms.push(dsp_start.elapsed().as_secs_f64()*1000.);
            }
            let t = Instant::now();
            match s.feed(&packet.pcm[..packet.len]) {
                Ok(value) => {
                    feed_ms.push(t.elapsed().as_secs_f64()*1000.);
                    completion_ms.push(packet.arrived.elapsed().as_secs_f64()*1000.);
                    if let Some(text)=value["text"].as_str() { if !text.trim().is_empty() { println!("{text}"); } }
                    trace.push(json!({"sample_end":consumed,"wall_ms":begin.elapsed().as_secs_f64()*1000.,"result":value}));
                }
                Err(e) => { errors.push(format!("ASR feed: {e}")); break; }
            }
        }
    }
    drop(rx);
    let cap = match worker.join() {
        Ok(Ok(value))=>value,
        Ok(Err(e))=>{ errors.push(e); Value::Null },
        Err(_)=>{ errors.push("capture thread panicked".into()); Value::Null },
    };
    let mut final_result = Value::Null; let mut finalize_ms = 0.;
    if errors.is_empty() {
        if let Some(s) = &mut stream {
            let t=Instant::now();
            match s.finalize() { Ok(v)=>{ if let Some(text)=v["text"].as_str() { if !text.trim().is_empty() {println!("{text}");} } final_result=v; }, Err(e)=>errors.push(format!("ASR finalize: {e}")) }
            finalize_ms=t.elapsed().as_secs_f64()*1000.;
        }
    }
    let elapsed = begin.elapsed().as_secs_f64();
    if let Some(e)=cap["error"].as_str() { errors.push(e.to_owned()); }
    if cap["device_frames_received"].as_u64()!=Some(consumed) { errors.push("captured and consumed sample totals differ".into()); }
    let capture_s=cap["capture_wall_s"].as_f64().unwrap_or(0.);
    let coverage=if capture_s>0. {consumed as f64 / (capture_s*SAMPLE_RATE as f64)} else {0.};
    // Require active playback for this initial acceptance, not idle/no-packet scenarios.
    if coverage<0.90 || coverage>1.10 {errors.push(format!("active playback coverage outside 90..110%: {coverage:.3}"));}
    if cap["nonzero_samples"].as_u64().unwrap_or(0)==0 {errors.push("no nonzero audio received".into());}
    if cap["later_discontinuities"].as_u64().unwrap_or(0)>0 {errors.push("WASAPI flagged discontinuities after initial packet".into());}
    if cap["timestamp_errors"].as_u64().unwrap_or(0)>0 {errors.push("WASAPI flagged timestamp errors".into());}
    if mode=="live" && !trace.iter().any(|row| row["result"]["words"].as_array().is_some_and(|w| !w.is_empty())) && !final_result["words"].as_array().is_some_and(|w|!w.is_empty()) {errors.push("no committed ASR words".into());}
    let max = |v:&[f64]| v.iter().copied().fold(0., f64::max);
    let metrics=json!({"mode":mode,"load_ms":load_ms,"capture_and_drain_wall_s":elapsed,"sample_rate":SAMPLE_RATE,"block_samples":BLOCK,"queue_capacity_blocks":audio::QUEUE_BLOCKS,"samples_consumed":consumed,"capture_coverage":coverage,
        "queue_wait_p95_ms":percentile(&queue_ms,0.95),"queue_wait_max_ms":max(&queue_ms),"feed_p95_ms":percentile(&feed_ms,0.95),"feed_max_ms":max(&feed_ms),"block_ready_to_result_p95_ms":percentile(&completion_ms,0.95),"block_ready_to_result_max_ms":max(&completion_ms),"finalize_ms":finalize_ms,"errors":errors,"capture":cap,
        "leveler_enabled":use_leveler,"leveler_gain_db":gain.gain_db(),"leveler_dsp_p95_ms":percentile(&dsp_ms,0.95)});
    println!("{}",serde_json::to_string_pretty(&metrics)?);
    let ok=errors.is_empty();
    let report=json!({"metrics":metrics,"stream_info":info,"queue_wait_ms":queue_ms,"feed_ms":feed_ms,"block_ready_to_result_ms":completion_ms,"trace":trace,"finalize":final_result});
    std::fs::write(Path::new(&args[4]),serde_json::to_vec_pretty(&report)?)?;
    if !ok {return Err("capture acceptance failed; see report".into());}
    Ok(())
}
#[cfg(windows)] fn main() { if let Err(e)=run() {ls_core::warn(format_args!("ERROR: {e}")); std::process::exit(1);} }
#[cfg(not(windows))] fn main() { eprintln!("WASAPI requires Windows"); }
