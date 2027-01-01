# Experiment log

Every trial that shaped the product, including the ones that failed. Newest first. The first trials, up to 22 December 2026, are not published.

All measurements: the same Windows 11 PC with a fast graphics card.

## 2027-01-01: the same test for 29 languages (two mistakes found and repaired)

`tools/bench_languages.py`: the first 20 different sentences of the FLEURS test set in each language, joined with 1 s between them, through the real engine at twice the speed, language on automatic. "Before" is the engine of 0.2.0 (Japanese and Chinese: after their repair). "Without" is the live model alone. Japanese, Chinese and Korean are counted by character.

| Language | Before | Wrong words % | Wrong letters % | Without | Words |
|---|---|---|---|---|---|
| Italian | 1,2 | 1,2 | 0,2 | 6,3 | 491 |
| Spanish | 1,4 | 1,4 | 0,7 | 17,0 | 483 |
| Korean | 2,7 | 2,7 | 2,7 | 11,4 | 913 |
| Japanese | 2,8 | 2,8 | 2,8 | 15,5 | 995 |
| German | 3,1 | 3,1 | 0,7 | 5,3 | 450 |
| Portuguese | 3,4 | 3,4 | 1,9 | 8,3 | 554 |
| Dutch | 3,6 | 3,6 | 0,9 | 17,1 | 445 |
| Polish | 3,6 | 3,6 | 1,3 | 7,5 | 333 |
| Vietnamese | 3,6 | 3,6 | 2,3 | 11,0 | 591 |
| French | 4,3 | 4,3 | 1,0 | 9,2 | 601 |
| English | 5,6 | 5,6 | 3,7 | 7,6 | 446 |
| Chinese | 5,7 | 5,7 | 5,7 | 17,2 | 667 |
| Greek | 5,8 | 5,8 | 3,0 | 48,2 | 496 |
| Slovak | 85,7 | 6,1 | 1,9 | - | 378 |
| Turkish | 24,2 | 7,2 | 2,1 | - | 376 |
| Ukrainian | 69,9 | 7,3 | 2,3 | - | 356 |
| Russian | 7,4 | 9,5 | 2,8 | - | 391 |
| Arabic | 10,3 | 10,3 | 2,4 | 18,2 | 417 |
| Czech | 81,6 | 12,0 | 3,6 | - | 392 |
| Hindi | 13,5 | 13,5 | 5,5 | - | 527 |
| Bulgarian | 87,1 | 15,9 | 3,9 | - | 473 |
| Romanian | 82,7 | 24,4 | 8,1 | - | 504 |
| Swedish | 94,0 | 25,9 | 7,9 | - | 348 |
| Finnish | 100,8 | 29,9 | 8,9 | - | 355 |
| Hungarian | 56,6 | 31,7 | 9,8 | - | 385 |
| Croatian | 57,3 | 32,7 | 8,5 | - | 452 |
| Estonian | 68,0 | 32,9 | 8,2 | - | 316 |
| Danish | 95,8 | 33,4 | 14,3 | - | 476 |
| Norwegian | 86,3 | 39,5 | 22,4 | - | 451 |

- **The correction wrote over languages it does not know.** The model card of Nemotron says 17 to 31 % for these languages in the step the app uses, the app had up to 101 %. The Swedish "Många tyska bakverk har också mandlar" became "werk haar ook zo'n mandlar". The rule that keeps the live words if both models disagree was not enough: related languages share too many letters.
- **Repair:** the small words of the live model tell the language, now in 23 languages, and the alphabet in the others (`language.rs`). Over the texts of the test, the rule never took one of the corrected languages for a foreign one. The other way round it was wrong only in Estonian, for 12 % of the words. After a change of language it needs 6 to 17 words (median), in Estonian 29. The first version looked at fewer words and let single Swedish sentences through: 39,7 instead of 25,9 %.
- **TinyASR** took Ukrainian for Russian and was not used for Czech and Slovak, although it knows all three. Now it writes them.
- **Japanese and Chinese:** the live model gives a whole sentence as one word. It came a second time after its correction, and the screen found no place to break the line. Before the repair Japanese had 13,1 % wrong characters.
- **Russian is worse than before**, 9,5 instead of 7,4 %: one sentence of 20 was taken for Ukrainian and written with its letters.
- **Nothing lost elsewhere:** languages that keep changing 4,8 % (5,0 before), film scene at 10 dB 12,5 % (11,9 to 12,5 before).
- **What it does not say:** read sentences, one clip at a time. Films, noise and conversation were measured mostly in German.

## 2027-01-01: TinyASR inside the app (built, where nobody corrects)

It must be told the language, so the small words of Nemotron tell it ("und", "nicht"). In clips of one language this chose the wrong one in 0 to 2 %. It writes German, French, Polish, Russian and Turkish. In English, Spanish, Italian and Portuguese it was no better, Japanese and Chinese are not built in.

The real engine, spoken language on automatic, wrong words in percent with TinyASR / without. "Changed" is how many words were taken back from the screen.

| Stream | Not corrected | Corrected | Changed, corrected |
|---|---|---|---|
| Podcast, 12 min | **10,9** / 16,9 | - | - |
| Podcast, 2 min | **11,7** / 17,8 | 9,4 / 9,4 | 125 / 97 |
| German with film sound, 6 clips | **13,7** / 28,6 | 8,7 / 11,2 | 141 / 102 |
| Film scene that switches languages, 10 dB | **20,7** / 26,8 | 11,9 / 12,5 | 323 / 175 |
| Languages switching, 0,8 s apart | 31,3 / 31,7 | 5,0 / 5,3 | - |
| French read | 8,7 / 9,4 | 5,4 / 4,7 | - |
| Polish read | 27,1 / 29,2 | 8,3 / 8,3 | - |
| Russian read, nobody corrects it | 11,7 / 13,3 | **6,3** / 11,1 | 76 / 68 |
| Turkish read, nobody corrects it | - | **28,2** / 39,8 | 124 / 104 |

- **With the correction** the text ends about as good without TinyASR, but more words change and most settle later: 0,65 s against 0,28 s on average in the podcast. The same with corrections only at the pauses, as on a slow graphics card. So TinyASR rests while the second model works, and the numbers are those without it again.
- **The price without the correction:** in 12 min of podcast, 675 words were taken back instead of 424, and a word stands for good after 0,44 s instead of 0,09 s on average.
- **A film with music has no pause.** The first version changed between the two models only at a pause and kept all sound until then. Now it changes at once, and keeps at most 60 s.
- **Small sets:** most have 100 to 490 words each. In the clips with film sound, 2,5 points are 4 words.
- **The start was taken for a slow processor.** In a second round with other clips, TinyASR switched itself off in 5 of 30 streams and never came back: whoever starts in the middle first has to hear up to 60 s again. Now it hears at most 10 s again, writes once it is less than 1 s behind, and after a real pause tries again. The table below is after that.
- **Turkish** has whole sentences of invented Latin capitals, with and without TinyASR: the second model writes over them although it does not know the language. Repaired later, see above.
- **Guessing among all languages** with every small word counting the same confused Spanish, French and Italian. A word that several languages have now counts less.

Second round, mostly other clips, spoken language on automatic, not corrected, wrong words in percent:

| Stream | With TinyASR | Without |
|---|---|---|
| Another podcast, 12 min | **9,6** | 14,7 |
| German read | **11,0** | 21,2 |
| German talk | **11,5** | 18,6 |
| German, several voices | **23,4** | 31,9 |
| German, echo | **16,6** | 27,2 |
| German whispers (synthetic) | **19,2** | 28,7 |
| German, voices in the background | **21,5** | 26,0 |
| German with film sound | **16,2** | 19,6 |
| German with English words | 20,1 | 20,5 |
| French read | **9,0** | 14,8 |
| French with English words | 19,2 | **13,0** |
| Polish read | **8,0** | 18,8 |
| Russian read | **8,6** | 13,1 |
| Turkish read | 16,0 | 18,2 |
| Languages switching, 0,3 s apart | **21,6** | 25,0 |
| Imitated film, 30 min, five languages, no pause | **28,9** | 33,8 |

- **Exactly the same with and without** in English, Italian, Spanish, Portuguese and Japanese, and nothing written in 20 clips without speech.
- **With the correction** the same mistakes as without in German and in switching languages. In an imitated film of 6 min it woke up for Russian: 12,6 against 13,2 %.
- **Sound eight times as fast**, for a processor that is too slow: it pauses, and the text is the one of Nemotron.
- **Memory** stayed the same for 30 min.
- **French with English words** is the one set that gets worse.
- **Dutch was taken out again:** 14,6 against 13,8 %, and twice the work for the processor (0,6 of a core).

## 2026-12-31: TinyASR of Telegram as the live model

Apache 2.0, Rust, about 35 MB for each group of languages, runs on the processor alone. Commit `c2e03f2`, German and French in one file. It takes exactly one language, which was given to it here. Nemotron found the language itself; on the sets where it was given too, it was no better overall.

Wrong words in percent, the same clips, live text at the end of each clip:

| Set | TinyASR | Nemotron 3.5 q8_0 | Cohere (correction) |
|---|---|---|---|
| German read | **7,5** | 11,0 | 2,6 |
| German talk | **11,0** | 16,1 | 9,2 |
| German, film sound 5 dB below | **14,2** | 24,0 | 3,3 |
| German whispers (synthetic) | **12,2** | 22,6 | 3,2 |
| German, short answers (69 words) | 39,1 | 44,9 | 20,3 |
| German with English words | 17,2 | 16,7 | 5,5 |
| French with English words | 22,7 | **15,5** | 9,9 |
| English real | 15,3 | 15,7 | 7,4 |
| Languages switching, 0,8 s apart | 38,6 | **23,1** | - |

Long streams, German given, Nemotron in the real engine without correction:

| Stream | TinyASR | Nemotron 3.5 |
|---|---|---|
| Podcast, 5 min | **9,5** | 18,0 |
| German book, 2,8 min | **6,9** | 14,3 |
| German with film sound, 2,6 min | **23,2** | 34,2 |
| Film scene that switches languages, 10 dB | 38,1 | **26,8** |
| The same, 0 dB | 43,2 | **34,8** |

- **Delay** of a correct word, in sound time without computing: median 0,08 s against 0,36 s, slowest 10 % 0,64 against 0,60 s. But the slowest 1 % took 3,2 s against 0,8 s, and twice as many words change after they appeared (71 against 37 in 100).
- **Load:** 0,25 to 0,30 of one processor core, one step at most 0,34 s. No graphics card. Slower processors not measured.
- **No words invented** in 22 clips without speech, as with Nemotron.
- **Its language finder** was right in 82 % of the German clips after 3 s of speech and 88 % after 5 s, all other languages 94 and 97 %. Too often wrong to choose the language alone.
- **Conclusion:** better than Nemotron when the language is known and stays the same, worse when it changes. Inside the app: see above.

## 2026-12-28: a slow graphics card, and less memory (built)

On slow graphics cards, such as those inside a processor, the captions of 0.1.0 fell behind after about 20 s. A test that plays the sound six times as fast leaves the graphics card a sixth of the time, and shows the same: podcast, 3 min, all three models.

| | Words late, median | slowest 10 % | Wrong words |
|---|---|---|---|
| 0.1.0, six times | 2,83 s | 2,99 s | 9,8 % |
| Now, six times | 0,02 s | 0,06 s | 8,5 % |
| Now, nine times | 0,06 s | 0,49 s | 8,5 % |

- **Cause:** the sentence is written again every second while it grows, up to 20 s long. That took 250 ms of graphics time for each second of sound, more than the other two models together (about 200).
- **At the start** the live model is timed on 2 s of silence. If it needs more than a quarter of the time, there are no drafts, and the voices are told apart in steps of 1,04 s instead of 0,32 s, a third of the work. 95 % of the time is then given to the same voices as before.
- **While it runs,** when sound waits longer than 0,6 s for over a second, the drafts go first, then the voice colors, then the correction. At nine times the speed the voices went after 38 s of sound, and the correction stayed. Drafts and correction are tried again after a minute without delay.
- On a fast card nothing changes: nothing given up at normal and at twice the speed.

**Smaller model files.** Each model exists in several sizes. Wrong words in percent:

| Model | Audio | Before | Smaller |
|---|---|---|---|
| Live, Nemotron 3.5 | 8 sets, 3503 words, real engine | 14,9 (f16) | **14,9 (q8_0)**, 15,0 (q4_k) |
| Correction, Cohere | 17 sets, 327 min | 7,36 (Q8_0) | 7,38 (Q5_K_M), **7,39 (Q4_K_M)** |

The voice model in q8_0 gives 99,5 % of the time to the same voices as in f16 (109 s, two recordings). The live model in q4_k would save 250 MiB more, but made more mistakes in the English film (31,3 against 24,2 %, only 198 words), so it was not taken.

| | 0.1.0 | Now |
|---|---|---|
| Download | 4,0 GB | 2,5 GB |
| Graphics memory, all models | 4117 MiB | 2594 MiB |
| Graphics memory, without correction | 1702 MiB | 1139 MiB |

Slow cards were imitated this way, not measured themselves.

## 2026-12-25: correcting while someone still speaks (built)

Until now a sentence was corrected only after a pause, so in long sentences wrong words stayed for up to 20 s. Now Cohere writes the utterance again every second while it goes on, and at every breath of 0,2 s. While someone speaks, only words that two drafts in a row wrote alike are shown. If the live model hears nothing for 2 s, the drafts are shown without it. The final text after the pause is made as before.

Real engine at real time, `SPEED=1 tools/bench_live.py`. "Right after": how long after a word was spoken its final form stands on the screen for good, in seconds.

| | Imitated film, 4 min: mean | slowest 10 % | Podcast, 2 min: mean | slowest 10 % |
|---|---|---|---|---|
| Correction only after a pause | 1,41 | 6,40 | 0,58 | 0,59 |
| Drafts every second | 0,96 | 3,01 | 0,30 | 0,61 |
| Also where the live model hears nothing (chosen) | 0,57 | 1,80 | 0,30 | 0,62 |
| Drafts every 0,5 s | 0,48 | 1,26 | 0,28 | 0,77 |

- **Wrong words stay the same**, 12,5 and 10,1 % in every row: this makes captions right sooner, not more exact.
- **Every 0,5 s is not taken:** little gain for nearly twice the drafts in the film, and the live words wait longer for the graphics card (99 %: 37 against 2 ms in the film, 51 against 28 ms in the podcast).
- **Before and after on eight more sets** (no speech, whispers, language switches, Russian, Turkish, Italian book, English film, Japanese, at twice real time): the same wrong words in all, none invented without speech. Russian and Turkish gain nothing, Cohere does not know them. In Japanese hardly anything changes.
- **Found on the way:** if the first line of a long sentence had left the screen, the whole correction was refused. Now the part still on screen is corrected.

## 2026-12-23: film-length run (passed, one open question)

`desktop/film.py`, the real app, a German conversation of 112 minutes played through Windows.

| Measure | Result |
|---|---|
| Interruptions of listening | 0 |
| Words shown / in the human transcript | 16732 / 16285 |
| Word error rate against that transcript | 14,0 % |
| Median delay of confirmed words, first and last 10 min | 0,7 s, 0,7 s |
| Graphics memory, first and last 10 min | 1668 MiB, 1668 MiB |
| Memory, first and last 10 min | 476 MiB, 532 MiB |
| Processor | 0,5 % of the machine |
| Audio queue, 99 % and worst | 14,5 ms, 23,8 ms |

- The capture lost nothing while the recording played. 13 gaps came in the last half second, after its end, in silence.
- Memory grew about 3,5 MiB every 10 minutes after the first hour. The test itself keeps every block and word, which can explain it; not separated from the app.
- **Bug found and fixed:** with the mouse over an empty overlay the status text ("Starting...") was not painted, because our paint function required two arguments the original treats as optional. A test now compares both.
- **Open:** the process ended with exit code 5 after writing its results. Two runs of 60 s ended with 0, with and without the paint fix, but the pointer was not over the overlay in either. Windows recorded no crash. The audio output was being changed around that time; whether that matters is not known.

## 2026-12-23: why the app felt slow

Real app, isolated settings, no playback. Seconds from launch.

| Version | Settings window visible | Listening |
|---|---|---|
| Before | 6,0 | 7,9 |
| Model check remembered | 6,0 | 6,0 |
| Settings window opened as a dialog | 1,4 | 2,3 |

- **Python was not the cause.** Imports take 0,3 to 0,5 s.
- **Model check, 6,4 s.** SHA-256 of 1,7 GB at every launch. The result is now stored and reused until the file's size or times change. Libraries are still hashed at every launch.
- **First window, 5,0 s.** For a plain window Qt 6,12 calls `Direct3DCreate9` to identify the graphics card, and AMD's driver waits 5 s there. Found with a native stack sample. An empty Qt window has the same delay, a raw Win32 window does not. `Dialog`, `Tool` and `SplashScreen` windows skip the query.
- **Tried without effect:** explicit window position, Fusion style, accessibility off, `nowmpointer`, input method off, `QT_OPENGL=desktop` and `software`.
- **Wrong guess, corrected by measurement:** that hashing froze the window. Removing it left the freeze unchanged.

## 2026-12-23: look and menus

- The night scene inherited from the original project is replaced by voices drawn as colored sound. See [STYLE-GUIDE.md](STYLE-GUIDE.md).
- Tray menu: 11 entries reduced to 5. Media lookup, video files and jobs do not exist in this version; the log folder moved to Settings, Listening.

## 2026-12-23: automatic level for the recognizer (accepted)

The capture follows the Windows volume on some outputs, so a low volume cost words. `ls-live` now raises quiet audio in its own copy before every model. What is heard does not change.

Nemotron 3.5 Q8 streaming, right context 3, 42 clips in German, Italian, French and English (1201 words) plus 12 clips without speech. Word error rate in percent, `tools/bench_level.py`:

| Volume | Untouched | Old leveler | Wide | Calm 10 s | Calm 30 s |
|---|---|---|---|---|---|
| Full | 15,0 | 15,3 | 17,6 | 16,5 | 16,6 |
| -25 dB | 16,5 | 15,7 | 16,9 | 15,4 | 15,6 |
| -40 dB | 26,6 | 27,1 | 15,5 | 15,5 | 15,5 |
| -55 dB | 49,5 | 49,5 | 15,2 | 15,7 | 15,6 |

- No variant invented a word where nobody speaks.
- The old leveler ignored everything below -62 dBFS and stopped at 24 dB of gain, so it did nothing where help is needed.
- "Wide" aims at -23 dBFS with a 2,5 s release. "Calm" acts only below -35 dBFS and releases slowly.
- At full volume this variant made 15 more deletions than untouched audio. Cause, found clip by clip: faint noise before a voice was raised by up to 53 dB, then the voice started and `tanh` squeezed it for about 0,3 s. One French clip lost half a sentence. The same gain without `tanh` removed the difference (46 deletions, 47 untouched, 62 with `tanh`).
- **Final version: a limiter instead of `tanh`.** It checks the peak of each 20 ms before raising it and never lets it pass 0,5. Repeated on 126 clips, 3498 words:

| Volume | Untouched | With `tanh` | Limiter (chosen) | Limiter, 0,05 s attack |
|---|---|---|---|---|
| Full | 15,3 | 15,6 | 14,8 | 14,8 |
| -45 dB | 28,1 | 14,5 | 14,3 | 14,6 |

- Stronger compression ("Wide") was worse at full volume. An equalizer was not tried: a low volume lowers all frequencies alike.
- Real app, sample at -45 dB, version with `tanh`: the old engine garbled the Italian and French sentences, the new one wrote all four correctly with 34 dB of gain.
- This corrects an earlier conclusion that the model is level-invariant. That test stopped at -49 dBFS.

## 2026-12-23: sample button

"Play a sample" in the settings window plays four FLEURS sentences (English, German, Italian, French; CC-BY 4.0, see `desktop/sample-license.txt`) and captions them with the real engine. Checked in the real app: all four sentences correct, subtitles switched on if hidden, listening started if off.

What building it showed:

- **Fast language switches are a real weakness.** With 0,8 s between sentences Nemotron 3.5 garbles or drops the French one, and Nemotron Unified loses the start or the whole of sentences. With 1,8 s the app closes each utterance and all four are correct. The sample uses 1,8 s. To do: a test set with fast switches.
- **Capture follows the Windows volume on this HDMI output.** The same file arrived with a peak of 0,023 and later 0,075, against 0,77 in the file. To do: streaming tests at low level.
- **At 1/32 of the level** the current engine mostly lost 5 of 32 sentences, against 1 of 32 at full level (eight start offsets, 0,8 s pauses). All or most of the losses are the French sentence. Too small a test to choose a remedy.
- **False alarm:** the first runs captioned only English because the test script forced that language. The app itself starts with automatic detection and saves it.

## 2026-12-23: recognition models

**First round complete: whole clips, no streaming.** 2369 clips, 7,9 h, one common runtime (transcribe.cpp 0.6.0, Vulkan, Q8). Word error rate in percent. "Hard" is German under voices, film sound, echo, speed, low level, phone band and synthetic whisper. "Mixed" is German with English words.

| Model | German read | German talk | German hard | German mixed | English real | Others read | Languages | VRAM MiB |
|---|---|---|---|---|---|---|---|---|
| Cohere Transcribe 2.0 | 2,6 | 9,1 | 6,8 | 5,5 | 7,5 | 3,1 | 14 | 2298 |
| GigaAM multilingual v2 (language given) | 3,8 | 11,0 | 7,4 | 8,1 | 10,5 | 3,6 | 21 | 800 |
| Qwen3-ASR 1.7B | 3,8 | 12,8 | 12,6 | 14,4 | 9,0 | 5,4 | 30 | 2326 |
| Cohere Transcribe 2.0 nano | 3,9 | 9,6 | 10,9 | 7,3 | 8,0 | 4,8 | 14 | 536 |
| Whisper large v3 | 3,9 | 8,9 | 14,0 | 11,4 | 10,7 | 4,8 | 100 | 1957 |
| Canary 1B v2 (language given) | 4,2 | 8,8 | 15,6 | 15,5 | 10,9 | 4,5 | 25 | 1163 |
| Parakeet Ultra | 4,4 | 8,4 | 10,5 | 8,7 | 9,6 | 4,2 | 25 | 745 |
| Whisper large v3 turbo | 4,7 | 8,4 | 15,6 | 10,5 | 9,9 | 5,2 | 100 | 905 |
| Parakeet TDT v3 | 4,8 | 10,2 | 17,5 | 9,9 | 11,4 | 4,9 | 25 | 724 |
| Nemotron Unified | 5,2 | 13,6 | 20,7 | 12,7 | 12,2 | 5,1 | 25 | 718 |
| Parakeet primeLine | 5,9 | 9,9 | 14,4 | 8,8 | 11,6 | 5,9 | 25 | 724 |
| Qwen3-ASR 0.6B | 6,5 | 14,6 | 19,2 | 17,4 | 10,1 | 9,3 | 30 | 1047 |
| Nemotron 3.5 streaming (family in use) | 10,3 | 15,1 | 24,3 | 15,6 | 15,5 | 10,8 | 28 | 738 |

- Nemotron 3.5 is last or nearly last everywhere. It is built for captions that appear while someone speaks; the streaming round decides whether there is something better. The app uses F16 in another runtime, this is Q8.
- "Others read" covers only the tested languages each model knows, so compare it with the language count beside it.
- GigaAM and Canary cannot detect the language and were told it. Their figures are flattered, and the app would need another way to find the language.
- Words written where nobody speaks: Whisper turbo 99, Whisper large 46, Cohere 2.0 2, primeLine 1, all others 0.
- Speeds are not listed: other GPU tests ran during some of these runs, so they must be measured again.

**Second round: streaming, and decoding at pauses.** Two more sets: `switch-03` and `switch-08`, German, French or English, German with 0,3 or 0,8 s between sentences. "Pause 0,5" cuts the clip with Silero VAD wherever nobody speaks for 0,5 s and decodes each part alone.

| Run | German read | Talk | Film sound | Whisper | Mixed | Switch 0,3 | Switch 0,8 | English real |
|---|---|---|---|---|---|---|---|---|
| Nemotron 3.5 streaming, right 3 | 11,0 | 16,1 | 24,0 | 22,6 | 16,7 | 24,9 | 23,1 | 15,7 |
| Nemotron Unified streaming, default | 5,8 | 12,4 | 16,1 | 12,2 | 16,2 | 22,6 | 17,7 | 11,6 |
| Parakeet Ultra, whole clip | 4,4 | 8,4 | 10,2 | 7,4 | 8,7 | 22,2 | 21,0 | 9,6 |
| Parakeet Ultra, pause 0,2 | 6,0 | 9,7 | 14,1 | 16,8 | 8,8 | 9,4 | 9,2 | 12,4 |
| Parakeet Ultra, pause 0,5 | 4,6 | 9,1 | 11,1 | 13,7 | 8,8 | 9,2 | 8,3 | 10,9 |
| Cohere 2.0 nano, whole clip | 3,9 | 9,6 | 7,8 | 6,5 | 7,3 | 26,1 | 25,3 | 8,0 |
| Cohere 2.0 nano, pause 0,5 | 4,0 | 9,9 | 10,6 | 12,7 | 7,7 | 10,8 | 8,3 | 9,1 |
| Cohere 2.0, whole clip | 2,6 | 9,1 | 3,6 | 2,9 | 5,5 | 22,9 | 22,8 | 7,5 |
| Cohere 2.0, pause 0,5 | 2,9 | 9,4 | 4,5 | 8,7 | 5,6 | 8,4 | 6,7 | 8,5 |

- **With several languages in one recording every model drops whole sentences**, Whisper almost half of the words. Decoding at pauses removes most of that loss.
- **0,5 s is better than 0,2 s.** It costs little on ordinary speech and saves nearly as much at the switches. These clips have soft sentence endings, so a gap of 0,3 s is often longer for the VAD.
- **The VAD misses whispers** (synthetic ones here). To do: a lower threshold.
- Streaming delay of Nemotron 3.5, median and 90 %: right 0 and 3: 360 ms, 520 and 600; right 6: 440 and 760; right 13: 680 and 1240. More look-ahead gains less than one point on read speech. Unified at its default: 1600 and 2080 ms.
- Unified with 160 ms chunks is as fast as Nemotron 3.5 (320 ms) but fails with voices behind the speaker (72,7 % against 36,3 %).

**Third round: settings of the streaming models.** German, word error rate in percent, delay from the end of a word to its first correct appearance.

| Run | Delay median ms | 90 % | Read | Talk | Voices at 10 dB | Film sound | Mixed | VRAM MiB |
|---|---|---|---|---|---|---|---|---|
| Nemotron 3.5, right 0 | 360 | 520 | 12,0 | 16,7 | 40,6 | 25,6 | 18,7 | 759 |
| Nemotron 3.5, right 3 (setting in use) | 360 | 600 | 11,0 | 16,1 | 36,3 | 24,0 | 16,7 | 760 |
| Nemotron 3.5, right 6 | 440 | 760 | 10,3 | 15,7 | 31,1 | 21,6 | 16,1 | 761 |
| Nemotron 3.5, right 13 | 680 | 1240 | 10,2 | 15,2 | 28,6 | 20,5 | 15,3 | 765 |
| Unified, 160 ms | 320 | 480 | 10,8 | 15,9 | 72,7 | 34,2 | 19,5 | 740 |
| Unified, 320 ms | 560 | 720 | 8,2 | 14,5 | 57,1 | 22,7 | 17,7 | 742 |
| Unified, 560 ms | 880 | 1200 | 6,5 | 12,8 | 42,7 | 18,3 | 18,3 | 745 |
| Unified, 1040 ms | 1600 | 2080 | 5,8 | 12,4 | 36,7 | 16,1 | 16,2 | 751 |
| Voxtral Realtime 4B Q4, default | 1160 | 1560 | 5,9 | 10,3 | 37,2 | 25,3 | 13,2 | 3607 |

- Nemotron 3.5 stays the best choice for words that appear at once. Right 6 costs 80 ms at the median and is better in every column: a candidate to replace right 3.
- Voxtral is rejected: five times the memory, three times the delay, no better with noise. On read speech: shorter delay (3 steps) 8,8, longer (12 steps) 5,0, Q8 instead of Q4 5,5 with 5390 MiB.
- **Telling the model the language** changes little: Cohere 2.0 2,6 and 2,6 on read speech, 5,5 and 5,8 on mixed; Nemotron 3.5 streaming 11,0 and 11,3, with voices 36,3 and 33,8. Unified, whole clips, gains on talk (13,6 to 10,8). Automatic detection stays.
- With the language given, some models invent more where nobody speaks: Whisper turbo 178 words, Qwen3 1.7B 60, Whisper large 35, Cohere nano 25.

**Direction:** Nemotron 3.5 writes at once, Cohere 2.0 rewrites the sentence after a pause of 0,5 s. Built, see the last section. Parakeet Ultra, with 25 languages, is a candidate for those Cohere does not know.

**Speed**, whole clips of German, nothing else on the graphics card. Times real time: Cohere 2.0 nano 165, primeLine 139, Parakeet TDT v3 139, Ultra 138, Unified 137, Nemotron 3.5 84, Canary 82, Cohere 2.0 68, Qwen3 0.6B 59, GigaAM 36, Qwen3 1.7B 36, Whisper turbo 34, Whisper large 24.

**Deleted after their last test** to free the disk: Voxtral Q4 and Q8, Whisper large and turbo, Qwen3 0.6B and 1.7B, Canary, primeLine, Parakeet TDT v3, Unified Q8. Kept: Nemotron 3.5, Cohere 2.0, Parakeet Ultra, Silero VAD. Deleted later: Cohere nano and GigaAM (best with loud voices behind the speaker, 19,8 against 29,2 for Ultra, but it cannot detect the language). `bench_fetch.py` downloads everything again.

Scripts: `tools/bench_fetch.py`, `bench_corpus.py`, `bench_asr.py`, `bench_all.py`, `bench_report.py`.

## 2026-12-23: correction after a pause (built)

Nemotron 3.5 writes at once. Silero VAD finds the utterances, Cohere Transcribe 2.0 Q8 writes each one again and the caption is replaced. Code: `crates/live/src/second.rs`, `crates/inference/src/offline.rs`, `desktop/revision.py`.

**Where to cut.** Cohere 2.0 alone, 260 clips, word error rate in percent. "Soft" also accepts a pause of 0,2 s once the utterance is that long.

| Rule | German read | Talk | Film sound | Whisper | Mixed | Switch 0,3 | English real |
|---|---|---|---|---|---|---|---|
| Pause 0,5 s | 3,3 | 10,8 | 5,4 | 12,5 | 5,4 | 8,8 | 10,8 |
| Soft after 6 s | 4,5 | 11,8 | 5,4 | 12,8 | 5,6 | 8,4 | 11,3 |
| Soft after 4 s | 5,1 | 12,7 | 7,5 | 13,4 | 5,8 | 8,7 | 12,2 |
| Soft after 6 s, voice from 0,3 | 4,4 | 11,6 | 5,7 | 9,7 | 5,3 | 8,4 | 10,5 |
| Pause 0,4 s, soft after 6 s, voice from 0,3 | 4,9 | 11,9 | 6,0 | 10,6 | 5,4 | 8,9 | 10,3 |

Cutting early costs words, a lower voice threshold saves whispers. Chosen: pause 0,5 s, soft only after 10 s, voice from 0,3. This exact combination was measured only in the engine, below. One call takes 130 ms at the median, 285 ms at most.

**The real engine, both models together** (`tools/bench_live.py`, clips joined into one stream, faster than real time):

| Audio | Live only | Two models |
|---|---|---|
| German read (20 clips, voice from 0,5) | 11,7 | 4,2 |
| German podcast, 5 min | 17,9 | 11,1 |
| German with film sound, 10 clips | 33,8 | 11,8 |
| German whisper (synthetic), 10 clips | 31,1 | 14,9 |
| Languages switching after 0,3 s, 8 clips | 24,4 | 6,7 |
| Russian (Cohere does not know it), 8 clips | 13,0 | 13,0 |
| Turkish (Cohere does not know it), 8 clips | 21,4 | 21,4 |
| No speech, 22 clips | no words | no words |

- These sets are small, 228 to 765 words where counted. The direction is clear, the decimals are not.
- **Delay in the real app at real time:** 0,65 to 0,69 s after the voice, 1,5 s for the first utterance. With another job on the graphics card 1,0 to 1,25 s.
- **The live captions do not wait.** Queue at most 108 ms at eight times real time.
- **Languages Cohere does not know stay as they are:** if fewer than 30 % of the letters agree, the live text is kept. A sentence Nemotron missed completely has nothing to compare with, so in such a language invented words are possible.
- **Very short sounds:** "うん?" and "Oh." appeared where Nemotron had heard nothing, 0,3 s long and with a voice probability above 0,8. What only the second model hears is now added from 0,6 s on.
- The translation line follows the corrected sentence, unless someone already speaks again.

**Reviews by Codex and agy.** Accepted: own process, cutting by voice and not by words, a limit for late results, the language check, a capture queue of 10 s instead of 1,3 s, following a change of the Windows default output, corrected translation, automatic level for the CPU, DirectML and Enhanced engines too. Not accepted: "reserved lines stay after translation is turned off" (the original code resets them). Following the default output is not tested on a real change.

**Automatic level after loud sound** (a point from the reviews). 12 s of loud sound without speech, then a clip 20 dB quieter, 42 clips, 1201 words, `tools/bench_level.py raw,limit,limit5,limit3 <volume> 1 loud`:

| Volume | Untouched | Release 10 s (before) | 5 s | 3 s (chosen) |
|---|---|---|---|---|
| Full | 16,7 | 17,2 | 17,5 | 18,7 |
| -20 dB | 29,8 | 23,7 | 21,6 | 19,2 |
| -35 dB | 51,4 | 24,5 | 23,3 | 21,8 |

Ordinary speech, 126 clips, 3498 words, does not change: at full volume 14,8 with 10 s and 14,9 with 3 s, at -45 dB 14,3 and 14,4. The price is 1,5 points at full volume right after loud sound; the gain is 4,5 and 2,7 points at low volume. All these differences are inside the uncertainty of the small set, but the low volumes agree with each other.

## 2026-12-23: does context help, and how good is the transcript?

Idea: the sentences before tell the language and the topic, so a hum in German speech should not become a Japanese word. Two whole podcast episodes, 229 minutes, 1156 utterances cut as in the app, `tools/bench_context.py`. Word error rate in percent against the published transcript:

| Episode | Cohere, automatic | Cohere, told German | Parakeet Ultra |
|---|---|---|---|
| Microorganisms, 118 min | 6,3 | 6,2 | 6,4 |
| Stellarator, 111 min | 7,9 | 7,8 | 7,4 |

- **Language: only below one second.** Told and automatic differ in 34 of the 67 utterances up to 1 s and in none from 1 to 4 s. Letters of another alphabet: 3 utterances of 0,3 s, none when told German. Always telling the language is not possible, films mix them.
- **Built:** in speech with Latin letters, a word in another alphabet is dropped if the live model did not hear it. A whole utterance from 2 s on is believed.
- **Topic vocabulary: not worth it.** Cohere accepts none in this runtime (Nemotron and Ultra do). Of 1459 topic words said, 21 are missing, 1,4 %, and several of those are spellings ("wieviele").
- **The published transcript is tidied.** Of the words the app writes and the transcript does not have, Ultra heard 690 of 1212 the same way. So a good part of the "errors" was really said, and the true error rate is lower than the table. Two models can also share a mistake, so this is a sign and not a proof.
- **More look-ahead for the live model is not pursued.** Earlier tests found it worse on short turns, and Cohere now writes the final text.

## 2026-12-23: film-length run with both models (passed)

`desktop/film.py <recording> silent`: the real app with correction and voice colors, the same 112 minutes, fed to the engine in real time instead of played.

| Measure | One model, this morning | Both models |
|---|---|---|
| Word error rate against the published transcript | 14,0 % | 7,8 % |
| Interruptions of listening | 0 | 0 |
| Delay of confirmed words, first and last 10 min | 0,7 s, 0,7 s | 0,6 s, 0,6 s |
| Correction after the voice, median, first and last 10 min | none | 0,57 s, 0,54 s |
| Graphics memory | 1668 MiB | 3955 MiB, constant |
| Memory, first and last 10 min | 476, 532 MiB | 982, 1035 MiB |
| Processor | 0,5 % of the machine | 0,6 % |
| Audio queue, 99 % and worst | 14,5, 23,8 ms | 15,4, 140,5 ms |
| Exit code | 5 | 0 |

- 661 utterances corrected, none late, no errors. 25 very short sounds and 3 words in another alphabet were kept out.
- 811 of the 1271 counted errors are words the transcript does not have. More than half of such words were also heard by a third model, see the section above.
- The first column was played through Windows and the second was not, so the capture from a real output was not part of this run.
- Memory still grows about 5 MiB every 10 minutes. The test keeps every block and word itself; not separated from the app.
- The exit code 5 of the first run did not come back.

## 2026-12-23: audiobooks, and the language of short sentences

Audiobooks are read from a known text, so every word of the reference was said (Multilingual LibriSpeech, CC-BY 4.0, `bench_fetch.py books`). Real engine, word error rate in percent:

| Audiobooks | Live only | Two models |
|---|---|---|
| German, 20 clips, 692 words | 13,9 | 4,5 |
| Italian, 15 clips, 479 words | 20,9 | 8,4 |
| French, 15 clips, 663 words | 14,5 | 4,1 |

Old spellings in the books count as errors, mostly in Italian.

**Cohere can slip into another language.** In a German book "etwa zweitausend Meilen zurück" became "It was 2000 miles in Suruk". Of 230 German book utterances 3 slipped like this, all of 2 s or less, plus 2 sounds under 0,7 s. In 229 minutes of podcast none did above one second. Over all words it hardly shows (4,8 against 4,8 when told the language), but such a sentence is nonsense to read.

**Built:** the last longer utterance tells the language by its small words ("der", "the", "les"). A sentence up to 2,5 s that does not look like that language is written a second time, told the language, and the version closer to the live words is taken. So a real "Thank you" in a German film stays.

**Result in the real engine.** 100 German clips, 27 minutes, 3413 words: 10,9 live, 5,0 with both models. The rule fired 3 times and repaired two of the three slips ("you're a million in saving" is "ein Millionen sehen" again). The "Suruk" sentence stays wrong, because the live model heard English there too. It never fired on real changes of language (`switch-03`, 8 clips: 27,0 live, 5,0 with both), on German with English words (11,9 and 6,6) or on short turns (44,9 and 23,2, only 69 words).

**Languages the second model does not know.** On 60 Russian sentences, read speech, whole clips: Parakeet Ultra 6,6 % wrong words, the live model as the app runs it 12,1 %. So Ultra as a third model would nearly halve the errors there, for about 0,75 GB more graphics memory and a way to choose between the two. It does not know Turkish. Not built.

## 2026-12-23: the real Windows output, and a screen that goes to sleep

**Failed first.** Two hours of a German conversation played through the HDMI output of the screen. After 32 minutes the screen went to sleep, Windows removed its audio output (error 0x88890004), and the app fell back to the old engine without correction and stayed there.

**Fixed.** `ls-live` opens the output again and waits if there is none (`follow` in `capture.rs`). The models stay loaded. An output that never opened, or audio that was dropped, still ends the engine as before.

**Checked in the real app** by switching the screen off for 30 s: 3 s later it listened to the other output, 2 s after the screen came back it listened to the screen again, and captions went on. The same test confirms that the app follows a changed Windows default output, which was untested until now. The sound itself stops with the output; that is up to the player.

**Fallback engines** with the automatic level, one English whisper of 12 s through Windows: DirectML 0 of 24 words wrong, processor 1 of 24.

**Repeated and passed.** One hour of the same conversation through the HDMI output, screen kept awake as a player does (`research/evidence/film/20261223-211256`): one single "live" state, no sound discontinuity, exit 0. Wrong words 12,9 % live, 6,1 % after correction. 219 sentences corrected, none late, no errors, median 0,38 to 0,49 s, worst 0,74 s. Caption delay the same at the end as at the start (0,4 s).

Memory of both engine processes stayed level. The Python part grew by about 23 MiB in the hour. That was the test, not the app: without storing measurements it stayed between 804 and 807 MiB over 30 minutes of the same recording (fed at four times the speed).

## 2026-12-24: an imitated film, 4 minutes

`tools/bench_live.py scene:<dB>`: German conversation and clips that switch between German and French or English, over the music and effects of a film (Tears of Steel) that never stop. The number says how far the film sound is below the voices. Wrong words in percent, 488 words, so differences of one or two points mean nothing.

| Film sound below the voices | Live only | Two models |
|---|---|---|
| 20 dB | 25,0 | 13,7 |
| 10 dB | 26,4 | 12,5 |
| 5 dB | 28,1 | 12,7 |
| 0 dB, as loud as the voices | 33,6 | 20,9 |

**Found and fixed:** with loud music the captions began with an invented Japanese word. Words in another alphabet that only the second model heard are dropped when the speech before was in Latin letters, but at the start there was no speech before. They are now dropped there too, up to 2 s.

## 2026-12-24: the engine died when the screen went to sleep

**Found in the log of a night of use.** After 1 h 43 min the engine ended with code 101 and the app went on for eight hours with the old engine, without correction. Cause: when the audio output disappears the engine writes a warning. The app has no console, so its error output was a pipe that nobody reads, and `eprintln!` panics there. Reproduced: exit 1 with a console, 101 without. The test of 23 December ran with a console and could not see it.

**Fixed.** Warnings can no longer end the engine (`ls_core::warn`). They go to `engine.log` in the log folder. An engine that ran for a minute and then fails is started again instead of giving way to the old one. Checked by killing it in the real app: back in 1 s, same engine, with correction. The same now holds when the graphics card stalls for 10 s ("audio transport aborted"), which used to stop the captions until they were turned on by hand. That case happened when three test engines ran beside the app; its restart was not provoked again.

## 2026-12-24: ideas of Codex and agy for films

Both read the code and advised without running it. Measured one engine at a time, wrong words in percent:

| | Now | More audio around a sentence (0,25 s) | More sensitive voice detector (0,2) |
|---|---|---|---|
| Film, 0 dB | 20,7 | 20,3 | 21,5 |
| Film, 10 dB | 12,5 | 11,7 | 12,3 |
| Whispers | 10,9 | 11,6 | 11,6 |
| Invented words in 8 clips without speech | 0 | 0 | 0 |

- **Neither is taken.** The differences are 2 to 4 words of 488, less than chance.
- **The rule that keeps the live words if both models disagree (30 %)** was named by both as a cause of errors in films. In both film scenes it did not act once, so changing it gains nothing there. On whispers it acted 3 times; not looked into.
- **What is wrong in loud scenes is missing words**, 63 of 101 errors at 0 dB.
- **Mixing 5,1 sound ourselves** gains nothing on this computer: Windows delivers two channels, the player has already mixed.
- **The language Cohere heard** is always empty in this runtime, so it cannot tell the source of a translation.

## 2026-12-24: translation into a chosen language

Only the target is chosen. The source is told for each phrase by its common words (`language_of` in `desktop/translation.py`). Whole FLEURS sentences: German 99 %, English 99 %, Italian 95 % right, none taken for another language that has a translator. Pieces of six words: 81, 78 and 62 %, the rest is "not sure" and keeps the language before. A phrase already in the target language, or in one without translator, gets no line.

**Found and fixed on the way:** after a sentence was corrected, the translator still got the uncorrected words, sometimes for several sentences. Now only words newer than the last correction are translated, the corrected sentence always is, and fewer than three new words do not push it away.

Present translators, 60 FLEURS sentences each, `tools/bench_translate.py old`, chrF (letters in common with one human translation, 0 to 100): German to Italian 52,0, English to Italian 55,4, German to English 67,4.

**Candidate, not measured yet:** Hy-MT3 1.8B of Tencent (Apache 2.0, 102 languages, needs only the target, 1,3 or 1,9 GB, runs on Vulkan with llama.cpp).

## 2026-12-25: captions while Windows is muted

Loopback of an output follows the volume and mute on some outputs. Loopback of all processes (Windows 10 2004 or newer) takes the sound before both. Same sample, Windows muted, LG HDR 4K output, both captures at once for 9 s: peak 0,0000 against 0,7106. In the app, 20 s: 0 words against 33.

Taken as an option, off by default (`muted`, "Captions while muted"), because it hears every program on every output and "Listen to" no longer applies. Not measured: accuracy against the normal capture at a good volume, a whole film, and a program turned down in the Windows mixer.

## 2026-12-25: new models looked at, none tested

- **VoxNexus-ASR** (arXiv 2612,14803): streaming, 24 to 28 million parameters, but only Chinese and English.
- **VibeVoice-ASR-Streaming** (arXiv 2609,02812): knows German, but the smaller of two versions has 1,5 billion parameters, and the paper gives 1,5 to 2 s of delay.
- **TranscribePsy-250M** (arXiv 2612,01891): 25 languages, not streaming, learned from Parakeet TDT v3, which was already behind here.

## 2026-12-25: taking music and effects away first (rejected)

MRX (MERL, 30,5 million parameters, MIT) splits a soundtrack into speech, music and effects. The imitated film, 4 minutes, 488 words, went through it before the real engine, so both models heard the result. Wrong words in percent, in brackets the missing words:

| Film sound below the voices | Untouched | Speech only | Speech and 20 % of the rest |
|---|---|---|---|
| 0 dB | 20,7 (63) | 25,0 (63) | 21,7 (61) |
| 10 dB | 12,5 (18) | 17,4 (50) | 18,4 (60) |

- **No missing word comes back** in the loud scene, and in the medium one three times as many go missing. It also takes 0,4 s on the processor for a sentence of 5 s. Model deleted.
- Not tested: MRX in front of the second model only, and Inworld Voice Isolator, which needs PyTorch and names no support for AMD cards.

## 2026-12-25: listening to one program

Two players at once, German in the chosen one, English in the other, both at -50 dB, in the real app: only the German appeared. After the chosen player was closed and started again, the captions went on by themselves. Some words at the very start were wrong, not looked into. Not tested on real browsers or calls.

## 2026-12-26: words in foreign letters

In a real film English words came out in Hindi letters ("and if you look" as "एंड इफ यू लुक"). The live model does this, the second one hardly: it writes the sound in the wrong alphabet for 0,2 to 15 s.

**Fix (`alphabet.rs`):** live words in an unexpected alphabet stay hidden until the second model has written the sentence, or until 2,5 s of such speech without a break, because then it may be real. If the second model writes the sentence in expected letters, its text replaces them.

Old and new engine on the same audio, both models. "Foreign" counts words with foreign letters, seen on the screen at any time and left in the final text:

| Audio | Wrong words, old and new | Foreign on screen | Foreign in the final text |
|---|---|---|---|
| German, then German in loud babble | 24,5, 24,5 % | 4, **0** | 0, 0 |
| German, then whispered German | 7,9, 7,9 % | 4, **0** | 0, 0 |
| German, then German with echo | 3,8, 3,8 % | 4, **0** | 0, 0 |
| Real English | 5,7, 5,7 % | 0, 0 | 0, 0 |
| German, French and English in turns | 10,2, 10,2 % | 0, 0 | 0, 0 |
| Imitated film, sound as loud as the voices | 20,7, 20,7 % | 0, 0 | 0, 0 |
| Russian, 12 clips | 11,9, 11,9 % | meant to be there | meant to be there |
| Japanese, Chinese | 3,7 and 29,3 %, unchanged | meant to be there | meant to be there |

- **Rejected on the way:** believing the second model as soon as its text had a clear language. It writes Russian as something close to Polish ("Pomimo seremowań w sredu"), and Russian got worse, from 6,6 to 22,4 %. Polish is now believed against Cyrillic only after Polish speech.
- **Not solved:** whispering at the very start of a session. Nothing was said before that could tell the language, and the second model hears nothing useful there either. 7 such words stay in 15 whispered clips.
- **Seen, not changed:** on Russian the second model often runs into its length limit, which takes long. At four times the normal speed it fell behind and was switched off. Not seen at normal speed, not tested for long.

## 2026-12-26: an app without setup

PyInstaller folder with the Rust engine, 236 MB, installer 42 MB, without models. Found by starting it, not by the tests: the build had packed the OpenSSL of another program from the PATH, and the app stopped with an error window. The build now sees only the libraries of its own Python and of Windows.

A download was stopped after 66 MB and went on to the end, 200 MB in 10 s, with the right hash.

Installed into a test folder, started and uninstalled again: every file there, nothing left behind, models kept.

**Without a graphics card:** the live model alone keeps up on a fast processor (sound waits 30 ms at most in 99 of 100 cases), with about four processor cores busy. A weaker processor was not tried.

**The `.msi` replaced a first installer made with Inno Setup.** Tried: a silent installation, one with its progress window, an update with the app running (Windows closed it by itself), and the removal. Models kept, no administrator needed. A check of the Windows version inside the package was dropped: it refused Windows 11.
