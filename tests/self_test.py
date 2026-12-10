"""Checks that render.py still finds what it should, with a widget built to fail each check.

    python tests/self_test.py --yasb <YASB repository or install folder>

Exits 1, listing what's missing, when a check no longer fires, or when one fires on text it shouldn't.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RENDER = HERE.parent / "plugins" / "render" / "skills" / "yasb-render" / "scripts" / "render.py"
EXPECTED = [
    "\"Faint text\"",
    "cuts off \"A name far too long for its space\"",
    "icon-only button \"Refresh\"",
    "has a CheckBox at",
    "blocked a request to https://example.com/render-self-test",
    "created notes.json in its own folder",
    "clicking the widget with its popup open didn't close it",
    "removing the widget left 1 window",
    "a timer repeats every 200 ms while the popup is closed",
    "a helper runs every 2000 ms while the popup is closed",
    "each bar runs its own copy of a helper: echo yasb-render",
]
NOT_EXPECTED = ["\"Readable\"", "\"Checks\""]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--yasb", required=True, help="YASB's repository with its packages, or its install folder")
    args = parser.parse_args()
    yasb = Path(args.yasb).resolve()
    venv = yasb / ".venv" / "Scripts" / "python.exe"
    python = venv if venv.is_file() else Path(sys.executable)
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([str(python), str(RENDER), "--yasb", str(yasb), "--case", str(HERE / "fixtures" / "checks.json"),
                        "--out", out, "--full"], capture_output=True, text=True, timeout=180)
        report = Path(out) / "self-test.json"
        if not report.is_file():
            print("render.py wrote no report")
            return 1
        failures = json.loads(report.read_text(encoding="utf-8"))["failures"]
    missing = [text for text in EXPECTED if not any(text in failure for failure in failures)]
    wrong = [text for text in NOT_EXPECTED if any(text in failure for failure in failures)]
    for text in missing:
        print(f"missing: a failure mentioning {text}")
    for text in wrong:
        print(f"wrong: a failure mentioning {text}")
    if not missing and not wrong:
        print(f"ok: {len(EXPECTED)} checks fired, none on readable text")
    return 1 if missing or wrong else 0


if __name__ == "__main__":
    sys.exit(main())
