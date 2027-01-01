# How the app works

Results and reasons: [EXPERIMENTS.md](EXPERIMENTS.md).

## From sound to caption

1. `ls-live` (Rust, `crates/live`) copies what the chosen Windows output plays, 16 kHz mono. If the default output changes or disappears, as with a sleeping screen, it opens the right one again. With "Captions while muted" it takes the sound of all programs instead, before volume and mute, and with a single program only the sound of its processes (`programs.rs`).
2. `leveler.rs` raises quiet audio in this copy. What you hear does not change.
3. Nemotron 3.5 streaming writes words at once. Sortformer tells the voices apart. Where nobody corrects, TinyASR writes some languages instead, on the processor.
4. A child process, `ls-live --second` (`second.rs`), finds the voices with Silero VAD and Cohere Transcribe 2.0 writes each sentence again. If it fails, the live captions go on.
5. `desktop/` (Python, Qt) draws the captions and replaces corrected sentences. Its window, tray and caption parts in `desktop/live_subtitles` come from Live Subtitles by Nymbo, reduced to what is used.

If the graphics card fails, the same live model runs on the processor. There, correction and voice colors are not available.

## Correction

- While someone speaks, the sentence is written again every second and at every breath of 0,2 s. Only words that two drafts in a row wrote alike are shown. After the pause comes the final text.
- If the graphics card is slow or busy, parts are given up so that the live words stay in time (`load.rs`): first these drafts, then the voice colors, then the correction.
- A sentence ends after 0,5 s without a voice, after 0,2 s once it is 10 s long, and at 20 s at the latest.
- 14 languages. In any other the live text stays. The small words of the live model tell what is spoken (`language.rs`), because in a language it does not know the second model writes nonsense in one that it knows. Until the language is known, only sentences of up to 5 words are corrected.
- Japanese and Chinese have no spaces: each character counts as a word, in the engine and on the screen.
- Sounds under 0,6 s that only the second model heard are dropped, and so are single words in another alphabet.
- Words of the live model in an unexpected alphabet, such as Hindi letters in an English film, stay hidden (`alphabet.rs`). The second model decides. If it cannot, they appear after 2,5 s of speech, because then someone may really speak that language.
- A sentence of up to 2,5 s in an unexpected language is written a second time, told the language of the speech before. The version closer to the live words wins.

## Two live models

TinyASR makes about a third fewer mistakes in German, French, Polish, Russian and Turkish, writes Czech, Slovak and Ukrainian well, too, but it must be told the language and cannot follow a change. In English, Italian, Spanish, Portuguese and Dutch it is not better. So Nemotron listens all the time, and TinyASR writes where it is better (`tiny.rs`).

- It rests while the second model corrects: the text then ends about as good without it, and fewer words change. Czech, Russian, Slovak, Turkish and Ukrainian, which the second model does not know, it always writes.
- The language comes from small words ("und", "nicht") among the newest 10 words of Nemotron. A word that several languages have counts less.
- If the language changes, the text is cut at the quietest moment between the nearest small words of both.
- TinyASR writes the whole sentence again with each new word. Words older than 2 s stay as they are, so that the correction finds them.
- Whoever starts in the middle hears at most 10 s again. Until TinyASR is less than 1 s behind, the words of Nemotron stay.
- If the processor falls 3 s behind, Nemotron goes on alone. TinyASR tries again after a minute, then after two, and so on.
- A language is loaded when it is heard for the first time, about 0,1 GB of memory for each file. With a fixed spoken language that TinyASR does not write, nothing is loaded.

## Files

| | From source | Installed |
|---|---|---|
| Engine `ls-live.exe` | `target/release` | `runtime` beside the app |
| Libraries `parakeet.dll`, `second/` | `runtime` | `runtime` |
| Models, 2,5 GB | `%LOCALAPPDATA%\Subspell\models` | the same |

`desktop/store.py` downloads the models from fixed revisions on Hugging Face. Libraries and models are checked against the SHA-256 in `desktop/engine.py` before they are used. `python tools/bench_fetch.py second` fetches the libraries of the second pass, `packaging/parakeet.py` builds `parakeet.dll` from its public source.

## Build the installer

```powershell
uv pip install --python .venv\Scripts\python.exe pyinstaller
.venv\Scripts\python.exe packaging\build.py
```

Needs Visual Studio with C++ (for the Microsoft runtime libraries) and WiX 5, the last version without a maintenance fee:

```powershell
dotnet tool install wix --version 5.0.2 --tool-path .cache\wix --add-source https://api.nuget.org/v3/index.json
```

The result is an `.msi` in `dist`. It is not signed, so Windows SmartScreen warns at the first start.

## Publish a version

1. Raise `__version__` in `desktop/live_subtitles/__init__.py` and `version` in `Cargo.toml`, write what changed in `CHANGELOG.md`, build, commit and push.
2. Create the release with the tag `v<version>` and the installer from `dist`.

## Settings window

`desktop/settings_view.py` owns the layout, `Settings` in `desktop/main.py` adds the Listening and Captions pages and the list of models. What belongs there: [STYLE-GUIDE.md](STYLE-GUIDE.md).

## Check a change

`PY` stands for `.venv\Scripts\python.exe -B -X utf8`.

| Command | What it does |
|---|---|
| `cargo test --locked --workspace` | Tests of the Rust parts |
| `PY desktop/test_desktop.py` | Tests of the window and captions |
| `python tools/bench_live.py <set>[:clips]` | Wrong words of the real engine, silent and fast |

Close the app first. The unfinished translation is only there from source: `desktop/setup.py` fetches it. German to Italian is converted once with `desktop/prepare_de_it.py`, in an environment that has `transformers` and `torch`.

## Sources and licenses

Check every license again before publishing a build: the terms of the Argos translation packages are not settled. Nemotron 3.5 and Nemotron 3 diarization are under [OpenMDW 1.1](https://openmdw.ai/license/1-1/) according to their pages on Hugging Face (25 December 2026).

| Runtime | Revision and terms | Integration |
| --- | --- | --- |
| [Live Subtitles](https://github.com/Nymbo/Live-Subtitles) by Nymbo | through [this fork](https://github.com/massimomazzariol/Live-Subtitles), 8f5fb3359409b5dbcb48e8185dfa9b1a9713fe58, MIT | Window, tray and caption parts, copied and reduced, in desktop/live_subtitles. PySide6 6.12.0 (LGPL 3). |
| [parakeet.cpp, own fork](https://github.com/massimomazzariol/parakeet.cpp) from [mudler](https://github.com/mudler/parakeet.cpp) | 05fe6a582f0f5f18c4b60689cab5406c64eaf525, MIT | Vulkan DLL, Nemotron streaming ASR and diarization. SHA-256 pins in desktop/engine.py. |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2) and [SentencePiece](https://github.com/google/sentencepiece) | 4.9.3 MIT and 0.2.3 Apache-2.0 | Unmodified wheels, translation from source only. |
| [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) | 0.6.0, unmodified binaries | Second pass: Cohere Transcribe 2.0 (Apache-2.0 according to [Cohere](https://docs.cohere.com/docs/transcribe)) and Silero VAD 6.2. SHA-256 pins in desktop/engine.py. |

[Argos index](https://github.com/argosopentech/argospm-index) supplied [German to English 1.3](https://argos-net.com/v1/translate-de_en-1_3.argosmodel) and [English to Italian 1.0](https://argos-net.com/v1/translate-en_it-1_0.argosmodel). Only tokenizer, model and documentation files are used. Package hashes are in desktop/setup.py. Index licensing does not establish weight redistribution rights. Keep model assets and corpus private pending separate review. Speech sources, authors, licenses and modifications remain in the legacy human corpus manifest.


