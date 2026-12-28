//! ABI 11 Sortformer streaming. The ASR and diarizer have separate contexts.
use super::{Free, Kind, Model, Ptr};
use ls_core::Result;
use serde_json::{Value, json};
use std::{path::Path, ptr::null_mut};

#[repr(C)]
struct Segment {
    speaker: i32,
    start: f32,
    end: f32,
}
type Feed = unsafe extern "C" fn(Ptr, *const f32, i32, i32, *mut *mut Segment, *mut i32) -> i32;
type Active = unsafe extern "C" fn(Ptr, *mut *mut Segment, *mut i32) -> i32;

pub struct Diarizer {
    model: Model,
    stream: Ptr,
    feed: Feed,
    active: Active,
    release: unsafe extern "C" fn(*mut Segment),
    close: Free,
}

impl Diarizer {
    /// # Safety
    /// Requires the trusted, pinned ABI 11 DLL and diarization weights.
    pub unsafe fn open(dll: &Path, path: &Path, latency: i32) -> Result<Self> {
        let model = unsafe { Model::load(dll, path)? };
        let lib = &model.api._library;
        // Resolve all functions before creating a stream so lookup failures cannot leak it.
        unsafe {
            let kind: Kind = *lib.get(b"parakeet_capi_model_kind\0")?;
            if kind(model.ctx.as_ptr()) != 2 {
                return Err("expected diarization weights".into());
            }
            let begin: unsafe extern "C" fn(Ptr, i32) -> Ptr =
                *lib.get(b"parakeet_capi_diarize_stream_begin_latency\0")?;
            let feed = *lib.get(b"parakeet_capi_diarize_stream_feed\0")?;
            let active = *lib.get(b"parakeet_capi_diarize_stream_active\0")?;
            let release = *lib.get(b"parakeet_capi_free_diar_segments\0")?;
            let close = *lib.get(b"parakeet_capi_diarize_stream_free\0")?;
            let stream = begin(model.ctx.as_ptr(), latency);
            if stream.is_null() {
                return Err(model.error().into());
            }
            let mut diar = Self {
                model,
                stream,
                feed,
                active,
                release,
                close,
            };
            // Compile the first 320 ms Vulkan dispatch before WASAPI starts.
            diar.feed(&[0.; 16640])?;
            let fresh = begin(diar.model.ctx.as_ptr(), latency);
            if fresh.is_null() {
                return Err(diar.model.error().into());
            }
            (diar.close)(diar.stream);
            diar.stream = fresh;
            Ok(diar)
        }
    }

    fn segments(&self, pcm: Option<&[f32]>) -> Result<Vec<Value>> {
        let mut p = null_mut();
        let mut n = 0;
        // The API owns each returned array until free_diar_segments.
        unsafe {
            let status = match pcm {
                Some(x) => (self.feed)(
                    self.stream,
                    x.as_ptr(),
                    x.len().try_into()?,
                    0,
                    &mut p,
                    &mut n,
                ),
                None => (self.active)(self.stream, &mut p, &mut n),
            };
            let result = if status != 0 || n < 0 || (n > 0 && p.is_null()) {
                Err(self.model.error().into())
            } else {
                Ok((0..n)
                    .map(|i| {
                        let s = &*p.add(i as usize);
                        json!([s.speaker, s.start, s.end])
                    })
                    .collect())
            };
            (self.release)(p);
            result
        }
    }

    pub fn feed(&mut self, pcm: &[f32]) -> Result<Value> {
        let closed = self.segments(Some(pcm))?;
        let active = self.segments(None)?;
        Ok(json!([closed, active]))
    }
}

impl Drop for Diarizer {
    fn drop(&mut self) {
        unsafe { (self.close)(self.stream) }
    }
}
