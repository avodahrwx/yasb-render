---
name: yasb-uxlint
description: A UX linter for YASB. Renders a YASB 3 widget, theme or layout and its popup under the conditions users have, such as another theme, Windows light or dark mode, a bar on any screen edge, display scaling, missing requirements and unusual states, then checks the result and shows every picture. Use before sharing or releasing a YASB addon, after changing how one looks, or when a user reports that it looks wrong somewhere. Use it with the yasb skill, which covers writing the addon itself.
license: MIT
compatibility: YASB 3 on Windows. Needs YASB's repository with its Python packages installed, or YASB's install folder with a Python that has PyQt6, as the yasb skill's check.py does.
---

# Render YASB 3 addons under every condition

An addon that looks right on its author's bar can look wrong on someone else's: another theme, light mode, a bar on
the left, 150% scaling, a missing program it reads from, a state the author never hit. This skill renders the addon's
bar item and popup under each of those, checks what it can, and leaves pictures for you to look at.

Write the addon itself by the `yasb` skill. Compile it with that skill's `check.py` first: this skill finds problems
that only show when the addon runs. Without the `yasb` skill installed, skip that step and say so.

## How it works

[scripts/render.py](scripts/render.py) renders one case:

```
python scripts/render.py --yasb <YASB repository or install folder> --case <case.json> --out <folder>
```

It lays out a temporary config folder, `%LOCALAPPDATA%`, `%APPDATA%` and home folder, installs the addons there, starts
Qt as YASB does, puts a stand-in bar at the chosen screen edge, loads the widgets and opens the popup. It saves
`<name>-bar.png` and `<name>-popup.png`, and writes `<name>.json` with any failures. Nothing of the user's is read or
written.

[scripts/run_cases.py](scripts/run_cases.py) runs every case in a folder and writes `report.html` and `report.md`. The
report opens with how many tests ran and failed, and how many checks ran across them and failed, then a verdict and what
was tested: each addon's situations, the themes, modes, edges and scales they ran under, and each check with how many
tests it ran in, passed and failed. Then comes a table by addon, then it lists each problem once under its kind, such as
text too faint to read, with what it means, who it affects, how to fix it and the WCAG rule where there is one, the
conditions it shows up under, and a close-up with the spot marked. `report.md` has the same without pictures, for an
issue or a message. [scripts/report.py](scripts/report.py) writes them again from a folder of case reports:

```
python scripts/run_cases.py --yasb <YASB repository or install folder> --cases <folder> --out <folder> --yes
```

`render.py` also saves `<picture>-marked.png`, with a numbered box round each finding, and a close-up of each box.
Only cases with a failure, a note or a changed picture keep their pictures; the report lists the rest by name.
`--keep-all` keeps every picture. Before a release, add `--save-baseline <folder>` to keep the whole run as a baseline.
Later runs with `--baseline <folder>` flag each picture that changed, with the baseline's picture and the changed pixels
in magenta beside it, so a change nobody meant to make shows up even when every check passes. A picture that shows the
date or time changes every day; expect those. Offscreen pictures differ from the screen's in their pixels, so a baseline
notes how it was rendered, and a run rendered the other way won't compare with it.

Keep the cases with the addon, in a `.uxlint-tests` folder in its repository, laid out like this, so the paths in the
cases, which are relative to each case file, hold:

```
.uxlint-tests/
  make-cases.py     writes cases/ and fixtures/; run it again before each run when they hold times relative to now
  cases/            one JSON file per case; run_cases.py reads only the top level, and a uxlint.json there holds
                    what every case shares
  fixtures/         the files the cases name, as "../fixtures/<file>", and copies of addon files swapped in
  check/            one light case of each situation, for the offscreen check below, which writes to out/check
  out/              the runs, with --runs
  print-json.ps1    a copy of assets/print-json.ps1, only when a case fakes one of the addon's scripts
```

For someone else's addon, which isn't yours to change, keep the same layout in a folder of your own beside a copy of
the addon. Leave `cases/`, `fixtures/`, `check/` and `out/` out of git. Run with `--cases .uxlint-tests/cases` and
`--runs .uxlint-tests/out` instead of `--out`: each run goes in `runs/<date and time>`, compared with the newest
baseline, `--save-baseline <version>` keeps one there, and `latest.html` opens the newest report. `--keep-all` also
keeps a close-up of each finding, so a run with it can hold hundreds of pictures.

Cases render on the screen, about 15 seconds a case, or about 40 with `--full`. A case that takes over 3 minutes, or 6
with `--full`, is stopped and fails, and the run goes on. While they run, the bar and popups are real windows, and a key
pressed or a click made meanwhile can land in them and spoil a picture. Before every run:

1. Tell the user how many cases will open on their screen and about how long that takes, and that they should keep
   away from the keyboard and mouse until you say they're free.
2. Ask for an explicit OK and wait for it. Don't start on silence, and don't take an earlier OK as one for this run.
3. Once they agree, run with `--yes`, in the background, and watch its output. Run from a terminal without it,
   `run_cases.py` asks before it starts.
4. When it prints "Finished rendering: the keyboard and mouse are yours again", tell the user at once; it also beeps,
   for a user who stepped away. Then give the results.

`--offscreen` renders in memory, so nothing shows and no OK is needed, but only the light cases: Qt's offscreen
platform has no dark mode, so it leaves dark cases out, and it has no see-through check. Use it for a quick look while
the user works, never as the check before a release.

Before the run on the screen, copy one light case of each situation into `check/`, run it with `run_cases.py --cases
.uxlint-tests/check --out .uxlint-tests/out/check --offscreen --keep-all`, not `--runs`, so it stays out of the release
runs, and look at each popup picture. That's the check; running every light case offscreen as well is up to you. A fake
that didn't take, such as a server the addon never reached, often shows as an error state ("couldn't be read", "N/A",
"Can't reach…") in a case that still passes. Fix the case until each picture shows the situation it names, then ask for
the run on the screen. What offscreen can't show waits for that run: every dark case, the see-through check, and parts
the FluentWinUI3 style draws from images, such as a ComboBox's open list, which offscreen draws dark even in a light
case; don't report contrast on those from an offscreen picture.

## 1. Write the cases

A case is a JSON file. Paths in it are relative to the case file. The docstring at the top of `render.py` lists every
key; these are the ones you'll use most:

```json
{
  "name": "weather-no-network-light-left",
  "situation": "The forecast service is down",
  "addons": { "john.weather": "../../weather" },
  "widgets": ["john.weather"],
  "open": "john.weather",
  "theme": "default",
  "scheme": "light",
  "edge": "left",
  "scale": 1.5,
  "revision": 1,
  "settings": { "john.weather": { "apiUrl": "http://127.0.0.1:18090" } },
  "serve": [{ "port": 18090, "status": 503, "routes": {} }],
  "wait": 4000
}
```

Cover each of these, and every combination that could interact:

- **Themes:** YASB's default (`"default"`) and at least one other installed theme. Put the theme's folder in `addons`
  and its id in `theme`. Give cases a partner that differs only in `theme`: `run_cases.py` compares the pair's colors.
- **Small screen:** one case with `"screen": {"width": 1366, "height": 768}` and `"scale": 1.5`.
- **Two bars:** one case with `"bars": 2`.
- **Windows' mode:** `"dark"` and `"light"`.
- **Bar edges:** `"top"`, `"bottom"`, `"left"` and `"right"`. A popup has to open away from the bar on each.
- **Scaling:** `1`, `1.5` and `2`.
- **Revision:** keep `1`, how YASB loads a file after it changed while YASB ran, which is how every user installs. Add
  one case with `0`, a fresh start.
- **Requirements:** with and without each thing the addon reads from: a program, a web service, a token, another
  addon. Fake each one, as below.
- **States:** empty, one, many; warnings and errors; anything waiting for the user, like an unsaved change.

Name each case `<addon>-<situation>-<theme>-<mode>-<edge>-<scale>-r<revision>`, such as
`weather-offline-nord-light-left-150-r1`: the report groups cases by the part before the first `-`, so start with the
addon's short name. Add `-small` for a case with `screen` and `-twobars` for one with `"bars": 2`. Give each a
`situation` in plain words, which the report shows: "The forecast service is down", not the conditions, which it adds
itself. `scheme` is dark when left out. A theme's folder can sit anywhere: give its path, relative or absolute, in
`addons`.

That comes to 20 to 40 cases for a widget: each situation under two themes and both modes, then the first situation
on the other edges, at 150% and 200%, on a fresh start, on a small screen and on two bars, in YASB's default theme
and dark mode, with one light case on a left bar so that `--offscreen` sees a bar on its side. A few cases in dark and
light on one theme are not a check of the addon; don't cut the list down to save time without saying so. A widget
with no popup leaves out `open`, and its cases show the bar alone. A theme from yasb-addons whose manifest has no
`type` is installed as a theme when its id is the case's `theme`.

## 2. Fake everything that touches the system

A case must never change the user's PC or reach a real service. Read the addon first, every QML and script file, and
list what it touches: each `Process` command, `XMLHttpRequest` address, `FileStore` and `DataFolder` path,
`Environment.value`, file path in its settings, and anything its scripts read, such as a program's sign-in under the
home folder. Each is a requirement to fake, and its answers are states to cover. `Notifier.toast` and
`Notifier.playSound` are kept from the user: the report lists them with each test, so a case can show that one was asked
for. A `Hotkey` isn't registered, as the stand-in bar doesn't register hotkeys. `render.py` gives the case its own home,
`%APPDATA%` and `%LOCALAPPDATA%`, so a path under them finds the case's files, never the user's, however the addon
builds it: `Environment.value("LOCALAPPDATA")`, `%LOCALAPPDATA%` in a setting, or the whole path that `FileStore.read`
is given. Write those files with `files`, under `home/`, `home/AppData/Roaming/` or `local/`; anything else, such as
`C:\ProgramData` or the registry, needs a fake.

- **A script the addon runs,** such as a PowerShell file: swap it for
  [assets/print-json.ps1](assets/print-json.ps1) with `replace`, and put the output it should print next to it as
  `fake-output.json`. The real script never runs:

  ```json
  "replace": {
    "john.weather/location.ps1": "path/to/print-json.ps1",
    "john.weather/fake-output.json": "fixtures/london.json"
  }
  ```

- **A web service or a local server:** run a fake one with `serve`, and point the addon at it through one of its
  settings. Make sure the address reaches the addon before its first request: a request that goes out before then
  is turned away and fails the case. Each route is a path without its query and answers with a file, to GET and
  POST alike; `"default"` answers anything else, and `status` sets the HTTP status of every route, such as 401 for a
  rejected token or 429 for too many requests. Each run moves the server to a free port, and `127.0.0.1:<port>` and
  `localhost:<port>` change to match in the case, in the text files `files` and `replace` copy, and in a setting
  that is the port number alone. If the address isn't a setting yet, add one to the addon, documented as being for
  tests. In someone else's addon, which you can't change, copy the file that holds the address, change only the
  address, and swap the copy in with `replace`.
- **A token or other environment variable:** set it in `env`, with a fake value.
- **Data the addon keeps:** write it under the temporary root with `files`, such as
  `"local/YASB/data/john.weather/cache.json"`, where a `DataFolder` finds it: the folder after `data/` is the addon's
  id. `local/` is `%LOCALAPPDATA%` and
  `home/` the home folder, so a file the addon reads from a setting, such as `%LOCALAPPDATA%/john/config.txt`, goes
  at `local/john/config.txt`.
- **A state reached by using the popup:** run QML with `actions` after it opens, such as `"showDay(1)"`. They run in
  turn once the popup has opened and the case's `wait` has passed, each in the widget's own scope: its properties
  and functions, the ids in its file, such as `eventList.rebuild()` or `currencyBox.popup.open()`, and the
  singletons it imports, such as a store. Give an action a `"wait"` in ms when what it starts takes time, such as a
  search that runs after a pause and then asks a server; the pictures follow 800 ms after the last.
- **Settings:** `settings` reach the widget before its `Component.onCompleted`, lists and objects too.
- **A service that's down or slow:** a link to a port where nothing listens, such as `http://127.0.0.1:9/`, fails at
  once, as with no network. A route's own `"delay"` in ms holds its answer, to show a loading state; its own
  `"status"` answers that path otherwise than the rest, such as 429 for one call only. The server's text answers
  get its address moved to its port, so links inside them, such as images, reach it too.

Generate fixtures that hold times relative to now, such as a deadline, when the cases are written, and keep them hours
from now, or days: a run on the screen with `--full` takes about 40 seconds a case, so "in 10 minutes" in the first case
is "now" twenty cases later, and the same text then differs from case to case and from the baseline. Only a case meant
to show something about to happen, such as a reminder, needs a time minutes away; expect its picture to change.

## 3. Check what can be checked

Each case fails on its own when a QML warning names one of the addon's files, the popup doesn't open, it shows
nothing, it leaves the screen, it covers the bar, or the addon asks for anything but this PC: those requests are
turned away, so a missed fake shows up as a failure instead of reaching a real service. When a case expects a
warning, such as one about a broken file, list it in `allow` as a regular expression.

It measures the contrast of every visible text and icon-font glyph on the bar and in the popup against the color most of
its background has, and fails below WCAG's 4.5:1 for text, or 3:1 for large text (24 px, or 18.66 px and bold) and for
icons, which WCAG counts as graphics. Disabled controls and placeholders are exempt, as in WCAG. The usual fix is the
theme's stronger text color, or a darker shade of an accent or state color for text in light mode: a state color that
works as a fill is often too light as text.

A theme's background can be see-through, so the desktop shows behind the bar and popups. The addon's contrast is
measured as if that background were opaque, since the theme isn't the addon's to change. What a see-through theme
loses over a black, grey or white desktop is reported as a note; set `"theme-check": true` to fail on it when
you're testing a theme.

Every case uses Windows' default accent color, `#0078D4`, so results don't depend on whose PC runs them. Set
`"accent"` to try another.

It also fails on these things users run into, in every window the popup opens:

- Text that's cut off, with no tooltip on it or on a parent up to four levels up. Someone with longer names than
  yours sees "Fabrikam Ultra…" and has no way to read the rest. Give the text room first, by wrapping it, a wider
  popup or a layout where long names fit, and add a tooltip with the whole text where it still can't fit.
- A button with only an icon, including an icon-font glyph as its text, and no tooltip. A mouse user can't tell
  what it does: `Accessible.name` is for screen readers, so add `ToolTip.text` too.
- A check box or switch with no text and no `Accessible.name`.
- A click target under 24 × 24 px with another target too close (WCAG 2.5.8).
- Text that is neither elided nor wrapped running over other text, a control or the window's edge, and text on
  the bar that runs past the bar's edge, as a widget laid out in a row does on a bar on the left or right.
- With `screen`, a popup bigger than that screen's room beside the bar, with nothing in it that scrolls.
- A control in the open popup that Tab never reaches, usually a Rectangle with a MouseArea, and a popup Escape
  doesn't close. Use Qt Quick's controls, or give the Rectangle `activeFocusOnTab`, `Keys` handlers and an
  `Accessible` role. A popup with no controls passes.

It notes, without failing, a focused control that looks no different, a widget that Enter and Space don't open,
text under 11 px and a popup that changes size or moves things after it opens: reserve
the space, or show a placeholder the size of what's coming. Across a pair of cases in two themes, `run_cases.py`
fails each color the addon's own items show the same in both, as it doesn't come from the theme; put a color that
must stay, such as a logo's, in `"fixed-colors"`.

It fails when the addon creates or changes a file in its own folder, which an update replaces, or in
`%LOCALAPPDATA%\YASB` outside its DataFolder: keep data with FileStore in `dataFolder.file(...)`. With `"bars": 2` it adds a second bar with the same widgets,
and fails when each bar's copy of the widget runs the same helper: run it once, in a `pragma Singleton`.

With `--full`, which takes two to three times as long, it also clicks the widget with its popup open, which must close
the popup (set the popup's `anchor` to the widget), and measures 10 seconds with the popup closed: helpers that run or
repeat, requests and fast timers over the case's `idle-budget` fail (bind them to the popup's `visible`). Then it clicks
again, which must open exactly one popup, and removes the widget, as YASB does on a reload, which must leave no window
on the screen and log no warning. Last it loads the widgets again under the next revision, as after an update, and opens
the popup: one window, no warnings, no helper running twice, and every `expect` still true. Run with `--full` before a
release.

When a check doesn't suit the addon, such as a mail widget that has to poll while closed to show unread mail on the bar,
put a `uxlint.json` beside the cases with `"quiet": ["idle-cost"]`, which reports it as a note, or `"skip"`, or defaults
such as `"idle-budget"`. Say in it why, and tell the user. [references/checks.md](references/checks.md) lists every
check, what makes it fail and which ones need `--full`.

A tooltip counts when the item or a parent has `ToolTip.text`, or a child whose type name contains "tooltip". Add the
addon's own checks with `expect`: a QML expression in the widget's scope and the value it should have:

```json
"expect": [{ "widget": "john.weather", "eval": "days.count > 0", "equals": true }]
```

## 4. Look at every picture

The checks can't see contrast, clipping, overlap or a color that's wrong for the theme. A passing case keeps no
pictures, so run with `--keep-all` when you review them. Open each picture, and for each ask:

- Is every text readable against what's behind it, in both modes?
- Does anything use a color the theme doesn't, such as white cards in a dark popup?
- Is anything cut off, overlapping, or touching an edge it shouldn't?
- Do spacing and corners match the rest of the popup and the theme?
- Does the popup open next to the widget and away from the bar?
- Would longer names, more items or another language fit? Fake the longest names users are likely to have.
- Does every control that shows only an icon say what it does on hover?
- Does the bar button's tooltip tell the user something they can't see on the bar, such as what's next or what's
  wrong, rather than repeat the widget's name?

Before you report a finding, make sure it's the addon's:

- Render a failing case again on its own. A picture taken while the popup was still fading in can fail contrast or
  cut-off text once and pass the next time.
- Find where the color comes from. A finding in every widget at the same ratio, such as text at 3.27:1 in light mode
  on YASB's default theme, is the theme's, and white on the accent color at 4.48:1 is the FluentWinUI3 style's
  checked and highlighted buttons. Report those once, as the theme's or the style's, not against each addon. Where
  the addon picked the color is the addon's call: a theme's tertiary color is for hints, so text the user needs in
  it, such as an event's time, is the addon's to fix, and so is a state or accent color used as text, or text faded
  with `opacity`.
- A set of colors the user picks from, such as categories or calendars, stays the same in every theme by design. Put
  them in `fixed-colors` in `uxlint.json`, as hex colors, with the reason in its `notes`, such as `"notes":
  {"fixed-colors": "the calendar colors the user picks"}`, so the theme comparison shows only real misses. Turn colors
  the addon builds, such as with `Qt.hsla`, into hex with PyQt's `QColor`.
- A failing `expect` can mean the case is out of date, such as one that expects no settings after another addon
  started offering them. Check the case against what the addon does now before calling it a bug.

Report what you find with the case names, fix the addon, and run the cases again until they pass and look right.

## Limits

- A real `BarBase` needs YASB's Python side, so the stand-in bar gives widgets only `theme` and `edge`, in a row or a
  column, and each widget the bar's full thickness. `render.py` changes `required property BarBase bar` to an `Item`
  in its temporary copy. A widget that uses more of the bar needs a case that checks it in YASB itself.
- Windows decides the color scheme only for the whole app, so each case runs in its own process.
