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
RENDER = HERE.parent / "plugins" / "uxlint" / "skills" / "yasb-uxlint" / "scripts" / "render.py"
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
    "each bar runs its own copy of a helper: echo yasb-uxlint",
    "has a click target",
    "\"Spills over its neighbour\" runs over",
    "and nothing in it scrolls",
    "after reloading, 2 windows showed",
    "shows \"Tiny\" at 9",
    "after it opened",
    "Tab never reaches \u201cMouseArea\u201d",
    "Escape doesn't close the popup",
    "Enter and Space on the focused widget don't open its popup",
    "\u201cOut of sight\u201d, which is scrolled or cut out of sight",
    "cuts off part of \u201cClipped\u201d's focus ring",
]
NOT_EXPECTED = ["\"Readable\"", "\"Checks\""]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--yasb", required=True, help="YASB's repository with its packages, or its install folder")
    parser.add_argument("--offscreen", action="store_true",
                        help="render in memory instead of on the screen; the fixture must then be a light case")
    args = parser.parse_args()
    yasb = Path(args.yasb).resolve()
    venv = yasb / ".venv" / "Scripts" / "python.exe"
    python = venv if venv.is_file() else Path(sys.executable)
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([str(python), str(RENDER), "--yasb", str(yasb), "--case", str(HERE / "fixtures" / "checks.json"),
                        "--out", out, "--full"] + (["--offscreen"] if args.offscreen else []),
                       capture_output=True, text=True, timeout=180)
        report = Path(out) / "self-test.json"
        if not report.is_file():
            print("render.py wrote no report")
            return 1
        data = json.loads(report.read_text(encoding="utf-8"))
        # Notes count too: some checks only note what they find
        failures = data["failures"] + data["notes"]
    missing = [text for text in EXPECTED if not any(text in failure for failure in failures)]
    wrong = [text for text in NOT_EXPECTED if any(text in failure for failure in failures)]
    for text in missing:
        print(f"missing: a failure mentioning {text}")
    for text in wrong:
        print(f"wrong: a failure mentioning {text}")
    pairing = theme_pairing()
    if pairing:
        print(f"theme colors: {pairing}")
    if not missing and not wrong and not pairing:
        print(f"ok: {len(EXPECTED)} checks fired, none on readable text, and theme colors pair")
    return 1 if missing or wrong or pairing else 0


def theme_pairing() -> str:
    """run_cases.py's theme-color check on two made-up reports: a fixed color fails, a themed one and the accent
    don't. Returns what went wrong, or ""."""
    sys.path.insert(0, str(RENDER.parent))
    import run_cases  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        reports = {}
        for theme, text in (("default", "#ffeeeeee"), ("john.other", "#ff222222")):
            name = f"pair-{theme}"
            (root / f"{name}.json").write_text(json.dumps({"name": name, "theme": theme, "addons": {}}),
                                               encoding="utf-8")
            reports[name] = {"name": name, "failures": [], "notes": [], "findings": [], "colors": {
                "popup 1|W.qml|Text|Themed|1|color": text,
                "popup 1|W.qml|Rectangle||1|color": "#ffff00ff",
                "popup 1|W.qml|Rectangle||2|color": "#ff0078d4"}}
        found = run_cases.theme_colors(sorted(root.glob("pair-*.json")), reports, root)
        messages = reports["pair-default"]["failures"]
    if found != 1 or len(messages) != 1 or "#ff00ff" not in messages[0]:
        return f"expected one finding for #ff00ff, got {messages}"
    return ""


if __name__ == "__main__":
    sys.exit(main())
