//! transcribe.cpp 0.6.0 adapter: a voice detector on the processor and an offline recognizer on Vulkan.
//! Struct layouts mirror the generated bindings of that release. The caller must verify the DLL hash.
use libloading::Library;
use ls_core::Result;
use std::{
    ffi::{CStr, CString, c_char, c_int, c_void},
    path::Path,
    ptr::{null, null_mut},
    slice,
};

type Ptr = *mut c_void;
const VERSION: &str = "0.6.0";
const BACKEND_CPU: c_int = 1;
const BACKEND_VULKAN: c_int = 3;
/// Samples per voice probability, 32 ms.
pub const FRAME: usize = 512;

#[repr(C)]
struct LoadParams { size: u64, backend: c_int, device: Ptr, no_mmap: bool, metadata_only: bool }
#[repr(C)]
struct SessionParams { size: u64, n_threads: c_int, kv_type: c_int, n_ctx: i32 }
#[repr(C)]
struct RunParams {
    size: u64, task: c_int, timestamps: c_int, pnc: c_int, itn: c_int, diarize: c_int,
    language: *const c_char, target_language: *const c_char, keep_special_tags: bool, family: Ptr,
    spec_k_drafts: i32, vocabulary: *const *const c_char, n_vocabulary: i32, prompt: *const c_char,
    prefix: *const c_char, transcript_style: c_int,
}
#[repr(C)]
struct Capabilities {
    size: u64, sample_rate: i32, n_languages: c_int, languages: *const *const c_char, max_timestamp_kind: c_int,
    flags: [bool; 4], max_audio_ms: i64, n_targets: c_int, targets: *const *const c_char,
}
#[repr(C)]
struct VadSessionParams { size: u64, n_threads: i32 }
#[repr(C)]
struct VadResult { size: u64, n_probs: i32, first_frame: i64, n_segments: i32 }

type Init = unsafe extern "C" fn(*mut c_void);
type Open = unsafe extern "C" fn(Ptr, *const c_void, *mut Ptr) -> c_int;
type Text = unsafe extern "C" fn(Ptr) -> *const c_char;

pub struct Offline {
    lib: Library,
    asr: Ptr,
    asr_session: Ptr,
    vad: Ptr,
    vad_session: Ptr,
    /// Two-letter codes the recognizer knows.
    pub languages: Vec<String>,
}

fn check(status: c_int, what: &str) -> Result<()> {
    if status == 0 { Ok(()) } else { Err(format!("transcribe.cpp: {what} failed with status {status}").into()) }
}

/// Copies a string owned by the library.
unsafe fn copy(p: *const c_char) -> String {
    if p.is_null() { String::new() } else { unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned() }
}

impl Offline {
    /// # Safety
    /// The library must be the verified 0.6.0 build: its structs and signatures are assumed here.
    pub unsafe fn open(dll: &Path, asr: &Path, vad: &Path) -> Result<Self> {
        use libloading::os::windows::{LOAD_LIBRARY_SEARCH_DEFAULT_DIRS, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR, Library as WinLibrary};
        if ![dll, asr, vad].iter().all(|p| p.is_absolute() && p.is_file()) {
            return Err("the second model needs existing absolute paths".into());
        }
        let lib: Library = unsafe { WinLibrary::load_with_flags(dll, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS)? }.into();
        let mut this = Self { lib, asr: null_mut(), asr_session: null_mut(), vad: null_mut(), vad_session: null_mut(), languages: Vec::new() };
        unsafe {
            let version = copy(this.get::<unsafe extern "C" fn() -> *const c_char>("version")?());
            if version != VERSION { return Err(format!("expected transcribe.cpp {VERSION}, got {version}").into()); }
            let dir = path(dll.parent().ok_or("the DLL has no folder")?)?;
            check(this.get::<unsafe extern "C" fn(*const c_char) -> c_int>("init_backends")?(dir.as_ptr()), "loading the backends")?;
            this.asr = this.load(asr, BACKEND_VULKAN)?;
            this.vad = this.load(vad, BACKEND_CPU)?;
            let mut p = SessionParams { size: 0, n_threads: 0, kv_type: 0, n_ctx: 0 };
            this.init("session_params_init", &mut p)?;
            check(this.get::<Open>("session_init")?(this.asr, (&raw const p).cast(), &mut this.asr_session), "opening the recognizer")?;
            let mut p = VadSessionParams { size: 0, n_threads: 0 };
            this.init("vad_session_params_init", &mut p)?;
            p.n_threads = 1; // the detector is tiny
            check(this.get::<Open>("vad_session_init")?(this.vad, (&raw const p).cast(), &mut this.vad_session), "opening the voice detector")?;
            let mut c = Capabilities { size: 0, sample_rate: 0, n_languages: 0, languages: null(), max_timestamp_kind: 0,
                                       flags: [false; 4], max_audio_ms: 0, n_targets: 0, targets: null() };
            this.init("capabilities_init", &mut c)?;
            check(this.get::<unsafe extern "C" fn(Ptr, *mut Capabilities) -> c_int>("model_get_capabilities")?(this.asr, &mut c), "reading the languages")?;
            for i in 0..usize::try_from(c.n_languages)? {
                this.languages.push(copy(*c.languages.add(i)).split('-').next().unwrap_or_default().to_lowercase());
            }
        }
        Ok(this)
    }

    unsafe fn get<T: Copy>(&self, name: &str) -> Result<T> {
        Ok(unsafe { *self.lib.get::<T>(format!("transcribe_{name}\0").as_bytes())? })
    }

    /// Fills a struct with the library's defaults, including its size.
    unsafe fn init<T>(&self, name: &str, value: &mut T) -> Result<()> {
        unsafe { self.get::<Init>(name)?((value as *mut T).cast()) };
        Ok(())
    }

    unsafe fn load(&self, file: &Path, backend: c_int) -> Result<Ptr> {
        let mut p = LoadParams { size: 0, backend: 0, device: null_mut(), no_mmap: false, metadata_only: false };
        let mut model = null_mut();
        unsafe {
            self.init("model_load_params_init", &mut p)?;
            p.backend = backend;
            let load: unsafe extern "C" fn(*const c_char, *const LoadParams, *mut Ptr) -> c_int = self.get("model_load_file")?;
            check(load(path(file)?.as_ptr(), &p, &mut model), "loading a model")?;
        }
        Ok(model)
    }

    /// Text and detected language of one utterance. No language means automatic.
    pub fn transcribe(&mut self, pcm: &[f32], language: Option<&str>) -> Result<(String, String)> {
        let language = language.map(CString::new).transpose()?;
        // SAFETY: the handles live as long as self, the strings are copied before the next call.
        unsafe {
            let mut p: RunParams = std::mem::zeroed();
            self.init("run_params_init", &mut p)?;
            p.language = language.as_ref().map_or(null(), |l| l.as_ptr());
            let run: unsafe extern "C" fn(Ptr, *const f32, c_int, *const RunParams) -> c_int = self.get("run")?;
            check(run(self.asr_session, pcm.as_ptr(), c_int::try_from(pcm.len())?, &p), "recognition")?;
            Ok((copy(self.get::<Text>("full_text")?(self.asr_session)).trim().to_owned(),
                copy(self.get::<Text>("detected_language")?(self.asr_session))))
        }
    }

    /// Voice probabilities of the frames completed by this audio. The detector keeps its own stream.
    pub fn voice(&mut self, pcm: &[f32]) -> Result<Vec<f32>> {
        // SAFETY: as above, the probabilities are copied before the next call.
        unsafe {
            let feed: unsafe extern "C" fn(Ptr, *const f32, c_int) -> c_int = self.get("vad_stream_feed")?;
            check(feed(self.vad_session, pcm.as_ptr(), c_int::try_from(pcm.len())?), "voice detection")?;
            let mut r = VadResult { size: 0, n_probs: 0, first_frame: 0, n_segments: 0 };
            self.init("vad_result_init", &mut r)?;
            check(self.get::<unsafe extern "C" fn(Ptr, *mut VadResult) -> c_int>("vad_get_result")?(self.vad_session, &mut r), "voice detection")?;
            let probs = self.get::<unsafe extern "C" fn(Ptr) -> *const f32>("vad_probs")?(self.vad_session);
            if r.n_probs <= 0 || probs.is_null() { return Ok(Vec::new()); }
            Ok(slice::from_raw_parts(probs, r.n_probs as usize).to_vec())
        }
    }
}

fn path(p: &Path) -> Result<CString> { Ok(CString::new(p.to_str().ok_or("path is not UTF-8")?)?) }

impl Drop for Offline {
    fn drop(&mut self) {
        // SAFETY: sessions before their models, each handle once.
        unsafe {
            for (name, handle) in [("session_free", self.asr_session), ("vad_session_free", self.vad_session),
                                   ("model_free", self.asr), ("model_free", self.vad)] {
                if !handle.is_null() && let Ok(free) = self.get::<unsafe extern "C" fn(Ptr)>(name) { free(handle); }
            }
        }
    }
}
