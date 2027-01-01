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

1. Open the [latest release](https://github.com/massimomazzariol/subspell/releases/latest), download the `.msi` file (43 MB) and start it. It asks nothing, needs no administrator and opens the app when it is done.
2. Windows warns, because the file is not signed: **More info**, then **Run anyway**.
3. In the app, at **Models**, press **Download all** (2,6 GB, only once).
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

## The models do the work

Subspell itself recognizes no speech. It catches the sound, hands it to speech models and puts their answers on the screen in time. How good the captions are in your language depends mostly on these models. They are free to use, made by others, and you download them in the app with one click:

| Model | What it does | Languages | Download |
|---|---|---|---|
| Nemotron 3.5, by NVIDIA | Writes each word at once and hears which language is spoken | 28 | 1,0 GB |
| Cohere Transcribe 2.0, by Cohere | Corrects each sentence, every second while someone speaks and once more at the pause | 14 | 1,4 GB |
| TinyASR, by Telegram | Writes in place of Nemotron where nobody corrects | 8 | 0,1 GB |
| Nemotron 3 diarization, by NVIDIA | Tells the voices apart, for the colors | any | 0,1 GB |

Only the first is needed. Each has its own switch. When a better model for a language appears, it can take the place of an old one.

## Languages

All 29 languages had the same test, each with 20 sentences read aloud by different people, on the real app with everything switched on and the language left on automatic:

| Language | Written by | Corrected | Wrong words | Result |
|---|---|---|---|---|
| Italian | Nemotron | yes | 1,2 % | Very good |
| Spanish | Nemotron | yes | 1,4 % | Very good |
| Korean | Nemotron | yes | 2,7 % * | Very good |
| Japanese | Nemotron | yes | 2,8 % * | Very good |
| German | Nemotron | yes | 3,1 % | Very good |
| Portuguese | Nemotron | yes | 3,4 % | Very good |
| Dutch | Nemotron | yes | 3,6 % | Very good |
| Polish | Nemotron | yes | 3,6 % | Very good |
| Vietnamese | Nemotron | yes | 3,6 % | Very good |
| French | Nemotron | yes | 4,3 % | Very good |
| English | Nemotron | yes | 5,6 % | Very good |
| Chinese | Nemotron | yes | 5,7 % * | Very good |
| Greek | Nemotron | yes | 5,8 % | Very good |
| Slovak | TinyASR | no | 6,1 % | Good |
| Turkish | TinyASR | no | 7,2 % | Good |
| Ukrainian | TinyASR | no | 7,3 % | Good |
| Russian | TinyASR | no | 9,5 % | Good |
| Arabic | Nemotron | yes | 10,3 % | Good |
| Czech | TinyASR | no | 12,0 % | Good |
| Hindi | Nemotron | no | 13,5 % | Usable |
| Bulgarian | Nemotron | no | 15,9 % | Usable |
| Romanian | Nemotron | no | 24,4 % | Needs tuning |
| Swedish | Nemotron | no | 25,9 % | Needs tuning |
| Finnish | Nemotron | no | 29,9 % | Needs tuning |
| Hungarian | Nemotron | no | 31,7 % | Needs tuning |
| Croatian | Nemotron | no | 32,7 % | Needs tuning |
| Estonian | Nemotron | no | 32,9 % | Needs tuning |
| Danish | Nemotron | no | 33,4 % | Needs tuning |
| Norwegian | Nemotron | no | 39,5 % | Needs tuning |

\* Wrong characters, because these languages are written without spaces or count words in another way.

- **Very good, good:** ready for daily use. **Usable:** you can follow, with mistakes. **Needs tuning:** you get the topic, but every third or fourth word is wrong.
- **The correction makes the difference.** All languages at the top have it. Those at the bottom wait for a better model.
- **This is clear speech.** Films and conversation are harder, see below. 20 sentences are a small test: a difference of one or two points means nothing.
- Switching between languages was tested with German, English and French. After a change to or from a language that is not corrected, the app needs 6 to 17 words to notice.

Do you speak one of these languages? [Tell us how it does](https://github.com/massimomazzariol/subspell/issues), above all in those that need tuning.

## Difficult sound

Clear speech is the easy part. Wrong words in percent, lower is better:

| Sound | Without correction | With correction |
|---|---|---|
| Languages that keep changing | 27,0 | **5,0** |
| Conversation, 1 hour | 12,9 | **6,1** |
| English words inside another language | 11,9 | **6,6** |
| Imitated film, film sound 10 dB below the voices | 26,4 | **12,5** |
| The same, film sound as loud as the voices | 33,6 | **20,9** |

These sets are small, and so far most of their speech is German, so other languages can differ. The films are speech mixed with film sound, not real films. In them a word reaches its final form 0,6 s after it was spoken on average. Every trial, also the failed ones: [Experiments](docs/EXPERIMENTS.md).

## Known limits

- **Loud scenes lose words.** When music and effects are as loud as the voices, about one word in five is wrong or missing, against one in twenty in calm speech. Most of these words do not appear at all. Taking the music away before listening was tried and made it worse.
- **A whole film is not free of mistakes.** Whispering, shouting and several people at once are the hardest parts.
- At the very start, before anyone has said a full sentence, whispered words can appear in foreign letters.
- Answers of one or two words are often wrong, about one word in four.
- A short sentence can, rarely, come out in the wrong language.
- Eight languages still need tuning, see [Languages](#languages).
- Translation is unfinished and not in the installed app. See the [Roadmap](docs/ROADMAP.md#later-translation).

## What it needs

- Windows 11.
- A graphics card with Vulkan and about 2,6 GB of free memory. Without correction 1,2 GB is enough. If the card is too slow for everything, the app does less by itself, so that the words stay in time. Without a suitable card the processor takes over, without correction and voice colors.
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

## License

Free software under the [GNU GPL 3](LICENSE) or later. You may use, change and pass it on. Whoever passes on a changed version must offer its source code and keep the credits. For closed products there is a paid commercial license. Details: [License and credits](NOTICE.md).

## Built on

[Live Subtitles](https://github.com/Nymbo/Live-Subtitles) by Nymbo, NVIDIA Nemotron 3.5 with [parakeet.cpp](https://github.com/mudler/parakeet.cpp), [TinyASR](https://github.com/dkaraush/tinyasr) by Telegram, Cohere Transcribe 2.0 with [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp), and Silero VAD. All sources and licenses: [How it works](docs/DESKTOP.md#sources-and-licenses).
