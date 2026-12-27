//! Offline secondary recognition of selected spans, for shadow evaluation.
//! Usage: ls-secondary <DLL> <model> <language> <pcm f32le> <spans.json> <out.json> [batch]
//! spans.json: [[start_s, end_s], ...]. Each batch is one native call; times are per call.
use ls_core::{Result, SAMPLE_RATE, read_pcm};
use ls_inference::Model;
use serde_json::{Value, json};
use std::{path::Path, time::Instant};

fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [dll, model, language, pcm, spans, out, rest @ ..] = args.as_slice() else {
        return Err("usage: ls-secondary <DLL> <model> <language> <pcm f32le> <spans.json> <out.json> [batch]".into());
    };
    let batch: usize = rest.first().map(|s| s.parse()).transpose()?.unwrap_or(1).max(1);
    let pcm = read_pcm(Path::new(pcm))?;
    let spans: Vec<[f64; 2]> = serde_json::from_slice(&std::fs::read(spans)?)?;
    let t = Instant::now();
    // SAFETY: the operator verifies the pinned DLL and model hashes before running this tool.
    let mut m = unsafe { Model::open_any(Path::new(dll), Path::new(model))? };
    let load_ms = t.elapsed().as_secs_f64() * 1000.;
    let t = Instant::now();
    m.transcribe(&[&[0.; SAMPLE_RATE][..]], language)?; // warm the offline graphs
    let warm_ms = t.elapsed().as_secs_f64() * 1000.;
    let clip = |&[a, b]: &[f64; 2]| {
        let i = ((a.max(0.) * SAMPLE_RATE as f64) as usize).min(pcm.len());
        let j = ((b * SAMPLE_RATE as f64) as usize).clamp(i, pcm.len());
        &pcm[i..j]
    };
    let mut results = Vec::new();
    for group in spans.chunks(batch) {
        let clips: Vec<&[f32]> = group.iter().map(clip).collect();
        let t = Instant::now();
        let docs = m.transcribe(&clips, language)?;
        let ms = t.elapsed().as_secs_f64() * 1000.;
        for (span, doc) in group.iter().zip(docs.as_array().into_iter().flatten()) {
            results.push(json!({"span":span,"call_ms":ms,"doc":doc}));
        }
    }
    let report: Value = json!({"kind":m.stream_kind(),"load_ms":load_ms,"warm_ms":warm_ms,"batch":batch,"results":results});
    std::fs::write(out, serde_json::to_vec(&report)?)?;
    Ok(())
}
