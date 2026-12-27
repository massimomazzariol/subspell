//! One local client, one model. Nonzero byte count = f32le PCM, zero = finalize.
use ls_core::{Result, pcm_from_bytes};
use ls_inference::Model;
use std::io::{self, BufRead, Read, Write};
use std::path::Path;

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let [_, dll, model, language] = args.as_slice() else {
        return Err("expected trusted DLL, model and language".into());
    };
    // SAFETY: the desktop launcher pins the ABI 11 DLL and model before spawning.
    let mut model = unsafe { Model::open_trusted(Path::new(dll), Path::new(model))? };
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut buffer = [0; 1280 * 4];
    loop {
        let mut stream = model.start(language)?;
        writeln!(output, "{}", stream.info()?)?;
        output.flush()?;
        loop {
            if input.fill_buf()?.is_empty() {
                return Ok(());
            }
            let mut size = [0; 4];
            input.read_exact(&mut size)?;
            let n = u32::from_le_bytes(size) as usize;
            if n == 0 {
                writeln!(output, "{}", stream.finalize()?)?;
                output.flush()?;
                break;
            }
            let frame = buffer.get_mut(..n).ok_or("oversized PCM block")?;
            input.read_exact(frame)?;
            writeln!(output, "{}", stream.feed(&pcm_from_bytes(frame)?)?)?;
            output.flush()?;
        }
    }
}
