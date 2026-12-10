# Spec: yasb-render, rendering YASB 3 addons under every condition

Date: 2026-12-10. Status: approved 2026-12-10, built.

## Why

amnweb's test of Drives showed white, square cards with no padding or usage bars: the cards lost their settings
whenever YASB loaded the widget after a change while it ran, which is how every user installs. Our tests never
loaded a widget that way, and never looked at a popup under another theme, in light mode, without
LibreHardwareMonitor, on a side bar or at 150% scaling. Each addon depends on things a user may or may not have, and
every combination needs to be seen before a release.

## Goals

- Render every popup of Prefs, Displays, Drives and Tasks under every combination that matters, check each, and build
  picture sheets for review. Run it once before any release.
- Fake every requirement, so the release check never touches the real system: no display switches, no real network calls,
  no files outside a temporary folder.
- Keep the renderer generic, so any YASB 3 author can use it on their own addon through a skill, and so it could later
  join amnweb's `yasb` skill next to `check.py`.

## Two layers

### 1. The renderer: generic

`render.py` renders one widget, theme or layout under one set of conditions, and prints a JSON report:

```
python render.py --yasb <YASB checkout or install> --case <case.json> --out <folder>
```

A case names the addon folders to install, the theme, the conditions and the fakes:

```json
{
  "name": "drives-no-lhm-warning",
  "addons": { "avodahrwx.drives": "../yasb-addons-drives" },
  "theme": "default",
  "scheme": "dark",
  "edge": "top",
  "scale": 1.5,
  "revision": 1,
  "widgets": ["avodahrwx.drives"],
  "open": "avodahrwx.drives",
  "replace": { "avodahrwx.drives/drives.ps1": "fakes/drives-warning.ps1" },
  "settings": { "avodahrwx.drives": { "lhmUrl": "http://127.0.0.1:9/none" } },
  "env": {},
  "files": { "local/YASB/data/avodahrwx.prefs/config.json": "fixtures/prefs-broken.json" },
  "serve": { "port": 18085, "path": "/data.json", "file": "fixtures/lhm-data.json" },
  "wait": 6000
}
```

What it does:

1. Lays out a temporary config folder and `%LOCALAPPDATA%`, installs the addons as `yasbc` would, replaces files with
   their fakes and writes the fixture files. Nothing of the user's is read or written.
2. Starts the app as YASB does: `-style FluentWinUI3`, YASB's types and import path, the color scheme, and
   `QT_SCALE_FACTOR` for the scale.
3. Puts a stand-in bar in a window at the chosen screen edge, with the theme, and loads each widget under
   `?revision=N`. A real `BarBase` needs YASB's Python context, so the stand-in gives widgets `theme` and `edge` and
   a horizontal or vertical row; settings in `settings` are set on each widget's `settings` object.
4. Saves a picture of the bar, opens the named widget's popup (its `togglePopup()`, or its `BackdropPopup`'s
   `open()`), waits, and saves a picture of the popup window.
5. Reports the QML warnings and errors, the popup's size and place, and whether it stays on the screen and clear of
   the bar.

The popups open as real windows, so they show on screen for a moment while each case runs.

### 2. Our release check: specific

A matrix file per addon lists the conditions that matter for it. The runner expands each into cases, renders them,
checks them, and writes a report with one picture sheet per addon.

Every addon runs under: YASB's default theme and Purrlescence; dark and light; top, bottom, left and right bars;
100%, 150% and 200% scaling; revision 0 and 1. That's 96 combinations each, so the runner tests every value of each
condition, not every product: each requirement and state below runs against all themes and modes at the top edge and
100%, and the edges and scales run with the defaults. A `--full` run does every product.

| Addon | Requirements, with and without | States |
| --- | --- | --- |
| Drives | LibreHardwareMonitor running (a local server with the readings fixture) or not (a closed port) | All healthy; a disk in warning (hot) and one critical (worn); a nearly full volume; one disk, and five |
| Displays | Prefs on the bar or not; one monitor, two, three, one off | A change waiting for Keep or Revert |
| Prefs | No supporting addon ("No settings to show"); each of Displays, Tasks and Purrlescence alone; all together | Changes waiting to be applied; a broken settings file; a broken section |
| Tasks | No token; a token the service rejects; TickTick or Todoist | No tasks; many tasks |

The fakes stand in for the real scripts and services:

- `drives.ps1` and `displays.ps1` are replaced by scripts that print fixture JSON, so the real ones never run. Displays'
  `set` and `check` print the fixture's state and change nothing.
- LibreHardwareMonitor is a local HTTP server serving `lhm-data.json` from Drives' tests.
- Tasks gets its token from the environment. A working service needs its backend's base address to be a setting;
  until it is, Tasks covers only the no-token and rejected-token cases.

### Checks

A case passes when:

- nothing in the log names one of the addon's files;
- the popup has a size, stays on the screen, and doesn't cover the bar;
- the widget's own checks hold, such as every Drives card having its settings.

Pictures still need a person, or an agent, to look at them: contrast, clipping, overlap and anything that just looks
wrong. The report puts each addon's pictures on a sheet, labelled, with failures first.

## The skill

`yasb-render`, in this repository's `.plugins` folder like the Prefs skill. It teaches an agent to:

1. write cases for an addon's own requirements and states, with fakes for anything that touches the system;
2. run them, read the report, and look at every picture;
3. fix what it finds and run them again.

It defers to amnweb's `yasb` skill for writing addons, and its `render.py` takes `--yasb` the way `check.py` does.

## Files

```
plugins/render/skills/yasb-render/   the skill, which other authors install
  SKILL.md
  scripts/render.py                  the generic renderer: one case
  scripts/run_cases.py               runs a folder of cases and writes report.html
  assets/print-json.ps1              the fake that stands in for an addon's script
release-check.py                     our matrices, in Python, since some fixtures hold times relative to now
.claude-plugin/marketplace.json      so Claude Code can install the skill
docs/specs/                          this spec
```

The renderer lives in the skill, so the skill carries everything it needs; the release check calls it from there.

## Known gaps to look for

- Drives' `placePopup()` only tells a bottom bar from the rest, so on a left or right bar its popup opens below the
  icon. The others likely do the same. The edge cases will show it.
- The stand-in bar isn't YASB's own layout, so the bar pictures show the widget, not how it sits among others.

## Decisions

1. The repository is public, so the skill and its scripts help other authors.
2. Tasks gets a `serviceAddress` setting, kept out of Prefs so a hand-edited settings file can't send the token
   elsewhere. The release check fakes a working service with it.
3. Once the renderer has proven itself here, offer it to amnweb for his `yasb` skill, along with the `yasb-render`
   skill.
4. The repository is named yasb-render, after the skill: "yasb-addons-battery" read as a battery widget. Our own
   cases run from release-check.py.
5. The renderer checks what it can of good design: cut-off text needs a tooltip, an icon-only button needs a
   tooltip, and a check box or switch without text needs an accessible name. The rest, such as whether a tooltip
   says something useful, is in the skill's questions for every picture. Broader design rules belong in amnweb's
   yasb skill, which covers writing the addon.
