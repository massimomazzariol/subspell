//! ABI 11 adapter. The caller must verify the trusted DLL hash before loading.
#![deny(unsafe_op_in_unsafe_fn)]
#[cfg(windows)] pub mod nemo;
#[cfg(windows)] pub mod offline;
pub mod diar;
use libloading::Library;
use ls_core::{Result, validate_result};
use serde_json::Value;
use std::{ffi::{CStr, CString, c_char, c_int, c_void}, path::Path, ptr::NonNull};

type Ptr = *mut c_void;
type Load = unsafe extern "C" fn(*const c_char) -> Ptr;
type ErrorGlobal = unsafe extern "C" fn() -> *const c_char;
type ErrorContext = unsafe extern "C" fn(Ptr) -> *const c_char;
type Free = unsafe extern "C" fn(Ptr);
type FreeString = unsafe extern "C" fn(*mut c_char);
type Begin = unsafe extern "C" fn(Ptr, *const c_char) -> Ptr;
type Json = unsafe extern "C" fn(Ptr) -> *mut c_char;
type Feed = unsafe extern "C" fn(Ptr, *const f32, c_int) -> *mut c_char;
type Kind = unsafe extern "C" fn(Ptr) -> c_int;
type Batch = unsafe extern "C" fn(Ptr, *const f32, *const c_int, c_int, c_int, c_int, *const c_char) -> *mut c_char;
struct Api {
    load: Load, load_error: ErrorGlobal, last_error: ErrorContext,
    free: Free, free_string: FreeString, kind: Kind, begin: Begin,
    info: Json, feed: Feed, finalize: Json, stream_free: Free, batch: Batch,
    // Keep the module loaded for all copied function pointers.
    _library: Library,
}
impl Api {
    unsafe fn open(path: &Path) -> Result<Self> {
        #[cfg(windows)]
        let library: Library = {
            use libloading::os::windows::{Library as WinLibrary, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR, LOAD_LIBRARY_SEARCH_DEFAULT_DIRS};
            // Absolute trusted path; sibling native dependencies and system search directories.
            unsafe { WinLibrary::load_with_flags(path, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS)? }.into()
        };
        #[cfg(not(windows))]
        let library = unsafe { Library::new(path)? };
        macro_rules! symbol { ($name:literal, $ty:ty) => {{
            // Signatures taken from the supplied header and existing ctypes wrapper.
            unsafe { *library.get::<$ty>(concat!("parakeet_capi_", $name, "\0").as_bytes())? }
        }}; }
        let abi = symbol!("abi_version", unsafe extern "C" fn() -> c_int);
        let version = unsafe { abi() };
        if version != ls_core::ABI { return Err(format!("expected ABI {}, got {version}", ls_core::ABI).into()); }
        Ok(Self {
            load: symbol!("load", Load), load_error: symbol!("load_error", ErrorGlobal),
            last_error: symbol!("last_error", ErrorContext), free: symbol!("free", Free),
            free_string: symbol!("free_string", FreeString), kind: symbol!("stream_kind", Kind),
            begin: symbol!("stream_begin_lang", Begin), info: symbol!("stream_info_json", Json),
            feed: symbol!("stream_feed_json", Feed), finalize: symbol!("stream_finalize_json", Json),
            stream_free: symbol!("stream_free", Free), batch: symbol!("transcribe_pcm_batch_json_lang", Batch),
            _library: library,
        })
    }
}
// Error strings are borrowed from the native context; copy before any other native call.
fn error_text(p: *const c_char) -> String {
    if p.is_null() { return "native error (no message)".into(); }
    // Only called with the error pointers returned by the trusted API.
    unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned()
}
struct NativeString<'a> { ptr: NonNull<c_char>, api: &'a Api }
impl Drop for NativeString<'_> { fn drop(&mut self) { unsafe { (self.api.free_string)(self.ptr.as_ptr()) } } }
pub struct Model { ctx: NonNull<c_void>, api: Api }
impl Model {
    /// # Safety
    /// The caller must trust the library and its dependencies and verify ABI/signatures.
    /// Native code can violate Rust memory safety. Set PARAKEET_DEVICE before launching.
    pub unsafe fn open_trusted(dll: &Path, model: &Path) -> Result<Self> {
        let this = unsafe { Self::load(dll, model)? };
        let kind = unsafe { (this.api.kind)(this.ctx.as_ptr()) };
        if kind != 1 { return Err(format!("expected cache-aware stream kind 1, got {kind}").into()); }
        Ok(this)
    }
    unsafe fn load(dll: &Path, model: &Path) -> Result<Self> {
        if !dll.is_absolute() || !model.is_absolute() || !dll.is_file() || !model.is_file() {
            return Err("DLL and model must be existing absolute paths".into());
        }
        let model_path = CString::new(model.to_str().ok_or("model path is not UTF-8")?)?;
        let api = unsafe { Api::open(dll)? };
        let raw = unsafe { (api.load)(model_path.as_ptr()) };
        let ctx = NonNull::new(raw).ok_or_else(|| error_text(unsafe { (api.load_error)() }))?;
        Ok(Self { ctx, api })
    }
    /// # Safety
    /// As `open_trusted`, for any model kind (offline, cache-aware or buffered).
    pub unsafe fn open_any(dll: &Path, model: &Path) -> Result<Self> { unsafe { Self::load(dll, model) } }
    pub fn stream_kind(&self) -> i32 { unsafe { (self.api.kind)(self.ctx.as_ptr()) } }
    /// Offline (full-context) batch transcription of 16 kHz mono clips: a JSON array of
    /// {"text","words","tokens"} documents, one per clip.
    pub fn transcribe(&mut self, clips: &[&[f32]], language: &str) -> Result<Value> {
        let lang = CString::new(language)?;
        let lengths: Vec<c_int> = clips.iter().map(|c| c_int::try_from(c.len())).collect::<std::result::Result<_, _>>()?;
        let samples: Vec<f32> = clips.concat();
        let n = c_int::try_from(clips.len())?;
        // The concatenation length equals the sum of `lengths`, the API precondition.
        let raw = unsafe { (self.api.batch)(self.ctx.as_ptr(), samples.as_ptr(), lengths.as_ptr(), n, ls_core::SAMPLE_RATE as c_int, 0, lang.as_ptr()) };
        let value = self.json(raw)?;
        if value.as_array().map(Vec::len) != Some(clips.len()) { return Err("native batch result does not match clip count".into()); }
        Ok(value)
    }
    fn error(&self) -> String { error_text(unsafe { (self.api.last_error)(self.ctx.as_ptr()) }) }
    fn json(&self, raw: *mut c_char) -> Result<Value> {
        let ptr = NonNull::new(raw).ok_or_else(|| self.error())?;
        let owned = NativeString { ptr, api: &self.api };
        let bytes = unsafe { CStr::from_ptr(owned.ptr.as_ptr()) }.to_bytes();
        // Guard is dropped even if UTF-8/JSON decoding fails.
        Ok(serde_json::from_slice(bytes)?)
    }
    pub fn start(&mut self, language: &str) -> Result<Stream<'_>> {
        let lang = CString::new(language)?;
        let raw = unsafe { (self.api.begin)(self.ctx.as_ptr(), lang.as_ptr()) };
        let ptr = NonNull::new(raw).ok_or_else(|| self.error())?;
        Ok(Stream { model: self, ptr, usable: true })
    }
}
impl Drop for Model { fn drop(&mut self) { unsafe { (self.api.free)(self.ctx.as_ptr()) } } }
// Exclusive borrow means a model cannot be dropped or used for another stream while borrowed.
pub struct Stream<'a> { model: &'a mut Model, ptr: NonNull<c_void>, usable: bool }
impl Stream<'_> {
    pub fn info(&self) -> Result<Value> { self.model.json(unsafe { (self.model.api.info)(self.ptr.as_ptr()) }) }
    pub fn feed(&mut self, pcm: &[f32]) -> Result<Value> {
        if !self.usable { return Err("stream finalized or failed".into()); }
        let n = c_int::try_from(pcm.len())?;
        self.usable = false; // No more calls if native state or parsing fails.
        let value = self.model.json(unsafe { (self.model.api.feed)(self.ptr.as_ptr(), pcm.as_ptr(), n) })?;
        validate_result(&value, true)?;
        self.usable = true;
        Ok(value)
    }
    pub fn finalize(&mut self) -> Result<Value> {
        if !self.usable { return Err("stream finalized or failed".into()); }
        self.usable = false;
        let value = self.model.json(unsafe { (self.model.api.finalize)(self.ptr.as_ptr()) })?;
        validate_result(&value, false)?;
        Ok(value)
    }
}
impl Drop for Stream<'_> { fn drop(&mut self) { unsafe { (self.model.api.stream_free)(self.ptr.as_ptr()) } } }
