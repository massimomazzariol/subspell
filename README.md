# Subspell

**Live captions for everything a Windows PC plays: films, videos, calls. On your own computer.**

![Windows 11](https://img.shields.io/badge/Windows-11-3EB0FF)
[![Version](https://img.shields.io/github/v/release/massimomazzariol/subspell?label=version&color=FFC928)](https://github.com/massimomazzariol/subspell/releases/latest)
![Speech stays on the PC](https://img.shields.io/badge/speech-stays_on_the_PC-FF6B4A)
![Vulkan](https://img.shields.io/badge/graphics-Vulkan-B79CFF)
![Rust 1.96](https://img.shields.io/badge/Rust-1.96-C8C8C8)
[![License: GPL 3](https://img.shields.io/badge/license-GPL_3-FF85B8)](NOTICE.md)

![Captions in English, German, Italian and French, written while the voices speak](docs/images/captions.gif)

*The real app on its built-in sample: four sentences, four languages, no setting changed in between.*

- **Fast.** Words appear while they are spoken and are corrected while the speaker goes on.
- **Many languages, also mixed.** The language is found automatically, even when it changes inside a film.
- **Listens to everything or to one program**, also while Windows is muted.
- **A color for each voice.**
- **Private.** No account and no cloud. See [Privacy](docs/GUIDE.md#privacy).

## Install it

1. Open the [latest release](https://github.com/massimomazzariol/subspell/releases/latest), download the `.msi` file (40 MB) and start it. It asks nothing, needs no administrator and opens the app when it is done.
2. Windows warns, because the file is not signed: **More info**, then **Run anyway**.
3. In the app, at **Models**, press **Download all** (2.6 GB, only once).
4. Go to **Listening**, turn on the switch and press **Play a sample**.
5. Drag the captions where you want them.

> [!NOTE]
> Subspell is young. What comes next: [Roadmap](docs/ROADMAP.md).

## Use it

| Keys | |
|---|---|
| `Ctrl+Alt+S` | Turn listening on or off |
| `Ctrl+Alt+H` | Show or hide the captions |
| `Ctrl+Alt+L` | Lock their position |

Every setting, and what to do when no captions appear: **[Guide](docs/GUIDE.md)**.

| | |
|---|---|
| ![Listening page](docs/images/dark-listening.png) | ![Appearance page](docs/images/dark-appearance.png) |
| ![Captions page](docs/images/dark-captions.png) | ![Models page](docs/images/dark-models.png) |

## How good is it

Two models work together. The first writes each word at once. The second writes the sentence again with fewer mistakes, every second while someone speaks and once more at the pause.

A small third one, TinyASR, writes German, French, Polish, Russian and Turkish at once where nobody corrects: when the correction is off, not downloaded or paused, and always in Russian and Turkish. The app hears by itself which language is spoken.

Wrong words in percent, lower is better:

| Audio | First model only | Both |
|---|---|---|
| German audiobooks, 27 min | 10.9 | **5.0** |
| German conversation, 1 hour | 12.9 | **6.1** |
| Languages that keep changing, 8 clips | 27.0 | **5.0** |
| German with English words | 11.9 | **6.6** |
| Imitated film, 4 min, film sound 10 dB below the voices | 26.4 | **12.5** |
| The same, film sound as loud as the voices | 33.6 | **20.9** |

In the imitated film, a word reaches its final form 0.6 s after it was spoken on average, and within 1.8 s in nine cases of ten.

Most sets are small, and the films are speech mixed with film sound, not real films. Every trial, also the failed ones: [Experiments](docs/EXPERIMENTS.md).

## Languages

The first model writes the words at once, in 32 languages. The second, much more exact one corrects them, but knows only 14. In all others you read what the first model wrote.

| | Languages |
|---|---|
| **Written and corrected** | German, English, French, Italian, Spanish, Portuguese, Dutch, Polish, Greek, Arabic, Chinese, Japanese, Korean, Vietnamese |
| **Written, not corrected** | The others the first model knows, such as Russian and Turkish. Expect more mistakes |

Measured so far: mostly German, less English, Italian and French, a few clips of Russian, Turkish and Japanese.

## Known limits

- **Loud scenes lose words.** When music and effects are as loud as the voices, about one word in five is wrong or missing, against one in twenty in calm speech. Most of these words do not appear at all. Taking the music away before listening was tried and made it worse.
- **A whole film is not free of mistakes.** Whispering, shouting and several people at once are the hardest parts.
- At the very start, before anyone has said a full sentence, whispered words can appear in foreign letters.
- Answers of one or two words are often wrong, about one word in four.
- A short sentence can, rarely, come out in the wrong language.
- Translation is unfinished and not in the installed app. See the [Roadmap](docs/ROADMAP.md#later-translation).

## What it needs

- Windows 11.
- A graphics card with Vulkan and about 2.6 GB of free memory. Without correction 1.2 GB is enough. If the card is too slow for everything, the app does less by itself, so that the words stay in time. Without a suitable card the processor takes over, without correction and voice colors.
- 3 GB of free disk space.
- Tested with AMD graphics cards. NVIDIA and Intel should work, too, but are not tested yet.

## Run it from source

Needs [Rust](https://rustup.rs) and [uv](https://docs.astral.sh/uv/). The folder `runtime` with the libraries of the two engines is not in the repository: copy it from an installed app, without `ls-live.exe`, or make it yourself ([Files](docs/DESKTOP.md#files)).

```powershell
uv venv --python 3.13 .venv
uv pip install --python .venv\Scripts\python.exe -r desktop\requirements.txt
.\Subspell.cmd
```

To build the app folder and the installer: [How it works](docs/DESKTOP.md#build-the-installer).

## Read more

| | |
|---|---|
| [Guide](docs/GUIDE.md) | Settings, problems, privacy |
| [Changelog](CHANGELOG.md) | What changed in each version |
| [Roadmap](docs/ROADMAP.md) | What comes next |
| [How it works](docs/DESKTOP.md) | From sound to caption, tests, sources and licenses |
| [Experiments](docs/EXPERIMENTS.md) | Every measurement and why each model was chosen |
| [Contributing](CONTRIBUTING.md) | Report a problem or change the code |

## The name

"Subs" and "spell": the magic one, and the one that writes a word letter by letter.

## License

Free software under the [GNU GPL 3](LICENSE) or later. You may use, change and pass it on. Whoever passes on a changed version must offer its source code and keep the credits. For closed products there is a paid commercial license. Details: [License and credits](NOTICE.md).

## Built on

[Live Subtitles](https://github.com/Nymbo/Live-Subtitles) by Nymbo, NVIDIA Nemotron 3.5 with [parakeet.cpp](https://github.com/mudler/parakeet.cpp), [TinyASR](https://github.com/dkaraush/tinyasr) by Telegram, Cohere Transcribe 2.0 with [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp), and Silero VAD. All sources and licenses: [How it works](docs/DESKTOP.md#sources-and-licenses).
