# Roadmap to 0.1.0

What is still open, in working order. Measurements and rejected ideas are in [EXPERIMENTS.md](EXPERIMENTS.md).

## 1. Now: captions as fast and as exact as possible

- [x] Correct while someone is still speaking, not only after a pause
- [x] Watch a whole film: usable, with many mistakes left, and words in foreign letters. The letters are fixed, see [EXPERIMENTS.md](EXPERIMENTS.md)
- [ ] Test a whole film against its own subtitle file
- [ ] Whispering right at the start, before any full sentence, can still appear in foreign letters
- [ ] Fewer missing words in loud scenes (63 of 101 errors in the film scenes). Taking music and effects away first (MRX) made it worse
- [ ] Option: show only corrected text. Later on screen, but calmer to read. Measure the delay first
- [ ] Adapt to the load by itself: fewer drafts when the graphics card is busy, for example with a game
- [ ] Raise each sentence on its own before the second model, for whispers right after a loud scene
- [ ] While someone speaks, write only the last 6 to 8 s again instead of the whole sentence: less work for weaker graphics cards
- [ ] Short answers ("ja", "doch", 23 % wrong): write them again together with the sentence before, keep only the new words
- [ ] Check the languages Cohere Transcribe does not cover, with Parakeet Ultra as a candidate
- [ ] Try the restart after the graphics card stalls, and with the screen really switched off

## Daily use, best first

- [ ] Read back what was missed: the last minute of corrected text, only in memory, gone when listening stops. One shortcut
- [x] Listen to one program only, so that music or a message sound does not mix into a call
- [x] Choose how long the text stays after the voices stop
- [ ] A finished line stays long enough to read while people go on speaking, when there is room
- [ ] A strip at the edge of the screen that covers nothing

## 2. Name

- [x] Subspell: "subs" and "spell". On 26 December 2026 no known app with exactly this name, .com and .app free. Changed in the app, the installer, the folders and the documents
- [ ] Look it up in the trademark registers (EUIPO, USPTO) before going public
- [ ] Register the domain, if wanted

## 3. App without setup

- [x] One folder with an `.exe`, Python included, no dependency on the old projects
- [x] Download the models on the Models page, with size, state, progress, resume and hash check
- [x] Installer for the current user, one `.msi` of 49 MB (`packaging/build.py`)
- [ ] Try it on the laptop with the Radeon 780M, a graphics part inside the processor: speed of both models, first start
- [ ] winget, on hold: needs a public repository
- [ ] Sign the installer, so that Windows does not warn. The free program for open source, [SignPath](https://signpath.org/terms), excludes projects that also sell a commercial license. Either drop that offer or pay for a certificate
- [ ] Replace Python step by step

## 4. Before going public

- [x] Licenses of the speech models: Nemotron OpenMDW 1.1, Cohere Apache 2.0, Silero MIT, listed on the About page
- [x] License of the two Argos translation packages is not settled: translation is not in the packaged app
- [x] README, guide, privacy note, contributing, form for problems
- [x] License: GPL 3 or later, with credits that must stay and a paid license for closed products ([NOTICE](../NOTICE.md))
- [x] Full license texts inside the app folder, as MIT, Apache and LGPL ask when an app is passed on
- [ ] Private email address in 10 old commits
- [ ] Delete `target-lex` and the old engine copies in `.cache`

## 5. Release

- [ ] Test on a second PC, also without an AMD graphics card
- [ ] Preview 1 as a release on GitHub
- [ ] Release 0.1.0

## Later: translation

**TODO, a weak part: check all of it before it comes back.** It is not in the installed app. From source it translates German and English into Italian and German into English, with clearly more mistakes than the captions.

- [ ] Choose a model that translates every language into every language. First candidate: Hy-MT3 1.8B (Tencent, 102 languages), not measured
- [ ] Measure quality against human translations for each pair, on spoken sentences and not only on read ones
- [ ] Measure the delay, and the load on the graphics card beside both speech models
- [ ] Check what happens with half sentences, corrected sentences and languages that change
- [ ] Settle the license of every translation model
