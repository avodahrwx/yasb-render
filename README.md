# yasb-uxlint

yasb-uxlint is a UX linter for [YASB](https://github.com/amnweb/yasb) 3 addons. It shows your addon the way its users
will see it, and flags what gets in their way, with a picture of each problem.

It renders the addon in another theme, in Windows light and dark mode, on any edge of the screen, at other display
scales, without its requirements, and in states such as warnings and unsaved changes. Then it checks for text too faint
to read, controls the keyboard can't reach, popups that open off the screen, work done while nobody looks, and more.

The `yasb-uxlint` skill is for any YASB 3 author. It teaches an AI coding agent to write cases for an addon, fake
whatever the addon reads from or changes, render them, and look at every picture. Its scripts work without an agent
too.

[The list of checks](plugins/uxlint/skills/yasb-uxlint/references/checks.md), part of the skill, lists every check, what
makes it fail, and which ones need `--full`.

## The yasb-uxlint skill

Install it next to amnweb's [`yasb` skill](https://github.com/amnweb/yasb-skills), which covers writing the addon
itself.

In Claude Code:

```
/plugin marketplace add avodahrwx/yasb-uxlint
/plugin install uxlint@yasb-uxlint
```

For another agent, copy the [`plugins/uxlint/skills/yasb-uxlint`](plugins/uxlint/skills/yasb-uxlint) folder into its
skills folder, next to the `yasb` skill.

Then ask, for example, "render my widget in light and dark mode, on every bar edge, with and without its service".

### Without an agent

You need YASB's repository with its Python packages installed (`pip install -e <repo>`), or YASB's install folder and
a Python with PyQt6, as the `yasb` skill's `check.py` does.

Render one case:

```powershell
python plugins/uxlint/skills/yasb-uxlint/scripts/render.py --yasb <YASB> --case my-case.json --out out
```

Run a folder of cases and write `out/report.html`, which starts with what was tested, each addon's situations and the
themes, modes, edges and scales they ran under, and the checks, then lists each problem once, says what it means and how
to fix it, and shows it marked on a close-up, and `out/report.md`, the same without pictures:

```powershell
python plugins/uxlint/skills/yasb-uxlint/scripts/run_cases.py --yasb <YASB> --cases cases --out out
```

The case format is described at the top of [render.py](plugins/uxlint/skills/yasb-uxlint/scripts/render.py), and the
[skill](plugins/uxlint/skills/yasb-uxlint/SKILL.md) explains which conditions to cover and how to fake requirements.

`tests/self_test.py --yasb <YASB>` renders a widget built to fail each check, and fails itself when a check stops
firing.

Cases render on the screen, in real windows, which take over the keyboard and mouse while they run, so `run_cases.py`
asks before it starts (`--yes` skips the question) and says when you can use them again. A case renders at its own
scale, whatever Windows' display scaling is.

`--offscreen` renders in memory instead, so nothing shows and you can keep working, several cases at a time (one for
every four processors, up to six, or `--jobs`). It renders only light cases: Qt's offscreen platform has no theme, so it
can't do dark mode, and a dark case there would render light. It also has no see-through check, as its software renderer
blends see-through backgrounds otherwise than YASB does on the screen. Everything happens in a temporary folder: nothing
of yours is read or written.

## Keeping an addon's cases

Keep the cases with the addon, in a `.uxlint-tests` folder: a script that writes them, and their fixtures, written
again before each run when they hold times relative to now. Run them with `--runs`, which keeps every run in
`runs/<date and time>`, compares it with the newest baseline, and makes `latest.html` open its report. At a release,
`--save-baseline <version>` keeps the whole run as a baseline, and later runs flag every picture that changed from it:

```powershell
python .uxlint-tests/make-cases.py
python <skill>/scripts/run_cases.py --yasb <YASB> --cases .uxlint-tests/cases --runs .uxlint-tests/out --full
```

My own addons do this, each in its repository:
[Prefs](https://github.com/avodahrwx/yasb-addons-prefs/tree/main/.uxlint-tests),
[Displays](https://github.com/avodahrwx/yasb-addons-displays/tree/main/.uxlint-tests),
[Drives](https://github.com/avodahrwx/yasb-addons-drives/tree/main/.uxlint-tests) and
[Tasks](https://github.com/avodahrwx/yasb-addons-tasks/tree/main/.uxlint-tests). Each covers its addon's situations
under YASB's default theme and Purrlescence, in both modes, then its first situation on every bar edge, at 150% and
200%, on a fresh start, on a small screen and on two bars, with every check `--full` adds: 10 to 15 minutes an addon, on
the screen.

The design is in [docs/specs](docs/specs).

## License

[MIT](LICENSE)

## More for YASB

- [YASB](https://github.com/amnweb/yasb): the status bar for Windows that these addons run on.
- [yasb-addons](https://github.com/amnweb/yasb-addons): the official collection of YASB addons.

### My other YASB projects

- [Catelier](https://github.com/avodahrwx/catelier): a Catppuccin bar for YASB 3, with its Purrlescence theme, Taboret
  layout and widgets for komorebi and GlazeWM. It comes with Prefs, Displays, Drives and Tasks.
- [Prefs](https://github.com/avodahrwx/yasb-addons-prefs): one settings panel for your theme, layout and widgets, kept
  in a file that updates never touch.
- [Displays](https://github.com/avodahrwx/yasb-addons-displays): switch between Extended, Mirrored and one monitor
  alone, and set each monitor's brightness and contrast.
- [Drives](https://github.com/avodahrwx/yasb-addons-drives): how full your drives are and how healthy each disk is.
- [Tasks](https://github.com/avodahrwx/yasb-addons-tasks): your TickTick or Todoist tasks on the bar.

My other projects are on [my GitHub profile](https://github.com/avodahrwx).
