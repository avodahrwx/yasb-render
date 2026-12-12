# Suggestions for the yasb skill

These are changes we'd suggest for amnweb's [yasb skill](https://github.com/amnweb/yasb-skills/tree/main/plugins/yasb/skills/yasb),
so that agents avoid the mistakes yasb-uxlint keeps finding in addons. They're written against the skill as of commit
`7180dfe` (2026-12-07).

Most of them come from one run: every addon in yasb-addons, 14 of them, tested on the screen with `--full`. That was
276 tests. 220 of them failed, and 458 of the 5,726 checks they ran failed. The rest come from building our own addons
and from watching fresh agents test addons using nothing but the skill. Where a suggestion is our judgement and not
something a run showed, it says so.

Rule text in quotes is written to drop into the skill as it stands.

## 1. The examples

Agents copy `assets/Widget.qml` and the guide's examples closely, so a gap there turns up in many addons. Four fixes:

| Where | Now | What the run found | Suggested fix |
| --- | --- | --- | --- |
| `Widget.qml`, the "More" button | An `Item` with a `MouseArea`. Tab can't reach it, it shows no focus, and it has no tooltip | Tab never reached a control in 184 tests, in 10 addons. Icon buttons had no tooltip in 24 tests | A `ToolButton` with a `ToolTip`. It takes the focus, answers Enter and Space, and draws the style's focus ring |
| `Widget.qml`, the bar's `Row` | A row on every bar | Bar text ran up to 61 px past the edge of a left or right bar, in 6 addons | A `Column`, or the icon alone, when `bar.vertical`. 33 of YASB's 35 widgets check `vertical` |
| `Widget.qml`, the tooltip | Placed above or below the widget | On a left or right bar it covers the bar | Beside the widget when `bar.vertical`, as `placePopup()` does |
| `guide-writing-widgets.md`, `togglePopup()` | Places the popup above or below the widget | The popup covered the bar on left and right bars, in 4 addons | Use the template's `placePopup()` |

## 2. New rules

### The keyboard

> **Keyboard.** Whatever a click does in a popup, Tab and then Enter or Space can do too. Build controls from Qt Quick
> Controls (`Button`, `ToolButton`, `ItemDelegate`, `Switch`), which take the focus and show it. A `Rectangle` or
> `Item` with a `MouseArea` needs `activeFocusOnTab: true`, `Keys.onReturnPressed`, `Keys.onSpacePressed`,
> `Accessible.role`, `Accessible.name`, `Accessible.onPressAction`, and a different look while it has `activeFocus`.
> When Tab moves to a row in a `ListView` or `ScrollView`, scroll it into view. Leave room for the focus ring inside
> anything that clips. Keep the template's `activeFocusOnTab` and `Keys` lines on the widget, so the popup can be
> opened from the keyboard.

This was the most common failure: 184 tests, mostly day cells, list rows and tiles built from a `MouseArea`. Three
addons lacked the template's keyboard lines on the widget (52 tests). A clip cut off the focus ring in 41 tests, and in 4 the
focus moved to a row out of sight.

### Text colours

> **Text colours.** Text the user needs to read uses `colors.text` or `colors.textSecondary`. `textTertiary` and
> `textDisabled` are for disabled items and decoration. `accent` and `critical` are for fills, with `textOnAccent` on
> top, or for large text and icons. Don't fade text with `opacity` or `Qt.alpha`. Always set a `Text`'s `color`: without
> it the text is black in every theme.

Contrast failed in 103 tests across 12 addons. The commonest failing pair, 147 findings, was `textTertiary` in YASB's
default light theme, which is 3.3:1 on its background where text needs 4.5:1. The default accent as text on the dark
background is 3.6:1 (37 findings). Two addons left out `color` and got black text.

That default `textTertiary` is really a YASB question. It could be darkened to pass, or its documentation could say
it isn't meant for text people have to read.

### Text that doesn't fit

> **Long text.** Text that can outgrow its space wraps, or elides and shows the full text in a `ToolTip` while
> `truncated` is true. A button that shows only an icon has a `ToolTip` and an `Accessible.name`.

49 tests cut off window titles, monitor names, notes or tasks with no way to see the rest.

### Room on the screen

> **Room.** On a 1366×768 screen at 150%, there are only about 460 px beside the bar. Put anything that can grow in a
> `ListView` or `ScrollView`, and don't let the popup grow past the space `placePopup()` has. Place the popup from the
> widget's own screen (`root.Screen`), never from the primary screen or fixed sizes. Try the widget on a left bar, a
> right bar, and at 200%.

Three popups, 541 to 650 px tall, had nothing that scrolled. Four addons' popups covered the bar on a side bar or at
200%.

### Loading, empty and error states

> **States.** A popup never opens blank. While data loads, show that it's loading. When there's nothing, say so. When a
> service is down, slow or answers with an error, or a file is missing or broken, show what went wrong and a way to
> try again.

To test addons we had to fake each of these: a service on a dead port, slow and failing answers, broken files. The
popups that opened blank or half-filled were missing one of these states.

### Work while nothing shows

Rule 8 covers YASB's services. We'd extend it:

> The same goes for a `Process` with an `interval`, a `Timer`, and repeated requests: tie them to `root.visible` or
> `popup.visible`. When the bar itself shows the data, refresh no more often than every 30 seconds. A `Timer` that
> repeats faster than once a second is rarely needed.
>
> Each bar has its own copy of a widget, so a helper or request that polls goes in the singleton with the data. In the
> widget it runs once per bar.

One addon sent 15 requests in 10 seconds with its popup closed, in all 16 of its tests. Two addons ran the same
PowerShell helper once for each bar.

### Reloads

> **Reloads.** YASB reloads a widget when its file is saved or the addon updates. While the old copy is torn down, a
> binding that reaches through another object, like `card.settings.itemRadius` in a delegate, can find that object
> gone and log a `TypeError`. Give delegates what they need as `required property`, or read with `?.` and a fallback. A
> window made with `createObject(null)`, or held in a singleton, stays on screen after a reload unless the widget
> destroys it in `Component.onDestruction`. To check, save the file while the popup is open, then read `yasb.log`.

One addon logged `Cannot read property 'itemRadius' of null` on every reload, in 16 tests.

### Settings people change

Rule 2 puts every option in the `Settings` component. Rule 10 says an addon update replaces the addon's folder. So a
user who changes an option in the file loses it at the next update. Our own addons follow this rule:

> **Changing options.** Options people are expected to change get a control in the widget, such as a menu item, a
> settings view or a right-click, and are saved in the DataFolder. The `Settings` values stay as the defaults.

If the skill takes this on, a few details for settings views, from building one:

- An editable `SpinBox` puts back its last good value when the text isn't a number it accepts.
- Shift with the arrows, or PageUp and PageDown, change it in bigger steps.
- In a settings view inside a `ScrollView`, Tab scrolls to the control it focuses.

This one is our view, not a run result.

## 3. Themes

YASB's default popup background is `Qt.alpha(background, 0.85)`, so the wallpaper shows through. Text that passes on
the plain background can drop below 4.5:1 over a white wallpaper: `textTertiary` falls to 4.16:1. This came up in 181
tests. `guide-themes.md` could say:

> If the bar or popup background lets the wallpaper through, choose text colours with contrast to spare, and check
> them over a white and a black wallpaper.

## 4. Checking the work

Step 3, "Outside a bar", could warn about Qt's offscreen platform. It has no dark mode, and FluentWinUI3 draws some
parts dark there anyway, such as a ComboBox's list. Its pictures also differ from YASB's on screen in blending,
antialiasing, and layout by about a pixel. So offscreen tests miss dark-mode problems, and their pictures shouldn't be
compared with on-screen ones.

And a new step:

> 5. **Where it can go wrong.** Look at the widget on a left and a right bar, in light and dark mode, at 150% and
>    200%, on two bars at once, and with the longest text it can get. Open the popup and Tab through it. Close it with
>    Escape after using each control. yasb-uxlint does all of this and reports it with pictures.

## 5. Smaller points

These are worth a look but less certain, or our judgement:

- **Escape after a combo box.** In one addon, once its `ComboBox` list (with `popup.popupType: Popup.Window`) had been
  used, three presses of Escape didn't close the popup, because the focus stayed with the list's window. We haven't
  confirmed the cause. If it holds, the fix goes with rule 4.
- **Layout jumps.** In 14 tests the popup moved by more than 4 px after opening, as data arrived. Hold the space, or a
  placeholder the same size, until the data comes.
- **Opening files and links.** `Qt.openUrlExternally` opens a file, folder or URL without a `Process` and its command
  line.
- **Process commands.** Give `command` as a list of arguments, never one string built from data such as a file path.
  Run PowerShell from a fixed `.ps1` beside the widget and pass values as arguments.
- **Toasts.** Send a toast when something changes, as the guide's CPU example does, not on every poll. Give users a
  setting to turn toasts off.
- **Dates and times.** Format them with `Qt.formatDateTime` and the user's locale, and try midnight and the end of a
  month.
- **The submission screenshot.** `guide-addons.md` asks for a square screenshot of at least 800×800 px. A picture of
  the open popup at 200% on a plain background does it.
- **check.py.** Two simple file checks would catch some of this before running anything: a hex colour outside
  `component Settings`, and a `Text` with no `color`.
- **AGENTS.md.** Its list of the rules that break widgets most often could add two: everything you can click works
  from the keyboard, and readable text uses `text` or `textSecondary`.
