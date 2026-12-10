"""Runs every case in a folder through render.py, and writes report.html and report.md: what was found, what each
finding means, and where it happens.

    python run_cases.py --yasb <YASB repository or install folder> --cases <folder> --out <folder>
                        [--baseline <folder>] [--save-baseline <folder>] [--keep-all]

A case is flagged when it failed, has notes, or, with --baseline, its pictures changed from the baseline's. Only
flagged cases keep their pictures; the report lists the others by name. --save-baseline copies every picture of the
run to a folder, to compare later runs with, such as at a release. Cases are grouped in the report by the part of
their name before the first "-", such as "drives" for "drives-no-lhm-light". The exit code is 1 when any case failed.
"""

import argparse
import json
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


def run_case(python: Path, yasb: Path, case: Path, out: Path, baseline: Path | None, full: bool = False) -> dict:
    """Renders one case, and returns its report; a crash is a failure with the end of what it printed."""
    command = [str(python), str(RENDER), "--yasb", str(yasb), "--case", str(case), "--out", str(out)]
    if baseline:
        command += ["--baseline", str(baseline)]
    if full:
        command.append("--full")
    run = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    name = json.loads(case.read_text(encoding="utf-8"))["name"]
    report = out / f"{name}.json"
    if report.is_file() and run.returncode in (0, 1):
        return json.loads(report.read_text(encoding="utf-8"))
    return {"name": name, "pictures": [], "failures": [f"render.py failed: {(run.stderr or run.stdout).strip()[-600:]}"]}


def flagged(case: dict) -> bool:
    return bool(case.get("failures") or case.get("notes") or case.get("changed"))


def run_all(yasb: Path, cases: list[Path], out: Path, title: str = "YASB render report",
            baseline: Path | None = None, save_baseline: Path | None = None, keep_all: bool = False,
            full: bool = False) -> int:
    """Runs the cases in order, printing each result, then writes the report. Returns how many failed."""
    out.mkdir(parents=True, exist_ok=True)
    if save_baseline:
        save_baseline.mkdir(parents=True, exist_ok=True)
    python = python_for(yasb)
    results: dict[str, list[dict]] = {}
    minutes = max(1, round(len(cases) * (30 if full else 15) / 60))
    print(f"Rendering {len(cases)} case{'s' if len(cases) != 1 else ''}, about {minutes} minute{'s' if minutes != 1 else ''}. Bars and popups open on "
          "the screen; keep away from the keyboard and mouse until this says it's finished.\n", flush=True)
    try:
        failed = run_cases_into(python, yasb, cases, out, title, baseline, save_baseline, keep_all, results, full)
    finally:
        print("\nFinished rendering: the keyboard and mouse are yours again.", flush=True)
        if sys.platform == "win32":
            import winsound
            winsound.MessageBeep()
    return failed


def run_cases_into(python: str, yasb: Path, cases: list[Path], out: Path, title: str, baseline: Path | None,
                   save_baseline: Path | None, keep_all: bool, results: dict[str, list[dict]],
                   full: bool = False) -> int:
    for case in cases:
        result = run_case(python, yasb, case, out, baseline, full)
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
        results.setdefault(result["name"].split("-", 1)[0], []).append(result)
        mark = "FAIL" if result["failures"] else "diff" if result.get("changed") else "ok  "
        print(f"{mark} {result['name']}", flush=True)
    report = report_writer.write(out, [case for group in results.values() for case in group], title, baseline)
    failed = sum(1 for group in results.values() for case in group if case["failures"])
    print(f"\n{report}\n{failed} of {len(cases)} failed")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--yasb", required=True, help="YASB's repository with its packages, or its install folder")
    parser.add_argument("--cases", required=True, help="the folder of case files")
    parser.add_argument("--out", required=True, help="the folder for the pictures and the report")
    parser.add_argument("--baseline", help="a folder of earlier pictures to compare with")
    parser.add_argument("--save-baseline", help="a folder to copy every picture of this run to")
    parser.add_argument("--keep-all", action="store_true", help="keep the pictures of cases with nothing flagged")
    parser.add_argument("--full", action="store_true",
                        help="also click each widget again, remove it and so on, after its pictures; for releases")
    parser.add_argument("--yes", action="store_true", help="start without asking; the user has already agreed")
    args = parser.parse_args()
    cases = sorted(Path(args.cases).resolve().glob("*.json"))
    # Run in a terminal, ask first: windows will open over whatever the user is doing
    if not args.yes and sys.stdin.isatty():
        try:
            input(f"{len(cases)} cases will open bars and popups on the screen. Press Enter to start, Ctrl+C to stop. ")
        except (KeyboardInterrupt, EOFError):
            print("\nStopped; nothing was rendered.")
            return 2
    failed = run_all(Path(args.yasb).resolve(), cases, Path(args.out).resolve(),
                     baseline=Path(args.baseline).resolve() if args.baseline else None,
                     save_baseline=Path(args.save_baseline).resolve() if args.save_baseline else None,
                     keep_all=args.keep_all, full=args.full)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
