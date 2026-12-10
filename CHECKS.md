# What yasb-render checks

Each case is rendered and then checked. A failed check fails the case; a note shows in the report and fails
nothing.

Most checks run in every run. A few take about 15 seconds more per case, because they do things to the widget after
its pictures are taken, so they run only with `--full`. Run without it while you work, and with it before a release.

Checks marked *planned* are specified in [docs/specs](docs/specs) but not built yet.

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
| Click targets *(planned)* | Something you click is smaller than 24 × 24 px and too close to the next thing you can click (WCAG 2.5.8) | Failure | Every run |
| Small screens *(planned)* | The popup doesn't fit the screen the case sets with `screen`, such as a 1366 × 768 laptop at 150%, and the part that doesn't fit can't be scrolled | Failure | Every run |
| Spilling text *(planned)* | Text that isn't shortened or wrapped runs over other text, a control or its container's edge | Failure | Every run |
| Layout jumps *(planned)* | The popup, or something in it, moves or resizes by more than 4 px after it opens | Note | Every run |
| Small text *(planned)* | Text is smaller than 11 px | Note | Every run |
| Keyboard *(planned)* | Tab doesn't reach every control, focus isn't visible, or Escape doesn't close the popup. Specified in the accessibility spec | Failure | Every run |

## YASB's rules

These follow the rules in amnweb's [`yasb` skill](https://github.com/amnweb/yasb-skills). That skill's `check.py`
reads an addon's files; these watch what the addon does when it runs.

| Check | Fails when | Result | Runs |
| --- | --- | --- | --- |
| Theme colors *(planned)* | A text, fill or border has the same color in two cases that differ only in theme, so it ignores the theme. Windows' accent, colors the case sets and colors listed in `fixed-colors` are exempt | Failure | Every run, for cases that have a partner in another theme |
| Two bars *(planned)* | With `"bars": 2`, a helper or a request runs twice as often as with one bar, when one shared copy would do | Failure | Every run, for cases that set `bars` |
| Data in the addon's folder | The addon writes a file into its own folder, which the next update replaces | Failure | Every run |
| Clicking the widget again | Clicking the widget while its popup is open doesn't close it, or opens a second popup | Failure | `--full` |
| Removing the widget | A window is left on the screen, or a warning shows, after the widget is removed with its popup open, as YASB does on a reload. A window the widget doesn't own, such as one made with `createObject(null)` or kept in a shared singleton, is what usually stays | Failure | `--full` |
| Work while closed *(planned)* | With the popup closed, a helper or request runs more often than every 30 seconds, or a repeating timer fires faster than every second. A case can set its own budget with `idle-budget` | Failure over the budget; the counts are always in the report | `--full` |
| Reloading *(planned)* | Loading the addon again, as after an update, leaves a window or a second running helper, logs a warning, or breaks one of the case's `expect` checks | Failure | `--full` |

## Changes since the last release

| Check | Shows when | Result | Runs |
| --- | --- | --- | --- |
| Changed pictures | With `--baseline`, a picture differs from the same case in the baseline. The changed pixels are marked in magenta | Change | Runs with `--baseline` |

## Things only a person can check

Pictures can show things no check measures: a color that's wrong for the theme, spacing that doesn't match, a
tooltip that only repeats what the bar shows. Step 4 of the [skill](plugins/render/skills/yasb-render/SKILL.md) lists
what to look for. A passing case keeps no pictures, so run with `--keep-all` when you look.
