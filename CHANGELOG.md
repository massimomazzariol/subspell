# Changelog

What changed in each version. The measurements behind it: [Experiments](docs/EXPERIMENTS.md).

## 0.2.0, 1 January 2027

- **A third model for the words, TinyASR by Telegram.** It runs on the processor and writes German, French, Polish, Russian and Turkish where nobody corrects: when the correction is off, not downloaded or paused, and always in Russian and Turkish. The app hears which language is spoken and switches by itself, also in the middle of a film.
- **Result without the correction:** 10.9 instead of 16.9 % wrong words in a German podcast of 12 minutes, 11.5 instead of 18.6 % in a German talk, 8.6 instead of 13.1 % in Russian. French with English words in it is the exception: 19.2 instead of 13.0 %.
- With the correction on, nothing changes in the other languages: TinyASR rests and takes no memory.
- It has its own switch at **Models**. Download: 0.13 GB more.
- **In use now**, on the Models page, shows what runs on the graphics card and what on the processor, with bars for work and memory: colored is this app, gray are the other programs.

## 0.1.1, 28 December 2026

On slow graphics cards, 0.1.0 worked but fell behind after about 20 seconds. This version is made for them.

### Faster on slow graphics cards

- **The cause:** the correction wrote the whole sentence again every second, and the sentence grew up to 20 seconds long. That alone took more of the graphics card than the other two models together.
- **At the start** the app measures the graphics card. On a slow one, sentences are corrected at each pause and not every second, and the voices are told apart in longer steps, with a third of the work.
- **While it runs** the app watches how late the words are. If they wait too long, it gives up the constant corrections first, then the voice colors, then the correction. The corrections come back when there is room.
- **Result** with a graphics card made six times slower: words 0.02 s late instead of 2.8 s. On a fast card nothing changes.

### Less memory

- All three models are now smaller files that make as many mistakes as before: 14.9 % wrong words for the live model in both sizes, 7.4 % for the correction in both.
- Graphics memory with all models: 2.6 GB instead of 4.1 GB. Without correction: 1.1 GB instead of 1.7 GB.
- Download: 2.5 GB instead of 4.0 GB.
- Installer: 40 MB instead of 49 MB, without the parts of Qt the app does not use.

### Models page

- A switch for each model. The drawing below shows at once what is on, loading or off.
- Each model says what it does now: checking the file, loading into memory, in use, paused.
- **In use now:** memory, graphics memory, graphics power and the delay of the words, once a second.

### Coming from 0.1.0

Install it over the old version, then press **Download all** on the Models page once more. When a new model has arrived, the old one is deleted.

## 0.1.0, 27 December 2026

First public version.

- Live captions for everything the PC plays, or for one program, also while Windows is muted.
- Two models together: one writes each word at once, the other corrects it. A third tells the voices apart by color.
- 32 languages, 14 of them corrected, also mixed.
- Everything runs on the PC. Installer for Windows 11, models downloaded in the app.
