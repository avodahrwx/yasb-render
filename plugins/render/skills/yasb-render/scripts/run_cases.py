"""Runs every case in a folder through render.py, and writes report.html with the failed cases first.

    python run_cases.py --yasb <YASB repository or install folder> --cases <folder> --out <folder>

Cases are grouped in the report by the part of their name before the first "-", such as "drives" for
"drives-no-lhm-light". The exit code is 1 when any case failed.
"""

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path

RENDER = Path(__file__).resolve().parent / "render.py"


def python_for(yasb: Path) -> Path:
    """The Python of YASB's repository, which has its packages, or this one."""
    venv = yasb / ".venv" / "Scripts" / "python.exe"
    return venv if venv.is_file() else Path(sys.executable)


def run_case(python: Path, yasb: Path, case: Path, out: Path) -> dict:
    """Renders one case, and returns its report; a crash is a failure with the end of what it printed."""
    run = subprocess.run([str(python), str(RENDER), "--yasb", str(yasb), "--case", str(case), "--out", str(out)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    name = json.loads(case.read_text(encoding="utf-8"))["name"]
    report = out / f"{name}.json"
    if report.is_file() and run.returncode in (0, 1):
        return json.loads(report.read_text(encoding="utf-8"))
    return {"name": name, "pictures": [], "failures": [f"render.py failed: {(run.stderr or run.stdout).strip()[-600:]}"]}


def write_report(out: Path, results: dict[str, list[dict]], title: str = "YASB render report") -> Path:
    """report.html: each group's cases with their pictures, the failed ones first and outlined."""
    parts = [f"<!DOCTYPE html><meta charset='utf-8'><title>{html.escape(title)}</title><style>",
             "body{font-family:Segoe UI,sans-serif;background:#808080;margin:24px}",
             "h1,h2{color:#111}.grid{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start}",
             ".case{background:#9a9a9a;padding:8px;border-radius:8px;max-width:520px}",
             ".case.failed{outline:4px solid #c42b1c}.case p{margin:4px 0;font-size:13px}",
             ".case img{max-width:500px;display:block;margin-top:6px}ul{margin:4px 0;color:#600;font-size:13px}",
             "ul.notes{color:#333}",
             "</style>"]
    total = sum(len(cases) for cases in results.values())
    failed = sum(1 for cases in results.values() for case in cases if case["failures"])
    parts.append(f"<h1>{html.escape(title)}: {total - failed} of {total} cases passed</h1>")
    for group, cases in results.items():
        cases = sorted(cases, key=lambda case: (not case["failures"], case["name"]))
        passed = sum(1 for case in cases if not case["failures"])
        parts.append(f"<h2>{html.escape(group)}: {passed} of {len(cases)}</h2><div class='grid'>")
        for case in cases:
            parts.append(f"<div class='{'case failed' if case['failures'] else 'case'}'>"
                         f"<p><b>{html.escape(case['name'])}</b></p>")
            if case["failures"]:
                parts.append("<ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in case["failures"]) + "</ul>")
            if case.get("notes"):
                parts.append("<ul class='notes'>" + "".join(f"<li>{html.escape(item)}</li>"
                                                            for item in case["notes"]) + "</ul>")
            for picture in case.get("pictures", []):
                parts.append(f"<img src='{html.escape(picture)}' alt='{html.escape(picture)}'>")
            parts.append("</div>")
        parts.append("</div>")
    report = out / "report.html"
    report.write_text("\n".join(parts), encoding="utf-8")
    return report


def run_all(yasb: Path, cases: list[Path], out: Path, title: str = "YASB render report") -> int:
    """Runs the cases in order, printing each result, then writes the report. Returns how many failed."""
    out.mkdir(parents=True, exist_ok=True)
    python = python_for(yasb)
    results: dict[str, list[dict]] = {}
    for case in cases:
        result = run_case(python, yasb, case, out)
        results.setdefault(result["name"].split("-", 1)[0], []).append(result)
        print(f"{'FAIL' if result['failures'] else 'ok  '} {result['name']}", flush=True)
    report = write_report(out, results, title)
    failed = sum(1 for group in results.values() for case in group if case["failures"])
    print(f"\n{report}\n{failed} of {len(cases)} failed")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--yasb", required=True, help="YASB's repository with its packages, or its install folder")
    parser.add_argument("--cases", required=True, help="the folder of case files")
    parser.add_argument("--out", required=True, help="the folder for the pictures and the report")
    args = parser.parse_args()
    cases = sorted(Path(args.cases).resolve().glob("*.json"))
    return 1 if run_all(Path(args.yasb).resolve(), cases, Path(args.out).resolve()) else 0


if __name__ == "__main__":
    sys.exit(main())
