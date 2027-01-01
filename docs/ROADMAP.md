# Roadmap

What is still open, in working order. Measurements and rejected ideas are in [EXPERIMENTS.md](EXPERIMENTS.md).

## 1. Now: captions as fast and as exact as possible

- [x] Correct while someone is still speaking, not only after a pause
- [x] Watch a whole film: usable, with many mistakes left, and words in foreign letters. The letters are fixed, see [EXPERIMENTS.md](EXPERIMENTS.md)
- [ ] Test a whole film against its own subtitle file
- [ ] Whispering right at the start, before any full sentence, can still appear in foreign letters
- [ ] Fewer missing words in loud scenes (63 of 101 errors in the film scenes). Taking music and effects away first (MRX) made it worse
- [ ] Option: show only corrected text. Later on screen, but calmer to read. Measure the delay first
- [x] Adapt to the load by itself: no drafts when the graphics card is slow or busy, then no voice colors, then no correction
- [ ] Raise each sentence on its own before the second model, for whispers right after a loud scene
- [ ] While someone speaks, write only the last 6 to 8 s again instead of the whole sentence: less work for weaker graphics cards
- [ ] Short answers ("ja", "doch", 23 % wrong): write them again together with the sentence before, keep only the new words
- [x] The second model keeps out of languages it does not know
- [x] Czech, Russian, Slovak, Turkish and Ukrainian, which Cohere Transcribe does not cover: TinyASR writes them
- [ ] The languages that need tuning: Romanian, Swedish, Finnish, Hungarian, Croatian, Estonian, Danish and Norwegian (24 to 40 % wrong words). They need a model that corrects them, Parakeet Ultra is a candidate
- [ ] Notice Estonian sooner: after another language it takes about 30 words
- [ ] Test films, noise and conversation in more languages, most of these tests are German so far
- [ ] Try the restart after the graphics card stalls, and with the screen really switched off

## Daily use, best first

- [ ] Read back what was missed: the last minute of corrected text, only in memory, gone when listening stops. One shortcut
- [x] Listen to one program only, so that music or a message sound does not mix into a call
- [x] Choose how long the text stays after the voices stop
- [ ] A finished line stays long enough to read while people go on speaking, when there is room
- [ ] A strip at the edge of the screen that covers nothing

## 2. Name

- [x] Subspell: "subs" and "spell". On 26 December 2026 no known app with exactly this name, .com and .app free. Changed in the app, the installer, the folders and the documents
- [ ] Look it up in the trademark registers (EUIPO, USPTO)
- [ ] Register the domain, if wanted

## 3. App without setup

- [x] One folder with an `.exe`, Python included, no dependency on the old projects
- [x] Download the models on the Models page, with size, state, progress, resume and hash check
- [x] Installer for the current user, one `.msi` of 43 MB (`packaging/build.py`)
- [ ] Measure it on graphics cards inside a processor
- [ ] winget
- [ ] Sign the installer, so that Windows does not warn. The free program for open source, [SignPath](https://signpath.org/terms), excludes projects that also sell a commercial license. Either drop that offer or pay for a certificate
- [ ] Replace Python step by step

## 4. Other computers

- [ ] Test with NVIDIA and Intel graphics cards

## Later: translation

**TODO, a weak part: check all of it before it comes back.** It is not in the installed app. From source it translates German and English into Italian and German into English, with clearly more mistakes than the captions.

- [ ] Choose a model that translates every language into every language. First candidate: Hy-MT3 1.8B (Tencent, 102 languages), not measured
- [ ] Measure quality against human translations for each pair, on spoken sentences and not only on read ones
- [ ] Measure the delay, and the load on the graphics card beside both speech models
- [ ] Check what happens with half sentences, corrected sentences and languages that change
- [ ] Settle the license of every translation model
