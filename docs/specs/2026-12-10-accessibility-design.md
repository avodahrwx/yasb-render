# Spec: accessibility and language checks in yasb-uxlint

Date: 2026-12-10. Status: open questions answered 2026-12-10; ready to build once approved.

## Why

An addon that works for its author can still be hard or impossible to use for someone else: text too faint to read,
a state shown only in red and green, a popup that can't be used without a mouse, a control a screen reader can't
name, a label cut off in a longer language, a layout that doesn't mirror for Arabic or Hebrew.

Nothing in the YASB toolchain looks at any of this today. amnweb's `yasb` skill says nothing about accessibility,
keyboard use, contrast or translation, and YASB installs no translator, for its own windows or for addons. yasb-uxlint already renders every
addon under the conditions its users have, so it's the place to check these too.

## Goals

- Find, without anyone translating anything, the problems an addon would have for users of other languages: longer
  text, right-to-left scripts, Chinese, Japanese and Korean characters, other number and date formats, and strings
  that can't be translated at all.
- Check what can be measured: contrast, keyboard reach, names for screen readers.
- Show what can't be measured, such as color blindness, as pictures to look at, with questions in the skill.
- Work for any author in any language: a Cantonese author's addon is checked the same way as an English one.

## Not goals

- Certifying an addon as accessible or WCAG compliant. These are checks; the skill says so.
- Translating addons, or shipping translations. YASB can't load them yet (see "Requests for YASB").
- Requiring an addon to follow Windows' accessibility preferences. YASB is for building your own bar, and most
  users won't care; theme and widget authors who do should be able to respond and test it. That's below, under
  "Windows' accessibility preferences".
- Windows' text size setting, which isn't among the preferences Qt 6.12's style hints report.

## What we found before writing this

Checked on 2026-12-10 against the PyQt6 in YASB's environment:

- **YASB has no translations.** Its QML wraps strings in `qsTr()`, but it ships no translation files and never
  installs a `QTranslator`, so everything shows as written.
- **A translator written in Python works.** A `QTranslator` subclass installed with
  `QCoreApplication.installTranslator` rewrites every `qsTr()` string in QML, including ones later filled with
  `.arg()`. Strings not wrapped in `qsTr()` come through unchanged, so they can be found.
- **Nothing mirrors by itself.** With the locale set to Arabic, or the application's layout direction set to
  right-to-left, `Row`, `RowLayout` and Qt Quick Controls stay left to right, and `LayoutMirroring.enabled` stays
  false. Only a `Text` holding right-to-left text aligns itself to the right. Mirroring needs
  `LayoutMirroring.enabled` and `LayoutMirroring.childrenInherit` on a root item, which YASB doesn't set.
- **QML can read Windows' accessibility preferences.** Qt 6.12, which YASB uses, reports them as
  `Application.styleHints.accessibility.contrastPreference` (`Qt.HighContrast` while a High Contrast theme is on)
  and `.motionPreference` (`Qt.ReducedMotion` while Windows' animations are off), with signals when they change.
  YASB needs to add nothing for a theme or widget to follow them. Qt has no way to set them, so a test can't change
  them without changing Windows.
- **Pictures keep their transparency.** `grabWindow()` returns the popup with its alpha, which `render.py` already
  uses to find where the popup is. A translucent popup can therefore be put over any background before measuring.

## New case keys

```json
{
  "language": "long",
  "locale": "de_DE",
  "keyboard": true,
  "prefers": { "contrast": "high", "motion": "reduced" },
  "vision": ["protanopia", "deuteranopia", "tritanopia"]
}
```

- `language`: `"long"`, `"rtl"` or `"cjk"`, below. Leave it out for the addon's own strings.
- `growth`: how much longer `"long"` makes each string, 1.4 when left out.
- `locale`: a Qt locale name, such as `"de_DE"` or `"ar_EG"`. It sets `QLocale.setDefault()` before QML starts,
  so `Qt.locale()`, `toLocaleString()` and number formatting follow it.
- `keyboard`: the keyboard check, below, runs in every case; `false` turns it off for one. It presses keys only in
  the renderer's own popup.
- `prefers`: Windows' accessibility preferences as the addon should see them, below.
- `vision`: color blindness simulations to add to the pictures.

Contrast and screen reader names are checked in every case, like the checks `render.py` has now.

## Checks that fail a case

### Contrast

For each visible text in a popup or on the bar:

1. Take the text's rectangle from `mapToScene()`, cut to every parent that clips, in device pixels.
2. The background is the most common color in the rectangle, since the glyphs cover the smaller part. The text
   color is the item's `color`, at the opacity of the item and its parents. A rich text with several colors is
   measured by its `color` only.
3. Treat the background as opaque for the addon's verdict, and also put it over a black, mid-grey and white desktop
   for the theme's, as decision 4 describes.
4. Compute the WCAG 2.2 contrast ratio. Fail below 4.5:1, or below 3:1 for large text (24 px, or 18.66 px and
   bold). Disabled controls and placeholder text are reported but don't fail, as WCAG exempts inactive parts.

Icon-font glyphs are measured too, at 3:1, since WCAG counts icons as graphics (1.4.11, non-text contrast).

The report lists each failure with the text, both colors, the ratio and the place, so the author can find it in the
picture.

### Names for screen readers

Extends today's check on icon buttons and toggles. Every enabled control a user can act on (a button, check box,
switch, combo box, slider, text field, or an item with `activeFocusOnTab` or a `TapHandler`/`MouseArea` that takes
clicks) needs a name: words in its text, or `Accessible.name`. A text field may take its name from
`placeholderText`.

### Keyboard

In every case, after the popup opens and its pictures are taken:

1. Give the popup focus and press Tab until focus comes back to where it started, or 100 presses.
2. Record each item that took focus.
3. Fail when an enabled control from the names check never took focus, or when focus took 100 presses without
   coming back (a trap).
4. For each focused item, compare a picture with focus to one without. Fail when nothing changed: focus that can't
   be seen.
5. Press Escape. Fail when the popup is still open.

As built (2026-12-10), after a talk about widgets that only show information:

- Only controls count: buttons, MouseAreas that take a click, items with a TapHandler. A popup without any passes,
  so a widget is never pushed to add controls. A control counts as reached when focus lands on it, on a parent of
  it or inside it, so a header Rectangle with activeFocusOnTab and a MouseArea passes.
- Unreached controls and Escape fail (kind `keyboard`). Focus that can't be seen is a note (`focus-visible`), as
  comparing pictures is less certain. A pinned popup skips Escape.
- Opening the popup with Enter or Space on the focused widget is a note (`keyboard-open`): YASB's bar windows don't
  take the focus by themselves, so a hotkey is the usual way in, and that's YASB's to offer.
- Tab presses stop when focus comes back to the first item, or after twice the controls plus ten.

### Strings that can't be translated

With `"language"` set, any visible text that wasn't rewritten by the translator didn't go through `qsTr()`. Fail
for each, unless it's data rather than the addon's own words: names from the system or a service, numbers, and
anything listed in `allow`. The renderer can't tell data from words by itself, so `allow` takes regular
expressions, and the report lists each untranslated text so the author can decide.

## Language variants

The renderer installs its own translator, so the author never needs a translation and the source language doesn't
matter. Every variant keeps `%1`, `%n`, `%L1` and HTML tags as they are.

- **`long`**: each string about 40% longer, with accented letters and brackets: `Settings` becomes
  `[Śéttîñĝš ~~~~]`. It shows truncation, text that doesn't wrap, and fixed widths. The brackets show where a
  string was cut. 40% is a common rule of thumb for translations from English; text written in Chinese, Japanese or
  Korean grows far more in English, so a case can set `"growth": 2.5`.
- **`rtl`**: each string's letters replaced with Arabic ones of similar length, with the application's layout
  direction right to left, and `LayoutMirroring.enabled` and `childrenInherit` set on each popup's root. That
  shows the popup as it would look if YASB mirrored for right-to-left languages, which it doesn't yet: the report
  says so, and this variant is a preview, not a pass or fail, until it does. Alignment of the text itself is real
  today.
- **`cjk`**: each string replaced with Chinese characters, about half as many as its letters. It shows fonts
  without those characters (boxes, or a fallback font of another height), line heights, and text cut through the
  middle.

The skill tells authors to run each variant at least once with their addon's main states.

## Windows' accessibility preferences

A soft requirement: the renderer doesn't fail an addon that ignores them. It lets an author who cares see the
response.

With `prefers` set, the renderer replaces, in its temporary copy of each addon and theme,
`Application.styleHints.accessibility.contrastPreference` with `Qt.HighContrast` or `Qt.NoPreference`, and
`.motionPreference` with `Qt.ReducedMotion` or `Qt.NoPreference`, as it already replaces `BarBase`. Code that
reads the preferences some other way isn't reached; the skill tells authors to read them there.

- **`"contrast": "high"`:** the pictures show the theme's high contrast colors. The contrast check runs as always,
  and a theme that responds should pass it by a wide margin.
- **`"motion": "reduced"`:** the renderer reports every animation still running a second after the popup opens,
  from each `Animation` and `Behavior` it can find, as a note, not a failure.

The skill gets a section for theme and widget authors: how to read the two preferences, what to change for each
(stronger borders and text colors, no translucency, no decorative motion), and how to test it with `prefers`.

## Pictures to look at

### Color blindness

For each name in `vision`, the renderer saves the popup picture through the Machado, Oliveira and Fernandes (2009)
simulation, at full severity, as `<name>-popup-deuteranopia.png` and so on. The report shows them next to the
original.

It can't tell whether a state is shown by color alone, so the skill adds questions for these pictures:

- Can you still tell every state apart: healthy from warning, on from off, chosen from not chosen?
- Does every state that matters also have a word or an icon, not only a color?
- Are charts and bars readable without their colors?

## Report

The case's JSON gains `contrast`, `names`, `keyboard` and `untranslated` lists, each with the place of every item.
`report.html` shows the simulated pictures in a row under the original, and marks failing places on the picture.

## The skill

- Step 1, cases: add the language variants, a locale with other number formats, and the keyboard check to the
  conditions to cover.
- Step 3, checks: describe each new check, what fails it, and the usual fix.
- Step 4, pictures: add the color blindness questions and the ones about language.
- A section on why `qsTr()` matters even for an addon in one language: it's what makes the language variants and a
  future translation possible.
- A limit stated plainly: passing these checks doesn't make an addon accessible; it means these problems weren't
  found.

## Requests for YASB

Added to the requests for amnweb in yasb-addons-prefs' `.github/yasb-integration.md`:

1. **Translations for addons.** Let an addon ship Qt translation files, for example in an `i18n` folder, and load the
   one for the user's language when YASB loads the addon. Without it, an addon is in its author's language only.
2. **Right-to-left mirroring.** Set `LayoutMirroring` on bars and popups when YASB's language is right to left, so
   addons that use anchors and layouts mirror without each doing it.
3. **Soft: follow Windows' accessibility preferences in the default theme,** and mention
   `Application.styleHints.accessibility` in the theme and widget guides, so authors know they can.

## Order of work

1. Contrast, since it would have caught the white cards.
2. The translator and the `long` variant, with untranslated strings.
3. Names for screen readers.
4. Keyboard.
5. Color blindness pictures.
6. `rtl`, `cjk` and `locale`.
7. `prefers`, and the skill's section for theme and widget authors.

Each step adds cases for our addons to release-check.py, and fixes what it finds before the next.

## Decisions

1. Windows' accessibility preferences are a soft requirement: authors get the tools to respond and to test it, and
   nothing fails an addon that doesn't. (2026-12-10)
2. Contrast is measured over black, mid-grey and white, and all three are reported. (2026-12-10)
3. The keyboard check runs in every case. (2026-12-10)
4. Contrast is split by who can fix it. The addon's contrast is measured with the theme's background treated as
   opaque, and fails the case. What a see-through theme loses over a black, grey or white desktop is a note, and
   fails only with `"theme-check": true`. Without the split, YASB's default theme, at 85 to 95% opaque, failed every
   addon over a white desktop. (2026-12-10)
5. The accent color is pinned to Windows' default, `#0078D4`, with `"accent"` to change it. Themes read Windows'
   accent, so results otherwise depended on whose PC ran them. (2026-12-10)
6. `tests/self_test.py` renders a widget built to fail each check, so a check that stops firing is noticed.
   (2026-12-10)
7. Icons need 3:1, not 4.5:1: WCAG counts them as graphics. The first build held them to the text ratio.
   (2026-12-10)
