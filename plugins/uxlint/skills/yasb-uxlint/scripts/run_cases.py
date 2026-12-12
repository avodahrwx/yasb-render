"""Runs every case in a folder through render.py, and writes report.html and report.md: what was found, what each
finding means, and where it happens.

    python run_cases.py --yasb <YASB repository or install folder> --cases <folder> --out <folder>
                        [--baseline <folder>] [--save-baseline <folder>] [--keep-all]
    python run_cases.py --yasb <YASB> --cases <folder> --runs <folder> --full [--save-baseline <name>]

With --runs, each run goes in <folder>/runs/<date and time> and is compared with the newest baseline in
<folder>/baselines; --save-baseline <name> keeps it there, such as at a release, and <folder>/latest.html opens the
newest report.

A case is flagged when it failed, has notes, or, with --baseline, its pictures changed from the baseline's. Only
flagged cases keep their pictures; the report lists the others by name. --save-baseline copies every picture of the
run to a folder, to compare later runs with, such as at a release. Cases are grouped in the report by the part of
their name before the first "-", such as "weather" for "weather-offline-light". The exit code is 1 when any case failed.
"""

import argparse
import colorsys
import datetime
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

RENDER = Path(__file__).resolve().parent / "render.py"
sys.path.insert(0, str(RENDER.parent))
import report as report_writer  # noqa: E402


def python_for(yasb: Path) -> Path:
    """The Python of YASB's repository, which has its packages, or this one."""
    venv = yasb / ".venv" / "Scripts" / "python.exe"
    return venv if venv.is_file() else Path(sys.executable)


def run_case(python: Path, yasb: Path, case: Path, out: Path, baseline: Path | None, full: bool = False,
             on_screen: bool = False) -> dict:
    """Renders one case, and returns its report; a crash is a failure with the end of what it printed."""
    command = [str(python), str(RENDER), "--yasb", str(yasb), "--case", str(case), "--out", str(out)]
    if baseline:
        command += ["--baseline", str(baseline)]
    if full:
        command.append("--full")
    if not on_screen:
        command.append("--offscreen")
    run = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    name = json.loads(case.read_text(encoding="utf-8"))["name"]
    report = out / f"{name}.json"
    if report.is_file() and run.returncode in (0, 1):
        return json.loads(report.read_text(encoding="utf-8"))
    return {"name": name, "pictures": [], "failures": [f"render.py failed: {(run.stderr or run.stdout).strip()[-600:]}"]}


def flagged(case: dict) -> bool:
    return bool(case.get("failures") or case.get("notes") or case.get("changed"))


# What the screen can change about a case's colors: nothing but these keys. Cases that differ only in their edge,
# scale, revision or what they expect look the same, so one of them on the screen does for all
LOOK_ONLY = ("name", "situation", "edge", "scale", "revision", "expect")


def screen_cases(cases: list[Path], screen: str) -> list[Path]:
    """The cases to render on the screen: every case with screen "all", none with "none", and with "see-through",
    one case of each look, at 100% on a top bar where there is one, for the see-through check"""
    if screen == "all":
        return list(cases)
    if screen == "none":
        return []
    looks: dict[str, Path] = {}
    for path in cases:
        case = json.loads(path.read_text(encoding="utf-8"))
        look = json.dumps({key: value for key, value in case.items() if key not in LOOK_ONLY}, sort_keys=True)
        best = case.get("edge", "top") == "top" and case.get("scale", 1) == 1
        if look not in looks or (best and not looks[look][1]):
            looks[look] = (path, best)
    return [path for path, _ in looks.values()]


def minutes_for(count: int, seconds: float) -> str:
    minutes = max(1, round(count * seconds / 60))
    return f"about {minutes} minute{'s' if minutes != 1 else ''}"


def run_all(yasb: Path, cases: list[Path], out: Path, title: str = "YASB render report",
            baseline: Path | None = None, save_baseline: Path | None = None, keep_all: bool = False,
            full: bool = False, screen: str = "see-through", jobs: int = 0) -> int:
    """Runs the cases and writes the report. Returns how many failed.

    screen says what runs on the screen, which takes over the keyboard and mouse while it runs: "see-through", the
    default, renders one case of each look there first, in one batch, for the see-through check alone, then every
    case offscreen; "all" renders every case on the screen; "none" renders offscreen only, without the see-through
    check. jobs is how many cases render offscreen at once; 0 picks one for every four processors, from 1 to 6."""
    import os  # noqa: PLC0415

    jobs = jobs or min(6, max(1, (os.cpu_count() or 4) // 4))
    out.mkdir(parents=True, exist_ok=True)
    # Pictures rendered offscreen differ from the screen's in their pixels, so a run compares only with a baseline
    # rendered the same way, which a baseline notes in uxlint-baseline.json
    how = "on the screen" if screen == "all" else "offscreen"
    if baseline:
        note = baseline / "uxlint-baseline.json"
        saved_how = json.loads(note.read_text(encoding="utf-8")).get("rendered") if note.is_file() else None
        if saved_how is None:
            print(f"Warning: the baseline {baseline.name} doesn't say how it was rendered. If it wasn't {how}, as "
                  "this run is, nearly every picture will show as changed.\n", flush=True)
        elif saved_how != how:
            print(f"The baseline {baseline.name} was rendered {saved_how}, and this run renders {how}: their pictures "
                  "differ in every pixel the renderers draw differently, so nothing could be compared. Render this run "
                  f"{saved_how}, or choose another baseline.", flush=True)
            return 1
    if save_baseline:
        save_baseline.mkdir(parents=True, exist_ok=True)
        (save_baseline / "uxlint-baseline.json").write_text(json.dumps({"rendered": how}) + "\n", encoding="utf-8")
    python = python_for(yasb)
    if screen != "all":
        # Qt's offscreen platform has no dark mode: a dark case would render light and pass for one it isn't
        dark = [case for case in cases
                if json.loads(case.read_text(encoding="utf-8")).get("scheme", "dark") == "dark"]
        if dark:
            print(f"Left out {len(dark)} dark case{'s' if len(dark) != 1 else ''}: offscreen rendering has no dark "
                  "mode, so they render only on the screen.\n", flush=True)
            cases = [case for case in cases if case not in dark]
    on_screen = screen_cases(cases, screen)
    see_through: dict[str, list[dict]] = {}
    if on_screen and screen != "all":
        print(f"First {len(on_screen)} case{'s' if len(on_screen) != 1 else ''} on the screen, for the see-through "
              "check, "
              f"{minutes_for(len(on_screen), 15)}. Bars and popups open on the screen: keep away from the keyboard "
              "and mouse until this says they're yours again.\n", flush=True)
        stay_awake(True, display=True)
        screen_out = out / "on-screen"
        try:
            for case in on_screen:
                result = run_case(python, yasb, case, screen_out, None, on_screen=True)
                # Only the see-through check is taken from the screen. A popup that didn't open there, or a crash,
                # leaves it undone, which the case's report says as a failure
                broken = [item for item in result.get("findings", []) if item["kind"] == "popup"]
                if "findings" in result and not broken:
                    see_through[result["name"]] = [item for item in result["findings"] if item["kind"] == "see-through"]
                    print(f"ok   {result['name']}, on the screen", flush=True)
                else:
                    why = broken[0]["message"] if broken else result["failures"][0]
                    see_through[result["name"]] = [{
                        "kind": "case", "severity": "failure", "picture": "", "rect": None,
                        "message": "the see-through check couldn't run on the screen: " + why}]
                    print(f"FAIL {result['name']}, on the screen: {why}", flush=True)
        finally:
            stay_awake(False)
            shutil.rmtree(screen_out, ignore_errors=True)
            print("\nThe screen part is done: the keyboard and mouse are yours again.\n", flush=True)
            beep()
    results: dict[str, list[dict]] = {}
    if screen == "all":
        print(f"Rendering {len(cases)} case{'s' if len(cases) != 1 else ''} on the screen, "
              f"{minutes_for(len(cases), 40 if full else 15)}. Bars and popups open on the screen: keep away from the "
              "keyboard and mouse until this says they're yours again.\n", flush=True)
    else:
        print(f"Rendering {len(cases)} case{'s' if len(cases) != 1 else ''} offscreen, {jobs} at a time, "
              f"{minutes_for(len(cases), (35 if full else 12) / jobs)}. Nothing shows, and the PC is yours "
              "meanwhile.\n", flush=True)
    stay_awake(True, display=screen == "all")
    try:
        failed = run_cases_into(python, yasb, cases, out, title, baseline, save_baseline, keep_all, results, full,
                                screen == "all", see_through, jobs)
    finally:
        stay_awake(False)
        print("\nFinished rendering: the keyboard and mouse are yours again." if screen == "all"
              else "\nFinished rendering.", flush=True)
        beep()
    return failed


def beep() -> None:
    if sys.platform == "win32":
        import winsound
        winsound.MessageBeep()


def stay_awake(on: bool, display: bool = True) -> None:
    """Asks Windows not to sleep while cases run, and while they run on the screen, not to lock or turn the display
    off either, as a video player does, and gives that back at the end. A lock screen can stop the popups drawing, and
    sleep stops the run"""
    if sys.platform != "win32":
        return
    import ctypes

    continuous, system, keep_display = 0x80000000, 0x00000001, 0x00000002
    wanted = system | (keep_display if display else 0) if on else 0
    ctypes.windll.kernel32.SetThreadExecutionState(continuous | wanted)


def run_cases_into(python: str, yasb: Path, cases: list[Path], out: Path, title: str, baseline: Path | None,
                   save_baseline: Path | None, keep_all: bool, results: dict[str, list[dict]],
                   full: bool = False, on_screen: bool = False, see_through: dict | None = None,
                   jobs: int = 1) -> int:
    # Offscreen, cases can run side by side, each in its own process with its own fake servers' ports; on the screen
    # they would cover each other, so they run one at a time. Each prints as it finishes; the report keeps the cases'
    # order
    from concurrent.futures import ThreadPoolExecutor, as_completed  # noqa: PLC0415

    done: dict[Path, dict] = {}
    with ThreadPoolExecutor(max_workers=1 if on_screen else max(1, jobs)) as pool:
        futures = {pool.submit(run_case, python, yasb, case, out, baseline, full, on_screen): case for case in cases}
        for future in as_completed(futures):
            done[futures[future]] = finish_case(future.result(), out, save_baseline, keep_all, see_through)
    for case in cases:
        results.setdefault(done[case]["name"].split("-", 1)[0], []).append(done[case])
    fixed = theme_colors(cases, {case["name"]: case for group in results.values() for case in group}, out)
    if fixed:
        print(f"\n{fixed} color{'s' if fixed != 1 else ''} stayed the same in another theme", flush=True)
    report = report_writer.write(out, [case for group in results.values() for case in group], title, baseline)
    failed = sum(1 for group in results.values() for case in group if case["failures"])
    print(f"\n{report}\n{failed} of {len(cases)} failed")
    return failed


def finish_case(result: dict, out: Path, save_baseline: Path | None, keep_all: bool,
                see_through: dict | None) -> dict:
    """Adds the case's see-through findings from its run on the screen, which lines up with this one as both are at
    the case's scale, keeps a baseline's pictures, drops the pictures of a case with nothing flagged, and prints how
    the case went."""
    for item in (see_through or {}).get(result["name"], []):
        result.setdefault("findings", []).append(item)
        result.setdefault("failures" if item["severity"] == "failure" else "notes", []).append(item["message"])
    pictures = result.get("pictures", [])
    if save_baseline:
        for picture in pictures:
            if (out / picture).is_file():
                shutil.copyfile(out / picture, save_baseline / picture)
    if not flagged(result) and not keep_all:
        for picture in pictures + list(result.get("crops", {}).values()):
            (out / picture).unlink(missing_ok=True)
        result["pictures"] = []
        result["crops"] = {}
    mark = "FAIL" if result["failures"] else "diff" if result.get("changed") else "ok  "
    print(f"{mark} {result['name']}", flush=True)
    return result


HEX = re.compile(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?\b")


def hue_and_saturation(color: str) -> tuple[float, float]:
    """A #rrggbb or #aarrggbb color's hue in degrees and its saturation, from 0 to 1."""
    digits = color.lstrip("#")[-6:]
    red, green, blue = (int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, _, saturation = colorsys.rgb_to_hls(red, green, blue)
    return hue * 360, saturation


def theme_colors(case_files: list[Path], reports: dict[str, dict], out: Path) -> int:
    """Pairs cases that differ only in theme, and fails each color the addon's own items show the same in both: it
    doesn't come from the theme. Windows' accent and its shades, colors the case sets and colors listed in
    "fixed-colors" are exempt. Returns how many it found."""
    folder_config: dict = {}
    groups: dict[str, dict[str, dict]] = {}
    for path in case_files:
        config_file = path.parent / "uxlint.json"
        if config_file.is_file() and not folder_config:
            folder_config = json.loads(config_file.read_text(encoding="utf-8"))
        case = json.loads(path.read_text(encoding="utf-8"))
        theme = case.get("theme", "default")
        rest = {key: value for key, value in case.items() if key not in ("name", "theme", "situation")}
        rest["addons"] = {key: value for key, value in case.get("addons", {}).items() if key != theme}
        groups.setdefault(json.dumps(rest, sort_keys=True), {}).setdefault(theme, case)
    found = 0
    for themes in groups.values():
        if len(themes) < 2:
            continue
        (first_theme, first), (second_theme, second) = list(themes.items())[:2]
        if first["name"] not in reports or second["name"] not in reports:
            continue
        skipped = set(folder_config.get("skip", [])) | set(first.get("skip", []))
        if "fixed-color" in skipped:
            continue
        quiet = "fixed-color" in set(folder_config.get("quiet", [])) | set(first.get("quiet", []))
        exempt = {color.lower()[-6:] for color in HEX.findall(json.dumps(first.get("settings", {})))}
        exempt |= {color.lower().lstrip("#")[-6:] for color in
                   first.get("fixed-colors", folder_config.get("fixed-colors", []))}
        accent_hue, _ = hue_and_saturation(first.get("accent", "#0078D4"))
        colors_one = reports[first["name"]].get("colors", {})
        colors_two = reports[second["name"]].get("colors", {})
        same: dict[tuple[str, str], list[str]] = {}
        for key in sorted(colors_one.keys() & colors_two.keys()):
            color = colors_one[key]
            if color != colors_two[key] or color.lower()[-6:] in exempt:
                continue
            hue, saturation = hue_and_saturation(color)
            if saturation > 0.35 and min(abs(hue - accent_hue), 360 - abs(hue - accent_hue)) < 12:
                continue
            where, file, kind, text, _, part = key.split("|")
            same.setdefault((file, "#" + color.lower()[-6:]), []).append(
                f"\u201c{text}\u201d" if text else f"a {kind}{' border' if part == 'border' else ''}")
        names = {first_theme: first["name"], second_theme: second["name"]}
        for (file, color), items in same.items():
            shown = ", ".join(items[:3]) + (f" and {len(items) - 3} more" if len(items) > 3 else "")
            message = (f"{file}: {shown} {'is' if len(items) == 1 else 'are'} {color} in both "
                       f"{first_theme} and {second_theme}")
            found += 1
            for theme, name in names.items():
                report = reports[name]
                severity = "note" if quiet else "failure"
                report.setdefault("findings", []).append({"kind": "fixed-color", "severity": severity,
                                                          "message": message, "picture": "", "rect": None,
                                                          "file": file, "color": color})
                report["notes" if quiet else "failures"].append(message)
                (out / f"{name}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--yasb", required=True, help="YASB's repository with its packages, or its install folder")
    parser.add_argument("--cases", required=True, help="the folder of case files")
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--out", help="the folder for the pictures and the report")
    where.add_argument("--runs", help="a folder that keeps every run, in runs/<date and time>, and baselines/: each "
                                      "run is compared with the newest baseline, and latest.html opens its report")
    parser.add_argument("--baseline", help="a folder of earlier pictures to compare with; with --runs, a baseline's "
                                           "name, instead of the newest")
    parser.add_argument("--save-baseline", help="a folder to copy every picture of this run to; with --runs, a name "
                                                "for it among the baselines, such as the version")
    parser.add_argument("--keep-all", action="store_true", help="keep the pictures of cases with nothing flagged")
    parser.add_argument("--title", default="YASB render report", help="the report's title")
    parser.add_argument("--full", action="store_true",
                        help="also click each widget again, remove it and so on, after its pictures; for releases")
    # Every case renders on the screen: Qt's offscreen platform has no dark mode, so a dark case there renders light
    parser.add_argument("--offscreen", action="store_true",
                        help="render in memory, so the screen is never used: light cases only, without the see-through "
                             "check, as Qt's offscreen platform has no dark mode")
    parser.add_argument("--jobs", type=int, default=0,
                        help="with --offscreen, how many cases render at once; by default one for every four "
                             "processors, up to 6")
    parser.add_argument("--yes", action="store_true", help="start without asking; the user has already agreed")
    args = parser.parse_args()
    # Every JSON file but uxlint.json, which holds what the cases share
    cases = sorted(path for path in Path(args.cases).resolve().glob("*.json") if path.name != "uxlint.json")
    screen = "none" if args.offscreen else "all"
    # Run in a terminal, ask first when windows will open over whatever the user is doing
    showing = len(screen_cases(cases, screen))
    if showing and not args.yes and sys.stdin.isatty():
        try:
            input(f"{showing} case{'s' if showing != 1 else ''} will open bars and popups on the screen first. Press "
                  "Enter to start, Ctrl+C to stop. ")
        except (KeyboardInterrupt, EOFError):
            print("\nStopped; nothing was rendered.")
            return 2
    if args.runs:
        runs = Path(args.runs).resolve()
        out = runs / "runs" / datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        baselines = runs / "baselines"
        if args.baseline:
            baseline = baselines / args.baseline
            if not baseline.is_dir():
                parser.error(f"no baseline {args.baseline} in {baselines}")
        else:
            saved = sorted(folder for folder in baselines.glob("*") if folder.is_dir()) if baselines.is_dir() else []
            baseline = saved[-1] if saved else None
        save_baseline = baselines / args.save_baseline if args.save_baseline else None
        if baseline:
            print(f"Comparing with the baseline {baseline.name}")
    else:
        out = Path(args.out).resolve()
        baseline = Path(args.baseline).resolve() if args.baseline else None
        save_baseline = Path(args.save_baseline).resolve() if args.save_baseline else None
    failed = run_all(Path(args.yasb).resolve(), cases, out, args.title, baseline=baseline,
                     save_baseline=save_baseline, keep_all=args.keep_all, full=args.full, screen=screen,
                     jobs=args.jobs)
    if args.runs and (out / "report.html").is_file():
        # latest.html opens the newest run's report
        (runs / "latest.html").write_text(
            f"<!DOCTYPE html><meta http-equiv='refresh' content='0; url=runs/{out.name}/report.html'>\n",
            encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
