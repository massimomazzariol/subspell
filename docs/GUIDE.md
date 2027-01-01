# Guide

- [First start](#first-start)
- [Settings](#settings)
- [Something is wrong](#something-is-wrong)
- [Privacy](#privacy)

## First start

1. Start the app. The settings open at **Models**, and an icon appears next to the clock.
2. Press **Download all**. You need 2,6 GB once. You can stop and go on later, also after a restart. The first model alone is enough to start.
3. Turn on the switch at the top right of **Listening**, then press **Play a sample**. You hear four sentences and read them on the screen.
4. Drag the captions where you want them.

![The Models page at the first start](images/dark-models-first-start.png)

Closing the settings does not end the app. Right-click the icon next to the clock for **Settings** and **Exit**.

## Settings

### Listening

![Listening](images/dark-listening.png)

| Setting | What it does |
|---|---|
| Spoken language | Leave it on **Automatic**. Choose a language only if the app keeps taking it for another one |
| Listen to | The output that plays the sound. The Windows default output is right for most people, and the app follows when it changes. Below the outputs are the programs that have sound open: choose one, for example **Only Firefox**, and music or message sounds of others stay out. It works while muted, too, and waits if the program is closed. Needs Windows 10 version 2004 or newer |
| Captions while muted | Takes the sound of all programs before the Windows volume and mute. **Listen to** then does not apply. Needs Windows 10 version 2004 or newer |
| Listen right away | Starts listening when you open the app |

### Captions

| Setting | What it does |
|---|---|
| Correct each sentence | A second model rewrites the words with far fewer mistakes. Turn it off to free 1,4 GB of graphics memory |
| A color for each voice | Shows who is speaking |

### Appearance

![Appearance](images/dark-appearance.png)

Seven styles, among them **High contrast** and **Boxed** for bright pictures. Below: size, font, color, background, number of lines, and how many seconds the text stays after the voices stop. **Play a sample** at the top shows every change at work. **Position** puts the captions at the left, center or right of the screen.

### Shortcuts

Click a shortcut and press the new keys. They work in every program. If another program already uses the keys, the app tells you.

### Models and About

![Models](images/dark-models.png)

**Models** downloads each model and switches it on or off. The first switch is the one of **Listening**. Those of Cohere and of the voices are the same as under **Captions**. TinyASR has its switch only here: it writes some languages with fewer mistakes when nobody corrects them. Beside the switch you read what the model does now:

| It says | It means |
|---|---|
| Ready | On, and starts when you turn on listening |
| Checking the file, Loading into memory | Takes a few seconds, the first time longer |
| In use | At work |
| In use, less often | The graphics card is slow or busy: the text is corrected at each pause, not while someone speaks |
| Paused, the graphics card is too slow | Given up so that the words stay in time. The correction comes back by itself when there is room, the voice colors when you turn listening off and on |
| Resting while the correction works | TinyASR is not needed now. It writes as soon as the correction is off or paused, or someone speaks Czech, Russian, Slovak, Turkish or Ukrainian, which nobody corrects |
| Paused, the processor is too slow | Nemotron writes everything. TinyASR tries again after a minute |
| Stopped | The model could not go on. The log says why |

**In use now** shows, once a second, what runs on the graphics card and what on the processor. The bars say how busy each of them is and how full its memory is: colored is this app, gray are the other programs, the rest is free. The numbers beside the bars are those of this app. Below the bars, each part says whether it is working, resting, paused or off. At the bottom you read how late the words are.

A graphics card inside the processor has no memory of its own: there, its memory is part of the normal memory.

**Folder** opens the place where they are, to delete one or to copy them to another computer. **About** has the version, the log folder and all licenses.

## Something is wrong

### No captions appear

1. Press **Play a sample**. If captions appear now, the app works, and the other sound goes to another output.
2. Set **Listen to** to the Windows default output, not to one program.
3. Is Windows muted or very quiet? Turn it up, or switch on **Captions while muted**.
4. Press `Ctrl+Alt+H`. The captions may be hidden.

### The captions are not visible over a game

Set the game to a borderless window. In exclusive full screen, Windows may not draw other windows on top.

### Many mistakes

1. Open **Models**. The part for correction must say **In use**.
2. If it does not, look at **Captions**, **Correct each sentence**. The graphics card needs 1,4 GB of free memory for it.
3. Loud music, whispering and very short answers stay hard. See [Difficult sound](../README.md#difficult-sound).

### The app is slow, or the computer is

Open **Models** and look at **In use now**. If the words come late, the app does less by itself after about a second. Games and other programs share the graphics card. If it is still slow, turn off **Correct each sentence** first, then **A color for each voice**.

### Report it

**About**, then **Open log folder**. Look through the files before you share them, see below.

### Remove the app

Uninstall **Subspell** in the Windows settings. The models (2,6 GB), settings and logs stay. To delete them, too, remove the folders `Subspell` in `%LOCALAPPDATA%` and `%APPDATA%`.

## Privacy

- **Speech is recognized on this computer.** In a test run the window opened no network connection, and our recognition program uses no network library. The network was not watched below that level. Only the **Models** page goes online: it downloads the models from Hugging Face when you ask for it.
- **Sound is not saved.**
- **Spoken words are not written to the log.**
- **The log contains** times, errors, and names such as the output device.
- **Settings and logs** are in the folders `Subspell` under `%APPDATA%` and `%LOCALAPPDATA%`. **Open log folder** opens it.
