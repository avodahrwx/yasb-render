"""Writes report.html and report.md from the case reports render.py wrote: what was found, what each finding means,
and where it happens, for readers who don't write code as much as for those who do.

    python report.py <folder of case reports> [--title "Weather widget"] [--baseline <folder>]

run_cases.py calls it after a run. The report opens with a verdict, then each problem once, in plain words, with
what it means, how to fix it, where it happens and a close-up with the spot marked, then every test on a line of its
own. report.md has the same findings without pictures, for an issue or a message.
"""

import argparse
import datetime
import html
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

# Each kind of finding in plain words, in the order the report shows them: what stops an addon from working first,
# then what its users run into, then notes and changes
KINDS: dict[str, dict[str, str]] = {
    "popup": {
        "title": "The popup didn't open",
        "means": "Clicking the widget didn't open its popup, or the popup was empty.",
        "affects": "Everyone using the widget in these situations.",
        "fix": "Check the QML warnings for the same test. A popup waiting for data it never gets is the usual cause.",
    },
    "placement": {
        "title": "The popup opens in the wrong place",
        "means": "The popup went off the screen or covered the bar.",
        "affects": "Anyone whose bar is on this edge of the screen.",
        "fix": "Open the popup beside the bar, on the side away from the screen's edge, and keep it on the screen.",
    },
    "network": {
        "title": "The addon tried to reach the internet",
        "means": "During the test the addon asked a real web address for something. Tests turn every such request "
                 "away, so nothing real is ever reached.",
        "affects": "The test, which didn't test what it should. It may also mean the addon sends data users don't "
                   "expect.",
        "fix": "Point the addon at a stand-in server in the test, through one of its settings.",
    },
    "qml-warning": {
        "title": "Warnings in YASB's log",
        "means": "The addon's code logged a warning: something in it doesn't work the way it was written to.",
        "affects": "Often nobody visibly, but some warnings show up as wrong values or a slow popup, and users see "
                   "them in YASB's log.",
        "fix": "Fix the line each warning names. A test that expects a warning lists it as allowed.",
    },
    "expectation": {
        "title": "A test's own check failed",
        "means": "The test checks something specific about the addon, and it wasn't true.",
        "affects": "Depends on the check: it's what the test's author said must be true.",
        "fix": "Read the check and its result: either the addon or the test is wrong.",
    },
    "case": {
        "title": "A test couldn't be set up",
        "means": "The test asks for a setting the addon doesn't have, or one of its steps failed.",
        "affects": "The test, which ran in a different situation than intended.",
        "fix": "Check the setting's name against the addon, or the step that failed.",
    },
    "contrast": {
        "title": "Text or icons too faint to read",
        "means": "There isn't enough difference between the text, or icon, and what's behind it. It's measured as a "
                 "ratio from 1:1, invisible, to 21:1, black on white. Text needs at least 4.5:1; large text and "
                 "icons need 3:1.",
        "affects": "People with low vision or older eyes, anyone with a dim screen or sunlight on it, and everyone "
                   "at a glance.",
        "fix": "Use the theme's text colors for words. Keep warning, error and accent colors for icons, fills and "
               "small marks, which need less contrast. These colors are often too light for text in light mode.",
        "standard": "WCAG 2.2: 1.4.3 Contrast (Minimum), 1.4.11 Non-text Contrast",
    },
    "cut-off": {
        "title": "Text cut off, with no way to read the rest",
        "means": "A name or label ends in \"…\", and nothing shows the whole of it.",
        "affects": "Anyone whose names are longer than the ones tested: other monitors, drives or languages.",
        "fix": "Give the text room, or show something shorter, such as a number. Where it still doesn't fit, show "
               "the whole text in a tooltip.",
    },
    "icon-button": {
        "title": "Icon buttons that don't say what they do",
        "means": "A button shows only an icon, and pointing at it shows no tooltip.",
        "affects": "Anyone who doesn't recognize the icon.",
        "fix": "Add a tooltip with the button's name.",
        "standard": "WCAG 2.2: 1.1.1 Non-text Content",
    },
    "unnamed-control": {
        "title": "Controls a screen reader can't name",
        "means": "A switch or check box has no name, so a screen reader says only \"switch\".",
        "affects": "People who use a screen reader.",
        "fix": "Give the control the name of the label beside it.",
        "standard": "WCAG 2.2: 4.1.2 Name, Role, Value",
    },
    "small-target": {
        "title": "Things to click that are too small",
        "means": "A button or other target is smaller than 24 by 24 pixels and sits close to another one.",
        "affects": "Anyone with a shaky hand, a touch screen or a trackpad: it's easy to click the wrong one.",
        "fix": "Make the target at least 24 px each way, or leave more room around it.",
        "standard": "WCAG 2.2: 2.5.8 Target Size (Minimum)",
    },
    "too-tall": {
        "title": "The popup doesn't fit a small screen",
        "means": "The popup is bigger than the room beside the bar on the small screen the test sets, and nothing "
                 "in it scrolls, so part of it would be off the screen.",
        "affects": "Anyone with a laptop or a high display scale.",
        "fix": "Cap the popup's height to the screen and put its list in a ListView or ScrollView.",
    },
    "spill": {
        "title": "Text running over other things",
        "means": "A label is wider than its space, isn't shortened with \"…\" or wrapped, and runs over other "
                 "text, a control or the edge of the window.",
        "affects": "Anyone with longer names or another language: the words overlap and can't be read.",
        "fix": "Let the label wrap, or shorten it with elide and show the whole text in a tooltip.",
    },
    "jump": {
        "title": "The popup jumps after it opens",
        "means": "The popup changed size, or moved things in it, after it appeared, usually when its data "
                 "arrived.",
        "affects": "Everyone: a button can move just as you click it.",
        "fix": "Reserve the space, or show a placeholder the size of what's coming.",
    },
    "small-text": {
        "title": "Very small text",
        "means": "Text smaller than 11 pixels. Windows' own smallest text is 12.",
        "affects": "People with low vision, and anyone on a high-resolution screen at a low scale.",
        "fix": "Use the theme's small font, or at least 11 px.",
    },
    "fixed-color": {
        "title": "Colors that don't follow the theme",
        "means": "The same thing has exactly the same color in two themes, so it doesn't come from the theme.",
        "affects": "People using a theme other than the one the addon was made with: the color may clash or be "
                   "hard to read.",
        "fix": "Take colors from the theme, through the widget's settings. A color that must stay, such as a "
               "logo's, goes in fixed-colors.",
    },
    "reload": {
        "title": "Problems after a reload",
        "means": "When the addon was loaded again, as after an update, more than one window showed, a warning "
                 "was logged, a helper ran twice, or one of the test's own checks stopped being true.",
        "affects": "Everyone who updates the addon or edits their config while YASB runs.",
        "fix": "Keep windows and helpers inside the widget, or in one shared singleton, so a reload replaces "
               "them instead of adding more.",
    },
    "keyboard": {
        "title": "Things the keyboard can't reach",
        "means": "In the open popup, pressing Tab never reaches a control, or Escape doesn't close the popup.",
        "affects": "People who use the keyboard instead of a mouse, and people using a screen reader, which moves "
                   "the same way.",
        "fix": "Use Qt Quick's own controls, such as Button and Switch, which take the focus. A Rectangle with a "
               "MouseArea needs activeFocusOnTab, Keys handlers and an Accessible role.",
        "standard": "WCAG 2.2: 2.1.1 Keyboard",
    },
    "focus-visible": {
        "title": "Focus that can't be seen",
        "means": "A control has the keyboard focus, but nothing on the screen shows it.",
        "affects": "Keyboard users, who can't tell where they are.",
        "fix": "Show a focus ring or a highlight while the control has activeFocus, as Qt Quick's controls do.",
        "standard": "WCAG 2.2: 2.4.7 Focus Visible",
    },
    "focus-hidden": {
        "title": "Focus out of sight",
        "means": "Tab moves the keyboard focus to a control that is scrolled out of view or cut off, and the popup "
                 "doesn't scroll to it.",
        "affects": "Keyboard users, who lose track of where they are, and type into a control they can't see.",
        "fix": "Scroll the list to the focused control when the window's activeFocusItem changes, as a "
               "Flickable's contentY can.",
        "standard": "WCAG 2.2: 2.4.11 Focus Not Obscured (Minimum)",
    },
    "focus-cut": {
        "title": "Focus ring cut off",
        "means": "A control's focus ring, which Qt Quick draws just outside its edges, is cut off by a parent that "
                 "clips, such as a list or a section that slides open.",
        "affects": "Keyboard users, who see only part of the ring, or none of it on one side.",
        "fix": "Leave a few pixels of room inside the clipping item, or clip only while it scrolls or slides.",
        "standard": "WCAG 2.2: 2.4.7 Focus Visible",
    },
    "keyboard-open": {
        "title": "No keyboard way to open the popup",
        "means": "With the widget focused, Enter and Space don't open its popup.",
        "affects": "Keyboard users. YASB's bar doesn't take the focus on its own, so a hotkey is their usual way in; "
                   "this matters most for widgets without one.",
        "fix": "Handle Keys.onReturnPressed and Keys.onSpacePressed, and Accessible.onPressAction, by opening the "
               "popup, and offer a hotkey setting.",
    },
    "data-in-addon": {
        "title": "Files written outside the addon's DataFolder",
        "means": "The addon created or changed a file in the folder it's installed in, or in %LOCALAPPDATA%\\YASB "
                 "outside its DataFolder.",
        "affects": "Everyone who updates the addon: an update replaces its folder, and the file is lost. A path of "
                   "its own in %LOCALAPPDATA%\\YASB can clash with another addon, and yasb-addons rejects it.",
        "fix": "Keep data in the addon's DataFolder (import Yasb.Common), with FileStore: "
               "FileStore.write(dataFolder.file(\"state.json\"), text).",
    },
    "reopen": {
        "title": "Clicking the widget doesn't close its popup",
        "means": "With the popup open, a click on the widget should close it. Here the popup closed and opened again, "
                 "or stayed open, or a second click didn't show exactly one popup.",
        "affects": "Everyone: the popup can only be closed by clicking somewhere else.",
        "fix": "Set the popup's anchor to the widget, so a click on the widget toggles it.",
    },
    "left-behind": {
        "title": "Windows left behind when the widget is removed",
        "means": "When the widget was removed, as YASB does on a reload or an update, a window stayed on the screen, "
                 "or a warning was logged.",
        "affects": "Everyone who reloads or updates the addon: the stray window stays until YASB restarts.",
        "fix": "Create windows inside the widget so they go with it, and hide the popup in Component.onDestruction.",
    },
    "idle-cost": {
        "title": "Work done while the popup is closed",
        "means": "With the popup closed, the addon kept running helpers, sending requests or firing a fast timer, "
                 "more often than the test allows: by default a helper or request every 30 seconds, and timers no "
                 "faster than once a second.",
        "affects": "Everyone running the addon: it uses the CPU, battery and network while nobody looks at it.",
        "fix": "Bind each helper's active, and each timer's running, to the popup's visible. Where the bar itself "
               "shows live data, such as an unread count, set the test's idle-budget to what it needs, or quiet "
               "this kind in uxlint.json.",
    },
    "per-bar": {
        "title": "Each bar runs its own copy of a helper",
        "means": "With the widget on two bars, each bar's copy of the widget ran the same helper.",
        "affects": "Anyone with more than one bar or monitor: the work is done once per bar.",
        "fix": "Run the helper once, in a pragma Singleton every bar's widget reads from, as YASB's guide for "
               "writing widgets shows.",
    },
    "skipped": {
        "title": "Steps that were skipped",
        "means": "A check couldn't run in this test, such as the --full steps while a popup is pinned open on "
                 "purpose. Nothing is wrong; the check just didn't happen here.",
        "affects": "Nobody.",
        "fix": "Nothing to fix. Another test without the pin covers those steps.",
    },
    "see-through": {
        "title": "See-through theme: text can fade over some wallpapers",
        "means": "The theme lets the desktop show through the bar or popup. The text is fine on the theme's own "
                 "color, but over a very dark or very light wallpaper it can get too faint.",
        "affects": "People using this theme with such a wallpaper. This is the theme's to fix, not the addon's.",
        "fix": "For theme authors: a less see-through background, or stronger text colors.",
    },
    "changed": {
        "title": "Pictures that changed since the last release",
        "means": "The picture looks different from the same test at the last release.",
        "affects": "Nobody, if the change was meant. This catches changes that weren't.",
        "fix": "Compare the pictures. Once the changes are right, save a new baseline. Pictures that show the date "
               "or time change every day.",
    },
}
LEVELS = {"failure": ("Must fix", "must"), "note": ("Worth a look", "look"), "change": ("Changed", "changed")}
NAME = re.compile(r"^(?P<addon>[^-]+)-(?P<situation>.+)-(?P<theme>[^-]+)-(?P<scheme>dark|light)"
                  r"-(?P<edge>top|bottom|left|right)-(?P<scale>\d+)-r(?P<revision>\d+)$")


def load(folder: Path) -> list[dict]:
    """The case reports in the folder: each <name>.json render.py wrote."""
    cases = []
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and "name" in data and "failures" in data:
            cases.append(data)
    return cases


def group_of(case: dict) -> str:
    return case["name"].split("-", 1)[0]


def findings_of(case: dict) -> list[dict]:
    """The case's findings; a case from an older render.py, or a crash, has only sentences."""
    if "findings" in case:
        return case["findings"]
    return [{"kind": "popup" if "render.py failed" in message else "case", "severity": "failure",
             "message": message, "picture": "", "rect": None} for message in case.get("failures", [])]


def theme_name(value: str) -> str:
    return "YASB default" if value == "default" else value.split(".", 1)[-1].capitalize()


def where_words(entry: dict) -> str:
    window = entry.get("window", "")
    return ("on the bar" if window == "bar" else "in the popup" if window == "popup 1"
            else f"in {window}" if window else "")


def describe(entry: dict) -> tuple[str, str]:
    """A finding as a plain headline and a smaller technical detail."""
    kind = entry["kind"]
    text = entry.get("text", "")
    where = where_words(entry)
    if kind in ("contrast", "see-through"):
        thing = "An icon" if entry.get("icon") else f"“{text[:60]}”"
        needed = f"{entry['needed']:g}"
        detail = f"Contrast {entry['ratio']}:1, needs at least {needed}:1. {entry['color']} on {entry['behind']}."
        if kind == "see-through":
            return f"{thing} {where} fades over a {entry['desktop']} wallpaper", detail
        return f"{thing} {where} is too faint to read", detail
    if kind == "cut-off":
        return f"“{text}” is cut off {where}", "No tooltip shows the whole text."
    if kind == "icon-button":
        return f"The “{text}” button {where} has no tooltip", "It shows only an icon."
    if kind == "unnamed-control":
        return f"A {text.lower()} {where} has no name for screen readers", "No text and no Accessible.name."
    if kind == "network":
        url = entry.get("url", "")
        host = re.sub(r"^\w+://([^/]+).*$", r"\1", url)
        return f"Tried to reach {host}", url
    if kind == "qml-warning":
        message = entry.get("warning", entry["message"])
        return "A warning in YASB's log", message.split("/config/", 1)[-1]
    if kind == "changed":
        picture = entry.get("picture", "")
        what = "The bar" if picture.endswith("-bar.png") else "The popup"
        return f"{what} looks different", f"{entry.get('change', '')} of the picture changed."
    return entry["message"], ""


def situation_of(case: dict) -> str:
    """What the test shows: the case's own words, or its name without the addon and the conditions."""
    revision = case.get("conditions", {}).get("revision")
    if case.get("situation"):
        return case["situation"] + (", fresh start" if revision == 0 else "")
    match = NAME.match(case["name"])
    words = match["situation"].replace("-", " ") if match else case["name"].split("-", 1)[-1]
    return words + (", fresh start" if revision == 0 else "")


def conditions_words(cases: list[dict]) -> str:
    """The situations a problem shows up in, such as "Catppuccin, light mode, top edge"."""
    found = {key: sorted({str(case["conditions"][key]) for case in cases if key in case.get("conditions", {})})
             for key in ("theme", "scheme", "edge", "scale")}
    parts = []
    if found["theme"]:
        parts.append(" and ".join(theme_name(value) for value in found["theme"]))
    if found["scheme"]:
        parts.append(" and ".join(found["scheme"]) + " mode")
    if found["edge"]:
        edges = found["edge"]
        parts.append("every bar edge" if len(edges) == 4
                     else " and ".join(edges) + (" edges" if len(edges) > 1 else " edge"))
    if found["scale"] and found["scale"] not in (["1"], ["1.0"]):
        parts.append(" and ".join(f"{round(float(value) * 100)}%" for value in found["scale"]) + " scale")
    return ", ".join(parts)


CHECKS_URL = "https://github.com/avodahrwx/yasb-uxlint/blob/main/plugins/uxlint/skills/yasb-uxlint/references/checks.md"
# What each test is checked for, in the words of a check rather than of a problem
EVERY_TEST = [
    ("The popup opens, in the right place", ["popup", "placement"]),
    ("Contrast of text and icons", ["contrast"]),
    ("Text cut off with no way to read the rest", ["cut-off"]),
    ("Text running over other things", ["spill"]),
    ("Very small text", ["small-text"]),
    ("Icon buttons say what they do", ["icon-button"]),
    ("Controls a screen reader can name", ["unnamed-control"]),
    ("Click targets big enough to hit", ["small-target"]),
    ("The popup holds still after it opens", ["jump"]),
    ("The keyboard reaches every control, and Escape closes the popup", ["keyboard"]),
    ("Focus can be seen, stays in sight, and its ring isn't cut off", ["focus-visible", "focus-hidden", "focus-cut"]),
    ("A keyboard way to open the popup", ["keyboard-open"]),
    ("No requests out to the internet", ["network"]),
    ("No warnings in YASB's log", ["qml-warning"]),
    ("No files written outside the addon's DataFolder", ["data-in-addon"]),
]
WITH_FULL = [
    ("Clicking the widget again closes its popup", ["reopen"]),
    ("Removing the widget leaves nothing behind", ["left-behind"]),
    ("No work while the popup is closed", ["idle-cost"]),
    ("Loading it again, as after an update, works cleanly", ["reload"]),
]
SUFFIXES = (", on a 1366 x 768 screen", ", on two bars")


def plain_situation(case: dict) -> str:
    """The situation alone, without the conditions some cases add to its words."""
    words = case.get("situation") or situation_of(case)
    for suffix in SUFFIXES:
        words = words.removesuffix(suffix)
    return words.removesuffix(", fresh start")


def coverage(cases: list[dict]) -> list[dict]:
    """For each addon, the situations it was tested in and the conditions it ran under."""
    rows = []
    for group in sorted({group_of(case) for case in cases}):
        mine = [case for case in cases if group_of(case) == group]
        situations = list(dict.fromkeys(plain_situation(case) for case in mine))
        conditions = [case.get("conditions", {}) for case in mine]
        values = {key: list(dict.fromkeys(str(c[key]) for c in conditions if c.get(key) is not None))
                  for key in ("theme", "scheme", "edge", "scale")}
        also = []
        screens = list(dict.fromkeys(f"{c['screen']['width']} × {c['screen']['height']}"
                                     for c in conditions if c.get("screen")))
        if screens:
            also.append("a small screen (" + ", ".join(screens) + ")")
        if any(c.get("bars", 1) > 1 for c in conditions):
            also.append("two bars")
        if any(c.get("revision") == 0 for c in conditions):
            also.append("a fresh start")
        rows.append({"addon": group, "tests": len(mine), "situations": situations,
                     "themes": [theme_name(v) for v in values["theme"]], "modes": values["scheme"],
                     "edges": [v for v in ("top", "bottom", "left", "right") if v in values["edge"]],
                     "scales": [f"{round(float(v) * 100)}%" for v in sorted(values["scale"], key=float)],
                     "also": also})
    return rows


def theme_pairs(cases: list[dict]) -> set[str]:
    """The tests that have a partner differing only in theme, which the theme-color check compares."""
    groups: dict[tuple, list[str]] = {}
    for case in cases:
        c = case.get("conditions", {})
        key = (group_of(case), plain_situation(case), c.get("scheme"), c.get("edge"), c.get("scale"), c.get("revision"))
        groups.setdefault(key, []).append(case["name"])
    paired = set()
    for key, names in groups.items():
        if len({case.get("conditions", {}).get("theme") for case in cases if case["name"] in names}) > 1:
            paired.update(names)
    return paired


def check_results(cases: list[dict]) -> list[dict]:
    """Each check with the tests it ran in, and in how many it passed, failed, or passed with a note."""
    paired = theme_pairs(cases)

    def full(case: dict) -> bool:
        kinds = {kind for _, group in WITH_FULL for kind in group}
        return bool(case.get("conditions", {}).get("full")) or any(f["kind"] in kinds for f in findings_of(case))

    checks = [(name, kinds, "every", lambda case: True) for name, kinds in EVERY_TEST]
    checks += [(name, kinds, "full", full) for name, kinds in WITH_FULL]
    checks += [
        ("The popup fits a small screen", ["too-tall"], "some",
         lambda case: bool(case.get("conditions", {}).get("screen"))),
        ("Two bars share one copy of a helper", ["per-bar"], "some",
         lambda case: case.get("conditions", {}).get("bars", 1) > 1),
        ("Colors follow the theme", ["fixed-color"], "some", lambda case: case["name"] in paired),
        ("See-through themes stay readable over any wallpaper", ["see-through"], "some",
         lambda case: bool(case.get("conditions", {}).get("on_screen"))),
        ("Pictures match the last release", ["changed"], "some",
         lambda case: bool(case.get("conditions", {}).get("baseline"))),
    ]
    rows = []
    for name, kinds, group, applies in checks:
        ran = [case for case in cases if applies(case)]
        if not ran:
            continue
        failed = noted = 0
        for case in ran:
            mine = [f for f in findings_of(case) if f["kind"] in kinds]
            if any(f.get("severity", "failure") == "failure" for f in mine):
                failed += 1
            elif mine:
                noted += 1
        rows.append({"name": name, "group": group, "ran": len(ran), "failed": failed, "noted": noted,
                     "passed": len(ran) - failed})
    return rows


def check_totals(rows: list[dict]) -> dict[str, int]:
    return {key: sum(row[key] for row in rows) for key in ("ran", "passed", "failed", "noted")}


def issues(cases: list[dict]) -> dict[str, list[dict]]:
    """For each kind, its distinct problems, most widespread first."""
    grouped: dict[str, dict[tuple, dict]] = defaultdict(dict)
    for case in cases:
        for entry in findings_of(case):
            kind = entry["kind"] if entry["kind"] in KINDS else "case"
            headline, detail = describe(entry)
            key = (group_of(case), headline, detail)
            issue = grouped[kind].setdefault(key, {"addon": key[0], "headline": headline, "detail": detail,
                                                   "severity": entry.get("severity", "failure"), "cases": [],
                                                   "closeup": None, "full": None, "mark": None})
            if not any(other is case for other in issue["cases"]):
                issue["cases"].append(case)
            if issue["closeup"] is None and (entry.get("closeup") or entry.get("diff")):
                issue["closeup"] = entry.get("closeup") or entry.get("diff")
                issue["full"] = entry.get("marked") or entry.get("diff")
                issue["mark"] = entry.get("mark")
    return {kind: sorted(found.values(), key=lambda issue: (issue["addon"], -len(issue["cases"]), issue["headline"]))
            for kind, found in grouped.items()}


# Every text color here passes WCAG's 4.5:1 against its background, and most reach 7:1
STYLE = """
:root{--ink:#16161a;--soft:#3d3d47;--line:#c9c9d3;--panel:#f3f3f7;--must:#a1122f;--must-bg:#fde9ec;
--look:#6b4a00;--look-bg:#fff3d6;--changed:#4b2a99;--changed-bg:#efe8ff;--ok:#11602a;--ok-bg:#e3f4e8;--link:#0b4fb3}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);font:16px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:32px 28px 80px}
h1{font-size:30px;margin:0}h2{font-size:23px;margin:48px 0 12px;padding-bottom:6px;border-bottom:2px solid var(--ink)}
h3{font-size:19px;margin:0}
a{color:var(--link)}
.meta{color:var(--soft);margin:4px 0 20px}
.intro{background:var(--panel);border-radius:10px;padding:14px 18px;margin:0 0 20px}
.intro p{margin:4px 0}
.verdict{border-radius:10px;padding:16px 20px;font-size:19px;margin:0 0 20px}
.verdict.bad{background:var(--must-bg);color:var(--must);border:2px solid var(--must)}
.verdict.good{background:var(--ok-bg);color:var(--ok);border:2px solid var(--ok)}
.totals{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:0 0 8px}
.total{border:1px solid var(--line);border-radius:10px;padding:12px 16px}
.total b{display:block;font-size:28px;line-height:1.1}.total span{color:var(--soft)}
table{width:100%;border-collapse:collapse}
th{text-align:left;font-size:14px;color:var(--soft);font-weight:600;border-bottom:2px solid var(--line);padding:8px 10px}
td{border-bottom:1px solid var(--line);padding:10px;vertical-align:top}
.tag{display:inline-block;font-size:13px;font-weight:700;padding:2px 10px;border-radius:999px;white-space:nowrap}
.tag.must{background:var(--must-bg);color:var(--must)}.tag.look{background:var(--look-bg);color:var(--look)}
.tag.changed{background:var(--changed-bg);color:var(--changed)}.tag.ok{background:var(--ok-bg);color:var(--ok)}
.kind{margin:28px 0 0}
.kind header{display:flex;align-items:center;gap:12px;margin-bottom:8px}
.explain{background:var(--panel);border-radius:10px;padding:12px 16px;margin:0 0 6px}
.explain p{margin:3px 0;display:grid;grid-template-columns:130px 1fr}
.issue{table-layout:fixed}.issue th:nth-child(1){width:90px}.issue th:nth-child(3){width:230px}
.issue th:nth-child(4){width:320px}
.issue .what b{display:block}.issue .what small,.small{color:var(--soft);font-size:14px}
.issue .pic img{display:block;max-width:300px;max-height:110px;border:1px solid var(--line);border-radius:6px}
.mark{display:inline-block;background:#c8103e;color:#fff;font-weight:700;font-size:12px;border-radius:3px;
padding:0 5px;margin-right:4px}
.coverage td{font-size:14px}.coverage ul{margin:0;padding-left:18px}.coverage th:nth-child(3){width:34%}
h3{margin:22px 0 8px}h4{font-size:15px;margin:0 0 6px}
.checks{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.checks>div{background:var(--panel);border-radius:10px;padding:12px 16px}
.checks ul{margin:0;padding-left:18px;font-size:14px}
.overall{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:0 0 16px}
.overall div{background:var(--ink);color:#fff;border-radius:10px;padding:12px 16px}
.overall b{display:block;font-size:30px;line-height:1.1}.overall span{opacity:.85}
.checks-table td{font-size:14px;padding:6px 10px}.checks-table tr.group td{font-weight:700;background:var(--panel)}
details summary{cursor:pointer;color:var(--link);font-size:14px}
.shots{display:flex;flex-wrap:wrap;gap:10px;margin-top:8px}
.shots figure{margin:0}.shots img{display:block;max-height:180px;max-width:360px;border:1px solid var(--line);
border-radius:6px}
.shots figcaption{font-size:13px;color:var(--soft)}
.tests td{font-size:15px}.tests td.result{width:130px}
nav{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:15px;margin:0 0 6px}
"""


def idle_words(case: dict) -> str:
    """What a test measured with the popup closed, such as "2 runs, no requests in 10 s"."""
    idle = case.get("idle")
    if not idle:
        return ""
    runs, requests = idle.get("runs", 0), idle.get("requests", 0)
    words = [f"{runs} run{'s' if runs != 1 else ''}" if runs else "no runs",
             f"{requests} request{'s' if requests != 1 else ''}" if requests else "no requests"]
    return ", ".join(words) + " in 10 s"


def picture_list(case: dict) -> list[tuple[str, str]]:
    """The pictures to show for a test: the bar cropped to its widgets, or close-ups of what's marked on it, and the
    popup, marked where it has findings."""
    crops = case.get("crops", {})
    findings = findings_of(case)
    marked = {entry["picture"]: entry["marked"] for entry in findings if entry.get("marked")}
    shots = []
    for picture in case.get("pictures", []):
        if picture.endswith("-bar.png"):
            if picture in marked:
                # A marked bar is the whole bar, mostly empty: its close-ups are what can be read
                closeups = sorted({entry["closeup"] for entry in findings
                                   if entry.get("picture") == picture and entry.get("closeup")})
                shots += [(closeup, "The bar, marked") for closeup in closeups]
            else:
                shots.append((crops.get(picture, picture), "The bar"))
        else:
            shots.append((marked.get(picture, picture), "The popup, marked" if picture in marked else "The popup"))
    return shots


def write_html(out: Path, cases: list[dict], title: str, baseline: Path | None) -> Path:
    e = html.escape
    found = issues(cases)
    failed = [case for case in cases if case["failures"]]
    must = sum(len(found.get(kind, [])) for kind in KINDS if kind not in ("see-through", "changed"))
    notes = len(found.get("see-through", []))
    changed = len(found.get("changed", []))
    when = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    parts = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
             f"content='width=device-width'><title>{e(title)}</title><style>{STYLE}</style></head><body><main>",
             f"<h1>{e(title)}</h1><p class='meta'>Run {e(when)}"
             f"{', compared with the release ' + e(baseline.name) if baseline else ''}</p>"]
    totals = check_totals(check_results(cases))
    parts.append(f"<div class='overall'><div><b>{len(cases)}</b><span>tests run</span></div>"
                 f"<div><b>{len(failed)}</b><span>tests failed</span></div>"
                 f"<div><b>{totals['ran']}</b><span>checks run, across the tests</span></div>"
                 f"<div><b>{totals['failed']}</b><span>checks failed</span></div></div>")
    if failed:
        parts.append(f"<div class='verdict bad'><b>Not ready:</b> {len(failed)} of {len(cases)} tests found "
                     f"problems. There are {must} different problems to fix, listed below.</div>")
    else:
        parts.append(f"<div class='verdict good'><b>Ready:</b> all {len(cases)} tests passed.</div>")
    parts.append(
        "<div class='intro'><p>Each test shows the addon on a bar in one situation: a theme, light or dark mode, "
        "the edge of the screen the bar is on, and the display's scale. It opens the popup, takes pictures, and "
        "checks what it can.</p><p><span class='tag must'>Must fix</span> stops the addon from working, or makes it "
        "hard to use for someone. <span class='tag look'>Worth a look</span> is usually for a theme's author. "
        "<span class='tag changed'>Changed</span> means it looks different from the last release.</p></div>")
    parts.append("<div class='totals'>"
                 f"<div class='total'><b>{must}</b><span>problems to fix</span></div>"
                 f"<div class='total'><b>{notes}</b><span>worth a look</span></div>"
                 f"<div class='total'><b>{changed}</b><span>changed pictures</span></div></div>")
    # What was tested
    parts.append("<h2>What was tested</h2><p>Each test put the addon on a bar, opened its popup, took pictures and "
                 "ran the checks below. Requirements such as scripts, web services and saved data were faked, so "
                 "nothing on the PC changed and no real service was reached.</p><table class='coverage'><tr>"
                 "<th>Addon</th><th>Tests</th><th>Situations</th><th>Themes</th><th>Modes</th><th>Bar edges</th>"
                 "<th>Scales</th><th>Also</th></tr>")
    for row in coverage(cases):
        parts.append(f"<tr><td><b>{e(row['addon'].capitalize())}</b></td><td>{row['tests']}</td><td><ul>"
                     + "".join(f"<li>{e(words)}</li>" for words in row["situations"])
                     + f"</ul></td><td>{e(', '.join(row['themes']))}</td><td>{e(', '.join(row['modes']))}</td>"
                     f"<td>{e(', '.join(row['edges']))}</td><td>{e(', '.join(row['scales']))}</td>"
                     f"<td>{e(', '.join(row['also']))}</td></tr>")
    parts.append("</table>")
    rows = check_results(cases)
    words = {"every": "In every test", "full": "With --full", "some": "Where a test calls for it"}
    parts.append("<h3>Checks</h3><table class='checks-table'><tr><th>Check</th><th>Tests</th><th>Passed</th>"
                 "<th>Failed</th><th>With a note</th></tr>")
    for group in ("every", "full", "some"):
        mine = [row for row in rows if row["group"] == group]
        if not mine:
            continue
        parts.append(f"<tr class='group'><td colspan='5'>{e(words[group])}</td></tr>")
        for row in mine:
            state = "ok" if not row["failed"] else "must"
            parts.append(f"<tr><td>{e(row['name'])}</td><td>{row['ran']}</td>"
                         f"<td><span class='tag {state}'>{row['passed']} of {row['ran']}</span></td>"
                         f"<td>{row['failed'] or ''}</td><td>{row['noted'] or ''}</td></tr>")
    parts.append(f"</table><p class='small'>A check passes in a test when it finds nothing to fix there; a note "
                 f"doesn't fail it. What each check looks for, and the standard behind it, is in "
                 f"<a href='{CHECKS_URL}'>the list of checks</a>."
                 + ("" if any(row["group"] == "full" for row in rows) else " The slower checks, such as removing and "
                    "reloading the widget, run with --full, which this run left out.") + "</p>")
    # By addon
    parts.append("<h2>By addon</h2><table><tr><th>Addon</th><th>Tests</th><th>Passed</th><th>Problems to fix</th>"
                 "<th>Worth a look</th></tr>")
    for group in sorted({group_of(case) for case in cases}):
        mine = [case for case in cases if group_of(case) == group]
        passed = sum(1 for case in mine if not case["failures"])
        problems = sum(1 for kind in KINDS if kind not in ("see-through", "changed")
                       for issue in found.get(kind, []) if issue["addon"] == group)
        looks = sum(1 for issue in found.get("see-through", []) if issue["addon"] == group)
        state = "ok" if passed == len(mine) else "must"
        parts.append(f"<tr><td><b>{e(group.capitalize())}</b></td><td>{len(mine)}</td>"
                     f"<td><span class='tag {state}'>{passed} of {len(mine)}</span></td><td>{problems}</td>"
                     f"<td>{looks}</td></tr>")
    parts.append("</table>")
    # What was found
    kinds = [kind for kind in KINDS if found.get(kind)]
    if kinds:
        parts.append("<h2>What was found</h2><nav>" + "".join(
            f"<a href='#{kind}'>{e(KINDS[kind]['title'])} ({len(found[kind])})</a>" for kind in kinds) + "</nav>")
    for kind in kinds:
        info = KINDS[kind]
        label, klass = LEVELS[found[kind][0]["severity"]]
        parts.append(f"<section class='kind' id='{kind}'><header><span class='tag {klass}'>{label}</span>"
                     f"<h3>{e(info['title'])}</h3></header><div class='explain'>"
                     f"<p><b>What it means</b><span>{e(info['means'])}</span></p>"
                     f"<p><b>Who it affects</b><span>{e(info['affects'])}</span></p>"
                     f"<p><b>How to fix it</b><span>{e(info['fix'])}</span></p>"
                     + (f"<p><b>Guideline</b><span>{e(info['standard'])}</span></p>" if "standard" in info else "")
                     + "</div><table class='issue'><tr><th>Addon</th><th>Problem</th><th>Where</th>"
                     "<th>Close-up</th></tr>")
        for issue in found[kind]:
            count = len(issue["cases"])
            names = ", ".join(case["name"] for case in issue["cases"])
            picture = ""
            if issue["closeup"]:
                mark = f"<span class='mark'>{issue['mark']}</span>" if issue["mark"] else ""
                picture = (f"<a href='{e(issue['full'] or issue['closeup'])}' title='Open the whole picture'>"
                           f"<img src='{e(issue['closeup'])}' alt='{e(issue['headline'])}'></a>"
                           f"<span class='small'>{mark}marked in the picture</span>")
            parts.append(f"<tr><td>{e(issue['addon'].capitalize())}</td>"
                         f"<td class='what'><b>{e(issue['headline'])}</b><small>{e(issue['detail'])}</small></td>"
                         f"<td>{count} test{'s' if count != 1 else ''}<br><span class='small'>"
                         f"{e(conditions_words(issue['cases']))}</span>"
                         f"<details><summary>Which tests</summary><span class='small'>{e(names)}</span></details></td>"
                         f"<td class='pic'>{picture}</td></tr>")
        parts.append("</table></section>")
    # Every test, one a line
    show_idle = any("idle" in case for case in cases)
    parts.append("<h2>Every test</h2><table class='tests'><tr><th>Result</th><th>Addon</th><th>Situation</th>"
                 "<th>Theme</th><th>Mode</th><th>Bar edge</th><th>Scale</th>"
                 + ("<th>While closed</th>" if show_idle else "") + "<th>Pictures</th></tr>")
    for case in sorted(cases, key=lambda case: (not case["failures"], group_of(case), case["name"])):
        conditions = case.get("conditions", {})
        if case["failures"]:
            result = f"<span class='tag must'>{len(case['failures'])} to fix</span>"
        elif case.get("notes"):
            result = "<span class='tag look'>Passed, notes</span>"
        elif case.get("changed"):
            result = "<span class='tag changed'>Changed</span>"
        else:
            result = "<span class='tag ok'>Passed</span>"
        shots = picture_list(case)
        pictures = ("<details><summary>Show</summary><div class='shots'>" + "".join(
            f"<figure><a href='{e(shot)}'><img src='{e(shot)}' alt='{e(caption)}'></a>"
            f"<figcaption>{e(caption)}</figcaption></figure>" for shot, caption in shots) + "</div></details>"
                    if shots else "<span class='small'>Not kept</span>")
        scale = conditions.get("scale")
        parts.append(f"<tr><td class='result'>{result}</td><td>{e(group_of(case).capitalize())}</td>"
                     f"<td>{e(situation_of(case))}"
                     + ("".join(f"<br><span class='small'>Kept from the PC: {e(asked)}</span>"
                                for asked in case.get("notified", [])[:3]))
                     + "</td>"
                     f"<td>{e(theme_name(conditions['theme'])) if 'theme' in conditions else ''}</td>"
                     f"<td>{e(conditions.get('scheme', ''))}</td><td>{e(conditions.get('edge', ''))}</td>"
                     f"<td>{str(round(float(scale) * 100)) + '%' if scale is not None else ''}</td>"
                     + (f"<td class='small'>{e(idle_words(case))}</td>" if show_idle else "")
                     + f"<td>{pictures}</td></tr>")
    parts.append("</table><p class='small'>Pictures are kept only for tests that found something; the others are "
                 "deleted to save space.</p></main></body></html>")
    path = out / "report.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def write_markdown(out: Path, cases: list[dict], title: str) -> Path:
    """The verdict and findings without pictures, for an issue or a message."""
    found = issues(cases)
    failed = [case for case in cases if case["failures"]]
    totals = check_totals(check_results(cases))
    lines = [f"# {title}", "",
             f"{len(cases)} tests run, {len(failed)} failed. {totals['ran']} checks run across them, "
             f"{totals['failed']} failed.", "",
             (f"**Not ready:** {len(failed)} of {len(cases)} tests found problems." if failed
              else f"**Ready:** all {len(cases)} tests passed."), "", "## What was tested", ""]
    for row in coverage(cases):
        lines.append(f"- **{row['addon'].capitalize()}**, {row['tests']} tests: " + "; ".join(row["situations"])
                     + f". Under {', '.join(row['themes'])}; {' and '.join(row['modes'])} mode; "
                     f"{', '.join(row['edges'])} edge{'s' if len(row['edges']) != 1 else ''}; "
                     f"{', '.join(row['scales'])}" + (f"; also {', '.join(row['also'])}" if row["also"] else "") + ".")
    lines += ["", "| Check | Tests | Passed | Failed | With a note |", "| --- | --- | --- | --- | --- |"]
    for row in check_results(cases):
        lines.append(f"| {row['name']}{' (with --full)' if row['group'] == 'full' else ''} | {row['ran']} | "
                     f"{row['passed']} | {row['failed']} | {row['noted']} |")
    lines.append("")
    lines += [f"See [the list of checks]({CHECKS_URL}) for what each looks for.", ""]
    for kind in [kind for kind in KINDS if found.get(kind)]:
        info = KINDS[kind]
        label = LEVELS[found[kind][0]["severity"]][0]
        lines += [f"## {info['title']} ({label.lower()})", "", info["means"], "", f"How to fix it: {info['fix']}", ""]
        for issue in found[kind]:
            count = len(issue["cases"])
            where = conditions_words(issue["cases"])
            lines.append(f"- {issue['addon'].capitalize()}: {issue['headline']}. {issue['detail']} "
                         f"In {count} test{'s' if count != 1 else ''}{': ' + where if where else ''}.")
        lines.append("")
    path = out / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write(out: Path, cases: list[dict], title: str = "YASB render report", baseline: Path | None = None) -> Path:
    write_markdown(out, cases, title)
    return write_html(out, cases, title, baseline)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", help="the folder of case reports, such as a run's folder")
    parser.add_argument("--title", default="YASB render report")
    parser.add_argument("--baseline", help="the baseline the run was compared with")
    args = parser.parse_args()
    folder = Path(args.folder).resolve()
    report = write(folder, load(folder), args.title, Path(args.baseline).resolve() if args.baseline else None)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
