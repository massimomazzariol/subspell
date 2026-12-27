//! NVIDIA NeMo-Speech.cpp 0.3.1 x64 C API, include/nemo_speech/asr.h.
use super::{Library, Ptr};
use libloading::os::windows::{
    LOAD_LIBRARY_SEARCH_DEFAULT_DIRS, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR, Library as WinLibrary,
};
use ls_core::Result;
use serde_json::{Value, json};
use std::{
    ffi::{CStr, CString, c_char},
    path::Path,
    ptr::null_mut,
};

#[repr(C)]
struct Backend {
    size: usize,
    gpu: i32,
}
#[repr(C)]
struct ModelConfig {
    size: usize,
    path: *const c_char,
    name: *const c_char,
}
#[repr(C)]
struct Streaming {
    size: usize,
    chunk: f32,
    left: f32,
    right: f32,
    context: i32,
}
#[repr(C)]
struct Endpoint {
    size: usize,
    enable: bool,
    vad: bool,
    history_ms: i32,
}
#[repr(C)]
struct Config {
    size: usize,
    backend: *const Backend,
    model: *const ModelConfig,
    streaming: *const Streaming,
    decoder: Ptr,
    vad: Ptr,
    endpoint: *const Endpoint,
    optional: [Ptr; 4],
}
#[repr(C)]
struct Options {
    size: usize,
    request: *const c_char,
    language: *const c_char,
    interim: bool,
    times: bool,
    punctuation: bool,
    verbatim: bool,
    profanity: bool,
    history: i32,
    contexts: Ptr,
    count: usize,
    alternatives: i32,
    speakers: bool,
    max_speakers: i32,
}
type Free = unsafe extern "C" fn(Ptr);
type Time = unsafe extern "C" fn(Ptr, usize, usize) -> i32;

pub struct Nemo {
    ctx: Ptr,
    stream: Ptr,
    destroy: Free,
    close: Free,
    release: Free,
    push: unsafe extern "C" fn(Ptr, *const f32, usize, i32) -> i32,
    endpoint: unsafe extern "C" fn(Ptr) -> i32,
    next: unsafe extern "C" fn(Ptr, *mut Ptr) -> i32,
    last_error: unsafe extern "C" fn() -> *const c_char,
    is_final: unsafe extern "C" fn(Ptr) -> bool,
    transcript: unsafe extern "C" fn(Ptr, usize) -> *const c_char,
    count: unsafe extern "C" fn(Ptr, usize) -> usize,
    word: unsafe extern "C" fn(Ptr, usize, usize) -> *const c_char,
    start: Time,
    end: Time,
    _language: CString,
    _lib: Library,
}

impl Nemo {
    /// # Safety
    /// Caller verifies the trusted 0.3.1 SDK, dependencies and model before launch.
    pub unsafe fn open(dll: &Path, model: &Path, language: &str) -> Result<Self> {
        if !dll.is_absolute() || !model.is_absolute() || !model.is_file() {
            return Err("invalid NeMo paths".into());
        }
        let path = CString::new(model.to_str().ok_or("model path")?)?;
        let lang = CString::new(if language == "auto" { "" } else { language })?;
        // SAFETY: all signatures and layouts correspond to the pinned C API.
        unsafe {
            let lib: Library = WinLibrary::load_with_flags(
                dll,
                LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS,
            )?
            .into();
            macro_rules! sym {
                ($name:literal) => {
                    *lib.get(concat!("nemo_speech_asr_", $name, "\0").as_bytes())?
                };
            }
            let create: unsafe extern "C" fn(*const Config, *mut Ptr) -> i32 = sym!("create");
            let begin: unsafe extern "C" fn(Ptr, *const Options, *mut Ptr) -> i32 =
                sym!("streaming_recognize");
            let default: unsafe extern "C" fn() -> Options = sym!("recognition_options_default");
            let mut this = Self {
                ctx: null_mut(),
                stream: null_mut(),
                destroy: sym!("destroy"),
                close: sym!("stream_close"),
                release: sym!("result_destroy"),
                push: sym!("stream_push_f32"),
                endpoint: sym!("stream_force_endpoint"),
                next: sym!("stream_next"),
                last_error: sym!("last_error"),
                is_final: sym!("result_is_final"),
                transcript: sym!("result_transcript"),
                count: sym!("result_word_count"),
                word: sym!("result_word_text"),
                start: sym!("result_word_start_time"),
                end: sym!("result_word_end_time"),
                _language: lang,
                _lib: lib,
            };
            let backend = Backend {
                size: size_of::<Backend>(),
                gpu: 0,
            };
            let model = ModelConfig {
                size: size_of::<ModelConfig>(),
                path: path.as_ptr(),
                name: std::ptr::null(),
            };
            let policy = Streaming {
                size: size_of::<Streaming>(),
                chunk: 0.16,
                left: 0.,
                right: 0.,
                context: 3,
            };
            let endpoint = Endpoint {
                size: size_of::<Endpoint>(),
                enable: true,
                vad: false,
                history_ms: 800,
            };
            let config = Config {
                size: size_of::<Config>(),
                backend: &backend,
                model: &model,
                streaming: &policy,
                decoder: null_mut(),
                vad: null_mut(),
                endpoint: &endpoint,
                optional: [null_mut(); 4],
            };
            let status = create(&config, &mut this.ctx);
            this.check(status)?;
            let mut options = default();
            if options.size != size_of::<Options>() {
                return Err("NeMo ABI mismatch".into());
            }
            options.interim = true;
            options.times = true;
            options.language = this._language.as_ptr();
            let status = begin(this.ctx, &options, &mut this.stream);
            this.check(status)?;
            // Warm lazy Vulkan graphs before capture, following NeMo Recognizer::warmup.
            for _ in 0..4 * ls_core::SAMPLE_RATE / ls_core::BLOCK {
                this.feed(&[0.; ls_core::BLOCK])?;
            }
            this.feed(&[])?;
            (this.close)(this.stream);
            this.stream = null_mut();
            let status = begin(this.ctx, &options, &mut this.stream);
            this.check(status)?;
            Ok(this)
        }
    }

    fn check(&self, status: i32) -> Result<()> {
        if status == 0 {
            return Ok(());
        }
        Err(super::error_text(unsafe { (self.last_error)() }).into())
    }

    pub fn feed(&mut self, pcm: &[f32]) -> Result<Vec<Value>> {
        let mut updates = Vec::new();
        // The stream and all result handles belong to this thread and never escape it.
        unsafe {
            self.check(if pcm.is_empty() {
                (self.endpoint)(self.stream)
            } else {
                (self.push)(self.stream, pcm.as_ptr(), pcm.len(), ls_core::SAMPLE_RATE as _)
            })?;
            loop {
                let mut result = null_mut();
                self.check((self.next)(self.stream, &mut result))?;
                if result.is_null() {
                    break;
                }
                let done = (self.is_final)(result);
                let mut words = Vec::new();
                for i in 0..(self.count)(result, 0) {
                    let p = (self.word)(result, 0, i);
                    if !p.is_null() {
                        words.push(json!({"w":CStr::from_ptr(p).to_string_lossy(),
                            "start":(self.start)(result,0,i) as f64 / 1000.,
                            "end":(self.end)(result,0,i) as f64 / 1000.}));
                    }
                }
                // NeMo returns only a transcript for interim hypotheses.
                if words.is_empty() {
                    let p = (self.transcript)(result, 0);
                    if !p.is_null() {
                        words.extend(
                            CStr::from_ptr(p)
                                .to_string_lossy()
                                .split_whitespace()
                                .map(|w| json!({"w":w})),
                        );
                    }
                }
                (self.release)(result);
                updates.push(if done {
                    json!({"words":words,"eou":1})
                } else {
                    json!({"pending":words.iter().map(|w| &w["w"]).collect::<Vec<_>>(),
                           "pending_meta":{"words":words}})
                });
            }
        }
        Ok(updates)
    }
}
impl Drop for Nemo {
    fn drop(&mut self) {
        unsafe {
            if !self.stream.is_null() {
                (self.close)(self.stream);
            }
            if !self.ctx.is_null() {
                (self.destroy)(self.ctx);
            }
        }
    }
}

#[test]
#[ignore = "requires verified local SDK, Q8 weights and canonical mono 16 kHz PCM16 WAV"]
fn replay_nemo() -> Result<()> {
    use ls_core::{BLOCK, percentile};
    use std::{env, hash::Hasher, time::Instant};

    let wav = std::fs::read(env::var("LS_WAV")?)?;
    assert_eq!(&wav[20..28], &[1, 0, 1, 0, 128, 62, 0, 0]);
    assert_eq!(&wav[34..40], b"\x10\0data");
    let pcm: Vec<_> = wav[44..]
        .chunks_exact(2)
        .map(|x| i16::from_le_bytes([x[0], x[1]]) as f32 / 32768.)
        .collect();
    assert_eq!(pcm.len() * 2 + 44, wav.len());
    let dll = env::var("LS_SDK")?;
    let weights = env::var("LS_Q8")?;
    let start = Instant::now();
    // SAFETY: operator checks all three desktop/native.py pins before this ignored test.
    let mut model = unsafe { Nemo::open(Path::new(&dll), Path::new(&weights), "auto")? };
    let ready = start.elapsed();
    let mut times = Vec::new();
    let mut trace = std::collections::hash_map::DefaultHasher::new();
    let mut words = 0;
    for (i, block) in pcm.chunks(BLOCK).chain([&[][..]]).enumerate() {
        let t = Instant::now();
        let results = model.feed(block)?;
        times.push(t.elapsed().as_secs_f64() * 1000.);
        for result in results {
            words += result["words"].as_array().map_or(0, Vec::len);
            trace.write_usize(i);
            trace.write(&serde_json::to_vec(&result)?);
        }
    }
    assert!(words > 0);
    let peak = times.iter().enumerate().max_by(|a, b| a.1.total_cmp(b.1));
    println!(
        "ready={ready:?} feeds={} peak={peak:?} p95={} p99={} words={words} trace={:x}",
        times.len(),
        percentile(&times, 0.95),
        percentile(&times, 0.99),
        trace.finish()
    );
    Ok(())
}
