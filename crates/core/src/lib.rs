//! Shared replay contract and caption state.
pub mod captions;
use serde_json::Value;
use std::{error::Error, path::Path};
pub type Result<T> = std::result::Result<T, Box<dyn Error>>;
pub const SAMPLE_RATE: usize = 16_000;
pub const BLOCK: usize = 640;
/// Version of the interface of parakeet.dll that this code was written for.
pub const ABI: i32 = 11;
/// What the library must say about the live model: its kind of stream and the length of a frame.
pub const STREAM_KIND: &str = "cache_aware";
pub const FRAME_S: f64 = 0.08;
pub fn pcm_from_bytes(bytes: &[u8]) -> Result<Vec<f32>> {
    if bytes.is_empty() || bytes.len() % 4 != 0 {
        return Err("expected nonempty little-endian float32 PCM".into());
    }
    let pcm: Vec<f32> = bytes.chunks_exact(4).map(|b| f32::from_le_bytes(b.try_into().unwrap())).collect();
    if pcm.iter().any(|x| !x.is_finite()) { return Err("non-finite PCM".into()); }
    Ok(pcm)
}
pub fn read_pcm(path: &Path) -> Result<Vec<f32>> { pcm_from_bytes(&std::fs::read(path)?) }
/// Says something on the error output. Unlike `eprintln!` it does not panic if nobody reads there, as in the
/// app without a console: a warning about a lost audio output ended the whole engine that way.
pub fn warn(text: std::fmt::Arguments) {
    let _ = std::io::Write::write_fmt(&mut std::io::stderr(), format_args!("{text}\n"));
}
/// Windows 11 runs windowless background processes under EcoQoS (E-cores, low clocks),
/// which multiplies the CPU-side cost of every Vulkan chunk. `eco=false` opts out.
#[cfg(windows)]
pub fn set_power_throttling(eco: bool) -> Result<()> {
    use std::ffi::c_void;
    #[repr(C)]
    struct State { version: u32, control: u32, state: u32 }
    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetCurrentProcess() -> *mut c_void;
        fn SetProcessInformation(process: *mut c_void, class: i32, info: *const c_void, size: u32) -> i32;
    }
    const EXECUTION_SPEED: u32 = 1;
    const IGNORE_TIMER_RESOLUTION: u32 = 4;
    const PROCESS_POWER_THROTTLING: i32 = 4;
    let s = if eco {
        State { version: 1, control: EXECUTION_SPEED, state: EXECUTION_SPEED }
    } else {
        State { version: 1, control: EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION, state: 0 }
    };
    // SAFETY: documented Win32 call on the current-process pseudo handle with a valid struct.
    let ok = unsafe { SetProcessInformation(GetCurrentProcess(), PROCESS_POWER_THROTTLING, (&raw const s).cast(), size_of::<State>() as u32) };
    if ok == 0 { return Err(format!("SetProcessInformation: {}", std::io::Error::last_os_error()).into()); }
    Ok(())
}
pub fn validate_result(value: &Value, feed: bool) -> Result<()> {
    if !value["text"].is_string() || !value["words"].is_array() || !value["events"].is_array()
        || !value["frame_sec"].is_number() || !value["eou"].is_number() || !value["eob"].is_number()
        || (feed && !value["pending"].is_array()) {
        return Err(format!("native result does not match the pinned ABI {ABI} cache-aware JSON contract").into());
    }
    Ok(())
}
/// Nearest-rank percentile, identical to the Python comparator.
pub fn percentile(values: &[f64], q: f64) -> f64 {
    if values.is_empty() { return 0.; }
    let mut sorted = values.to_vec();
    sorted.sort_by(f64::total_cmp);
    sorted[((q.clamp(0.,1.) * sorted.len() as f64).ceil() as usize).max(1)-1]
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn exact_pcm() { let bytes: Vec<u8> = [-0.5f32, 0., 0.75].into_iter().flat_map(f32::to_le_bytes).collect(); assert_eq!(pcm_from_bytes(&bytes).unwrap(), [-0.5, 0., 0.75]); }
    #[test] fn bad_pcm() { assert!(pcm_from_bytes(&[0; 3]).is_err()); assert!(pcm_from_bytes(&f32::NAN.to_le_bytes()).is_err()); }
    #[test] fn p95() { assert_eq!(percentile(&[1.,2.,3.,4.,5.], 0.95_f64), 5.); }
    #[test] fn contract() { let v=serde_json::json!({"text":"","words":[],"events":[],"eou":0,"eob":0,"frame_sec":0.08}); assert!(validate_result(&v,false).is_ok()); assert!(validate_result(&v,true).is_err()); }
}
