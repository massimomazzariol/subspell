# Style guide

**Idea.** The subtitles are the product, the window is a place to visit once. It should be read in ten seconds and closed.

Sources: Anthropic's [frontend-design](https://github.com/anthropics/skills/tree/main/skills/frontend-design) skill, the "distill" and "quieter" guides of [Impeccable](https://github.com/pbakaus/impeccable), Microsoft's [guidelines for app settings](https://learn.microsoft.com/en-us/windows/apps/design/app-settings/guidelines-for-app-settings) and [toggle switches](https://learn.microsoft.com/en-us/windows/apps/develop/ui/controls/toggles). Values live at the top of `desktop/settings_view.py`.

**Does an option belong here?** All three must be true:
1. People differ in what they want. If one answer is best for nearly everybody, it is the default and has no control.
2. It can be explained in one short sentence without naming a model or an engine.
3. It works in this version. No experiments, nothing "not available yet".

**Look**
1. A menu on the left with six short pages, each with a colored icon. A heading stands above each card, a thin line divides the rows. Cards have no border.
2. Backgrounds are neutral, never tinted. The color comes from the open page: orange, blue, yellow, pink or violet fills its menu entry, switches and sliders. The light version uses darker shades of the same five. The main switch is white or black. About is gray. Dark and light follow Windows.
3. Segoe UI: 30 px title, 15 px card heading, 14 px text, 12 px explanation.
4. On or off is always a switch with the word beside it. It acts at once, there is no Save button.
5. The preview shows a dark and a bright scene, because subtitles lie on both.
6. Keyboard focus stays visible. No animation in the window.

**Words**
1. The title names the thing, the line below says what it does for the reader. Leave the line out if the title is enough.
2. Say a cost where there is one ("Needs 2,3 GB of graphics memory").
3. Sentence case, plain words.

**Structure**
- Always visible: the menu. The main switch and what is being heard are on Listening only.
- Styles are tiles that show the look itself, not names in a list.
- Listening: the main switch, language, source, captions while muted, listen right away, the sample.
- Captions: correction, voice colors, translation.
- Appearance: style, size, font, color, background, lines, lock, side (left, center or right; the text starts from the same side).
- Shortcuts: three keys.
- Models: information only, for people who want to know. How the sound flows, which models are installed and which work now. The one page that names models.
- About: version, privacy, the log folder, licenses. Always last.
- Tray menu: on or off, show, lock, settings, exit.

**Removed on 23 December 2026**, with the reason. Values already saved keep working, except the last row, which is switched off.

| Removed | Why |
|---|---|
| Outline, shadow, padding, corners, fade, line spacing, bold, italic, uppercase | Every style sets them well |
| Saving and deleting own styles | Changes to the look are kept anyway |
| Characters per line, roll up or clear, silence time, line breaks | One good default; the width is set by dragging |
| Speaker rows, labels and names | The color says who speaks |
| Engine choice | The app picks the fastest and falls back alone |
| Refresh device list | It refreshes when the window opens |
| Four keys for media subtitles | The feature is not in this version, and they blocked the keys for other programs |
| Noise reduction, extra punctuation, voice memory, overlapping speech | Experiments. Noise reduction also turned the correction off |
