"""Runs every case in a folder through render.py, and writes report.html with the flagged cases first.

    python run_cases.py --yasb <YASB repository or install folder> --cases <folder> --out <folder>
                        [--baseline <folder>] [--save-baseline <folder>] [--keep-all]

A case is flagged when it failed, has notes, or, with --baseline, its pictures changed from the baseline's. Only
flagged cases keep their pictures; the report lists the others by name. --save-baseline copies every picture of the
run to a folder, to compare later runs with, such as at a release. Cases are grouped in the report by the part of
their name before the first "-", such as "drives" for "drives-no-lhm-light". The exit code is 1 when any case failed.
"""

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

RENDER = Path(__file__).resolve().parent / "render.py"


def python_for(yasb: Path) -> Path:
    """The Python of YASB's repository, which has its packages, or this one."""
    venv = yasb / ".venv" / "Scripts" / "python.exe"
    return venv if venv.is_file() else Path(sys.executable)


def run_case(python: Path, yasb: Path, case: Path, out: Path, baseline: Path | None) -> dict:
    """Renders one case, and returns its report; a crash is a failure with the end of what it printed."""
    command = [str(python), str(RENDER), "--yasb", str(yasb), "--case", str(case), "--out", str(out)]
    if baseline:
        command += ["--baseline", str(baseline)]
    run = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    name = json.loads(case.read_text(encoding="utf-8"))["name"]
    report = out / f"{name}.json"
    if report.is_file() and run.returncode in (0, 1):
        return json.loads(report.read_text(encoding="utf-8"))
    return {"name": name, "pictures": [], "failures": [f"render.py failed: {(run.stderr or run.stdout).strip()[-600:]}"]}


def flagged(case: dict) -> bool:
    return bool(case.get("failures") or case.get("notes") or case.get("changed"))


def items(entries: list[str], klass: str) -> str:
    return f"<ul class='{klass}'>" + "".join(f"<li>{html.escape(entry)}</li>" for entry in entries) + "</ul>"


def write_report(out: Path, results: dict[str, list[dict]], title: str = "YASB render report",
                 baseline: Path | None = None) -> Path:
    """report.html: each group's flagged cases with their pictures, failed ones outlined, then the rest by name."""
    parts = [f"<!DOCTYPE html><meta charset='utf-8'><title>{html.escape(title)}</title><style>",
             "body{font-family:Segoe UI,sans-serif;background:#808080;margin:24px}",
             "h1,h2{color:#111}.grid{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start}",
             ".case{background:#9a9a9a;padding:8px;border-radius:8px;max-width:1040px}",
             ".case.failed{outline:4px solid #c42b1c}.case p{margin:4px 0;font-size:13px}",
             ".case img{max-width:500px;display:inline-block;vertical-align:top;margin:6px 6px 0 0}",
             "ul{margin:4px 0;font-size:13px}ul.failures{color:#600}ul.notes,ul.changed{color:#222}",
             ".passed{font-size:13px;color:#222}</style>"]
    total = sum(len(cases) for cases in results.values())
    failed = sum(1 for cases in results.values() for case in cases if case["failures"])
    changed = sum(1 for cases in results.values() for case in cases if case.get("changed"))
    summary = f"{total - failed} of {total} cases passed"
    if baseline:
        summary += f", {changed} changed from the baseline"
    parts.append(f"<h1>{html.escape(title)}: {summary}</h1>")
    for group, cases in results.items():
        cases = sorted(cases, key=lambda case: (not case["failures"], not flagged(case), case["name"]))
        passed = sum(1 for case in cases if not case["failures"])
        parts.append(f"<h2>{html.escape(group)}: {passed} of {len(cases)}</h2><div class='grid'>")
        quiet = []
        for case in cases:
            if not flagged(case):
                quiet.append(case["name"])
                continue
            parts.append(f"<div class='{'case failed' if case['failures'] else 'case'}'>"
                         f"<p><b>{html.escape(case['name'])}</b></p>")
            if case["failures"]:
                parts.append(items(case["failures"], "failures"))
            if case.get("notes"):
                parts.append(items(case["notes"], "notes"))
            for difference in case.get("changed", []):
                parts.append(items([f"{difference['picture']} changed: {difference['change']}"], "changed"))
                if baseline and difference["change"] != "new":
                    before = os.path.relpath(baseline / difference["picture"], out).replace("\\", "/")
                    parts.append(f"<img src='{html.escape(before)}' alt='before' title='before'>")
                if difference.get("diff"):
                    parts.append(f"<img src='{html.escape(difference['diff'])}' alt='changes' title='changes'>")
            for picture in case.get("pictures", []):
                parts.append(f"<img src='{html.escape(picture)}' alt='{html.escape(picture)}'>")
            parts.append("</div>")
        parts.append("</div>")
        if quiet:
            parts.append(f"<p class='passed'>Passed, nothing to look at: {html.escape(', '.join(quiet))}</p>")
    report = out / "report.html"
    report.write_text("\n".join(parts), encoding="utf-8")
    return report


def run_all(yasb: Path, cases: list[Path], out: Path, title: str = "YASB render report",
            baseline: Path | None = None, save_baseline: Path | None = None, keep_all: bool = False) -> int:
    """Runs the cases in order, printing each result, then writes the report. Returns how many failed."""
    out.mkdir(parents=True, exist_ok=True)
    if save_baseline:
        save_baseline.mkdir(parents=True, exist_ok=True)
    python = python_for(yasb)
    results: dict[str, list[dict]] = {}
    for case in cases:
        result = run_case(python, yasb, case, out, baseline)
        pictures = result.get("pictures", [])
        if save_baseline:
            for picture in pictures:
                if (out / picture).is_file():
                    shutil.copyfile(out / picture, save_baseline / picture)
        if not flagged(result) and not keep_all:
            for picture in pictures:
                (out / picture).unlink(missing_ok=True)
            result["pictures"] = []
        results.setdefault(result["name"].split("-", 1)[0], []).append(result)
        mark = "FAIL" if result["failures"] else "diff" if result.get("changed") else "ok  "
        print(f"{mark} {result['name']}", flush=True)
    report = write_report(out, results, title, baseline)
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
    args = parser.parse_args()
    cases = sorted(Path(args.cases).resolve().glob("*.json"))
    failed = run_all(Path(args.yasb).resolve(), cases, Path(args.out).resolve(),
                     baseline=Path(args.baseline).resolve() if args.baseline else None,
                     save_baseline=Path(args.save_baseline).resolve() if args.save_baseline else None,
                     keep_all=args.keep_all)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
