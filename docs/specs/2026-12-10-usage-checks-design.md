# Spec: usability and YASB usage checks in yasb-render

Written 2026-12-10. Status: agreed 2026-12-10. Built: all twelve checks, `--full` and `yasb-render.json` (2026-12-10). The decisions are at the end.

## Why

yasb-render checks contrast, cut-off text, icon buttons without a tooltip, unnamed controls, placement and warnings.
Two kinds of problem still need someone looking at pictures, or don't show in pictures at all:

- **Usability** that can be measured: targets too small to click, a popup taller than a laptop's screen, text spilling
  over its neighbours, a popup that jumps when its data arrives, text too small to read.
- **YASB's own rules**, from the yasb skill, that `check.py` can't see because they're about what the addon does when
  it runs: colors that ignore the theme, a popup that opens twice or outlives its widget, work done while nobody is
  looking, data kept where an update deletes it, a helper run once per bar, and an addon that doesn't survive a
  reload.

Every check here has a clear pass or fail, so it can run on every case without anyone looking.

## Goals

- Twelve new checks, each a `finding` with a kind, a severity and a marked picture where there's something to mark.
- Each kind explained in the report in plain words, as the existing kinds are.
- No false failure on YASB's own widgets, on Catelier's addons, or on the self-test's readable fixture.
- The self-test grows a fixture that trips each new check.

## Not goals

- Keyboard checks: they're in the accessibility spec (`2026-12-10-accessibility-design.md`, "Keyboard").
- Judgement calls: hover feedback, pointer shapes, whether a color means something on its own. Those stay in step 4
  of the skill, "Look at every picture".
- Measuring speed. Cost here is counted (runs, requests, timers), not timed.

## How it can be measured (checked 2026-12-10, YASB origin/main)

- Every program YASB's `Process` runs goes through one module function, `core.services.process.process._start`.
  render.py can wrap it before QML loads, and so count each run with its command line and time. `Process` also has
  its own repeat timer (`_tick`).
- QML `Timer`s are objects in the widget's tree: their `interval`, `repeat` and `running` can be read.
- Every network request already passes render.py's network access manager.
- The addon is copied into a temporary root, so its folder can be listed before and after.
- The stand-in bar is render.py's own window, so a second bar is a second instance of it.

## UI checks

### 1. Click targets (kind `small-target`, failure)

Every enabled, visible item that takes a click (an `AbstractButton`, a `MouseArea`, a `TapHandler`'s parent, an
`ItemDelegate`) must be at least 24 × 24 px, as WCAG 2.2's 2.5.8 Target Size (Minimum) asks, measured in logical
pixels in the scene. WCAG's spacing exception applies: a smaller target passes when a 24 px circle centred on it
crosses no other target's circle. Text links inside a sentence are exempt, as in WCAG.

### 2. Small screens (kind `too-tall`, failure; new case key `screen`)

`"screen": {"width": 1366, "height": 768}` gives the case a screen of that size in logical pixels, divided by
`scale`, so 1366 × 768 at 150% is 911 × 512. The popup fails when it's taller or wider than what's left beside the
bar, less the popup's gap, unless the part that doesn't fit scrolls (a `Flickable` or `ScrollView` whose content is
taller than itself). The real window isn't moved: the check compares the popup's size with that area. The release
check adds a 1366 × 768 case at 150% for each addon.

### 3. Text spilling out (kind `spill`, failure)

A `Text` or `Label` that isn't elided and doesn't wrap fails when its painted text is wider than its own box and the
extra width crosses another visible text or control, or the edge of a clipping parent. The existing `cut-off` check
covers text that is elided; this one covers text that isn't.

### 4. Layout jumps (kind `jump`, note)

The popup's size and each card's place are measured when the popup first shows, then again after the case's `wait`.
A change of more than 4 px is noted, with both pictures. It's a note rather than a failure, because some popups grow
on purpose as data arrives; the note says to reserve the space, or to show a placeholder of the final size.

### 5. Text size (kind `small-text`, note)

Text smaller than 11 logical px is noted. WCAG sets no minimum, so it's a note: Windows' own smallest text (Caption,
12 px) is the usual floor.

## YASB usage checks

Each names the rule in the yasb skill it follows.

### 6. Colors that ignore the theme (kind `fixed-color`, failure; rule 2)

render.py records the color of every visible text, fill and border, keyed by the item's path in the tree and its
text. run_cases.py pairs cases that differ only in `theme`, and fails each item whose color is exactly the same in
both. Exempt: transparent, Windows' accent (pinned) and the shades the theme derives from it, colors the case sets
through `settings`, and colors listed in a new case key, `"fixed-colors": ["#ffffff"]`, for a logo or a color with a
meaning of its own. A case without a partner of another theme skips the check; the skill tells authors to have one.

### 7. Clicking the widget again (kind `reopen`, failure; rule 3, `anchor`)

With the popup open, render.py clicks the widget's centre with a synthetic press and release. After 500 ms no popup
window may be visible. A second click must show exactly one. Fails on a popup that closes and opens again, or a
second popup.

### 8. Removing the widget (kind `left-behind`, failure; rule 3, `Component.onDestruction`)

Found while building it: YASB removes a widget with `setParentItem(None)` and `deleteLater()`, as render.py does, and
that destroys every window the widget owns, a `BackdropPopup` without `onDestruction` included. So this check finds
windows the widget doesn't own, such as one made with `createObject(null)` or kept in a singleton, not a missing
`onDestruction` on its own.

With the popup open, render.py destroys the widget, as YASB does on a reload, and processes events for 500 ms. No
window but the bar may be visible, and no warning may name the addon's files. Runs after the pictures, so it doesn't
change them.

### 9. Work while nobody's looking (kind `idle-cost`, note; failure over a budget; rule 8)

After the pictures the popup is closed, and for 10 seconds render.py counts helper runs (with their command lines),
network requests, and repeating timers that are running. The report shows the counts for every case. Over the
budget it's a failure: by default no helper or request more often than every 30 seconds, and no repeating timer
faster than 1 second. A case can set its own budget with `"idle-budget": {"runs": 1, "requests": 0, "timer": 1000}`
per 10 seconds, for a widget whose bar text really is live. The same counts with the popup open are reported, not
judged.

### 10. Data in the addon's folder (kind `data-in-addon`, failure; rule 11)

The addon's temporary folder is listed, with sizes and times, before the widget loads and after the case ends. Any
file created or changed there fails: the next update replaces that folder. The message names the file and suggests
FileStore in `%LOCALAPPDATA%\YASB` or the config folder.

### 11. Two bars (kind `per-bar`, failure; new case key `bars`; the singleton rule)

As built: QML gives a `Process` declared in a widget no QObject parent and no context render.py can follow, so the
bars are told apart by creation order: each bar's widgets are made in turn, and a singleton's `Process` only once.
A command with a `Process` from each bar's turn fails. Requests aren't counted per bar yet.

`"bars": 2` puts a second stand-in bar on the opposite edge, with the same widgets. Over the case, a helper command
line, or a request to the same URL, that runs twice as often as with one bar fails: data every bar shows belongs in
a `pragma Singleton`. The release check adds one two-bar case per addon.

### 12. Reloading (kind `reload`, failure)

After the case, render.py destroys the widgets and loads them again under the next `revision`, as YASB does after an
update, then opens the popup once more. Fails on a window left from the first load, a warning, two `Process`
objects running the same command at once, or a singleton's state lost when it shouldn't be (the case can say what to
expect with `expect`, which runs again after the reload).

## Order in a case

1. Load, wait, open the popup, take the pictures, run `expect`: as now. Checks 1 to 5 measure on the open popup;
   check 4's first measurement is taken as it opens.
2. Check 7 (click again), then check 9 (idle, popup closed), then check 8 (remove), then check 12 (reload, open,
   `expect` again). Check 10 compares the folder last. Check 6 and check 11 are run_cases.py's, across cases.

Steps after the pictures (checks 7, 8, 9 and 12) add about 15 seconds a case, so they run only with a new flag,
`--full`, which release checks use. Without it, a run is quick: what authors run while working.

## Report

Each kind gets a title, what it means, who it affects and how to fix it, in `report.py`'s `KINDS`, worded for
readers who don't write code, like the rest. `idle-cost` shows its counts in the "Every test" table as a small
column ("Idle: 2 runs, 0 requests").

## The skill

SKILL.md section 3 lists the new checks in two groups, usability and YASB's rules, each in a sentence with its fix.
Section 1 adds: a second theme for each case (check 6), one small-screen case (check 2) and one two-bar case
(check 11).

## Self-test

`tests/fixtures/test.checks/Checks.qml` gains a 16 px button, a popup taller than 512 px, a label that spills, a
card that grows after 300 ms, 9 px text, a hard-coded `#ff00ff` fill, a popup without `anchor`, no
`onDestruction`, a 200 ms repeating timer, a FileStore write into its own folder, and a helper run per bar. The
readable fixture must still trip nothing.

## Order of work

0. `--full`, and CHECKS.md, which lists every check and whether it runs without `--full`.
1. Check 10 (folder), check 7 (click again), check 8 (remove): small and certain.
2. Check 9 (idle cost), with the `_start` wrapper; then check 11 (two bars), which uses the same counts.
3. Checks 1, 3 and 5 (target size, spill, text size): measured on the tree render.py already walks.
4. Check 2 (small screens) and check 4 (jumps).
5. Check 6 (theme colors), across cases.
6. Check 12 (reload).
7. Run the release check and Catelier's addons; tune what fails falsely; then SKILL.md, the report and the self-test.

## Decisions

Agreed 2026-12-10:

1. `jump` and `small-text` are notes, not failures: some popups grow on purpose, and WCAG sets no minimum size.
2. The idle budget's defaults: no helper run or request more often than every 30 seconds, no repeating timer faster
   than 1 second, per 10 seconds measured; a case can set its own with `idle-budget`.
3. Quick is the default: checks 7, 8, 9 and 12 run only with `--full`, which the release check passes.
4. Check 6 exempts Windows' accent and its shades. A third render with another accent is added only if that proves
   unreliable.

## Added while building: yasb-render.json

A file beside the cases, holding defaults for every case there: `skip` (kinds left out), `quiet` (kinds reported as
notes instead of failures) and any case key, such as `idle-budget`. A case's own keys win; its own `skip` and `quiet`
add to the folder's. For findings that are right for an addon, such as a mail widget polling while closed.

## Found while building checks 1 to 6 and 12

- PyQt can't convert Qt Quick's enum properties (`elide`, `wrapMode`, `horizontalAlignment`, `acceptedButtons`) or a
  Rectangle's grouped `border`: render.py reads them through a QML expression. Qt numbers `Text.ElideNone` 3.
- A Rectangle reports a 1 px black border it doesn't draw unless one is set, and QML can't tell which: check 6
  leaves that one out.
- A synthetic click leaves the pointer on the widget, so its hover tooltip showed and counted as a second window
  after a reload: render.py moves the pointer off after each click.
- Check 2 can't shrink the real screen. It compares the popup's size with the small screen's room, and fails only a
  popup with nothing that scrolls.
- Checks 1, 3, 5 and 6 look only at items declared in the addons' own files, so the style's and YASB's internals,
  such as BackdropPopup's own MouseArea, never count.
