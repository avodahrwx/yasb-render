"""Writes report.html and report.md from the case reports render.py wrote: what was found, what each finding means,
and where it happens.

    python report.py <folder of case reports> [--title "Release check"] [--baseline <folder>]

run_cases.py calls it after a run. Findings are grouped by kind, and each problem is listed once, with the
conditions it shows up under and a picture with the spot marked. The cases themselves follow, for reference.
"""

import argparse
import datetime
import html
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

# Each kind of finding in plain words, in the order the report shows them: the ones that stop an addon from working
# first, then what users of it run into, then notes
KINDS: dict[str, dict[str, str]] = {
    "popup": {
        "title": "The popup didn't open or showed nothing",
        "means": "Clicking the widget didn't open its popup, or the popup was empty, within the case's wait and ten "
                 "seconds more.",
        "affects": "Everyone using the widget under these conditions.",
        "fix": "Look at the QML warnings for the case. A popup that needs data it never got, or a missing "
               "togglePopup(), are the usual causes. A popup that's only slow can be given a longer wait in the "
               "case.",
    },
    "placement": {
        "title": "The popup is in the wrong place",
        "means": "The popup went off the screen or covered the bar.",
        "affects": "Anyone whose bar is on this edge of the screen.",
        "fix": "Place the popup beside the bar, on the side away from the screen edge: below a top bar, above a "
               "bottom one, right of a left one, left of a right one. Keep it within the screen.",
    },
    "network": {
        "title": "A request went to the internet",
        "means": "The addon asked for something from a real address. The renderer turns away every request that "
                 "isn't to this PC, so a test never reaches a real service with fake data.",
        "affects": "The test, which isn't testing what it should; and a user's privacy, if the request isn't one "
                   "they expect.",
        "fix": "Point the addon at a fake server in the case, through one of its settings, and make sure the address "
               "arrives before the addon's first request.",
    },
    "qml-warning": {
        "title": "QML warnings",
        "means": "Qt logged a warning from one of the addon's files: a binding loop, a missing property, a type "
                 "error. YASB's log shows the same to users.",
        "affects": "Often nobody visibly, but each one is code that doesn't do what it was written to do, and some "
                   "show up as wrong values or slow popups.",
        "fix": "Fix the line the warning names. A case that expects a warning, such as one about a broken file it "
               "set up, lists it in \"allow\".",
    },
    "expectation": {
        "title": "A check of the case failed",
        "means": "An expression the case expected to have a value had another, or failed.",
        "affects": "Depends on the check: it's the case author's statement of what should be true.",
        "fix": "Read the expression and its value. Either the addon is wrong, or the case's expectation is.",
    },
    "case": {
        "title": "The case couldn't be set up as written",
        "means": "A setting the case sets doesn't exist, or one of its actions failed.",
        "affects": "The test, which ran under other conditions than intended.",
        "fix": "Check the setting's name against the addon's settings, or the action's expression.",
    },
    "contrast": {
        "title": "Text or icons too faint to read",
        "means": "The contrast between the text or icon and what's behind it is below what WCAG asks: 4.5:1 for "
                 "text, 3:1 for large text and for icons. The ratio runs from 1:1, invisible, to 21:1, black on "
                 "white.",
        "affects": "Anyone with low vision, older eyes, a dim or glossy screen, or sunlight on it; and everyone, "
                   "at a glance.",
        "fix": "Use the theme's text colors for words, and keep state colors (warning, error, accent) for icons, "
               "fills and marks around them, where 3:1 is enough. A state color that's too light as text in light "
               "mode is common. Avoid the theme's tertiary text color for anything that must be read.",
        "standard": "WCAG 2.2, 1.4.3 Contrast (Minimum) and 1.4.11 Non-text Contrast",
    },
    "cut-off": {
        "title": "Text cut off with no way to read the rest",
        "means": "A name or label is cut short with \"…\", and nothing shows the whole of it.",
        "affects": "Anyone whose names are longer than yours: other monitors, drives, languages.",
        "fix": "Give the text room first: wrap it, widen the popup, or show something shorter, such as a number. "
               "Where it still can't fit, add a tooltip with the whole text.",
        "standard": "WCAG 2.2, 1.4.10 Reflow, in spirit",
    },
    "icon-button": {
        "title": "Buttons with only an icon and no tooltip",
        "means": "A button shows an icon and no words, and hovering over it says nothing.",
        "affects": "Anyone who doesn't recognize the icon. Accessible.name helps screen readers, but a mouse user "
                   "never sees it.",
        "fix": "Add ToolTip.text, the same words as Accessible.name.",
        "standard": "WCAG 2.2, 1.1.1 Non-text Content and 2.5.3 Label in Name",
    },
    "unnamed-control": {
        "title": "Controls a screen reader can't name",
        "means": "A check box or switch has no text and no Accessible.name, so a screen reader announces only "
                 "\"switch\" or \"check box\".",
        "affects": "Anyone using a screen reader.",
        "fix": "Set Accessible.name to the label shown beside the control.",
        "standard": "WCAG 2.2, 4.1.2 Name, Role, Value",
    },
    "see-through": {
        "title": "Notes: a see-through theme loses contrast over some desktops",
        "means": "The theme's background lets the desktop show through. The text passes against the theme's own "
                 "color, but over a black, grey or white desktop it drops below WCAG's ratio.",
        "affects": "Users of this theme with a desktop like that. It's the theme's to fix, not the addon's.",
        "fix": "For theme authors: a more opaque background, or stronger text colors. Cases with \"theme-check\": "
               "true fail on these.",
        "standard": "WCAG 2.2, 1.4.3 Contrast (Minimum)",
    },
    "changed": {
        "title": "Pictures that changed from the baseline",
        "means": "The picture differs from the same case's picture in the baseline, in more than 0.05% of its "
                 "pixels.",
        "affects": "Nobody, if the change was meant. It catches the changes that weren't.",
        "fix": "Look at the baseline, the changes in magenta and the new picture. Save a new baseline once the "
               "changes are right. A picture that shows the date or time changes every day.",
    },
}
SEVERITY_ORDER = {"failure": 0, "note": 1, "change": 2}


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


def subject(entry: dict) -> str:
    """What a finding is about, in a few words, for grouping and for the table."""
    kind = entry["kind"]
    text = entry.get("text", "")
    # "in the popup", or "in popup 2" when a widget opens more than one window
    window = entry.get("window", "")
    where = ("on the bar" if window == "bar" else "in the popup" if window == "popup 1"
             else f"in {window}" if window else "")
    if kind in ("contrast", "see-through"):
        thing = "an icon" if entry.get("icon") else f"“{text[:60]}”"
        extra = f" over a {entry['desktop']} desktop" if kind == "see-through" else ""
        needed = f"{entry['needed']:g}"
        return (f"{thing} {where}: {entry['ratio']}:1{extra}, needs {needed}:1 "
                f"({entry['color']} on {entry['behind']})")
    if kind == "cut-off":
        return f"“{text}” {where}"
    if kind == "icon-button":
        return f"“{text}” {where}"
    if kind == "unnamed-control":
        return f"a {text} {where}"
    if kind == "network":
        return entry.get("url", entry["message"])
    if kind == "qml-warning":
        return entry.get("warning", entry["message"]).split("/config/", 1)[-1]
    if kind == "changed":
        return entry.get("picture", entry["message"])
    return entry["message"]


def conditions_text(cases: list[dict]) -> str:
    """The conditions a problem shows up under, such as "both themes, light mode, top edge"."""
    keys = [("theme", "theme"), ("scheme", "mode"), ("edge", "edge"), ("scale", "scale")]
    parts = []
    for key, word in keys:
        values = sorted({str(case["conditions"][key]) for case in cases
                         if key in case.get("conditions", {})})
        if not values:
            continue
        if key == "theme":
            values = ["YASB's default" if value == "default" else value.split(".", 1)[-1].capitalize() for value in values]
        if key == "scale":
            values = [f"{round(float(value) * 100)}%" for value in values]
        if len(values) == 1:
            parts.append(f"{values[0]} {word}")
        else:
            parts.append(f"{' and '.join(values)} {word}s")
    return ", ".join(parts)


def issues(cases: list[dict]) -> dict[str, list[dict]]:
    """For each kind, its distinct problems: { addon, subject, severity, cases, example } , most cases first."""
    grouped: dict[str, dict[tuple, dict]] = defaultdict(dict)
    for case in cases:
        for entry in findings_of(case):
            kind = entry["kind"] if entry["kind"] in KINDS else "case"
            key = (group_of(case), subject(entry))
            issue = grouped[kind].setdefault(key, {"addon": key[0], "subject": key[1],
                                                   "severity": entry.get("severity", "failure"), "cases": [],
                                                   "example": None, "mark": None})
            if case not in issue["cases"]:
                issue["cases"].append(case)
            if issue["example"] is None and entry.get("marked"):
                issue["example"] = entry.get("closeup") or entry["marked"]
                issue["full"] = entry["marked"]
                issue["mark"] = entry.get("mark")
            elif issue["example"] is None and entry.get("diff"):
                issue["example"] = entry["diff"]
    return {kind: sorted(found.values(), key=lambda issue: (issue["addon"], -len(issue["cases"]), issue["subject"]))
            for kind, found in grouped.items()}


def relative(path: Path, out: Path) -> str:
    return os.path.relpath(path, out).replace("\\", "/")


def write_html(out: Path, cases: list[dict], title: str, baseline: Path | None) -> Path:
    found = issues(cases)
    groups = sorted({group_of(case) for case in cases})
    failed = [case for case in cases if case["failures"]]
    when = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    e = html.escape
    parts = [f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{e(title)}</title>
<style>
body{{font-family:"Segoe UI",system-ui,sans-serif;margin:0;background:#f4f4f6;color:#1b1b1f;line-height:1.45}}
main{{max-width:1180px;margin:0 auto;padding:28px 32px 64px}}
h1{{margin:0 0 4px;font-size:28px}}h2{{margin:40px 0 8px;font-size:21px}}h3{{margin:0 0 6px;font-size:17px}}
.sub{{color:#555;margin:0 0 20px}}
.verdict{{font-size:18px;padding:14px 18px;border-radius:10px;margin:16px 0 24px}}
.verdict.ok{{background:#e3f5e8;border:1px solid #9bd3ab}}.verdict.bad{{background:#fde8eb;border:1px solid #f0a8b4}}
table{{border-collapse:collapse;width:100%;background:#fff;border-radius:8px;overflow:hidden}}
th,td{{text-align:left;padding:8px 12px;border-bottom:1px solid #e6e6ea;vertical-align:top;font-size:14px}}
th{{background:#ececf1;font-weight:600}}
.kind{{background:#fff;border-radius:12px;padding:18px 20px;margin:18px 0;border-left:6px solid #e8114d}}
.kind.note{{border-left-color:#8a8a99}}.kind.change{{border-left-color:#7a4fd6}}
dl.explain{{display:grid;grid-template-columns:130px 1fr;gap:4px 14px;margin:8px 0 14px;font-size:14px}}
dl.explain dt{{font-weight:600;color:#444}}dl.explain dd{{margin:0}}
.issue td.pic img{{max-width:340px;max-height:180px;border:1px solid #ddd;border-radius:6px}}
.count{{white-space:nowrap;color:#444}}.mark{{display:inline-block;background:#e8114d;color:#fff;font-weight:700;
padding:0 6px;border-radius:3px;font-size:12px;margin-right:6px}}
details{{margin:4px 0}}summary{{cursor:pointer;color:#444;font-size:13px}}
.cases td{{font-size:13px}}.cases img{{max-width:220px;border:1px solid #ddd;border-radius:4px;margin:2px}}
.pass{{color:#1a7f37}}.fail{{color:#c4102f;font-weight:600}}
nav a{{margin-right:14px;font-size:14px}}
</style></head><body><main>
<h1>{e(title)}</h1>
<p class="sub">{len(cases)} cases, run {e(when)}{f", compared with the baseline {e(baseline.name)}" if baseline else ""}</p>
"""]
    problems = sum(len(found.get(kind, [])) for kind in KINDS if kind not in ("see-through", "changed"))
    if failed:
        parts.append(f"<div class='verdict bad'><b>{len(failed)} of {len(cases)} cases failed</b>, with "
                     f"{problems} distinct problems. Each is listed once below, with what it means and how to fix it."
                     "</div>")
    else:
        parts.append(f"<div class='verdict ok'><b>All {len(cases)} cases passed.</b></div>")
    # Summary by addon
    parts.append("<h2>By addon</h2><table><tr><th>Addon</th><th>Cases</th><th>Failed</th><th>Problems</th>"
                 "<th>Notes</th><th>Changed pictures</th></tr>")
    for group in groups:
        mine = [case for case in cases if group_of(case) == group]
        count = {kind: sum(1 for issue in found.get(kind, []) if issue["addon"] == group) for kind in KINDS}
        problems_here = sum(value for kind, value in count.items() if kind not in ("see-through", "changed"))
        failed_here = sum(1 for case in mine if case["failures"])
        parts.append(f"<tr><td>{e(group)}</td><td>{len(mine)}</td>"
                     f"<td class='{'fail' if failed_here else 'pass'}'>{failed_here}</td><td>{problems_here}</td>"
                     f"<td>{count['see-through']}</td><td>{count['changed']}</td></tr>")
    parts.append("</table>")
    # Findings by kind
    shown_kinds = [kind for kind in KINDS if found.get(kind)]
    if shown_kinds:
        parts.append("<h2>Findings</h2><nav>" + "".join(
            f"<a href='#{kind}'>{e(KINDS[kind]['title'])} ({len(found[kind])})</a>" for kind in shown_kinds) + "</nav>")
    for kind in shown_kinds:
        info = KINDS[kind]
        severity = found[kind][0]["severity"]
        klass = "kind" + (" note" if severity == "note" else " change" if severity == "change" else "")
        parts.append(f"<section class='{klass}' id='{kind}'><h3>{e(info['title'])}</h3><dl class='explain'>"
                     f"<dt>What it means</dt><dd>{e(info['means'])}</dd>"
                     f"<dt>Who it affects</dt><dd>{e(info['affects'])}</dd>"
                     f"<dt>How to fix it</dt><dd>{e(info['fix'])}</dd>"
                     + (f"<dt>Standard</dt><dd>{e(info['standard'])}</dd>" if "standard" in info else "")
                     + "</dl><table class='issue'><tr><th>Addon</th><th>Problem</th><th>Where it happens</th>"
                     "<th>Example</th></tr>")
        for issue in found[kind]:
            names = [case["name"] for case in issue["cases"]]
            picture = ""
            if issue["example"]:
                mark = f"<span class='mark'>{issue['mark']}</span>marked " if issue["mark"] else ""
                full = issue.get("full") or issue["example"]
                picture = (f"<a href='{e(full)}' title='The whole picture'><img src='{e(issue['example'])}' "
                           f"alt='{e(issue['subject'])}'></a><br><small>{mark}in {e(names[0])}</small>")
            parts.append(f"<tr><td>{e(issue['addon'])}</td><td>{e(issue['subject'])}</td>"
                         f"<td><span class='count'>{len(names)} case{'s' if len(names) != 1 else ''}</span>: "
                         f"{e(conditions_text(issue['cases']))}<details><summary>Cases</summary>"
                         f"{e(', '.join(names))}</details></td><td class='pic'>{picture}</td></tr>")
        parts.append("</table></section>")
    # Every case
    parts.append("<h2>Every case</h2><table class='cases'><tr><th>Case</th><th>Result</th><th>Pictures kept</th></tr>")
    for case in sorted(cases, key=lambda case: (not case["failures"], case["name"])):
        result = (f"<span class='fail'>{len(case['failures'])} failed</span>" if case["failures"]
                  else "<span class='pass'>passed</span>")
        if case.get("notes"):
            result += f", {len(case['notes'])} notes"
        if case.get("changed"):
            result += f", {len(case['changed'])} changed"
        pictures = "".join(f"<a href='{e(picture)}'><img src='{e(picture)}' alt='{e(picture)}'></a>"
                           for picture in case.get("pictures", []))
        parts.append(f"<tr><td>{e(case['name'])}</td><td>{result}</td><td>{pictures}</td></tr>")
    parts.append("</table></main></body></html>")
    path = out / "report.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def write_markdown(out: Path, cases: list[dict], title: str) -> Path:
    """The same summary and findings, without pictures, for an issue or a message."""
    found = issues(cases)
    failed = [case for case in cases if case["failures"]]
    lines = [f"# {title}", "",
             f"{len(failed)} of {len(cases)} cases failed." if failed else f"All {len(cases)} cases passed.", ""]
    for kind in [kind for kind in KINDS if found.get(kind)]:
        info = KINDS[kind]
        lines += [f"## {info['title']}", "", info["means"], "", f"**How to fix it:** {info['fix']}", ""]
        for issue in found[kind]:
            count = len(issue["cases"])
            lines.append(f"- **{issue['addon']}:** {issue['subject']}. {count} case{'s' if count != 1 else ''}: "
                         f"{conditions_text(issue['cases'])}.")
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
