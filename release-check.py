"""Renders Prefs, Displays, Drives and Tasks under every condition that matters, and writes a report.

    python release-check.py --yasb <YASB checkout or install folder> [--only drives,prefs] [--out out]

The addon repositories sit next to this one: yasb-addons-prefs, yasb-addons-displays, yasb-addons-drives,
yasb-addons-tasks, and catelier for the Purrlescence theme. Each addon's variants, its requirements and states, run
under both themes and both color schemes, on a top bar at 100% and loaded under ?revision=1. Each addon's first
variant then runs on the bottom, left and right edges, at 150% and 200%, and at revision 0. Every case also runs
the slower checks of run_cases.py --full, so a run takes about an hour: some 40 minutes on the screen,
then the rest offscreen, five cases at a time (--jobs).

--every-combination runs every variant under every theme, scheme, edge, scale and revision instead: about 2,500
cases, which take a day or more. It's there for completeness, not for releases.

Each run goes in out/runs/<date and time>, and out/latest.html opens its report. Only cases with a failure, a note or
a changed picture keep their pictures. --save-baseline 2026-12-10 also keeps every picture in out/baselines/2026-12-10,
and later runs compare with the newest baseline, or the one --baseline names. It exits 1 when any case failed.

Cases render offscreen, so the PC stays usable, after one batch on the screen for the see-through check: one case of
each look, which takes over the keyboard and mouse until it says they're free again. --on-screen renders everything on
the screen, and --no-screen nothing. Fake scripts stand in for drives.ps1 and displays.ps1, and fake servers for
LibreHardwareMonitor and the task services, so nothing on the PC changes.
"""

import argparse
import copy
import datetime
import itertools
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECTS = HERE.parent
REPOS = {
    "avodahrwx.prefs": PROJECTS / "yasb-addons-prefs",
    "avodahrwx.displays": PROJECTS / "yasb-addons-displays",
    "avodahrwx.drives": PROJECTS / "yasb-addons-drives",
    "avodahrwx.tasks": PROJECTS / "yasb-addons-tasks",
    "avodahrwx.purrlescence": PROJECTS / "catelier" / "catelier" / "themes" / "avodahrwx.purrlescence",
}
THEMES = ["default", "avodahrwx.purrlescence"]
SCHEMES = ["dark", "light"]
EDGES = ["top", "bottom", "left", "right"]
SCALES = [1.0, 1.5, 2.0]
LHM_PORT = 18085
TASKS_PORT = 18090
SKILL = HERE / "plugins" / "uxlint" / "skills" / "yasb-uxlint"
FAKE_SCRIPT = SKILL / "assets" / "print-json.ps1"
sys.path.insert(0, str(SKILL / "scripts"))
from run_cases import run_all  # noqa: E402


# Fixtures. Written into the run's folder, since some hold times relative to now

def monitor(number: int, name: str, active: bool, main: bool, width: int = 2560, height: int = 1440,
            x: int = 0) -> dict:
    """A made-up monitor in displays.ps1's list format, its left edge at x on the desktop while it's on."""
    entry = {
        "id": f"CTS{number:04d}-FAKE{number:04d}", "name": name, "connection": "DisplayPort", "active": active,
        "main": main, "hmonitor": 1000 + number if active else 0,
        "mode": {"width": width, "height": height, "hz": 60, "rate": 60} if active else None,
        "rotation": 0, "hdr": {"supported": number == 1, "on": False},
        "modes": [{"width": width, "height": height, "rates": [144, 120, 60]},
                  {"width": 1920, "height": 1080, "rates": [120, 60]}],
        "native": {"width": width, "height": height},
    }
    if active:
        entry["position"] = {"x": x, "y": 0}
    return entry


def displays_state(kind: str) -> dict:
    a, b, c = "Contoso 27Q", "Fabrikam UltraWide", "Northwind 24"
    states = {
        "one": ("single", [monitor(1, a, True, True)]),
        "two": ("extend", [monitor(1, a, True, True), monitor(2, b, True, False, 3440, 1440, x=2560)]),
        "two-one-off": ("single", [monitor(1, a, True, True), monitor(2, b, False, False, 3440, 1440)]),
        "three": ("extend", [monitor(1, a, True, True), monitor(2, b, True, False, 3440, 1440, x=2560),
                             monitor(3, c, True, False, 1920, 1080, x=6000)]),
        # Two of the same model, which Windows lists right one first, as on the desk of the report that found it
        "twins-reversed": ("extend", [monitor(2, a, True, False, x=2560), monitor(1, a, True, True)]),
    }
    layout, monitors = states[kind]
    return {"layout": layout, "monitors": monitors, "pending": None}


def displays_pending() -> dict:
    state = displays_state("two")
    state["pending"] = {"token": "fake", "id": state["monitors"][0]["id"], "label": "1920 × 1080 at 60 Hz",
                        "deadline": int(time.time() * 1000) + 60000}
    return state


def drives_state(kind: str) -> dict:
    state = json.loads((REPOS["avodahrwx.drives"] / ".tests" / "fixtures" / "windows-drives.json").read_text())
    if kind == "warning":
        state["disks"][0]["health"] = "Warning"
        state["volumes"][0]["free"] = state["volumes"][0]["size"] // 50
    elif kind == "critical":
        state["disks"][1]["health"] = "Unhealthy"
    elif kind == "one":
        state["disks"] = state["disks"][:1]
        state["volumes"] = [v for v in state["volumes"] if v["disk"] == state["disks"][0]["number"]]
    elif kind == "five":
        for number in range(3, 5):
            disk = dict(state["disks"][0], number=number + 10, model=f"Fake Disk {number}")
            state["disks"].append(disk)
            state["volumes"].append({"letter": chr(ord("H") + number), "label": f"Data {number}",
                                     "size": disk["size"], "free": disk["size"] // 3, "disk": disk["number"]})
    return state


def ticktick_tasks(count: int) -> list:
    now = datetime.datetime.now(datetime.timezone.utc)
    titles = ["Water the plants", "Send the invoice", "Call the garage", "Book the dentist", "Renew the domain",
              "Back up the laptop", "Order printer ink", "Pay the electric bill", "Plan the weekend", "Read chapter 4"]
    tasks = []
    for number in range(count):
        due = now + datetime.timedelta(days=number - 2, hours=number)
        stamp = due.strftime("%Y-%m-%dT%H:%M:%S.000+0000")
        tasks.append({"id": f"t{number}", "projectId": "p1", "title": titles[number % len(titles)],
                      "startDate": stamp, "dueDate": stamp, "timeZone": "UTC", "isAllDay": number % 3 == 0,
                      "priority": 0, "status": 0, "tags": [], "kind": "TEXT"})
    return tasks


def write(folder: Path, name: str, data: object) -> str:
    """Writes data as JSON, or a str as it is, such as a broken file."""
    path = folder / name
    text = data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return str(path)


# The matrices: each addon's variants, as parts of a case

def fake(addon: str, output: str) -> dict:
    """Swaps the addon's script, such as drives.ps1, for one that prints output."""
    script = addon.split(".", 1)[1] + ".ps1"
    return {f"{addon}/{script}": str(FAKE_SCRIPT), f"{addon}/fake-output.json": output}


def matrices(fixtures: Path) -> dict[str, dict]:
    two = write(fixtures, "displays-two.json", displays_state("two"))
    drives_ok = write(fixtures, "drives-healthy.json", drives_state("healthy"))
    lhm = str(REPOS["avodahrwx.drives"] / ".tests" / "fixtures" / "lhm-data.json")
    lhm_on = {"settings": {"avodahrwx.drives": {"lhmUrl": f"http://127.0.0.1:{LHM_PORT}/data.json"}},
              "serve": [{"port": LHM_PORT, "routes": {"/data.json": lhm}}]}
    lhm_off = {"settings": {"avodahrwx.drives": {"lhmUrl": "http://127.0.0.1:9/data.json"}}}
    cards_have_settings = {"widget": "avodahrwx.drives", "equals": True, "eval": (
        "Array.from(cards.children).filter(card => card.disk !== undefined)"
        ".every(card => card.settings !== null && card.settings !== undefined)")}
    tasks_api = {"port": TASKS_PORT, "routes": {
        "/task/filter": write(fixtures, "ticktick-filter.json", ticktick_tasks(6)),
        "/project": str(REPOS["avodahrwx.tasks"] / ".tests" / "fixtures" / "ticktick-projects.json"),
        "/project/inbox/data": write(fixtures, "ticktick-inbox.json", {"tasks": [], "columns": []})}}
    todoist_page = json.loads((REPOS["avodahrwx.tasks"] / ".tests" / "fixtures" / "todoist-tasks-page1.json")
                              .read_text(encoding="utf-8"))
    todoist_page["next_cursor"] = None
    todoist_api = {"port": TASKS_PORT, "routes": {
        "/tasks/filter": write(fixtures, "todoist-tasks.json", todoist_page),
        "/projects": str(REPOS["avodahrwx.tasks"] / ".tests" / "fixtures" / "todoist-projects.json"),
        "default": write(fixtures, "todoist-empty.json", {"results": [], "next_cursor": None})}}
    tasks_at = {"avodahrwx.tasks": {"serviceAddress": f"http://127.0.0.1:{TASKS_PORT}"}}
    # The tokens Tasks keeps in its data folder, as the popup saves them
    tokens = "local/YASB/data/avodahrwx.tasks/tokens.json"
    ticktick_token = {tokens: write(fixtures, "tokens-ticktick.json", {"ticktick": "fake", "todoist": ""})}
    todoist_token = {tokens: write(fixtures, "tokens-todoist.json", {"ticktick": "", "todoist": "fake"})}
    prefs_file = "local/YASB/data/avodahrwx.prefs/config.json"
    return {
        "drives": {
            "open": "avodahrwx.drives", "widgets": ["avodahrwx.drives"], "wait": 5000,
            "expect": [cards_have_settings],
            "variants": {
                "healthy-lhm": {"replace": fake("avodahrwx.drives", drives_ok)} | lhm_on,
                "healthy-no-lhm": {"replace": fake("avodahrwx.drives", drives_ok)} | lhm_off,
                "warning-nearly-full": {"replace": fake("avodahrwx.drives", write(
                    fixtures, "drives-warning.json", drives_state("warning")))} | lhm_on,
                "critical": {"replace": fake("avodahrwx.drives", write(
                    fixtures, "drives-critical.json", drives_state("critical")))} | lhm_off,
                "one-disk": {"replace": fake("avodahrwx.drives", write(
                    fixtures, "drives-one.json", drives_state("one")))} | lhm_off,
                "five-disks": {"replace": fake("avodahrwx.drives", write(
                    fixtures, "drives-five.json", drives_state("five")))} | lhm_off,
                "prefs-levels": {"replace": fake("avodahrwx.drives", drives_ok),
                                 "files": {prefs_file: write(fixtures, "prefs-drives.json",
                                                             {"avodahrwx.drives": {"usedWarn": 50, "usedCrit": 60}})},
                                 "expect": [cards_have_settings, {"widget": "avodahrwx.drives", "equals": True,
                                            "eval": "resolved.usedWarn === 50 && resolved.usedCrit === 60"}]}
                | lhm_off,
            },
        },
        "displays": {
            "open": "avodahrwx.displays", "widgets": ["avodahrwx.displays"], "wait": 4000,
            "variants": {
                "two": {"replace": fake("avodahrwx.displays", two)},
                "one": {"replace": fake("avodahrwx.displays", write(fixtures, "displays-one.json",
                                                                    displays_state("one")))},
                "two-one-off": {"replace": fake("avodahrwx.displays", write(
                    fixtures, "displays-off.json", displays_state("two-one-off")))},
                "three": {"replace": fake("avodahrwx.displays", write(fixtures, "displays-three.json",
                                                                      displays_state("three")))},
                "pending-keep": {"replace": fake("avodahrwx.displays", write(fixtures, "displays-pending.json",
                                                                             displays_pending()))},
                "renaming": {"replace": fake("avodahrwx.displays", two),
                             "files": {"local/YASB/data/avodahrwx.displays/aliases.json": write(
                                 fixtures, "displays-aliases.json", {"CTS0001-FAKE0001": "Desk"})},
                             "actions": [{"widget": "avodahrwx.displays",
                                          "eval": "startRename('CTS0002-FAKE0002', false)"}],
                             "expect": [{"widget": "avodahrwx.displays", "equals": "Desk",
                                         "eval": "displayState.monitors[0].alias"}]},
                "twins-reversed": {"replace": fake("avodahrwx.displays", write(
                    fixtures, "displays-twins.json", displays_state("twins-reversed"))),
                    "expect": [{"widget": "avodahrwx.displays", "equals": True, "eval": (
                        "tiles[2].value === 'only:CTS0001-FAKE0001' && tiles[2].screens[0] === true"
                        " && tiles[2].label === '1 only' && tiles[2].title === 'Contoso 27Q (1) only'")}]},
                "with-prefs": {"replace": fake("avodahrwx.displays", two),
                               "widgets": ["avodahrwx.displays", "avodahrwx.prefs"]},
            },
        },
        "prefs": {
            "open": "avodahrwx.prefs", "wait": 3000,
            "variants": {
                "no-supporting-addon": {"widgets": ["avodahrwx.drives", "avodahrwx.prefs"],
                                        "replace": fake("avodahrwx.drives", drives_ok), "theme": "default",
                                        "settings": lhm_off["settings"],
                                        "expect": [{"widget": "avodahrwx.prefs", "eval": "entries.length",
                                                    "equals": 0}]},
                "displays": {"widgets": ["avodahrwx.displays", "avodahrwx.prefs"],
                             "replace": fake("avodahrwx.displays", two), "theme": "default"},
                "tasks": {"widgets": ["avodahrwx.tasks", "avodahrwx.prefs"], "theme": "default"},
                "theme-only": {"widgets": ["avodahrwx.prefs"], "theme": "avodahrwx.purrlescence"},
                "all": {"widgets": ["avodahrwx.displays", "avodahrwx.drives", "avodahrwx.tasks",
                                    "avodahrwx.prefs"],
                        "replace": fake("avodahrwx.displays", two) | fake("avodahrwx.drives", drives_ok)}
                | lhm_off,
                "changes-waiting": {"widgets": ["avodahrwx.displays", "avodahrwx.prefs"],
                                    "replace": fake("avodahrwx.displays", two),
                                    "actions": [{"widget": "avodahrwx.prefs", "eval":
                                                 "setValue(entries[0], entries[0].choices[1].value)"}],
                                    "expect": [{"widget": "avodahrwx.prefs", "eval": "pendingCount",
                                                "equals": 1}]},
                "broken-file": {"widgets": ["avodahrwx.displays", "avodahrwx.prefs"],
                                "replace": fake("avodahrwx.displays", two),
                                "files": {prefs_file: write(fixtures, "prefs-broken.json", "{ broken")},
                                "allow": ["PrefsReader: .* can't be read"]},
                "broken-section": {"widgets": ["avodahrwx.displays", "avodahrwx.prefs"],
                                   "replace": fake("avodahrwx.displays", two),
                                   "files": {prefs_file: write(fixtures, "prefs-section.json",
                                                               {"avodahrwx.displays": "not an object"})},
                                   "allow": ["PrefsReader: .* can't be read"]},
            },
        },
        "tasks": {
            "open": "avodahrwx.tasks", "widgets": ["avodahrwx.tasks"], "wait": 4000,
            "variants": {
                "no-token": {},
                "rejected-token": {"files": ticktick_token, "settings": tasks_at,
                                   "serve": [{"port": TASKS_PORT, "status": 401, "routes": {}}],
                                   "allow": ["failed with 401"]},
                "ticktick": {"files": ticktick_token, "settings": tasks_at, "serve": [tasks_api]},
                "todoist": {"files": todoist_token,
                            "settings": {"avodahrwx.tasks": tasks_at["avodahrwx.tasks"] | {"service": "todoist"}},
                            "serve": [todoist_api]},
                "nothing-due": {"files": ticktick_token, "settings": tasks_at, "serve": [{
                    "port": TASKS_PORT, "routes": tasks_api["routes"] | {
                        "/task/filter": write(fixtures, "ticktick-none.json", [])}}]},
                "changing-token": {"files": ticktick_token, "settings": tasks_at, "serve": [tasks_api],
                                   "actions": [{"widget": "avodahrwx.tasks",
                                                "eval": "popupContent.changingToken = true"}]},
            },
        },
    }


# Each variant in plain words, for the report
SITUATIONS = {
    "drives": {"healthy-lhm": "Healthy drives, with LibreHardwareMonitor",
               "healthy-no-lhm": "Healthy drives, without LibreHardwareMonitor",
               "warning-nearly-full": "A drive warning, and one nearly full", "critical": "A drive failing",
               "one-disk": "One drive", "five-disks": "Five drives",
               "prefs-levels": "Warning levels set in Prefs"},
    "displays": {"two": "Two monitors", "one": "One monitor", "two-one-off": "Two monitors, one off",
                 "three": "Three monitors", "pending-keep": "A change waiting for Keep",
                 "twins-reversed": "Two identical monitors, listed right one first",
                 "renaming": "Renaming a monitor, one already named",
                 "with-prefs": "Two monitors, with Prefs on the bar"},
    "prefs": {"no-supporting-addon": "No addon that offers settings", "displays": "Displays' settings",
              "tasks": "Tasks' settings", "theme-only": "The theme's settings only",
              "all": "Displays, Drives, Tasks and the theme", "changes-waiting": "A change waiting for Apply",
              "broken-file": "A settings file that can't be read",
              "broken-section": "A settings file with a broken section"},
    "tasks": {"no-token": "No token set", "rejected-token": "A token the service rejects",
              "ticktick": "Tasks from TickTick", "todoist": "Tasks from Todoist", "nothing-due": "Nothing due",
              "changing-token": "Changing the token"},
}


def case_for(addon: str, matrix: dict, variant: str, theme: str, scheme: str, edge: str, scale: float,
             revision: int) -> dict:
    part = copy.deepcopy(matrix["variants"][variant])
    theme = part.pop("theme", theme)
    case = {key: copy.deepcopy(value) for key, value in matrix.items() if key != "variants"}
    for key, value in part.items():
        case[key] = case.get(key, []) + value if key == "expect" else value
    widgets = case["widgets"]
    case["addons"] = {addon_id: str(REPOS[addon_id]) for addon_id in widgets}
    if theme != "default":
        case["addons"][theme] = str(REPOS[theme])
    tag = "default" if theme == "default" else "purr"
    case["situation"] = SITUATIONS.get(addon, {}).get(variant, variant.replace("-", " "))
    case.update(name=f"{addon}-{variant}-{tag}-{scheme}-{edge}-{int(scale * 100)}-r{revision}", theme=theme,
                scheme=scheme, edge=edge, scale=scale, revision=revision)
    return case


def expand(addon: str, matrix: dict, every: bool) -> list[dict]:
    variants = list(matrix["variants"])
    if every:
        return [case_for(addon, matrix, *combo)
                for combo in itertools.product(variants, THEMES, SCHEMES, EDGES, SCALES, [0, 1])]
    cases = [case_for(addon, matrix, variant, theme, scheme, "top", 1.0, 1)
             for variant in variants for theme in THEMES for scheme in SCHEMES]
    first = variants[0]
    cases += [case_for(addon, matrix, first, "default", "dark", edge, 1.0, 1) for edge in EDGES[1:]]
    cases += [case_for(addon, matrix, first, "default", "dark", "top", scale, 1) for scale in SCALES[1:]]
    cases.append(case_for(addon, matrix, first, "default", "dark", "top", 1.0, 0))
    # A laptop at 150%, and two bars, each once
    small = case_for(addon, matrix, first, "default", "dark", "top", 1.5, 1)
    small.update(name=small["name"].replace(f"{addon}-{first}-", f"{addon}-{first}-small-screen-"),
                 situation=small["situation"] + ", on a 1366 x 768 screen", screen={"width": 1366, "height": 768})
    two = case_for(addon, matrix, first, "default", "dark", "top", 1.0, 1)
    two.update(name=two["name"].replace(f"{addon}-{first}-", f"{addon}-{first}-two-bars-"),
               situation=two["situation"] + ", on two bars", bars=2)
    cases += [small, two]
    seen, unique = set(), []
    for case in cases:
        if case["name"] not in seen:
            seen.add(case["name"])
            unique.append(case)
    return unique


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--yasb", required=True, help="YASB's repository with its packages installed")
    parser.add_argument("--only", default="", help="addons to run, such as drives,prefs")
    parser.add_argument("--every-combination", action="store_true",
                        help="every variant under every combination: about 2,500 cases and a day or more")
    parser.add_argument("--out", default=str(HERE / "out"), help="the folder for runs and baselines")
    parser.add_argument("--baseline", help="the baseline to compare with, such as 2026-12-10; the newest when left out")
    parser.add_argument("--save-baseline", metavar="NAME", help="keep every picture of this run as a baseline")
    parser.add_argument("--keep-all", action="store_true", help="keep the pictures of cases with nothing flagged")
    parser.add_argument("--jobs", type=int, default=0,
                        help="how many cases render offscreen at once; by default one for every four processors, "
                             "up to 6")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--on-screen", action="store_true", help="render every case on the screen")
    where.add_argument("--no-screen", action="store_true",
                       help="render offscreen only, without the see-through check, so the screen is never used")
    args = parser.parse_args()
    out = Path(args.out).resolve()
    run = out / "runs" / datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    cases_dir = run / "cases"
    fixtures = run / "fixtures"
    cases_dir.mkdir(parents=True)
    fixtures.mkdir()
    baselines = out / "baselines"
    if args.baseline:
        baseline = baselines / args.baseline
        if not baseline.is_dir():
            parser.error(f"no baseline {args.baseline} in {baselines}")
    else:
        saved = sorted(folder for folder in baselines.glob("*") if folder.is_dir()) if baselines.is_dir() else []
        baseline = saved[-1] if saved else None
    chosen = [name for name in args.only.split(",") if name] or None
    cases = []
    for addon, matrix in matrices(fixtures).items():
        if chosen and addon not in chosen:
            continue
        for case in expand(addon, matrix, args.every_combination):
            path = cases_dir / f"{case['name']}.json"
            path.write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            cases.append(path)
    if baseline:
        print(f"Comparing with the baseline {baseline.name}")
    failed = run_all(Path(args.yasb).resolve(), cases, run, "Release check", baseline=baseline,
                     save_baseline=baselines / args.save_baseline if args.save_baseline else None,
                     keep_all=args.keep_all, full=True,
                     screen="all" if args.on_screen else "none" if args.no_screen else "see-through",
                     jobs=args.jobs)
    # out/latest.html opens the newest run's report
    (out / "latest.html").write_text(
        f"<!DOCTYPE html><meta http-equiv='refresh' content='0; url=runs/{run.name}/report.html'>\n",
        encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
