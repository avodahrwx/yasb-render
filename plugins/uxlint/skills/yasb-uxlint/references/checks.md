# What yasb-uxlint checks

Each case is rendered and then checked. A failed check fails the case; a note shows in the report and fails
nothing.

Cases render on the screen. `--offscreen` renders light cases only, as Qt's offscreen platform has no dark mode, and
without the see-through check, as its renderer blends see-through backgrounds otherwise than YASB does.

Most checks run in every run. A few take about 15 seconds more per case, because they do things to the widget after
its pictures are taken, so they run only with `--full`. Run without it while you work, and with it before a release.

The specs behind these checks are in the yasb-uxlint repository's [docs/specs](https://github.com/avodahrwx/yasb-uxlint/tree/main/docs/specs).

## Basic function

| Check | Fails when | Result | Runs |
| --- | --- | --- | --- |
| Popup opens | The popup doesn't open, or opens empty | Failure | Every run |
| Popup placement | The popup leaves the screen or covers the bar | Failure | Every run |
| Network | The addon asks anywhere but this PC for something. The request is turned away, so a missed fake can't reach a real service | Failure | Every run |
| QML warnings | A warning names one of the addon's files and the case doesn't list it in `allow` | Failure | Every run |
| Expectations | One of the case's own `expect` checks isn't true | Failure | Every run |
| Case setup | The case sets a setting the addon doesn't have, or one of its steps fails | Failure | Every run |

## Usability and accessibility

| Check | Fails when | Result | Runs |
| --- | --- | --- | --- |
| Contrast | Text is below 4.5:1 against what's behind it, or large text and icons are below 3:1 (WCAG 1.4.3 and 1.4.11). Disabled controls and placeholders are exempt | Failure | Every run |
| See-through themes | The theme lets the desktop show through, and the text loses contrast over a black, grey or white wallpaper. It's for the theme's author; `"theme-check": true` makes it a failure | Note | Every run |
| Cut-off text | Text ends in "…" and no tooltip shows the whole of it | Failure | Every run |
| Icon buttons | A button shows only an icon and has no tooltip | Failure | Every run |
| Unnamed controls | A switch or check box has no text and no `Accessible.name`, so a screen reader can't name it | Failure | Every run |
| Click targets | Something you click is smaller than 24 × 24 px and too close to the next thing you can click (WCAG 2.5.8) | Failure | Every run |
| Small screens | With `"screen": {"width": 1366, "height": 768}`, the popup is bigger than the room beside the bar on that screen at the case's scale, and nothing in it scrolls. The real screen isn't changed: a popup with something that scrolls is taken to fit | Failure | Every run |
| Spilling text | Text that isn't shortened or wrapped runs over other text, a control or its container's edge, or text on the bar runs past the bar's edge, as a widget laid out in a row does on a left or right bar | Failure | Every run |
| Layout jumps | The popup, or something in it, moves or resizes by more than 4 px after it opens | Note | Every run |
| Small text | Text is smaller than 11 px | Note | Every run |
| Keyboard | In the open popup, Tab never reaches a control, such as a Rectangle with a MouseArea, or Escape doesn't close the popup (WCAG 2.1.1). A popup with no controls passes. A disabled control, such as a MouseArea with `enabled: false`, doesn't count | Failure | Every run |
| Visible focus | A control has the keyboard focus but looks no different (WCAG 2.4.7) | Note | Every run |
| Focus out of sight | Tab moves the focus to a control scrolled or cut out of view, and nothing scrolls to it (WCAG 2.4.11) | Failure | Every run |
| Focus ring cut off | A parent that clips, such as a list or a section sliding open, cuts off part of a control's focus ring | Note | Every run |
| Opening from the keyboard | With the widget focused, Enter and Space don't open its popup. YASB's bar doesn't take the focus by itself, so this is a note: a hotkey is the usual way in | Note | Every run |

## YASB's rules

These follow the rules in amnweb's [`yasb` skill](https://github.com/amnweb/yasb-skills). That skill's `check.py`
reads an addon's files; these watch what the addon does when it runs.

| Check | Fails when | Result | Runs |
| --- | --- | --- | --- |
| Theme colors | A text, fill or border has the same color in two cases that differ only in theme, so it ignores the theme. Windows' accent, colors the case sets and colors listed in `fixed-colors` are exempt | Failure | Every run, for cases that have a partner in another theme |
| Two bars | With `"bars": 2`, each bar's copy of the widget runs the same helper, when one shared copy, in a singleton, would do. Requests aren't counted yet | Failure | Every run, for cases that set `bars` |
| Data outside the DataFolder | The addon writes a file into its own folder, which the next update replaces, or into `%LOCALAPPDATA%\YASB` outside its DataFolder, which yasb-addons rejects | Failure | Every run |
| Clicking the widget again | Clicking the widget while its popup is open doesn't close it, or opens a second popup | Failure | `--full` |
| Removing the widget | A window is left on the screen, or a warning shows, after the widget is removed with its popup open, as YASB does on a reload. A window the widget doesn't own, such as one made with `createObject(null)` or kept in a shared singleton, is what usually stays | Failure | `--full` |
| Work while closed | Over 10 seconds with the popup closed: helpers run more than once, requests go out more than once, a helper is set to repeat more often than every 30 seconds, or a timer repeats faster than every second. `idle-budget` changes those limits | Failure over the budget; the counts are always in the report | `--full` |
| Reloading | Loading the addon again, as after an update, leaves a window or a second running helper, logs a warning, or breaks one of the case's `expect` checks | Failure | `--full` |

## Changes since the last release

| Check | Shows when | Result | Runs |
| --- | --- | --- | --- |
| Changed pictures | With `--baseline`, a picture differs from the same case in the baseline. The changed pixels are marked in magenta | Change | Runs with `--baseline` |

## Things only a person can check

Pictures can show things no check measures: a color that's wrong for the theme, spacing that doesn't match, a
tooltip that only repeats what the bar shows. Step 4 of the [skill](../SKILL.md) lists
what to look for. A passing case keeps no pictures, so run with `--keep-all` when you look.

## Quieting or skipping checks

Some findings are fine for some addons. A widget that shows unread mail on the bar has to check for mail while its
popup is closed. Put a `uxlint.json` beside your cases to say so once for all of them:

```json
{
  "quiet": ["idle-cost"],
  "skip": ["network"],
  "idle-budget": { "runs": 1, "requests": 3, "timer": 1000, "interval": 30000 }
}
```

- `quiet` lists kinds of finding to report as notes instead of failures. They still show in the report.
- `skip` lists kinds to leave out altogether.
- Any other key is a default for every case in the folder, such as `idle-budget`. A case's own keys win, and a case
  can have its own `quiet` and `skip`, which add to the folder's.

`idle-budget` counts per 10 seconds: `runs` helper runs, `requests` requests, timers no faster than `timer`
milliseconds, and helpers set to repeat no more often than every `interval` milliseconds.

The kinds are the names render.py writes in each case's report: `popup`, `placement`, `network`, `qml-warning`,
`expectation`, `case`, `contrast`, `see-through`, `cut-off`, `icon-button`, `unnamed-control`, `data-in-addon`,
`reopen`, `left-behind`, `idle-cost`, `per-bar`, `small-target`, `too-tall`, `spill`, `jump`, `small-text`,
`fixed-color`, `reload`, `keyboard`, `focus-visible`, `focus-hidden`, `focus-cut`, `keyboard-open`, `skipped` and `changed`.
